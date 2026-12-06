"""Telegram bot for collecting and managing service requests."""

from __future__ import annotations

import logging
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ReplyKeyboardMarkup,
    Update,
)
from telegram.error import InvalidToken, NetworkError, TelegramError
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)


PROJECT_DIR = Path(__file__).resolve().parent
load_dotenv(PROJECT_DIR / ".env")

DATABASE_PATH = PROJECT_DIR / "data" / "requests.sqlite3"
TITLE, DESCRIPTION, CONFIRMATION = range(3)
MAX_TITLE_LENGTH = 100
MAX_DESCRIPTION_LENGTH = 2000

MENU = ReplyKeyboardMarkup(
    [["📝 Оставить заявку"], ["📂 Мои заявки", "ℹ️ Помощь"]],
    resize_keyboard=True,
)

STATUS_LABELS = {
    "new": "Новая",
    "in_progress": "В работе",
    "closed": "Закрыта",
}

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


def get_admin_id() -> int | None:
    """Return the configured owner ID, or None if it is missing or invalid."""
    raw_value = os.getenv("ADMIN_USER_ID", "").strip()
    if not raw_value:
        return None
    try:
        admin_id = int(raw_value)
    except ValueError:
        logger.error("ADMIN_USER_ID must contain a numeric Telegram user ID")
        return None
    if admin_id <= 0 or admin_id == 123456789:
        logger.warning("ADMIN_USER_ID is blank, invalid, or still the example value")
        return None
    return admin_id


def initialize_database() -> None:
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DATABASE_PATH) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'new',
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_requests_owner_id ON requests(owner_id)"
        )


def save_request(owner_id: int, title: str, description: str) -> int:
    created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with sqlite3.connect(DATABASE_PATH) as connection:
        cursor = connection.execute(
            """
            INSERT INTO requests (owner_id, title, description, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (owner_id, title, description, created_at),
        )
        return int(cursor.lastrowid)


def get_user_requests(owner_id: int, limit: int = 10) -> list[tuple]:
    with sqlite3.connect(DATABASE_PATH) as connection:
        return connection.execute(
            """
            SELECT id, title, status, created_at
            FROM requests
            WHERE owner_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (owner_id, limit),
        ).fetchall()


def get_recent_requests(limit: int = 10) -> list[tuple]:
    with sqlite3.connect(DATABASE_PATH) as connection:
        return connection.execute(
            """
            SELECT id, owner_id, title, status, created_at
            FROM requests
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()


def get_request(request_id: int) -> tuple | None:
    with sqlite3.connect(DATABASE_PATH) as connection:
        return connection.execute(
            """
            SELECT id, owner_id, title, description, status, created_at
            FROM requests
            WHERE id = ?
            """,
            (request_id,),
        ).fetchone()


def set_request_status(request_id: int, status: str) -> bool:
    with sqlite3.connect(DATABASE_PATH) as connection:
        cursor = connection.execute(
            "UPDATE requests SET status = ? WHERE id = ?",
            (status, request_id),
        )
        return cursor.rowcount > 0


def delete_user_request(request_id: int, owner_id: int) -> bool:
    with sqlite3.connect(DATABASE_PATH) as connection:
        cursor = connection.execute(
            "DELETE FROM requests WHERE id = ? AND owner_id = ?",
            (request_id, owner_id),
        )
        return cursor.rowcount > 0


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    await update.effective_message.reply_text(
        "Привет! Я помогу отправить заявку и следить за её статусом.\n"
        f"Твой Telegram ID: {user_id}\n\n"
        "Если ты владелец бота, добавь этот ID в ADMIN_USER_ID в файле .env.",
        reply_markup=MENU,
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(
        "Пользовательские команды:\n"
        "/new — оставить заявку\n"
        "/my_requests — посмотреть свои заявки\n"
        "/delete ID — удалить свою заявку\n"
        "/cancel — отменить заполнение формы\n\n"
        "Команды владельца:\n"
        "/requests — последние заявки\n"
        "/request ID — открыть заявку\n"
        "/status ID new|in_progress|closed — изменить статус\n"
        "/reply ID текст — ответить пользователю",
        reply_markup=MENU,
    )


async def begin_request(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    context.user_data["request_draft"] = {}
    await update.effective_message.reply_text(
        f"Напиши короткое название заявки (до {MAX_TITLE_LENGTH} символов).\n"
        "В любой момент можно отправить /cancel."
    )
    return TITLE


async def receive_title(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    title = update.effective_message.text.strip()
    if not title or len(title) > MAX_TITLE_LENGTH:
        await update.effective_message.reply_text(
            f"Название должно содержать от 1 до {MAX_TITLE_LENGTH} символов."
        )
        return TITLE

    context.user_data["request_draft"]["title"] = title
    await update.effective_message.reply_text(
        f"Теперь опиши, что нужно сделать (до {MAX_DESCRIPTION_LENGTH} символов).\n"
        "Не отправляй пароли и другие личные данные."
    )
    return DESCRIPTION


async def receive_description(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    description = update.effective_message.text.strip()
    if not description or len(description) > MAX_DESCRIPTION_LENGTH:
        await update.effective_message.reply_text(
            f"Описание должно содержать от 1 до {MAX_DESCRIPTION_LENGTH} символов."
        )
        return DESCRIPTION

    context.user_data["request_draft"]["description"] = description
    title = context.user_data["request_draft"]["title"]
    keyboard = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("✅ Отправить заявку", callback_data="request:submit")],
            [InlineKeyboardButton("Отменить", callback_data="request:cancel")],
        ]
    )
    await update.effective_message.reply_text(
        "Проверь заявку перед отправкой:\n\n"
        f"Название: {title}\n"
        f"Описание: {description}\n\n"
        "После подтверждения заявка сохранится на компьютере владельца и будет ему отправлена.",
        reply_markup=keyboard,
    )
    return CONFIRMATION


async def confirm_request(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    query = update.callback_query
    await query.answer()

    if query.data == "request:cancel":
        context.user_data.pop("request_draft", None)
        await query.edit_message_text("Заявка отменена и не отправлена.")
        return ConversationHandler.END

    draft = context.user_data.get("request_draft", {})
    if not draft.get("title") or not draft.get("description"):
        await query.edit_message_text(
            "Черновик заявки не найден. Начни заново командой /new."
        )
        return ConversationHandler.END

    request_id = save_request(
        update.effective_user.id,
        draft["title"],
        draft["description"],
    )
    context.user_data.pop("request_draft", None)

    admin_id = get_admin_id()
    if admin_id is None:
        await query.edit_message_text(
            f"Заявка №{request_id} сохранена. Уведомление владельцу не настроено."
        )
        return ConversationHandler.END

    notification = (
        f"Новая заявка №{request_id}\n"
        f"От пользователя: {update.effective_user.id}\n"
        f"Название: {draft['title']}\n\n"
        f"Описание:\n{draft['description']}\n\n"
        f"Посмотреть: /request {request_id}"
    )
    try:
        await context.bot.send_message(chat_id=admin_id, text=notification)
        await query.edit_message_text(
            f"Заявка №{request_id} отправлена владельцу. Он сможет ответить тебе через бота."
        )
    except TelegramError:
        logger.exception("Request was saved, but owner notification could not be sent")
        await query.edit_message_text(
            f"Заявка №{request_id} сохранена, но уведомить владельца не удалось."
        )
    return ConversationHandler.END


async def cancel_request(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    context.user_data.pop("request_draft", None)
    await update.effective_message.reply_text(
        "Заполнение отменено.", reply_markup=MENU
    )
    return ConversationHandler.END


async def my_requests(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    rows = get_user_requests(update.effective_user.id)
    if not rows:
        await update.effective_message.reply_text(
            "У тебя пока нет заявок.", reply_markup=MENU
        )
        return

    lines = ["Твои последние заявки:"]
    for request_id, title, status, created_at in rows:
        label = STATUS_LABELS.get(status, status)
        lines.append(f"№{request_id} · {title} · {label} · {created_at[:10]}")
    await update.effective_message.reply_text("\n".join(lines), reply_markup=MENU)


async def delete_my_request(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    if not context.args or not context.args[0].isdigit():
        await update.effective_message.reply_text("Использование: /delete ID")
        return

    deleted = delete_user_request(
        int(context.args[0]), update.effective_user.id
    )
    if deleted:
        await update.effective_message.reply_text("Твоя заявка удалена.")
    else:
        await update.effective_message.reply_text(
            "Не нашёл твою заявку с таким номером."
        )


async def require_admin(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int | None:
    admin_id = get_admin_id()
    if admin_id is None:
        await update.effective_message.reply_text(
            "Команды владельца не настроены. Проверь ADMIN_USER_ID в .env."
        )
        return None
    if update.effective_user.id != admin_id:
        await update.effective_message.reply_text(
            "Эта команда доступна только владельцу бота."
        )
        return None
    return admin_id


async def admin_requests(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    if await require_admin(update, context) is None:
        return

    rows = get_recent_requests()
    if not rows:
        await update.effective_message.reply_text("Заявок пока нет.")
        return

    lines = ["Последние заявки (до 10):"]
    for request_id, owner_id, title, status, created_at in rows:
        label = STATUS_LABELS.get(status, status)
        lines.append(
            f"№{request_id} · {label} · {title} · user {owner_id} · {created_at[:10]}"
        )
    await update.effective_message.reply_text("\n".join(lines))


async def admin_request_detail(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    if await require_admin(update, context) is None:
        return
    if not context.args or not context.args[0].isdigit():
        await update.effective_message.reply_text("Использование: /request ID")
        return

    row = get_request(int(context.args[0]))
    if row is None:
        await update.effective_message.reply_text("Заявка не найдена.")
        return

    request_id, owner_id, title, description, status, created_at = row
    label = STATUS_LABELS.get(status, status)
    await update.effective_message.reply_text(
        f"Заявка №{request_id} · {label}\n"
        f"Пользователь: {owner_id}\n"
        f"Создана: {created_at}\n"
        f"Название: {title}\n\n"
        f"Описание:\n{description}\n\n"
        f"Статус: /status {request_id} new|in_progress|closed\n"
        f"Ответ: /reply {request_id} текст ответа"
    )


async def admin_set_status(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    if await require_admin(update, context) is None:
        return
    if len(context.args) != 2 or not context.args[0].isdigit():
        await update.effective_message.reply_text(
            "Использование: /status ID new|in_progress|closed"
        )
        return

    request_id = int(context.args[0])
    status = context.args[1].lower()
    if status not in STATUS_LABELS:
        await update.effective_message.reply_text(
            "Статус должен быть new, in_progress или closed."
        )
        return

    row = get_request(request_id)
    if row is None or not set_request_status(request_id, status):
        await update.effective_message.reply_text("Заявка не найдена.")
        return

    owner_id = row[1]
    label = STATUS_LABELS[status]
    await update.effective_message.reply_text(
        f"Статус заявки №{request_id} изменён: {label}."
    )
    try:
        await context.bot.send_message(
            chat_id=owner_id,
            text=f"Статус твоей заявки №{request_id} обновлён: {label}.",
        )
    except TelegramError:
        logger.warning("Status changed, but requester could not be notified")


async def admin_reply(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    if await require_admin(update, context) is None:
        return
    if len(context.args) < 2 or not context.args[0].isdigit():
        await update.effective_message.reply_text(
            "Использование: /reply ID текст ответа"
        )
        return

    request_id = int(context.args[0])
    row = get_request(request_id)
    if row is None:
        await update.effective_message.reply_text("Заявка не найдена.")
        return

    reply_text = " ".join(context.args[1:]).strip()
    if len(reply_text) > 3500:
        await update.effective_message.reply_text(
            "Ответ слишком длинный. Ограничение — 3500 символов."
        )
        return

    try:
        await context.bot.send_message(
            chat_id=row[1], text=f"Ответ по заявке №{request_id}:\n\n{reply_text}"
        )
        await update.effective_message.reply_text("Ответ отправлен пользователю.")
    except TelegramError:
        logger.exception("Could not send a reply to the requester")
        await update.effective_message.reply_text(
            "Не удалось отправить ответ. Возможно, пользователь заблокировал бота."
        )


async def error_handler(
    update: object, context: ContextTypes.DEFAULT_TYPE
) -> None:
    logger.error("Unhandled error while processing an update", exc_info=context.error)
    if isinstance(update, Update) and update.effective_message:
        try:
            await update.effective_message.reply_text(
                "Не получилось обработать сообщение. Попробуй ещё раз чуть позже."
            )
        except TelegramError:
            logger.exception("Could not send the error notification")


def main() -> None:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not token or token == "paste_your_token_here":
        print(
            "Не найден TELEGRAM_BOT_TOKEN. Проверь строку в локальном файле .env. "
            "Не отправляй токен в чат или GitHub."
        )
        return

    initialize_database()
    application = Application.builder().token(token).build()
    conversation = ConversationHandler(
        entry_points=[
            CommandHandler("new", begin_request),
            MessageHandler(filters.Regex("^📝 Оставить заявку$"), begin_request),
        ],
        states={
            TITLE: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_title)],
            DESCRIPTION: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_description)
            ],
            CONFIRMATION: [
                CallbackQueryHandler(
                    confirm_request,
                    pattern=r"^request:(submit|cancel)$",
                )
            ],
        },
        fallbacks=[CommandHandler("cancel", cancel_request)],
        allow_reentry=True,
    )
    application.add_handler(conversation)
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("my_requests", my_requests))
    application.add_handler(CommandHandler("delete", delete_my_request))
    application.add_handler(
        MessageHandler(filters.Regex("^📂 Мои заявки$"), my_requests)
    )
    application.add_handler(MessageHandler(filters.Regex("^ℹ️ Помощь$"), help_command))
    application.add_handler(CommandHandler("requests", admin_requests))
    application.add_handler(CommandHandler("request", admin_request_detail))
    application.add_handler(CommandHandler("status", admin_set_status))
    application.add_handler(CommandHandler("reply", admin_reply))
    application.add_error_handler(error_handler)

    logger.info("Bot is starting in long-polling mode")
    try:
        application.run_polling()
    except InvalidToken:
        logger.error("Telegram rejected the bot token. Check TELEGRAM_BOT_TOKEN.")
    except NetworkError:
        logger.exception("Could not connect to the Telegram Bot API")
    except TelegramError:
        logger.exception("Telegram returned an API error")


if __name__ == "__main__":
    main()
