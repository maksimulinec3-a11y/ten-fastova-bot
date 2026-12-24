import os
import logging
import asyncio

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters
)

TOKEN = os.getenv("BOT_TOKEN")

logging.basicConfig(level=logging.INFO)

MENU = (
    "👋 Добро пожаловать в анонимный бот «Тень Фастова»!\n\n"
    "Выбери действие, отправив команду:\n\n"
    "/send — отправить анонимное сообщение\n"
    "/report_message — пожаловаться на сообщение\n"
    "/report_chat — пожаловаться на чат\n"
    "/suggest — предложить идею\n"
    "/help — помощь\n\n"
    "Твоя анонимность важна для нас."
)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text(MENU)


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(MENU)


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text("❌ Действие отменено.")


async def setadmin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    user = update.effective_user

    if chat.type not in ("group", "supergroup"):
        await update.message.reply_text(
            "Эту команду нужно отправить в админской группе."
        )
        return

    member = await context.bot.get_chat_member(chat.id, user.id)

    if member.status not in ("administrator", "creator"):
        await update.message.reply_text(
            "❌ Только администратор группы может настроить чат."
        )
        return

    context.application.bot_data["admin_chat_id"] = chat.id

    await update.message.reply_text(
        "✅ Админская группа успешно настроена!"
    )


async def choose_action(update, context, action, message):
    context.user_data["action"] = action
    await update.message.reply_text(message)


async def send_command(update, context):
    await choose_action(
        update, context,
        "Анонимное сообщение",
        "📨 Напиши сообщение, которое хочешь отправить анонимно.\n\n/cancel — отмена"
    )


async def report_message(update, context):
    await choose_action(
        update, context,
        "Жалоба на сообщение",
        "⚠️ Отправь ссылку на сообщение или его описание и причину жалобы.\n\n/cancel — отмена"
    )


async def report_chat(update, context):
    await choose_action(
        update, context,
        "Жалоба на чат",
        "🚫 Отправь ссылку на чат и причину жалобы.\n\n/cancel — отмена"
    )


async def suggest(update, context):
    await choose_action(
        update, context,
        "Предложение",
        "💡 Напиши свою идею или предложение.\n\n/cancel — отмена"
    )


async def receive_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    action = context.user_data.get("action")

    if not action:
        await update.message.reply_text(
            "Используй /start, чтобы открыть меню."
        )
        return

    admin_chat_id = context.application.bot_data.get("admin_chat_id")

    if not admin_chat_id:
        await update.message.reply_text(
            "❌ Администраторы ещё не настроили группу. Попробуй позже."
        )
        return

    user = update.effective_user
    message = update.message.text

    admin_text = (
        "📩 Новое обращение\n\n"
        f"Тип: {action}\n"
        f"Отправитель ID: {user.id}\n"
        f"Username: @{user.username if user.username else 'не указан'}\n\n"
        f"Содержание:\n{message}"
    )

    try:
        await context.bot.send_message(
            chat_id=admin_chat_id,
            text=admin_text
        )

        await update.message.reply_text(
            "✅ Твоё обращение отправлено администраторам!"
        )

    except Exception:
        logging.exception("Не удалось отправить обращение")
        await update.message.reply_text(
            "❌ Не удалось отправить обращение. Попробуй позже."
        )

    context.user_data.clear()


async def main():
    if not TOKEN:
        raise RuntimeError("Не задан BOT_TOKEN")
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("setadmin", setadmin))
    app.add_handler(CommandHandler("send", send_command))
    app.add_handler(CommandHandler("report_message", report_message))
    app.add_handler(CommandHandler("report_chat", report_chat))
    app.add_handler(CommandHandler("suggest", suggest))
    app.add_handler(CommandHandler("cancel", cancel))

    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            receive_message
        )
    )

    print("Бот запущен!")

    await app.initialize()
    await app.start()
    await app.updater.start_polling()
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main())
