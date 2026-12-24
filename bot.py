import os
import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
)

TOKEN = os.getenv("BOT_TOKEN")

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

# =========================================================
# МЕНЮ
# =========================================================

def main_menu():
    keyboard = [
        [
            InlineKeyboardButton("📨 Отправить сообщение", callback_data="menu_send"),
        ],
        [
            InlineKeyboardButton("⚠️ Пожаловаться на сообщение", callback_data="menu_report_message"),
        ],
        [
            InlineKeyboardButton("🚫 Пожаловаться на чат", callback_data="menu_report_chat"),
        ],
        [
            InlineKeyboardButton("💡 Предложить идею", callback_data="menu_suggest"),
        ],
        [
            InlineKeyboardButton("📜 Правила", callback_data="menu_rules"),
            InlineKeyboardButton("ℹ️ О боте", callback_data="menu_about"),
        ],
        [
            InlineKeyboardButton("📊 Статус", callback_data="menu_status"),
        ],
    ]

    return InlineKeyboardMarkup(keyboard)


MENU_TEXT = (
    "👋 Добро пожаловать в анонимный бот «Тень Фастова»!\n\n"
    "Здесь ты можешь отправить анонимное сообщение, "
    "пожаловаться на сообщение или чат, либо предложить идею.\n\n"
    "👇 Выбери действие:"
)


# =========================================================
# START
# =========================================================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()

    await update.message.reply_text(
        MENU_TEXT,
        reply_markup=main_menu(),
    )


# =========================================================
# HELP
# =========================================================

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "❓ Помощь\n\n"
        "📨 Отправить сообщение — отправить анонимное сообщение "
        "администрации.\n\n"
        "⚠️ Жалоба на сообщение — сообщить о проблемном сообщении.\n\n"
        "🚫 Жалоба на чат — пожаловаться на чат.\n\n"
        "💡 Предложение — предложить идею для развития бота.\n\n"
        "📜 Правила — посмотреть правила использования.\n\n"
        "❌ /cancel — отменить текущее действие.",
        reply_markup=main_menu(),
    )


# =========================================================
# CANCEL
# =========================================================

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()

    await update.message.reply_text(
        "❌ Действие отменено.",
        reply_markup=main_menu(),
    )


# =========================================================
# ПРАВИЛА
# =========================================================

async def rules(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📜 ПРАВИЛА\n\n"
        "1️⃣ Не отправляй незаконный контент.\n\n"
        "2️⃣ Не используй бота для угроз и травли.\n\n"
        "3️⃣ Не отправляй спам.\n\n"
        "4️⃣ Не злоупотребляй системой жалоб.\n\n"
        "5️⃣ Администрация оставляет за собой право "
        "отклонять обращения, нарушающие правила.\n\n"
        "6️⃣ Отправляя сообщение, ты соглашаешься "
        "с правилами бота.",
        reply_markup=main_menu(),
    )


# =========================================================
# ABOUT
# =========================================================

async def about(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "ℹ️ О БОТЕ\n\n"
        "👤 «Тень Фастова» — анонимный бот для отправки "
        "сообщений администрации.\n\n"
        "🔒 Сообщения проходят проверку администраторами "
        "перед дальнейшей обработкой.\n\n"
        "🤖 Бот автоматически уведомляет отправителя "
        "о принятии или отклонении обращения.",
        reply_markup=main_menu(),
    )


# =========================================================
# SETADMIN
# =========================================================

async def setadmin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    user = update.effective_user

    if chat is None or user is None:
        return

    if chat.type not in ("group", "supergroup"):
        await update.message.reply_text(
            "❌ Команду /setadmin нужно отправить "
            "в админской группе."
        )
        return

    try:
        member = await context.bot.get_chat_member(
            chat.id,
            user.id,
        )

        if member.status not in ("administrator", "creator"):
            await update.message.reply_text(
                "❌ Только администратор группы может "
                "выполнить эту команду."
            )
            return

        context.application.bot_data["admin_chat_id"] = chat.id

        await update.message.reply_text(
            "✅ Админская группа успешно настроена!\n\n"
            f"ID группы: {chat.id}"
        )

    except Exception as error:
        logging.exception("Ошибка настройки админской группы")

        await update.message.reply_text(
            f"❌ Ошибка:\n{error}"
        )


# =========================================================
# ADMIN STATUS
# =========================================================

async def admin_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    admin_chat_id = context.application.bot_data.get(
        "admin_chat_id"
    )

    if admin_chat_id:
        await update.message.reply_text(
            "✅ Админская группа настроена.\n\n"
            f"ID: {admin_chat_id}"
        )
    else:
        await update.message.reply_text(
            "❌ Админская группа ещё не настроена.\n\n"
            "Добавь бота в группу и выполни там /setadmin."
        )


# =========================================================
# STATS
# =========================================================

async def stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    chat = update.effective_chat

    if user is None or chat is None:
        return

    # Статистика доступна только в админской группе
    admin_chat_id = context.application.bot_data.get(
        "admin_chat_id"
    )

    if chat.id != admin_chat_id:
        await update.message.reply_text(
            "❌ Эта команда доступна только администраторам."
        )
        return

    total = context.application.bot_data.get(
        "total_requests",
        0,
    )

    accepted = context.application.bot_data.get(
        "accepted_requests",
        0,
    )

    rejected = context.application.bot_data.get(
        "rejected_requests",
        0,
    )

    pending = context.application.bot_data.get(
        "pending_requests",
        0,
    )

    await update.message.reply_text(
        "📊 СТАТИСТИКА\n\n"
        f"📩 Всего обращений: {total}\n"
        f"⏳ На проверке: {pending}\n"
        f"✅ Принято: {accepted}\n"
        f"❌ Отклонено: {rejected}"
    )


# =========================================================
# CHOOSE ACTION
# =========================================================

async def choose_action(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    action: str,
    text: str,
):
    context.user_data["action"] = action

    await update.message.reply_text(
        text + "\n\n❌ /cancel — отмена"
    )


# =========================================================
# SEND
# =========================================================

async def send_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    await choose_action(
        update,
        context,
        "Анонимное сообщение",
        "📨 Напиши сообщение, которое хочешь отправить "
        "администраторам.\n\n"
        "После отправки оно будет проверено администрацией.",
    )


# =========================================================
# REPORT MESSAGE
# =========================================================

async def report_message(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    await choose_action(
        update,
        context,
        "Жалоба на сообщение",
        "⚠️ Отправь ссылку на сообщение или его описание "
        "и укажи причину жалобы.",
    )


# =========================================================
# REPORT CHAT
# =========================================================

async def report_chat(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    await choose_action(
        update,
        context,
        "Жалоба на чат",
        "🚫 Отправь ссылку на чат и причину жалобы.",
    )


# =========================================================
# SUGGEST
# =========================================================

async def suggest(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    await choose_action(
        update,
        context,
        "Предложение",
        "💡 Напиши свою идею или предложение.",
    )


# =========================================================
# ПОЛУЧЕНИЕ СООБЩЕНИЯ
# =========================================================

async def receive_message(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    if update.message is None:
        return

    action = context.user_data.get("action")

    if not action:
        await update.message.reply_text(
            "Используй /start, чтобы открыть меню.",
            reply_markup=main_menu(),
        )
        return

    admin_chat_id = context.application.bot_data.get(
        "admin_chat_id"
    )

    if not admin_chat_id:
        await update.message.reply_text(
            "❌ Администраторы ещё не настроили группу.\n\n"
            "Попробуй позже.",
            reply_markup=main_menu(),
        )
        return

    user = update.effective_user

    if user is None:
        return

    message_text = update.message.text

    if not message_text:
        await update.message.reply_text(
            "❌ Можно отправлять только текстовые сообщения."
        )
        return

    # Уникальный ID обращения
    request_id = (
        str(update.message.message_id)
        + "_"
        + str(user.id)
    )

    # Хранилище заявок
    context.application.bot_data.setdefault(
        "requests",
        {}
    )

    context.application.bot_data["requests"][request_id] = {
        "user_id": user.id,
        "action": action,
        "text": message_text,
        "status": "pending",
    }

    # Статистика
    context.application.bot_data["total_requests"] = (
        context.application.bot_data.get(
            "total_requests",
            0,
        ) + 1
    )

    context.application.bot_data["pending_requests"] = (
        context.application.bot_data.get(
            "pending_requests",
            0,
        ) + 1
    )

    # Кнопки
    keyboard = [
        [
            InlineKeyboardButton(
                "✅ Принять",
                callback_data=f"accept:{request_id}",
            ),
            InlineKeyboardButton(
                "❌ Отклонить",
                callback_data=f"reject:{request_id}",
            ),
        ]
    ]

    reply_markup = InlineKeyboardMarkup(keyboard)

    # Сообщение администраторам
    admin_text = (
        "📩 НОВОЕ ОБРАЩЕНИЕ\n\n"
        f"📌 Тип: {action}\n\n"
        f"📝 Сообщение:\n"
        f"{message_text}\n\n"
        "👇 Выберите действие:"
    )

    try:
        await context.bot.send_message(
            chat_id=admin_chat_id,
            text=admin_text,
            reply_markup=reply_markup,
        )

        await update.message.reply_text(
            "✅ Твоё обращение отправлено "
            "администраторам на проверку.\n\n"
            "После проверки ты получишь уведомление "
            "о результате.",
            reply_markup=main_menu(),
        )

    except Exception as error:
        logging.exception(
            "Ошибка отправки в админскую группу"
        )

        context.application.bot_data["requests"].pop(
            request_id,
            None,
        )

        context.application.bot_data["total_requests"] -= 1
        context.application.bot_data["pending_requests"] -= 1

        await update.message.reply_text(
            "❌ Не удалось отправить обращение.\n\n"
            "Попробуй позже.",
            reply_markup=main_menu(),
        )

        print(f"ОШИБКА TELEGRAM: {error}")

        return

    context.user_data.clear()


# =========================================================
# ОБРАБОТКА КНОПОК
# =========================================================

async def handle_decision(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    query = update.callback_query

    if query is None:
        return

    await query.answer()

    data = query.data

    if not data:
        return

    parts = data.split(":", 1)

    if len(parts) != 2:
        return

    decision = parts[0]
    request_id = parts[1]

    requests = context.application.bot_data.get(
        "requests",
        {}
    )

    request = requests.get(request_id)

    if not request:
        await query.answer(
            "❌ Заявка не найдена.",
            show_alert=True,
        )
        return

    if request["status"] != "pending":
        await query.answer(
            "⚠️ Эта заявка уже обработана.",
            show_alert=True,
        )
        return

    user_id = request["user_id"]

    # =====================================================
    # ПРИНЯТО
    # =====================================================

    if decision == "accept":

        request["status"] = "accepted"

        context.application.bot_data["accepted_requests"] = (
            context.application.bot_data.get(
                "accepted_requests",
                0,
            ) + 1
        )

        context.application.bot_data["pending_requests"] = (
            max(
                0,
                context.application.bot_data.get(
                    "pending_requests",
                    0,
                ) - 1,
            )
        )

        try:
            await context.bot.send_message(
                chat_id=user_id,
                text=(
                    "✅ Твоё сообщение принято!\n\n"
                    "Спасибо за обращение."
                ),
            )
        except Exception as error:
            logging.exception(
                "Не удалось уведомить пользователя"
            )

        try:
            await query.edit_message_reply_markup(
                reply_markup=None
            )
        except Exception:
            pass

        await query.message.reply_text(
            "✅ Обращение принято."
        )

    # =====================================================
    # ОТКЛОНЕНО
    # =====================================================

    elif decision == "reject":

        request["status"] = "rejected"

        context.application.bot_data["rejected_requests"] = (
            context.application.bot_data.get(
                "rejected_requests",
                0,
            ) + 1
        )

        context.application.bot_data["pending_requests"] = (
            max(
                0,
                context.application.bot_data.get(
                    "pending_requests",
                    0,
                ) - 1,
            )
        )

        try:
            await context.bot.send_message(
                chat_id=user_id,
                text=(
                    "❌ Твоё сообщение было отклонено "
                    "администратором.\n\n"
                    "Если ты считаешь, что это произошло "
                    "ошибочно, можешь отправить обращение ещё раз."
                ),
            )
        except Exception as error:
            logging.exception(
                "Не удалось уведомить пользователя"
            )

        try:
            await query.edit_message_reply_markup(
                reply_markup=None
            )
        except Exception:
            pass

        await query.message.reply_text(
            "❌ Обращение отклонено."
        )


# =========================================================
# ОБРАБОТКА КНОПОК МЕНЮ
# =========================================================

async def menu_callback(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    query = update.callback_query

    if query is None:
        return

    await query.answer()

    data = query.data

    if data == "menu_send":

        context.user_data["action"] = "Анонимное сообщение"

        await query.message.reply_text(
            "📨 Напиши сообщение, которое хочешь отправить.\n\n"
            "После отправки оно попадёт администраторам "
            "на проверку.\n\n"
            "❌ /cancel — отмена"
        )

    elif data == "menu_report_message":

        context.user_data["action"] = "Жалоба на сообщение"

        await query.message.reply_text(
            "⚠️ Отправь ссылку на сообщение или его описание "
            "и причину жалобы.\n\n"
            "❌ /cancel — отмена"
        )

    elif data == "menu_report_chat":

        context.user_data["action"] = "Жалоба на чат"

        await query.message.reply_text(
            "🚫 Отправь ссылку на чат и причину жалобы.\n\n"
            "❌ /cancel — отмена"
        )

    elif data == "menu_suggest":

        context.user_data["action"] = "Предложение"

        await query.message.reply_text(
            "💡 Напиши свою идею или предложение.\n\n"
            "❌ /cancel — отмена"
        )

    elif data == "menu_rules":

        await query.message.reply_text(
            "📜 ПРАВИЛА\n\n"
            "1️⃣ Не отправляй незаконный контент.\n\n"
            "2️⃣ Не используй бота для угроз, травли "
            "и оскорблений.\n\n"
            "3️⃣ Не отправляй спам.\n\n"
            "4️⃣ Не злоупотребляй жалобами.\n\n"
            "5️⃣ Администрация может отклонить обращение, "
            "если оно нарушает правила.",
            reply_markup=main_menu(),
        )

    elif data == "menu_about":

        await query.message.reply_text(
            "ℹ️ О БОТЕ\n\n"
            "👤 «Тень Фастова» — анонимный бот "
            "для обращений к администрации.\n\n"
            "🔒 Каждое обращение проходит проверку.\n\n"
            "🤖 После решения администратора пользователь "
            "получает уведомление.",
            reply_markup=main_menu(),
        )

    elif data == "menu_status":

        admin_chat_id = context.application.bot_data.get(
            "admin_chat_id"
        )

        if admin_chat_id:
            await query.message.reply_text(
                "🟢 Бот работает.\n\n"
                "📡 Админская группа подключена.\n"
                "📨 Сообщения принимаются.",
                reply_markup=main_menu(),
            )
        else:
            await query.message.reply_text(
                "🟡 Бот работает, но админская группа "
                "ещё не настроена.",
                reply_markup=main_menu(),
            )


# =========================================================
# ЗАПУСК
# =========================================================

def main():

    if not TOKEN:
        raise RuntimeError(
            "❌ Переменная BOT_TOKEN не задана!"
        )

    app = Application.builder().token(TOKEN).build()

    # Основные команды
    app.add_handler(
        CommandHandler("start", start)
    )

    app.add_handler(
        CommandHandler("help", help_command)
    )

    app.add_handler(
        CommandHandler("cancel", cancel)
    )

    app.add_handler(
        CommandHandler("rules", rules)
    )

    app.add_handler(
        CommandHandler("about", about)
    )

    # Админские команды
    app.add_handler(
        CommandHandler("setadmin", setadmin)
    )

    app.add_handler(
        CommandHandler("admin_status", admin_status)
    )

    app.add_handler(
        CommandHandler("stats", stats)
    )

    # Команды обращений
    app.add_handler(
        CommandHandler("send", send_command)
    )

    app.add_handler(
        CommandHandler("report_message", report_message)
    )

    app.add_handler(
        CommandHandler("report_chat", report_chat)
    )

    app.add_handler(
        CommandHandler("suggest", suggest)
    )

    # Кнопки принятия / отклонения
    app.add_handler(
        CallbackQueryHandler(
            handle_decision,
            pattern=r"^(accept|reject):"
        )
    )

    # Кнопки главного меню
    app.add_handler(
        CallbackQueryHandler(
            menu_callback,
            pattern=r"^menu_"
        )
    )

    # Текстовые сообщения
    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            receive_message,
        )
    )

    print("🤖 Бот запущен!")
    print("Для настройки админской группы:")
    print("1. Добавь бота в группу")
    print("2. Сделай бота администратором")
    print("3. Отправь /setadmin")

    app.run_polling()


if __name__ == "__main__":
    main()
