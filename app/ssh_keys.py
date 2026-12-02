import hashlib
import json
import os
import re
import shlex
import subprocess
from datetime import datetime

from .i18n import t


KEY_HEADER_RE = re.compile(
    r"-----BEGIN (?:OPENSSH |RSA |DSA |EC |ENCRYPTED )?PRIVATE KEY-----"
)


def utcnow():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def slugify(name):
    slug = re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_")
    return (slug or "key").lower()


class SSHKeyStore:
    """通过 WebUI 保存的 SSH 私钥：仅存放路径与指纹，私钥文件权限 0600。"""

    def __init__(self, data_dir):
        self.dir = os.path.join(data_dir, "ssh")
        self.keys_dir = os.path.join(self.dir, "keys")
        self.index_path = os.path.join(self.dir, "keys.json")
        os.makedirs(self.keys_dir, mode=0o700, exist_ok=True)
        try:
            os.chmod(self.keys_dir, 0o700)
        except OSError:
            pass

    def _load(self):
        if not os.path.exists(self.index_path):
            return []
        try:
            with open(self.index_path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
            return data if isinstance(data, list) else []
        except (OSError, ValueError):
            return []

    def _write(self, items):
        tmp = self.index_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(items, handle, ensure_ascii=False, indent=2)
        os.replace(tmp, self.index_path)
        try:
            os.chmod(self.index_path, 0o600)
        except OSError:
            pass

    def list_keys(self):
        items = self._load()
        valid = [item for item in items if os.path.isfile(item.get("path", ""))]
        if len(valid) != len(items):
            self._write(valid)
        return valid

    def find(self, name):
        for item in self.list_keys():
            if item.get("name") == name:
                return item
        return None

    def path_of(self, name):
        item = self.find(name)
        return item.get("path") if item else None

    @staticmethod
    def validate(private_key):
        text = (private_key or "").strip()
        if not text:
            return t("sshkey.private_key_required")
        if not KEY_HEADER_RE.search(text):
            return t("sshkey.invalid")
        if "-----END " not in text:
            return t("sshkey.incomplete")
        return None

    def _fingerprint(self, path):
        try:
            result = subprocess.run(
                ["ssh-keygen", "-lf", path],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=10,
            )
            if result.returncode == 0 and result.stdout:
                parts = result.stdout.split()
                if len(parts) >= 2 and parts[1].startswith("SHA256:"):
                    return parts[1]
                return result.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            pass
        return ""

    def save(self, name, private_key):
        name = (name or "").strip()
        if not name:
            return None, t("flash.ssh_key_name_required")
        error = self.validate(private_key)
        if error:
            return None, error

        items = self.list_keys()
        existing = self.find(name)
        if existing:
            old_path = existing.get("path")
            if old_path and os.path.isfile(old_path):
                os.remove(old_path)
            items = [item for item in items if item.get("name") != name]

        text = private_key.strip().replace("\r\n", "\n") + "\n"
        digest = hashlib.sha1(name.encode("utf-8")).hexdigest()[:8]
        filename = "{}-{}.key".format(slugify(name), digest)
        path = os.path.join(self.keys_dir, filename)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.chmod(path, 0o600)

        item = {
            "name": name,
            "path": path,
            "filename": filename,
            "fingerprint": self._fingerprint(path),
            "created_at": utcnow(),
        }
        items.append(item)
        self._write(items)
        return item, None

    def delete(self, name):
        target = self.find(name)
        if not target:
            return False
        path = target.get("path")
        if path and os.path.isfile(path):
            os.remove(path)
        self._write([item for item in self.list_keys() if item.get("name") != name])
        return True

    def ssh_option(self, name, port=22):
        """返回可直接作为 rsync `-e` 参数使用的 ssh 命令字符串。"""
        parts = [
            "ssh",
            "-o", "BatchMode=yes",
            "-o", "StrictHostKeyChecking=no",
            "-o", "UserKnownHostsFile=/dev/null",
            "-o", "LogLevel=ERROR",
        ]
        try:
            port = int(port)
        except (TypeError, ValueError):
            port = 22
        if port > 0:
            parts.extend(["-p", str(port)])
        if name:
            path = self.path_of(name)
            if path:
                parts.extend(["-i", shlex.quote(path)])
        return " ".join(parts)

    @staticmethod
    def ssh_password_option(port=22):
        """密码认证用的 ssh 命令：sshpass 从 SSHPASS 环境变量读取密码。

        密码不出现在命令行中，因此不会被 rsync 日志或进程列表记录。
        """
        parts = [
            "sshpass", "-e", "ssh",
            "-o", "StrictHostKeyChecking=no",
            "-o", "UserKnownHostsFile=/dev/null",
            "-o", "LogLevel=ERROR",
            "-o", "PreferredAuthentications=password",
            "-o", "PubkeyAuthentication=no",
            "-o", "NumberOfPasswordPrompts=1",
        ]
        try:
            port = int(port)
        except (TypeError, ValueError):
            port = 22
        if port > 0:
            parts.extend(["-p", str(port)])
        return " ".join(parts)
