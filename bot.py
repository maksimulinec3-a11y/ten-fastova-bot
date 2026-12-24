
import os
import logging
from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters
)

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_CHAT_ID = os.getenv("ADMIN_CHAT_ID")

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

async def choose_action(update, context, action, message):
    context.user_data["action"] = action
    await update.message.reply_text(message)

async def send_command(update, context):
    await choose_action(
        update, context, "Анонимное сообщение",
        "📨 Напиши сообщение, которое хочешь отправить анонимно.\n\n/cancel — отмена"
    )

async def report_message(update, context):
    await choose_action(
        update, context, "Жалоба на сообщение",
        "⚠️ Отправь ссылку на сообщение или его описание и причину жалобы.\n\n/cancel — отмена"
    )

async def report_chat(update, context):
    await choose_action(
        update, context, "Жалоба на чат",
        "🚫 Отправь ссылку на чат и причину жалобы.\n\n/cancel — отмена"
    )

async def suggest(update, context):
    await choose_action(
        update, context, "Предложение",
        "💡 Напиши свою идею или предложение.\n\n/cancel — отмена"
    )

async def receive_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    action = context.user_data.get("action")
    if not action:
        await update.message.reply_text("Используй /start, чтобы открыть меню.")
        return

    user = update.effective_user
    text = update.message.text

    admin_text = (
        f"📩 Новое обращение\n\n"
        f"Тип: {action}\n"
        f"Отправитель ID: {user.id}\n"
        f"Username: @{user.username if user.username else 'не указан'}\n\n"
        f"Содержание:\n{text}"
    )

    try:
        await context.bot.send_message(
            chat_id=int(ADMIN_CHAT_ID),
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
    if not TOKEN or not ADMIN_CHAT_ID:
        raise RuntimeError("Не заданы BOT_TOKEN и ADMIN_CHAT_ID")

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("send", send_command))
    app.add_handler(CommandHandler("report_message", report_message))
    app.add_handler(CommandHandler("report_chat", report_chat))
    app.add_handler(CommandHandler("suggest", suggest))
    app.add_handler(CommandHandler("cancel", cancel))

    app.add_handler(MessageHandler(
        filters.TEXT & ~filters.COMMAND,
        receive_message
    ))

    print("Бот запущен!")
    await app.initialize()
    await app.start()
    await app.updater.start_polling()
    await __import__("asyncio").Event().wait()

if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
