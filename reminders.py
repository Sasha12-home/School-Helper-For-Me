"""Щоденні нагадування: що задано на завтра і що горить."""
import logging
from datetime import date, time, timedelta

from telegram.error import Forbidden, TelegramError
from telegram.ext import ContextTypes

import config
from keyboards import task_keyboard
from storage import Storage
from utils import format_tasks, today

logger = logging.getLogger(__name__)
ACTIONS = [("✅ Виконано", "done"), ("⏰ Відкласти", "snooze")]


def build_digest(storage: Storage, user_id: int, today_: date):
    """Повертає (текст, завдання) нагадування; текст порожній, якщо нічого казати."""
    tomorrow = today_ + timedelta(days=1)
    tasks = [t for t in storage.open_tasks(user_id) if t.deadline <= tomorrow]
    lessons = storage.get_schedule(user_id).get(tomorrow.weekday(), [])
    parts = []
    if lessons:
        parts.append("Завтра за розкладом: " + ", ".join(lessons))
    if tasks:
        parts.append("Що горить:\n" + format_tasks(tasks, today_))
    return "\n\n".join(parts), tasks


def job_name(user_id: int) -> str:
    return f"remind_{user_id}"


def schedule(job_queue, user_id: int, hhmm: str) -> None:
    """Ставить (або перепризначає) щоденне нагадування користувачу на вказаний час."""
    for job in job_queue.get_jobs_by_name(job_name(user_id)):
        job.schedule_removal()
    hour, minute = map(int, hhmm.split(":"))
    job_queue.run_daily(send_digest, time=time(hour, minute, tzinfo=config.TZ),
                        chat_id=user_id, name=job_name(user_id))


async def send_digest(context: ContextTypes.DEFAULT_TYPE) -> None:
    """Завдання планувальника: надсилає нагадування одному користувачу."""
    user_id = context.job.chat_id
    text, tasks = build_digest(context.bot_data["storage"], user_id, today())
    if not text:
        return
    try:
        await context.bot.send_message(user_id, "Нагадування на вечір\n\n" + text,
                                       reply_markup=task_keyboard(tasks, ACTIONS))
    except Forbidden:  # користувач заблокував бота — більше не турбуємо
        logger.info("Користувач %s заблокував бота, нагадування вимкнено", user_id)
        context.job.schedule_removal()
    except TelegramError:
        logger.exception("Не вдалося надіслати нагадування користувачу %s", user_id)
