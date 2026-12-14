"""Моделі даних: завдання, користувач, клас."""
from dataclasses import dataclass
from datetime import date
from typing import Optional


@dataclass
class Task:
    """Домашнє завдання."""
    id: int
    user_id: int
    subject: str
    description: str
    deadline: date
    done: bool = False
    done_at: Optional[date] = None

    def is_overdue(self, today: date) -> bool:
        """Завдання не виконане, а дедлайн уже минув."""
        return not self.done and self.deadline < today


@dataclass
class User:
    """Користувач бота (id збігається з id в Telegram)."""
    id: int
    remind_time: str
    class_id: Optional[int] = None


@dataclass
class SchoolClass:
    """Клас: староста (owner_id) і код запрошення для учнів."""
    id: int
    name: str
    code: str
    owner_id: int
