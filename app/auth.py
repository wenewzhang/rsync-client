import hashlib
import hmac
import json
import os
import secrets


def hash_password(password, salt_hex):
    return hashlib.pbkdf2_hmac(
        "sha256", password.encode(), bytes.fromhex(salt_hex), 200000
    ).hex()


class AdminStore:
    """Persist the WebUI administrator account (salted PBKDF2 hash)."""

    def __init__(self, path):
        self.path = path
        os.makedirs(os.path.dirname(path), exist_ok=True)

    def exists(self):
        return os.path.exists(self.path)

    def load(self):
        try:
            with open(self.path) as handle:
                return json.load(handle)
        except (OSError, ValueError):
            return None

    def save(self, username, password):
        salt = secrets.token_hex(16)
        data = {
            "username": username,
            "salt": salt,
            "hash": hash_password(password, salt),
        }
        with open(self.path, "w") as handle:
            json.dump(data, handle)
        os.chmod(self.path, 0o600)
        return data

    def check(self, username, password):
        data = self.load()
        if not data:
            return False
        try:
            return hmac.compare_digest(
                username, data["username"]
            ) and hmac.compare_digest(
                hash_password(password, data["salt"]), data["hash"]
            )
        except (KeyError, ValueError, TypeError):
            return False

    def username(self):
        data = self.load()
        return data.get("username", "") if data else ""
