import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime


TASK_FIELDS = (
    "name",
    "mode",
    "auth_method",
    "host",
    "port",
    "module",
    "remote_path",
    "username",
    "password",
    "local_path",
    "extra_options",
    "delete_extraneous",
    "compress",
    "schedule",
    "enabled",
    "timeout",
    "ssh_key",
    "ssh_port",
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    name              TEXT    NOT NULL,
    mode              TEXT    NOT NULL DEFAULT 'daemon',
    auth_method       TEXT    NOT NULL DEFAULT 'password',
    host              TEXT    NOT NULL DEFAULT '',
    port              INTEGER NOT NULL DEFAULT 873,
    module            TEXT    NOT NULL DEFAULT '',
    remote_path       TEXT    NOT NULL DEFAULT '',
    username          TEXT    NOT NULL DEFAULT '',
    password          TEXT    NOT NULL DEFAULT '',
    local_path        TEXT    NOT NULL DEFAULT '',
    extra_options     TEXT    NOT NULL DEFAULT '',
    delete_extraneous INTEGER NOT NULL DEFAULT 0,
    compress          INTEGER NOT NULL DEFAULT 1,
    schedule          TEXT    NOT NULL DEFAULT '',
    enabled           INTEGER NOT NULL DEFAULT 1,
    timeout           INTEGER NOT NULL DEFAULT 3600,
    ssh_key           TEXT    NOT NULL DEFAULT '',
    ssh_port          INTEGER NOT NULL DEFAULT 22,
    last_run          TEXT,
    last_status       TEXT    NOT NULL DEFAULT 'never',
    created_at        TEXT    NOT NULL,
    updated_at        TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tasks_enabled ON tasks(enabled);
"""


def utcnow():
    return datetime.now().astimezone().isoformat(timespec="seconds")


class Database:
    def __init__(self, path):
        self.path = path
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with self._connection() as conn:
            conn.executescript(SCHEMA)
            self._migrate(conn)

    @staticmethod
    def _migrate(conn):
        columns = {row[1] for row in conn.execute("PRAGMA table_info(tasks)")}
        if "ssh_key" not in columns:
            conn.execute("ALTER TABLE tasks ADD COLUMN ssh_key TEXT NOT NULL DEFAULT ''")
        if "ssh_port" not in columns:
            conn.execute("ALTER TABLE tasks ADD COLUMN ssh_port INTEGER NOT NULL DEFAULT 22")
        if "auth_method" not in columns:
            conn.execute("ALTER TABLE tasks ADD COLUMN auth_method TEXT NOT NULL DEFAULT 'password'")
            # 已有的 SSH 任务保持原来的密钥认证行为
            conn.execute("UPDATE tasks SET auth_method = 'key' WHERE mode = 'ssh'")

    @contextmanager
    def _connection(self):
        conn = sqlite3.connect(self.path, timeout=30)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def list_tasks(self):
        with self._connection() as conn:
            rows = conn.execute("SELECT * FROM tasks ORDER BY id").fetchall()
        return [dict(row) for row in rows]

    def get_task(self, task_id):
        with self._connection() as conn:
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return dict(row) if row else None

    def create_task(self, data):
        values = {field: data.get(field, "") for field in TASK_FIELDS}
        now = utcnow()
        columns = list(TASK_FIELDS) + ["created_at", "updated_at"]
        params = [values[field] for field in TASK_FIELDS] + [now, now]
        placeholders = ", ".join("?" for _ in columns)
        with self._connection() as conn:
            cur = conn.execute(
                "INSERT INTO tasks ({}) VALUES ({})".format(
                    ", ".join(columns), placeholders
                ),
                params,
            )
            task_id = cur.lastrowid
        return self.get_task(task_id)

    def update_task(self, task_id, data):
        values = {field: data.get(field, "") for field in TASK_FIELDS}
        assignments = ", ".join("{} = ?".format(field) for field in TASK_FIELDS)
        params = [values[field] for field in TASK_FIELDS] + [utcnow(), task_id]
        with self._connection() as conn:
            conn.execute(
                "UPDATE tasks SET {}, updated_at = ? WHERE id = ?".format(assignments),
                params,
            )
        return self.get_task(task_id)

    def delete_task(self, task_id):
        with self._connection() as conn:
            conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))

    def set_enabled(self, task_id, enabled):
        with self._connection() as conn:
            conn.execute(
                "UPDATE tasks SET enabled = ?, updated_at = ? WHERE id = ?",
                (int(bool(enabled)), utcnow(), task_id),
            )

    def record_run(self, task_id, status):
        with self._connection() as conn:
            conn.execute(
                "UPDATE tasks SET last_run = ?, last_status = ?, updated_at = ? "
                "WHERE id = ?",
                (utcnow(), status, utcnow(), task_id),
            )
