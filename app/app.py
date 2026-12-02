import os
import re

from flask import (
    Flask,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from .auth import AdminStore
from .db import Database
from .i18n import (
    DEFAULT_LANG,
    LANG_LABELS,
    SUPPORTED_LANGS,
    configure,
    current_lang,
    global_lang,
    set_global_lang,
    t,
)
from .rsync import TaskRunner
from .scheduler import SyncScheduler, validate_cron
from .ssh_keys import SSHKeyStore


def _reset_session():
    """清空会话但保留语言选择。"""
    lang = session.get("lang", DEFAULT_LANG)
    session.clear()
    if lang in SUPPORTED_LANGS:
        session["lang"] = lang


def _int(value, default):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _form_to_task(form, sync_root):
    name = (form.get("name") or "").strip()
    local_path = (form.get("local_path") or "").strip()
    if not local_path:
        slug = re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_") or "task"
        local_path = os.path.join(sync_root, slug)
    mode = form.get("mode") if form.get("mode") in ("daemon", "ssh") else "daemon"
    auth_method = form.get("auth_method")
    if auth_method not in ("password", "key"):
        auth_method = "key" if mode == "ssh" else "password"
    if mode == "daemon":
        auth_method = "password"  # rsync daemon 协议只支持密码认证
    return {
        "name": name,
        "mode": mode,
        "auth_method": auth_method,
        "host": (form.get("host") or "").strip(),
        "port": _int(form.get("port"), 873),
        "module": (form.get("module") or "").strip().strip("/"),
        "remote_path": (form.get("remote_path") or "").strip(),
        "username": (form.get("username") or "").strip(),
        "password": form.get("password") or "",
        "local_path": local_path,
        "extra_options": (form.get("extra_options") or "").strip(),
        "delete_extraneous": 1 if form.get("delete_extraneous") else 0,
        "compress": 1 if form.get("compress") else 0,
        "schedule": (form.get("schedule") or "").strip(),
        "enabled": 1 if form.get("enabled") else 0,
        "timeout": max(_int(form.get("timeout"), 3600), 30),
        "ssh_key": (form.get("ssh_key") or "").strip(),
        "ssh_port": min(max(_int(form.get("ssh_port"), 22), 1), 65535),
    }


def _validate(task, ssh_keys=None):
    errors = []
    if not task["name"]:
        errors.append(t("flash.task_name_required"))
    if not task["host"]:
        errors.append(t("flash.host_required"))
    if task["mode"] == "daemon" and not task["module"]:
        errors.append(t("flash.module_required"))
    if task["mode"] == "ssh" and not task["remote_path"]:
        errors.append(t("flash.remote_path_required"))
    if task["mode"] == "ssh" and task["auth_method"] == "key":
        if task["ssh_key"] and ssh_keys is not None and not ssh_keys.path_of(task["ssh_key"]):
            errors.append(t("flash.ssh_key_missing"))
    if task["mode"] == "ssh" and task["auth_method"] == "password" and not task["password"]:
        errors.append(t("flash.ssh_password_required"))
    if not task["local_path"]:
        errors.append(t("flash.local_path_required"))
    cron_error = validate_cron(task["schedule"])
    if cron_error:
        errors.append(cron_error)
    return errors


def create_app():
    app = Flask(__name__)
    app.secret_key = os.environ.get("SECRET_KEY", "rsync-client-secret")
    app.config["JSON_AS_ASCII"] = False

    data_dir = os.environ.get("DATA_DIR", "/data")
    log_dir = os.path.join(data_dir, "logs")
    secrets_dir = os.path.join(data_dir, "secrets")
    sync_root = os.path.join(data_dir, "sync")

    configure(data_dir)
    db = Database(os.path.join(data_dir, "tasks.db"))
    ssh_keys = SSHKeyStore(data_dir)
    runner = TaskRunner(db, log_dir, secrets_dir, sync_root, ssh_keys)
    scheduler = SyncScheduler(db, runner)
    scheduler.start()
    admin = AdminStore(os.path.join(data_dir, "admin.json"))

    app.extensions["sync"] = {
        "db": db,
        "runner": runner,
        "scheduler": scheduler,
        "sync_root": sync_root,
        "ssh_keys": ssh_keys,
    }
    app.extensions["admin"] = admin

    @app.context_processor
    def inject_admin():
        return {
            "admin_user": session.get("admin_user"),
            "t": t,
            "lang": current_lang(),
            "languages": SUPPORTED_LANGS,
            "lang_labels": LANG_LABELS,
        }

    @app.before_request
    def set_language():
        lang = session.get("lang") or global_lang()
        g.lang = lang if lang in SUPPORTED_LANGS else DEFAULT_LANG

    @app.before_request
    def require_login():
        if request.endpoint in ("setup", "login", "health", "static", "favicon", "set_language"):
            return None
        if not admin.exists():
            return redirect(url_for("setup"))
        if not session.get("admin_user"):
            target = request.path if request.method == "GET" else None
            return redirect(url_for("login", next=target) if target else url_for("login"))
        return None

    @app.route("/favicon.ico")
    def favicon():
        return "", 204

    @app.route("/language/<lang>", methods=["POST"])
    def set_language(lang):
        if lang in SUPPORTED_LANGS:
            session["lang"] = lang
            set_global_lang(lang)
        target = request.form.get("next") or request.referrer or url_for("index")
        if not target.startswith("/") or target.startswith("//"):
            target = url_for("index")
        return redirect(target)

    @app.route("/setup", methods=["GET", "POST"])
    def setup():
        if admin.exists():
            return redirect(url_for("index"))
        if request.method == "POST":
            username = (request.form.get("username") or "").strip()
            password = request.form.get("password") or ""
            confirm = request.form.get("confirm") or ""
            if not username:
                flash(t("flash.admin_user_required"), "error")
            elif len(password) < 6:
                flash(t("flash.setup_password_short"), "error")
            elif password != confirm:
                flash(t("flash.setup_password_mismatch"), "error")
            else:
                admin.save(username, password)
                _reset_session()
                session["admin_user"] = username
                flash(t("flash.admin_created"), "success")
                return redirect(url_for("index"))
        return render_template("setup.html")

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if not admin.exists():
            return redirect(url_for("setup"))
        if request.method == "POST":
            username = (request.form.get("username") or "").strip()
            password = request.form.get("password") or ""
            if not admin.check(username, password):
                flash(t("flash.login_failed"), "error")
            else:
                _reset_session()
                session["admin_user"] = admin.username()
                target = request.args.get("next", "")
                if not target.startswith("/") or target.startswith("//"):
                    target = url_for("index")
                return redirect(target)
        return render_template("login.html")

    @app.route("/logout")
    def logout():
        _reset_session()
        flash(t("flash.logged_out"), "success")
        return redirect(url_for("login"))

    @app.route("/account", methods=["GET", "POST"])
    def account():
        if request.method == "POST":
            current = request.form.get("current_password") or ""
            username = (request.form.get("username") or "").strip()
            password = request.form.get("password") or ""
            confirm = request.form.get("confirm") or ""
            if not admin.check(session.get("admin_user", ""), current):
                flash(t("flash.current_password_wrong"), "error")
            elif not username:
                flash(t("flash.admin_user_required"), "error")
            elif len(password) < 6:
                flash(t("flash.new_password_short"), "error")
            elif password != confirm:
                flash(t("flash.new_password_mismatch"), "error")
            else:
                admin.save(username, password)
                _reset_session()
                session["admin_user"] = username
                flash(t("flash.account_updated"), "success")
                return redirect(url_for("index"))
        return render_template("account.html")

    @app.route("/settings/ssh", methods=["GET", "POST"])
    def ssh_settings():
        if request.method == "POST":
            if request.form.get("action") == "delete":
                name = (request.form.get("name") or "").strip()
                if ssh_keys.delete(name):
                    flash(t("flash.ssh_key_deleted", name=name), "success")
                else:
                    flash(t("flash.ssh_key_not_found"), "error")
            else:
                name = request.form.get("name") or ""
                private_key = request.form.get("private_key") or ""
                key, error = ssh_keys.save(name, private_key)
                if error:
                    flash(error, "error")
                else:
                    flash(
                        t(
                            "flash.ssh_key_saved",
                            name=key["name"],
                            fingerprint=key["fingerprint"] or t("ssh.fingerprint_unknown"),
                        ),
                        "success",
                    )
            return redirect(url_for("ssh_settings"))
        return render_template("ssh_settings.html", keys=ssh_keys.list_keys())

    def decorated_tasks():
        tasks = db.list_tasks()
        jobs = scheduler.jobs()
        for task in tasks:
            job = jobs.get("task-{}".format(task["id"]))
            task["next_run"] = job.next_run_time.strftime("%Y-%m-%d %H:%M:%S") if job and job.next_run_time else ""
            task["running"] = runner.is_running(task["id"])
        return tasks

    @app.route("/")
    def index():
        return render_template("index.html", tasks=decorated_tasks())

    @app.route("/health")
    def health():
        return jsonify({"status": "ok", "tasks": len(db.list_tasks())})

    @app.route("/api/tasks")
    def api_tasks():
        tasks = []
        for task in db.list_tasks():
            safe = dict(task)
            safe["password"] = "***" if safe.get("password") else ""
            tasks.append(safe)
        return jsonify(tasks)

    @app.route("/task/new", methods=["GET", "POST"])
    def new_task():
        if request.method == "POST":
            task = _form_to_task(request.form, sync_root)
            errors = _validate(task, ssh_keys)
            if errors:
                for error in errors:
                    flash(error, "error")
                return render_template(
                    "task_form.html", task=task, editing=False, ssh_keys=ssh_keys.list_keys()
                )
            created = db.create_task(task)
            scheduler.reload()
            flash(t("flash.task_created", name=created["name"]), "success")
            return redirect(url_for("index"))
        return render_template(
            "task_form.html",
            task={
                "mode": "daemon",
                "auth_method": "key",
                "port": 873,
                "timeout": 3600,
                "compress": 1,
                "delete_extraneous": 0,
                "enabled": 1,
                "schedule": "",
                "ssh_port": 22,
            },
            editing=False,
            ssh_keys=ssh_keys.list_keys(),
        )

    @app.route("/task/<int:task_id>/edit", methods=["GET", "POST"])
    def edit_task(task_id):
        task = db.get_task(task_id)
        if not task:
            flash(t("flash.task_not_found"), "error")
            return redirect(url_for("index"))
        if request.method == "POST":
            updated = _form_to_task(request.form, sync_root)
            if not request.form.get("password"):
                updated["password"] = task["password"]
            errors = _validate(updated, ssh_keys)
            if errors:
                for error in errors:
                    flash(error, "error")
                updated["id"] = task_id
                updated["password"] = task["password"]
                return render_template(
                    "task_form.html", task=updated, editing=True, ssh_keys=ssh_keys.list_keys()
                )
            db.update_task(task_id, updated)
            scheduler.reload()
            flash(t("flash.task_updated"), "success")
            return redirect(url_for("index"))
        view = dict(task)
        view["password"] = ""
        return render_template(
            "task_form.html", task=view, editing=True, ssh_keys=ssh_keys.list_keys()
        )

    @app.route("/task/<int:task_id>/delete", methods=["POST"])
    def delete_task(task_id):
        task = db.get_task(task_id)
        if not task:
            flash(t("flash.task_not_found"), "error")
            return redirect(url_for("index"))
        db.delete_task(task_id)
        runner.forget(task_id)
        scheduler.reload()
        flash(t("flash.task_deleted", name=task["name"]), "success")
        return redirect(url_for("index"))

    @app.route("/task/<int:task_id>/toggle", methods=["POST"])
    def toggle_task(task_id):
        task = db.get_task(task_id)
        if not task:
            flash(t("flash.task_not_found"), "error")
            return redirect(url_for("index"))
        enabled = not bool(task["enabled"])
        db.set_enabled(task_id, enabled)
        scheduler.reload()
        flash(t("flash.task_enabled" if enabled else "flash.task_disabled"), "success")
        return redirect(url_for("index"))

    @app.route("/task/<int:task_id>/run", methods=["POST"])
    def run_task(task_id):
        task = db.get_task(task_id)
        if not task:
            flash(t("flash.task_not_found"), "error")
            return redirect(url_for("index"))
        runner.submit(task_id)
        flash(t("flash.task_queued", name=task["name"]), "success")
        return redirect(url_for("index"))

    @app.route("/task/<int:task_id>/logs")
    def task_logs(task_id):
        task = db.get_task(task_id)
        if not task:
            flash(t("flash.task_not_found"), "error")
            return redirect(url_for("index"))
        return render_template(
            "logs.html", task=task, content=runner.read_log(task_id)
        )

    @app.route("/task/<int:task_id>/logs/clear", methods=["POST"])
    def clear_logs(task_id):
        if not db.get_task(task_id):
            flash(t("flash.task_not_found"), "error")
            return redirect(url_for("index"))
        runner.clear_log(task_id)
        flash(t("flash.logs_cleared"), "success")
        return redirect(url_for("task_logs", task_id=task_id))

    return app
