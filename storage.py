"""Робота з базою даних SQLite."""
import secrets
import sqlite3
from datetime import date, timedelta
from typing import Optional

import config
from models import SchoolClass, Task, User

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
    id INTEGER PRIMARY KEY, remind_time TEXT NOT NULL, class_id INTEGER);
CREATE TABLE IF NOT EXISTS tasks(
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
    subject TEXT NOT NULL, description TEXT NOT NULL, deadline TEXT NOT NULL,
    done INTEGER NOT NULL DEFAULT 0, done_at TEXT);
CREATE TABLE IF NOT EXISTS schedule(
    user_id INTEGER NOT NULL, weekday INTEGER NOT NULL, lesson INTEGER NOT NULL,
    subject TEXT NOT NULL, PRIMARY KEY(user_id, weekday, lesson));
CREATE TABLE IF NOT EXISTS classes(
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
    code TEXT NOT NULL UNIQUE, owner_id INTEGER NOT NULL);
"""


def _task(row) -> Task:
    return Task(row["id"], row["user_id"], row["subject"], row["description"],
                date.fromisoformat(row["deadline"]), bool(row["done"]),
                date.fromisoformat(row["done_at"]) if row["done_at"] else None)


class Storage:
    """Усі операції з даними. Завдання завжди прив'язані до user_id власника."""

    def __init__(self, path: str = config.DB_PATH):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    # --- користувачі ---
    def add_user(self, user_id: int) -> None:
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO users(id, remind_time) VALUES(?, ?)",
                            (user_id, config.DEFAULT_REMIND_TIME))

    def get_user(self, user_id: int) -> Optional[User]:
        r = self.db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        return User(r["id"], r["remind_time"], r["class_id"]) if r else None

    def all_users(self) -> list:
        return [User(r["id"], r["remind_time"], r["class_id"])
                for r in self.db.execute("SELECT * FROM users")]

    def set_remind_time(self, user_id: int, hhmm: str) -> None:
        with self.db:
            self.db.execute("UPDATE users SET remind_time=? WHERE id=?", (hhmm, user_id))

    # --- завдання ---
    def add_task(self, user_id: int, subject: str, description: str, deadline: date) -> Task:
        with self.db:
            cur = self.db.execute(
                "INSERT INTO tasks(user_id, subject, description, deadline) VALUES(?,?,?,?)",
                (user_id, subject, description, deadline.isoformat()))
        return Task(cur.lastrowid, user_id, subject, description, deadline)

    def all_tasks(self, user_id: int) -> list:
        rows = self.db.execute("SELECT * FROM tasks WHERE user_id=?", (user_id,))
        return [_task(r) for r in rows]

    def open_tasks(self, user_id: int) -> list:
        """Невиконані завдання, найближчі дедлайни першими."""
        rows = self.db.execute(
            "SELECT * FROM tasks WHERE user_id=? AND done=0 ORDER BY deadline, id", (user_id,))
        return [_task(r) for r in rows]

    def mark_done(self, task_id: int, user_id: int, today: date) -> bool:
        with self.db:
            cur = self.db.execute(
                "UPDATE tasks SET done=1, done_at=? WHERE id=? AND user_id=? AND done=0",
                (today.isoformat(), task_id, user_id))
        return cur.rowcount > 0

    def delete_task(self, task_id: int, user_id: int) -> bool:
        with self.db:
            cur = self.db.execute("DELETE FROM tasks WHERE id=? AND user_id=?", (task_id, user_id))
        return cur.rowcount > 0

    def postpone(self, task_id: int, user_id: int, days: int = 1) -> Optional[date]:
        """Переносить дедлайн на days днів; повертає нову дату або None, якщо завдання немає."""
        row = self.db.execute("SELECT * FROM tasks WHERE id=? AND user_id=? AND done=0",
                              (task_id, user_id)).fetchone()
        if row is None:
            return None
        new_deadline = _task(row).deadline + timedelta(days=days)
        with self.db:
            self.db.execute("UPDATE tasks SET deadline=? WHERE id=?",
                            (new_deadline.isoformat(), task_id))
        return new_deadline

    # --- розклад ---
    def set_day_schedule(self, user_id: int, weekday: int, subjects: list) -> None:
        """Повністю замінює розклад на день (порожній список — очищує день)."""
        with self.db:
            self.db.execute("DELETE FROM schedule WHERE user_id=? AND weekday=?", (user_id, weekday))
            self.db.executemany(
                "INSERT INTO schedule(user_id, weekday, lesson, subject) VALUES(?,?,?,?)",
                [(user_id, weekday, i, s) for i, s in enumerate(subjects, 1)])

    def get_schedule(self, user_id: int) -> dict:
        """Розклад як {день_тижня: [предмети за порядком уроків]}."""
        result: dict = {}
        rows = self.db.execute(
            "SELECT weekday, subject FROM schedule WHERE user_id=? ORDER BY weekday, lesson",
            (user_id,))
        for r in rows:
            result.setdefault(r["weekday"], []).append(r["subject"])
        return result

    # --- класи ---
    def create_class(self, owner_id: int, name: str) -> SchoolClass:
        """Створює клас із унікальним кодом і робить власника його учасником."""
        while True:
            code = secrets.token_hex(3).upper()
            try:
                with self.db:
                    cur = self.db.execute(
                        "INSERT INTO classes(name, code, owner_id) VALUES(?,?,?)",
                        (name, code, owner_id))
                break
            except sqlite3.IntegrityError:  # дуже малоймовірний збіг коду — пробуємо інший
                continue
        self.set_user_class(owner_id, cur.lastrowid)
        return SchoolClass(cur.lastrowid, name, code, owner_id)

    def _class(self, row) -> Optional[SchoolClass]:
        return SchoolClass(row["id"], row["name"], row["code"], row["owner_id"]) if row else None

    def find_class(self, code: str) -> Optional[SchoolClass]:
        return self._class(self.db.execute("SELECT * FROM classes WHERE code=?", (code,)).fetchone())

    def get_class(self, class_id: int) -> Optional[SchoolClass]:
        return self._class(self.db.execute("SELECT * FROM classes WHERE id=?", (class_id,)).fetchone())

    def set_user_class(self, user_id: int, class_id: Optional[int]) -> None:
        with self.db:
            self.db.execute("UPDATE users SET class_id=? WHERE id=?", (class_id, user_id))

    def class_members(self, class_id: int) -> list:
        rows = self.db.execute("SELECT id FROM users WHERE class_id=?", (class_id,))
        return [r["id"] for r in rows]
