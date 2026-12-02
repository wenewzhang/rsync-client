import os
import shlex
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from .i18n import t
from .ssh_keys import SSHKeyStore


class TaskRunner:
    def __init__(self, db, log_dir, secrets_dir, sync_root, ssh_keys=None):
        self.db = db
        self.log_dir = log_dir
        self.secrets_dir = secrets_dir
        self.sync_root = sync_root
        self.ssh_keys = ssh_keys
        self._locks = {}
        self._locks_guard = threading.Lock()
        self._executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="sync")
        for directory in (self.log_dir, self.secrets_dir, self.sync_root):
            os.makedirs(directory, exist_ok=True)

    def _lock_for(self, task_id):
        with self._locks_guard:
            if task_id not in self._locks:
                self._locks[task_id] = threading.Lock()
            return self._locks[task_id]

    def is_running(self, task_id):
        lock = self._lock_for(task_id)
        acquired = lock.acquire(blocking=False)
        if acquired:
            lock.release()
        return not acquired

    def submit(self, task_id):
        return self._executor.submit(self.run, task_id)

    def source_of(self, task):
        host = str(task.get("host") or "").strip()
        username = str(task.get("username") or "").strip()
        auth = "{}@{}".format(username, host) if username else host
        remote_path = str(task.get("remote_path") or "").strip()
        mode = task.get("mode") or "daemon"

        if mode == "ssh":
            # SSH 模式保留开头的 "/"，表示服务端绝对路径
            target = "{}:{}".format(auth, remote_path) if remote_path else auth
        else:
            module = str(task.get("module") or "").strip().strip("/")
            target = "{}::{}".format(auth, module)
            relative = remote_path.strip("/")
            if relative:
                target = "{}/{}".format(target, relative)
        return target

    def destination_of(self, task):
        path = str(task.get("local_path") or "").strip()
        if not path:
            path = os.path.join(self.sync_root, "task-{}".format(task["id"]))
        return path

    @staticmethod
    def _auth_method(task):
        """返回任务使用的认证方式：password 或 key。"""
        method = str(task.get("auth_method") or "").strip()
        if method in ("password", "key"):
            return method
        # 兼容旧任务：SSH 且选过密钥的任务继续使用密钥认证
        if task.get("mode") == "ssh" and task.get("ssh_key"):
            return "key"
        return "password"

    def _password_file(self, task):
        password = task.get("password") or ""
        # daemon 模式用 rsync 的 --password-file；SSH 密码经 SSHPASS 环境变量传递，不落盘
        if task.get("mode") == "ssh" or not password:
            return None
        path = os.path.join(self.secrets_dir, "task-{}.pass".format(task["id"]))
        with open(path, "w") as handle:
            handle.write("{}\n".format(password))
        os.chmod(path, 0o600)
        return path

    @staticmethod
    def _strip_rsh(tokens):
        """SSH 模式下忽略 extra_options 里手写的 -e/--rsh，避免与保存的密钥冲突。"""
        cleaned = []
        skip_value = False
        for token in tokens:
            if skip_value:
                skip_value = False
                continue
            if token in ("-e", "--rsh"):
                skip_value = True
                continue
            if token.startswith("--rsh="):
                continue
            cleaned.append(token)
        return cleaned

    def command_of(self, task, password_file=None):
        command = ["rsync", "-a"]
        if task.get("compress"):
            command.append("--compress")
        if task.get("delete_extraneous"):
            command.append("--delete")
        command.append("--timeout={}".format(int(task.get("timeout") or 3600)))

        if task.get("mode") != "ssh":
            command.append("--port={}".format(int(task.get("port") or 873)))
            if password_file:
                command.append("--password-file={}".format(password_file))

        extra = str(task.get("extra_options") or "").strip()
        if extra:
            tokens = shlex.split(extra)
            if task.get("mode") == "ssh":
                tokens = self._strip_rsh(tokens)
            command.extend(tokens)

        if task.get("mode") == "ssh":
            if self._auth_method(task) == "key":
                ssh_option = (
                    self.ssh_keys.ssh_option(task.get("ssh_key"), task.get("ssh_port", 22))
                    if self.ssh_keys
                    else "ssh"
                )
            else:
                ssh_option = SSHKeyStore.ssh_password_option(task.get("ssh_port", 22))
            command.extend(["-e", ssh_option])

        command.append(self.source_of(task))
        command.append(self.destination_of(task))
        return command

    def _log_path(self, task_id):
        return os.path.join(self.log_dir, "task-{}.log".format(task_id))

    def _append_log(self, task_id, text):
        with open(self._log_path(task_id), "a") as handle:
            handle.write(text)

    def read_log(self, task_id, tail=500):
        path = self._log_path(task_id)
        if not os.path.exists(path):
            return t("logs.empty") + "\n"
        with open(path, "r", errors="replace") as handle:
            lines = handle.readlines()
        return "".join(lines[-tail:])

    def clear_log(self, task_id):
        path = self._log_path(task_id)
        if os.path.exists(path):
            os.remove(path)

    def run(self, task_id):
        task = self.db.get_task(task_id)
        if not task:
            return False

        lock = self._lock_for(task_id)
        if not lock.acquire(blocking=False):
            self._append_log(
                task_id,
                t("log.skipped", time=datetime.now().isoformat(timespec="seconds")) + "\n",
            )
            return False

        password_file = None
        try:
            destination = self.destination_of(task)
            os.makedirs(destination, exist_ok=True)
            auth_method = self._auth_method(task)
            password_file = self._password_file(task)
            command = self.command_of(task, password_file)
            if (
                task.get("mode") == "ssh"
                and auth_method == "key"
                and task.get("ssh_key")
                and self.ssh_keys
                and not self.ssh_keys.path_of(task["ssh_key"])
            ):
                self._append_log(
                    task_id,
                    t("log.ssh_key_missing", name=task["ssh_key"]) + "\n",
                )

            started = datetime.now().isoformat(timespec="seconds")
            self._append_log(
                task_id,
                "\n" + t("log.start", time=started, command=shlex.join(command)) + "\n",
            )

            env = None
            if task.get("mode") == "ssh" and auth_method == "password":
                env = os.environ.copy()
                env["SSHPASS"] = task.get("password") or ""
            completed = subprocess.run(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=max(int(task.get("timeout") or 3600), 30),
                errors="replace",
                env=env,
            )
            output = completed.stdout or ""
            code = completed.returncode
            status = "success" if code in (0, 24) else "failed"

            self._append_log(task_id, output)
            if not output.endswith("\n"):
                self._append_log(task_id, "\n")
            if code == 5:
                self._append_log(
                    task_id,
                    t(
                        "log.auth_hint",
                        username=task.get("username") or t("index.anonymous"),
                    )
                    + "\n",
                )
            self._append_log(
                task_id,
                t("log.finished", code=code, status=status) + "\n",
            )
            self.db.record_run(task_id, status)
            return status == "success"
        except subprocess.TimeoutExpired as exc:
            self._append_log(task_id, t("log.timeout", error=exc) + "\n")
            self.db.record_run(task_id, "failed")
            return False
        except Exception as exc:
            self._append_log(task_id, t("log.exception", error=exc) + "\n")
            self.db.record_run(task_id, "failed")
            return False
        finally:
            lock.release()
            if password_file and os.path.exists(password_file):
                os.remove(password_file)

    def forget(self, task_id):
        path = os.path.join(self.secrets_dir, "task-{}.pass".format(task_id))
        if os.path.exists(path):
            os.remove(path)
        self.clear_log(task_id)
        with self._locks_guard:
            self._locks.pop(task_id, None)
