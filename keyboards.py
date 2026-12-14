"""Інлайн-кнопки під повідомленнями зі списком завдань."""
from typing import Optional

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup

MAX_BUTTON_ROWS = 15


def main_menu(labels: list) -> ReplyKeyboardMarkup:
    """Постійні кнопки під полем введення: по дві в рядку."""
    rows = [labels[i:i + 2] for i in range(0, len(labels), 2)]
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)


def task_keyboard(tasks: list, actions: list) -> InlineKeyboardMarkup:
    """Рядок кнопок на кожне завдання; actions — пари (підпис, дія), напр. ("Виконано", "done")."""
    rows = [[InlineKeyboardButton(f"{label} #{t.id}", callback_data=f"{action}:{t.id}")
             for label, action in actions] for t in tasks[:MAX_BUTTON_ROWS]]
    return InlineKeyboardMarkup(rows)


def without_task(markup: Optional[InlineKeyboardMarkup], task_id: int) -> Optional[InlineKeyboardMarkup]:
    """Клавіатура без рядка кнопок указаного завдання (None, якщо кнопок не лишилось)."""
    if markup is None:
        return None
    rows = [r for r in markup.inline_keyboard if not r[0].callback_data.endswith(f":{task_id}")]
    return InlineKeyboardMarkup(rows) if rows else None
