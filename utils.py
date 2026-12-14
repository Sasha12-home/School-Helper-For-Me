"""Допоміжні функції: розбір дат і часу, форматування, статистика."""
import re
from collections import Counter
from datetime import date, datetime, timedelta

import config
from models import Task

WEEKDAYS = ["пн", "вт", "ср", "чт", "пт", "сб", "нд"]
MAX_TASKS_IN_TEXT = 30


def today() -> date:
    """Сьогоднішня дата в часовому поясі бота."""
    return datetime.now(config.TZ).date()


def parse_date(text: str, today_: date) -> date:
    """Розбирає «сьогодні», «завтра», «ДД.ММ» або «ДД.ММ.РРРР».

    Дата без року — найближча майбутня. Кидає ValueError з поясненням,
    якщо формат невірний, дати не існує або вона в минулому.
    """
    t = text.strip().lower()
    if t == "сьогодні":
        result = today_
    elif t == "завтра":
        result = today_ + timedelta(days=1)
    else:
        m = re.fullmatch(r"(\d{1,2})\.(\d{1,2})(?:\.(\d{4}))?", t)
        if not m:
            raise ValueError("Невірний формат дати. Приклади: 25.11.2026, 25.11, завтра.")
        day, month, year = int(m[1]), int(m[2]), m[3]
        try:
            if year:
                result = date(int(year), month, day)
            else:
                result = date(today_.year, month, day)
                if result < today_:
                    result = date(today_.year + 1, month, day)
        except ValueError:
            raise ValueError("Такої дати не існує.") from None
    if result < today_:
        raise ValueError("Дедлайн не може бути в минулому.")
    return result


def parse_time(text: str) -> str:
    """Перевіряє час «ГГ:ХХ» і повертає його у форматі «ГГ:ХХ»."""
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", text.strip())
    if not m or int(m[1]) > 23 or int(m[2]) > 59:
        raise ValueError("Невірний час. Приклад: 19:30")
    return f"{int(m[1]):02d}:{m[2]}"


def parse_weekday(text: str):
    """Індекс дня тижня (0 — пн) за скороченням або None."""
    text = text.strip().lower()
    return WEEKDAYS.index(text) if text in WEEKDAYS else None


def format_date(d: date) -> str:
    return f"{d:%d.%m.%Y} ({WEEKDAYS[d.weekday()]})"


def format_task(task: Task, today_: date) -> str:
    line = f"#{task.id} {task.subject}: {task.description} — до {format_date(task.deadline)}"
    return line + " ПРОСТРОЧЕНО" if task.is_overdue(today_) else line


def format_tasks(tasks: list, today_: date) -> str:
    """Список завдань текстом (не більше MAX_TASKS_IN_TEXT рядків)."""
    lines = [format_task(t, today_) for t in tasks[:MAX_TASKS_IN_TEXT]]
    if len(tasks) > MAX_TASKS_IN_TEXT:
        lines.append(f"…і ще {len(tasks) - MAX_TASKS_IN_TEXT}")
    return "\n".join(lines)


def compute_stats(tasks: list, today_: date) -> dict:
    """Статистика за списком усіх завдань користувача."""
    done = [t for t in tasks if t.done]
    late = [t for t in done if t.done_at > t.deadline]
    overdue = [t for t in tasks if t.is_overdue(today_)]
    problem = Counter(t.subject for t in late + overdue).most_common(1)
    return {
        "total": len(tasks),
        "done": len(done),
        "on_time": len(done) - len(late),
        "late": len(late),
        "overdue": len(overdue),
        "problem_subject": problem[0][0] if problem else None,
    }
