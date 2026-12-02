"""极简的多语言支持：文本放在下面的字典里，语言同时保存在 session 和 data/lang.json。

文件形式的选择可供无请求上下文的后台定时任务使用，并在重启后保留。
"""

import json
import os

from flask import g

DEFAULT_LANG = "zh"
SUPPORTED_LANGS = ("zh", "en")
LANG_LABELS = {"zh": "中文", "en": "English"}

_state = {"lang": DEFAULT_LANG, "path": None}

MESSAGES = {
    "zh": {
        "app.title": "Rsync 同步管理",
        "app.footer": "Rsync 客户端 · Debian · Web UI",
        "nav.tasks": "任务列表",
        "nav.new_task": "新建任务",
        "nav.ssh_keys": "SSH 密钥",
        "nav.account": "账号设置",
        "nav.logout": "退出登录",
        "lang.label": "语言",

        "login.title": "登录",
        "login.hint": "请输入管理员用户名与密码以继续。",
        "login.username": "用户名",
        "login.password": "密码",
        "login.submit": "登录",

        "setup.title": "首次设置",
        "setup.hint": "为管理界面创建管理员账号。密码将以加盐哈希方式保存。",
        "setup.admin_user": "管理员用户名",
        "setup.admin_password": "管理员密码（至少 6 位）",
        "setup.confirm": "确认密码",
        "setup.submit": "创建管理员",

        "account.title": "账号设置",
        "account.hint": "修改 WebUI 管理员的用户名与密码。",
        "account.current": "当前密码",
        "account.new_user": "新用户名",
        "account.new_password": "新密码（至少 6 位）",
        "account.confirm": "确认新密码",
        "account.submit": "保存",

        "index.title": "任务列表",
        "index.h1": "同步任务",
        "index.new": "+ 新建任务",
        "index.cron_title": "Cron 示例：",
        "index.cron_5m": "每 5 分钟",
        "index.cron_daily": "每天 02:00",
        "index.cron_6h": "每 6 小时",
        "index.cron_weekly": "每周一 03:00",
        "index.cron_empty": "留空表示仅手动执行。",
        "index.col.task": "任务",
        "index.col.source": "同步源 → 目标",
        "index.col.schedule": "计划",
        "index.col.status": "状态",
        "index.col.next": "下次运行",
        "index.col.actions": "操作",
        "index.anonymous": "匿名",
        "index.auth_password": "密码认证",
        "index.auth_key": "密钥认证",
        "index.current_user": "当前用户",
        "index.manual": "手动",
        "index.running": "运行中",
        "index.disabled": "已停用",
        "index.success": "成功",
        "index.failed": "失败",
        "index.never": "未运行",
        "index.run_now": "立即同步",
        "index.logs": "日志",
        "index.edit": "编辑",
        "index.disable": "停用",
        "index.enable": "启用",
        "index.delete": "删除",
        "index.delete_confirm": "确定删除该任务？",
        "index.empty": "还没有同步任务，点击右上角“新建任务”开始。",

        "task.new_title": "新建任务",
        "task.edit_title": "编辑任务",
        "task.back": "返回列表",
        "task.name": "任务名称 *",
        "task.mode": "同步模式",
        "task.mode_daemon": "Rsync Daemon (rsync://)",
        "task.mode_ssh": "SSH",
        "task.auth_method": "认证方式",
        "task.auth_password": "输入密码",
        "task.auth_key": "选择已保存的密钥",
        "task.auth_hint": "SSH 模式可选用密码或已保存的私钥；daemon 模式固定使用密码。",
        "task.ssh_password_hint": "密码认证需服务端允许密码登录；密码不会写入日志或命令行。",
        "task.schedule": "定时计划 (Cron)",
        "task.schedule_hint": "5 段格式：分 时 日 月 星期；留空为仅手动执行",
        "task.host": "远程主机 *",
        "task.port": "端口 (Daemon)",
        "task.module": "模块名 (Daemon) *",
        "task.remote_path": "远程路径",
        "task.remote_path_ph": "模块内子目录 / SSH 绝对路径",
        "task.username": "用户名",
        "task.password": "密码 (Daemon)",
        "task.password_keep": "留空则不修改",
        "task.password_optional": "可留空（匿名）",
        "task.ssh_key": "SSH 私钥",
        "task.ssh_key_default": "使用 ssh 默认密钥",
        "task.ssh_key_hint": "密钥在“SSH 密钥”设置页保存；留空则使用 ssh 默认密钥",
        "task.ssh_port": "SSH 端口",
        "task.local_path": "本地保存目录",
        "task.local_path_hint": "容器内路径，需通过卷映射到宿主机；留空则自动生成",
        "task.extra": "额外 rsync 参数",
        "task.timeout": "超时（秒）",
        "task.compress": "启用压缩",
        "task.delete_extraneous": "删除目标端多余文件 (--delete)",
        "task.enabled": "启用任务",
        "task.save": "保存",
        "task.cancel": "取消",

        "ssh.title": "SSH 密钥",
        "ssh.back": "返回任务列表",
        "ssh.saved": "已保存的密钥",
        "ssh.col.name": "名称",
        "ssh.col.fingerprint": "指纹",
        "ssh.col.saved_at": "保存时间",
        "ssh.col.actions": "操作",
        "ssh.empty": "尚未保存任何 SSH 私钥。可在下方粘贴私钥进行保存。",
        "ssh.delete_confirm": "确定删除密钥“{name}”？使用该密钥的任务将回退到 ssh 默认密钥。",
        "ssh.delete": "删除",
        "ssh.fingerprint_unknown": "无法识别",
        "ssh.save_title": "保存私钥",
        "ssh.hint1": "私钥将写入容器的",
        "ssh.hint2": "（权限 0600），不会在页面中再次显示。同名保存会覆盖原密钥。",
        "ssh.name": "密钥名称 *",
        "ssh.name_ph": "例如：rsync-server",
        "ssh.private_key": "私钥内容 *",
        "ssh.private_key_hint": "粘贴完整的私钥文本。定时同步请使用无口令（passphrase）的私钥，否则 SSH 会等待交互输入导致任务失败。",
        "ssh.submit": "保存密钥",
        "ssh.usage_title": "使用方式：",
        "ssh.usage1": "新建或编辑 SSH 模式任务时，在“SSH 私钥”下拉框中选择此处保存的密钥，并填写 SSH 端口（默认 22，若服务端为 2222 请相应修改）。保存后 rsync 会自动带上",
        "ssh.code": '-e "ssh -i <私钥路径> -p <端口> ..."',
        "ssh.usage2": "，无需再手动填写额外参数。",

        "logs.title": "日志",
        "logs.h1": "同步日志：{name}",
        "logs.back": "返回列表",
        "logs.clear_confirm": "确定清空日志？",
        "logs.clear": "清空日志",
        "logs.empty": "暂无日志。",

        "flash.admin_created": "管理员账号已创建，欢迎使用。",
        "flash.login_failed": "用户名或密码错误。",
        "flash.logged_out": "已退出登录。",
        "flash.account_updated": "管理员账号已更新。",
        "flash.current_password_wrong": "当前密码错误。",
        "flash.admin_user_required": "管理员用户名不能为空。",
        "flash.admin_password_short": "管理员密码至少需要 6 位。",
        "flash.setup_password_short": "管理员密码至少需要 6 位。",
        "flash.setup_password_mismatch": "两次输入的密码不一致。",
        "flash.new_password_short": "新密码至少需要 6 位。",
        "flash.new_password_mismatch": "两次输入的新密码不一致。",
        "flash.task_name_required": "任务名称不能为空。",
        "flash.host_required": "远程主机不能为空。",
        "flash.module_required": "daemon 模式下模块名不能为空。",
        "flash.remote_path_required": "SSH 模式下远程路径不能为空。",
        "flash.ssh_key_missing": "所选 SSH 密钥不存在，请重新选择。",
        "flash.ssh_password_required": "使用密码认证时，密码不能为空。",
        "flash.local_path_required": "本地保存目录不能为空。",
        "flash.cron_invalid": "Cron 表达式无效：{error}",
        "flash.task_created": "任务“{name}”已创建。",
        "flash.task_not_found": "任务不存在。",
        "flash.task_updated": "任务已更新。",
        "flash.task_deleted": "任务“{name}”已删除。",
        "flash.task_enabled": "任务已启用。",
        "flash.task_disabled": "任务已停用。",
        "flash.task_queued": "任务“{name}”已加入执行队列。",
        "flash.logs_cleared": "日志已清空。",
        "flash.ssh_key_deleted": "SSH 密钥“{name}”已删除。",
        "flash.ssh_key_not_found": "SSH 密钥不存在。",
        "flash.ssh_key_name_required": "密钥名称不能为空。",
        "flash.ssh_key_saved": "SSH 密钥“{name}”已保存，指纹：{fingerprint}。",

        "sshkey.private_key_required": "私钥内容不能为空。",
        "sshkey.invalid": "不是有效的 SSH 私钥：应以 “-----BEGIN ... PRIVATE KEY-----” 开头。",
        "sshkey.incomplete": "私钥内容不完整：缺少结束标记。",

        "log.skipped": "[{time}] 跳过执行：上一次任务仍在运行。",
        "log.start": "===== {time} 开始同步 =====\n命令: {command}",
        "log.timeout": "同步超时：{error}",
        "log.exception": "执行异常：{error}",
        "log.auth_hint": "认证失败排查：当前使用的用户名是“{username}”。请确认它与 rsync-server WebUI 中“rsync 访问凭据”的用户名/密码一致；daemon 模式的密码字段只需填写密码本身（不要写成 user:password）。若服务端刚在 WebUI 改过用户名，需重启 rsync-server 容器让 rsyncd 重新加载 auth users。",
        "log.finished": "===== 结束，退出码 {code}，状态 {status} =====",
        "log.ssh_key_missing": "警告：所选 SSH 密钥“{name}”已不存在，本次将使用 ssh 默认密钥。",
    },
    "en": {
        "app.title": "Rsync Sync Manager",
        "app.footer": "Rsync Client · Debian · Web UI",
        "nav.tasks": "Tasks",
        "nav.new_task": "New Task",
        "nav.ssh_keys": "SSH Keys",
        "nav.account": "Account",
        "nav.logout": "Log Out",
        "lang.label": "Language",

        "login.title": "Log In",
        "login.hint": "Enter the admin username and password to continue.",
        "login.username": "Username",
        "login.password": "Password",
        "login.submit": "Log In",

        "setup.title": "Initial Setup",
        "setup.hint": "Create an admin account for the web UI. The password is stored as a salted hash.",
        "setup.admin_user": "Admin Username",
        "setup.admin_password": "Admin Password (at least 6 characters)",
        "setup.confirm": "Confirm Password",
        "setup.submit": "Create Admin",

        "account.title": "Account Settings",
        "account.hint": "Change the web UI admin username and password.",
        "account.current": "Current Password",
        "account.new_user": "New Username",
        "account.new_password": "New Password (at least 6 characters)",
        "account.confirm": "Confirm New Password",
        "account.submit": "Save",

        "index.title": "Tasks",
        "index.h1": "Sync Tasks",
        "index.new": "+ New Task",
        "index.cron_title": "Cron examples:",
        "index.cron_5m": "Every 5 minutes",
        "index.cron_daily": "Daily at 02:00",
        "index.cron_6h": "Every 6 hours",
        "index.cron_weekly": "Every Monday at 03:00",
        "index.cron_empty": "Leave empty for manual runs only.",
        "index.col.task": "Task",
        "index.col.source": "Source → Destination",
        "index.col.schedule": "Schedule",
        "index.col.status": "Status",
        "index.col.next": "Next Run",
        "index.col.actions": "Actions",
        "index.anonymous": "anonymous",
        "index.auth_password": "password auth",
        "index.auth_key": "key auth",
        "index.current_user": "current user",
        "index.manual": "manual",
        "index.running": "Running",
        "index.disabled": "Disabled",
        "index.success": "Success",
        "index.failed": "Failed",
        "index.never": "Never",
        "index.run_now": "Run Now",
        "index.logs": "Logs",
        "index.edit": "Edit",
        "index.disable": "Disable",
        "index.enable": "Enable",
        "index.delete": "Delete",
        "index.delete_confirm": "Delete this task?",
        "index.empty": "No sync tasks yet. Click “New Task” above to get started.",

        "task.new_title": "New Task",
        "task.edit_title": "Edit Task",
        "task.back": "Back to List",
        "task.name": "Task Name *",
        "task.mode": "Sync Mode",
        "task.mode_daemon": "Rsync Daemon (rsync://)",
        "task.mode_ssh": "SSH",
        "task.auth_method": "Authentication",
        "task.auth_password": "Enter password",
        "task.auth_key": "Use a saved key",
        "task.auth_hint": "In SSH mode choose either a password or a saved private key; daemon mode always uses a password.",
        "task.ssh_password_hint": "Password auth requires the server to allow password login; the password is never logged or passed on the command line.",
        "task.schedule": "Schedule (Cron)",
        "task.schedule_hint": "5 fields: min hour day month weekday; leave empty for manual only",
        "task.host": "Remote Host *",
        "task.port": "Port (Daemon)",
        "task.module": "Module (Daemon) *",
        "task.remote_path": "Remote Path",
        "task.remote_path_ph": "Subdir in module / absolute SSH path",
        "task.username": "Username",
        "task.password": "Password (Daemon)",
        "task.password_keep": "Leave empty to keep",
        "task.password_optional": "Optional (anonymous)",
        "task.ssh_key": "SSH Private Key",
        "task.ssh_key_default": "Use ssh default key",
        "task.ssh_key_hint": "Save keys on the SSH Keys page; leave empty to use the ssh default key",
        "task.ssh_port": "SSH Port",
        "task.local_path": "Local Destination",
        "task.local_path_hint": "Container path, map it via a volume; leave empty to auto-generate",
        "task.extra": "Extra rsync Options",
        "task.timeout": "Timeout (seconds)",
        "task.compress": "Enable Compression",
        "task.delete_extraneous": "Delete extraneous files (--delete)",
        "task.enabled": "Enable Task",
        "task.save": "Save",
        "task.cancel": "Cancel",

        "ssh.title": "SSH Keys",
        "ssh.back": "Back to Tasks",
        "ssh.saved": "Saved Keys",
        "ssh.col.name": "Name",
        "ssh.col.fingerprint": "Fingerprint",
        "ssh.col.saved_at": "Saved At",
        "ssh.col.actions": "Actions",
        "ssh.empty": "No SSH private keys saved yet. Paste one below to save it.",
        "ssh.delete_confirm": 'Delete key “{name}”? Tasks using it will fall back to the ssh default key.',
        "ssh.delete": "Delete",
        "ssh.fingerprint_unknown": "unavailable",
        "ssh.save_title": "Save Private Key",
        "ssh.hint1": "The private key is written to",
        "ssh.hint2": "(mode 0600) inside the container and is never shown again. Saving with the same name overwrites the old key.",
        "ssh.name": "Key Name *",
        "ssh.name_ph": "e.g. rsync-server",
        "ssh.private_key": "Private Key *",
        "ssh.private_key_hint": "Paste the full private key. Use a key without a passphrase for scheduled syncs, otherwise SSH will wait for interactive input and the task will fail.",
        "ssh.submit": "Save Key",
        "ssh.usage_title": "How to use:",
        "ssh.usage1": "When creating or editing an SSH task, select the key saved here in the “SSH Private Key” dropdown and set the SSH port (default 22; use 2222 for rsync-server). rsync will then automatically add",
        "ssh.code": '-e "ssh -i <key path> -p <port> ..."',
        "ssh.usage2": "; no need to write extra options manually.",

        "logs.title": "Logs",
        "logs.h1": "Sync Logs: {name}",
        "logs.back": "Back to List",
        "logs.clear_confirm": "Clear the logs?",
        "logs.clear": "Clear Logs",
        "logs.empty": "No logs yet.",

        "flash.admin_created": "Admin account created. Welcome!",
        "flash.login_failed": "Invalid username or password.",
        "flash.logged_out": "You have been logged out.",
        "flash.account_updated": "Admin account updated.",
        "flash.current_password_wrong": "Current password is incorrect.",
        "flash.admin_user_required": "Admin username cannot be empty.",
        "flash.admin_password_short": "Admin password must be at least 6 characters.",
        "flash.setup_password_short": "Admin password must be at least 6 characters.",
        "flash.setup_password_mismatch": "Passwords do not match.",
        "flash.new_password_short": "New password must be at least 6 characters.",
        "flash.new_password_mismatch": "New passwords do not match.",
        "flash.task_name_required": "Task name cannot be empty.",
        "flash.host_required": "Remote host cannot be empty.",
        "flash.module_required": "A module name is required in daemon mode.",
        "flash.remote_path_required": "A remote path is required in SSH mode.",
        "flash.ssh_key_missing": "The selected SSH key no longer exists. Please choose another.",
        "flash.ssh_password_required": "A password is required when using password authentication.",
        "flash.local_path_required": "Local destination cannot be empty.",
        "flash.cron_invalid": "Invalid cron expression: {error}",
        "flash.task_created": "Task “{name}” created.",
        "flash.task_not_found": "Task not found.",
        "flash.task_updated": "Task updated.",
        "flash.task_deleted": "Task “{name}” deleted.",
        "flash.task_enabled": "Task enabled.",
        "flash.task_disabled": "Task disabled.",
        "flash.task_queued": "Task “{name}” queued for execution.",
        "flash.logs_cleared": "Logs cleared.",
        "flash.ssh_key_deleted": "SSH key “{name}” deleted.",
        "flash.ssh_key_not_found": "SSH key not found.",
        "flash.ssh_key_name_required": "Key name cannot be empty.",
        "flash.ssh_key_saved": "SSH key “{name}” saved. Fingerprint: {fingerprint}.",

        "sshkey.private_key_required": "Private key cannot be empty.",
        "sshkey.invalid": 'Not a valid SSH private key: it should start with “-----BEGIN ... PRIVATE KEY-----”.',
        "sshkey.incomplete": "Incomplete private key: missing end marker.",

        "log.skipped": "[{time}] Skipped: the previous run is still in progress.",
        "log.start": "===== {time} sync started =====\nCommand: {command}",
        "log.timeout": "Sync timed out: {error}",
        "log.exception": "Execution error: {error}",
        "log.auth_hint": 'Auth failure troubleshooting: the username in use is “{username}”. Make sure it matches the username/password in the rsync-server WebUI “rsync access credentials”. In daemon mode, the password field should contain only the password (not user:password). If the username was just changed in the rsync-server WebUI, restart the container so rsyncd reloads auth users.',
        "log.finished": "===== Finished, exit code {code}, status {status} =====",
        "log.ssh_key_missing": "Warning: the selected SSH key “{name}” no longer exists; using the ssh default key for this run.",
    },
}


def configure(data_dir):
    """加载已保存的语言偏好（由 create_app 调用）。"""
    _state["path"] = os.path.join(data_dir, "lang.json")
    try:
        with open(_state["path"], "r", encoding="utf-8") as handle:
            lang = json.load(handle)
        if lang in SUPPORTED_LANGS:
            _state["lang"] = lang
    except (OSError, ValueError):
        pass


def global_lang():
    return _state["lang"]


def set_global_lang(lang):
    if lang not in SUPPORTED_LANGS:
        return
    _state["lang"] = lang
    if _state["path"]:
        try:
            with open(_state["path"], "w", encoding="utf-8") as handle:
                json.dump(lang, handle)
        except OSError:
            pass


def current_lang():
    try:
        return getattr(g, "lang", global_lang())
    except RuntimeError:  # 请求上下文之外（例如后台定时任务）
        return global_lang()


def t(key, **kwargs):
    table = MESSAGES.get(current_lang(), MESSAGES[DEFAULT_LANG])
    text = table.get(key)
    if text is None:
        text = MESSAGES[DEFAULT_LANG].get(key, key)
    if kwargs:
        try:
            return text.format(**kwargs)
        except (KeyError, IndexError, ValueError):
            pass
    return text
