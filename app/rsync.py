import os
import shlex
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime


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

    def _password_file(self, task):
        password = task.get("password") or ""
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
            ssh_option = (
                self.ssh_keys.ssh_option(task.get("ssh_key"), task.get("ssh_port", 22))
                if self.ssh_keys
                else "ssh"
            )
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
            return "暂无日志。\n"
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
                "[{}] 跳过执行：上一次任务仍在运行。\n".format(datetime.now().isoformat(timespec="seconds")),
            )
            return False

        password_file = None
        try:
            destination = self.destination_of(task)
            os.makedirs(destination, exist_ok=True)
            password_file = self._password_file(task)
            command = self.command_of(task, password_file)
            if (
                task.get("mode") == "ssh"
                and task.get("ssh_key")
                and self.ssh_keys
                and not self.ssh_keys.path_of(task["ssh_key"])
            ):
                self._append_log(
                    task_id,
                    "警告：所选 SSH 密钥“{}”已不存在，本次将使用 ssh 默认密钥。\n".format(
                        task["ssh_key"]
                    ),
                )

            started = datetime.now().isoformat(timespec="seconds")
            self._append_log(task_id, "\n===== {} 开始同步 =====\n命令: {}\n".format(started, shlex.join(command)))

            completed = subprocess.run(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=max(int(task.get("timeout") or 3600), 30),
                errors="replace",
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
                    "认证失败排查：当前使用的用户名是“{}”。请确认它与 rsync-server WebUI 中"
                    "“rsync 访问凭据”的用户名/密码一致；daemon 模式的密码字段只需填写密码本身"
                    "（不要写成 user:password）。若服务端刚在 WebUI 改过用户名，需重启 rsync-server "
                    "容器让 rsyncd 重新加载 auth users。\n".format(
                        task.get("username") or "(匿名)"
                    ),
                )
            self._append_log(
                task_id,
                "===== 结束，退出码 {}，状态 {} =====\n".format(code, status),
            )
            self.db.record_run(task_id, status)
            return status == "success"
        except subprocess.TimeoutExpired as exc:
            self._append_log(task_id, "同步超时：{}\n".format(exc))
            self.db.record_run(task_id, "failed")
            return False
        except Exception as exc:
            self._append_log(task_id, "执行异常：{}\n".format(exc))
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
