import logging
import re

from telegram import BotCommand, Update
from telegram.error import BadRequest, TelegramError
from telegram.ext import (Application, CallbackQueryHandler, CommandHandler, ContextTypes,
                          ConversationHandler, MessageHandler, filters)

import config
import reminders
from keyboards import main_menu, task_keyboard, without_task
from storage import Storage
from utils import (WEEKDAYS, compute_stats, format_date, format_task, format_tasks, parse_date,
                   parse_time, parse_weekday, today)

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)  
logger = logging.getLogger(__name__)

SUBJECT, DESCRIPTION, DEADLINE = range(3)

HELP = """Команди:
/add — додати завдання
/list — усі невиконані завдання
/today, /tomorrow — завдання на сьогодні / завтра
/done — позначити виконаним
/delete — видалити завдання
/schedule — розклад (змінити: /schedule пн Математика, Фізика)
/remind ГГ:ХХ — час вечірнього нагадування
/stats — статистика
/class — класи: /class create НАЗВА, /class join КОД, /class leave
/classtask Предмет; Опис; Дата — завдання для всього класу (лише староста)
/cancel — скасувати поточну дію"""


def register(update: Update, context: ContextTypes.DEFAULT_TYPE) -> Storage:
    """Повертає сховище; новому користувачу створює запис і щоденне нагадування."""
    db: Storage = context.bot_data["storage"]
    user_id = update.effective_user.id
    if db.get_user(user_id) is None:
        db.add_user(user_id)
        reminders.schedule(context.job_queue, user_id, config.DEFAULT_REMIND_TIME)
    return db


async def reply(update: Update, text: str, **kwargs) -> None:
    await update.effective_message.reply_text(text, **kwargs)



async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    register(update, context)
    await reply(update, "Привіт! Я «Шкільний помічник»: записую домашні завдання й "
                        "нагадую про дедлайни щовечора о " + config.DEFAULT_REMIND_TIME + ".\n\n" + HELP,
                reply_markup=MENU)


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    register(update, context)
    await reply(update, HELP, reply_markup=MENU)


async def list_tasks(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    tasks = register(update, context).open_tasks(update.effective_user.id)
    await reply(update, format_tasks(tasks, today()) if tasks else "Невиконаних завдань немає 🎉")


def due_handler(days: int):
    """Створює обробник для /today (days=0, разом із простроченими) та /tomorrow (days=1)."""
    async def handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        target = today().toordinal() + days
        tasks = [t for t in register(update, context).open_tasks(update.effective_user.id)
                 if t.deadline.toordinal() == target or (days == 0 and t.deadline.toordinal() < target)]
        await reply(update, format_tasks(tasks, today()) if tasks else "На цей день завдань немає.")
    return handler


def pick_handler(label: str, action: str):
    """Створює обробник /done та /delete: показує завдання кнопками."""
    async def handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        tasks = register(update, context).open_tasks(update.effective_user.id)
        if not tasks:
            await reply(update, "Невиконаних завдань немає.")
            return
        await reply(update, format_tasks(tasks, today()), reply_markup=task_keyboard(tasks, [(label, action)]))
    return handler


async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Обробляє кнопки «Виконано», «Видалити», «Відкласти»."""
    query = update.callback_query
    action, task_id = query.data.split(":")
    task_id, user_id = int(task_id), query.from_user.id
    db: Storage = context.bot_data["storage"]

    if action == "done":
        ok, text = db.mark_done(task_id, user_id, today()), "✅ Виконано"
    elif action == "delete":
        ok, text = db.delete_task(task_id, user_id), "🗑 Видалено"
    else:
        new_deadline = db.postpone(task_id, user_id)
        ok, text = new_deadline is not None, f"⏰ Відкладено до {new_deadline and format_date(new_deadline)}"

    await query.answer(text if ok else "Це завдання вже не актуальне")
    try:
        await query.edit_message_reply_markup(without_task(getattr(query.message, "reply_markup", None), task_id))
    except BadRequest:  
        pass


async def add_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    register(update, context)
    await reply(update, "З якого предмета завдання? (/cancel — скасувати)")
    return SUBJECT


async def add_subject(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["subject"] = update.message.text.strip()[:50]
    await reply(update, "Що задано?")
    return DESCRIPTION


async def add_description(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["description"] = update.message.text.strip()[:300]
    await reply(update, "Дедлайн? Наприклад: 25.11.2026, 25.11 або «завтра»")
    return DEADLINE


async def add_deadline(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    try:
        deadline = parse_date(update.message.text, today())
    except ValueError as error:
        await reply(update, f"{error} Спробуйте ще раз або /cancel.")
        return DEADLINE
    task = register(update, context).add_task(
        update.effective_user.id, context.user_data["subject"], context.user_data["description"], deadline)
    context.user_data.clear()
    await reply(update, "Додано: " + format_task(task, today()))
    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.clear()
    await reply(update, "Скасовано.")
    return ConversationHandler.END


async def interrupted(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Натиснули кнопку меню посеред додавання завдання — діалог скасовується."""
    context.user_data.clear()
    await reply(update, "Додавання скасовано. Натисніть потрібну кнопку ще раз.")
    return ConversationHandler.END



async def schedule_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    db, user_id = register(update, context), update.effective_user.id
    args = context.args or []
    if args:
        day = parse_weekday(args[0])
        if day is None:
            await reply(update, "Вкажіть день: пн, вт, ср, чт, пт, сб, нд.\n"
                                "Приклад: /schedule пн Математика, Фізика (знак «-» очищає день)")
            return
        subjects = [s.strip()[:50] for s in " ".join(args[1:]).split(",") if s.strip()]
        db.set_day_schedule(user_id, day, [] if subjects == ["-"] else subjects)
    schedule = db.get_schedule(user_id)
    lines = [f"{WEEKDAYS[d]}: " + ", ".join(schedule[d]) for d in sorted(schedule)]
    hint = "\n\nЗмінити день: /schedule пн Математика, Фізика"
    await reply(update, ("\n".join(lines) if lines else "Розклад порожній.") + hint)


async def remind(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    db, user_id = register(update, context), update.effective_user.id
    args = context.args or []
    if not args:
        await reply(update, f"Нагадування щодня о {db.get_user(user_id).remind_time}. Змінити: /remind 20:30")
        return
    try:
        hhmm = parse_time(args[0])
    except ValueError as error:
        await reply(update, str(error))
        return
    db.set_remind_time(user_id, hhmm)
    reminders.schedule(context.job_queue, user_id, hhmm)
    await reply(update, f"Готово, нагадуватиму щодня о {hhmm}.")


async def stats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    s = compute_stats(register(update, context).all_tasks(update.effective_user.id), today())
    text = (f"Усього завдань: {s['total']}\nВиконано: {s['done']} (вчасно {s['on_time']}, "
            f"із запізненням {s['late']})\nПрострочено зараз: {s['overdue']}")
    if s["problem_subject"]:
        text += f"\nНайпроблемніший предмет: {s['problem_subject']}"
    await reply(update, text)


async def class_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    db, user_id = register(update, context), update.effective_user.id
    user = db.get_user(user_id)
    args = context.args or []
    action = args[0].lower() if args else ""
    argument = " ".join(args[1:]).strip()
    current = db.get_class(user.class_id) if user.class_id else None

    if action in ("create", "join") and current:
        await reply(update, "Ви вже в класі. Спочатку вийдіть: /class leave")
    elif action == "create" and argument:
        cls = db.create_class(user_id, argument[:50])
        await reply(update, f"Клас «{cls.name}» створено. Код для запрошення: {cls.code}")
    elif action == "join" and argument:
        cls = db.find_class(argument.upper())
        if cls is None:
            await reply(update, "Клас із таким кодом не знайдено.")
        else:
            db.set_user_class(user_id, cls.id)
            await reply(update, f"Ви приєдналися до класу «{cls.name}».")
    elif action == "leave" and current:
        if current.owner_id == user_id:
            await reply(update, "Староста не може залишити свій клас.")
        else:
            db.set_user_class(user_id, None)
            await reply(update, "Ви вийшли з класу.")
    elif current:
        await reply(update, f"Ваш клас: «{current.name}», учнів: {len(db.class_members(current.id))}"
                            + (f", код: {current.code}" if current.owner_id == user_id else ""))
    else:
        await reply(update, "Ви не в класі. /class create НАЗВА — створити, /class join КОД — приєднатися")


async def class_task(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Староста додає завдання всім учням класу: /classtask Предмет; Опис; Дата."""
    db, user_id = register(update, context), update.effective_user.id
    user = db.get_user(user_id)
    cls = db.get_class(user.class_id) if user.class_id else None
    if cls is None or cls.owner_id != user_id:
        await reply(update, "Ця команда лише для старости класу.")
        return
    parts = [p.strip() for p in " ".join(context.args or []).split(";")]
    if len(parts) != 3 or not all(parts):
        await reply(update, "Формат: /classtask Предмет; Опис; Дата")
        return
    try:
        deadline = parse_date(parts[2], today())
    except ValueError as error:
        await reply(update, str(error))
        return
    members = db.class_members(cls.id)
    for member in members:
        task = db.add_task(member, parts[0][:50], parts[1][:300], deadline)
        if member != user_id:
            try:
                await context.bot.send_message(member, "Нове завдання від старости:\n" + format_task(task, today()))
            except TelegramError:
                logger.warning("Не вдалося сповістити учня %s", member)
    await reply(update, f"Завдання додано {len(members)} учням.")


async def unknown(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await reply(update, "Не розумію 🤔 Список команд: /help")


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.error("Помилка під час обробки оновлення", exc_info=context.error)
    if isinstance(update, Update) and update.effective_message:
        await update.effective_message.reply_text("Сталася помилка. Спробуйте ще раз пізніше.")


async def on_startup(app: Application) -> None:
    """Після запуску: відновлює нагадування всіх користувачів і ставить меню команд."""
    for user in app.bot_data["storage"].all_users():
        reminders.schedule(app.job_queue, user.id, user.remind_time)
    try:
        await app.bot.set_my_commands([BotCommand(name, text) for name, text in COMMANDS])
    except TelegramError:
        logger.warning("Не вдалося встановити меню команд")


ADD_BUTTON = "➕ Додати"
BUTTONS = {  
    "📋 Список": list_tasks,
    "📅 Сьогодні": due_handler(0),
    "🌅 Завтра": due_handler(1),
    "✅ Виконано": pick_handler("✅ Виконано", "done"),
    "🗑 Видалити": pick_handler("🗑 Видалити", "delete"),
    "🗓 Розклад": schedule_command,
    "📊 Статистика": stats,
    "⏰ Нагадування": remind,
    "🏫 Клас": class_command,
    "❓ Допомога": help_command,
}
MENU = main_menu([ADD_BUTTON, *BUTTONS])
MENU_FILTER = filters.Regex("^(" + "|".join(re.escape(label) for label in [ADD_BUTTON, *BUTTONS]) + ")$")
ANSWER = filters.TEXT & ~filters.COMMAND & ~MENU_FILTER  

COMMANDS = [("start", "Почати"), ("add", "Додати завдання"), ("list", "Усі завдання"),
            ("today", "На сьогодні"), ("tomorrow", "На завтра"), ("done", "Позначити виконаним"),
            ("delete", "Видалити завдання"), ("schedule", "Розклад"), ("remind", "Час нагадування"),
            ("stats", "Статистика"), ("class", "Клас"), ("help", "Допомога")]


def main() -> None:
    if not config.BOT_TOKEN:
        raise SystemExit("Не задано токен. Вставте його у файл token.txt або змінну середовища BOT_TOKEN (токен від @BotFather).")
    app = Application.builder().token(config.BOT_TOKEN).post_init(on_startup).build()
    if app.job_queue is None:
        raise SystemExit('Для нагадувань встановіть: pip install "python-telegram-bot[job-queue]"')
    app.bot_data["storage"] = Storage()

    app.add_handler(ConversationHandler(
        entry_points=[CommandHandler("add", add_start),
                      MessageHandler(filters.Regex("^" + re.escape(ADD_BUTTON) + "$"), add_start)],
        states={SUBJECT: [MessageHandler(ANSWER, add_subject)],
                DESCRIPTION: [MessageHandler(ANSWER, add_description)],
                DEADLINE: [MessageHandler(ANSWER, add_deadline)]},
        fallbacks=[CommandHandler("cancel", cancel), MessageHandler(MENU_FILTER, interrupted)]))
    for name, handler in [("start", start), ("help", help_command), ("list", list_tasks),
                          ("today", due_handler(0)), ("tomorrow", due_handler(1)),
                          ("done", pick_handler("✅ Виконано", "done")),
                          ("delete", pick_handler("🗑 Видалити", "delete")),
                          ("schedule", schedule_command), ("remind", remind), ("stats", stats),
                          ("class", class_command), ("classtask", class_task), ("cancel", cancel)]:
        app.add_handler(CommandHandler(name, handler))
    for label, handler in BUTTONS.items():
        app.add_handler(MessageHandler(filters.Regex("^" + re.escape(label) + "$"), handler))
    app.add_handler(CallbackQueryHandler(on_button, pattern=r"^(done|delete|snooze):\d+$"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, unknown))
    app.add_handler(MessageHandler(filters.COMMAND, unknown))
    app.add_error_handler(on_error)

    logger.info("Бот запущено")
    app.run_polling()


if __name__ == "__main__":
    main()
