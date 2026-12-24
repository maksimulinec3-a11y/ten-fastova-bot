
import os
import uuid
import logging
from datetime import datetime, timezone

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    PicklePersistence,
    ContextTypes,
    filters,
)

# =====================================================
# НАСТРОЙКИ
# =====================================================

# ВСТАВЬ СВОЙ НАСТОЯЩИЙ ТОКЕН МЕЖДУ КАВЫЧКАМИ
TOKEN = "9174878200:AAGiS5T_FkcKtYXGSowejvRLE_z83YGr5uo"

# ТВОЙ TELEGRAM-КАНАЛ
PUBLIC_CHANNEL_ID = "@antishepotomFastiv"

logging.basicConfig(
    format="%(asctime)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)


# =====================================================
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# =====================================================

def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def is_private_chat(update):
    return (
        update.effective_chat is not None
        and update.effective_chat.type == "private"
    )


def main_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📨 Отправить сообщение", callback_data="menu_send")],
        [InlineKeyboardButton("⚠️ Жалоба на сообщение", callback_data="menu_report_message")],
        [InlineKeyboardButton("🚫 Жалоба на чат", callback_data="menu_report_chat")],
        [InlineKeyboardButton("💡 Предложить идею", callback_data="menu_suggest")],
        [
            InlineKeyboardButton("📜 Правила", callback_data="menu_rules"),
            InlineKeyboardButton("ℹ️ О боте", callback_data="menu_about"),
        ],
        [InlineKeyboardButton("📊 Статус", callback_data="menu_status")],
    ])


def get_requests(context):
    return context.application.bot_data.setdefault("requests", {})


# =====================================================
# ПРОФИЛИ
# =====================================================

def save_profile(user, context):
    profiles = context.application.bot_data.setdefault("profiles", {})
    uid = str(user.id)

    if uid not in profiles:
        profiles[uid] = {
            "id": user.id,
            "name": user.full_name,
            "username": user.username,
            "first_seen": now(),
            "last_seen": now(),
            "requests": 0,
        }

    profiles[uid]["name"] = user.full_name
    profiles[uid]["username"] = user.username
    profiles[uid]["last_seen"] = now()

    return profiles[uid]


# =====================================================
# ПРОВЕРКА АДМИНИСТРАТОРА
# =====================================================

async def is_admin(user_id, context):
    admin_chat = context.application.bot_data.get("admin_chat_id")

    if not admin_chat:
        return False

    try:
        member = await context.bot.get_chat_member(admin_chat, user_id)
        return member.status in ("administrator", "creator")
    except Exception:
        return False


async def admin_only(update, context):
    user = update.effective_user

    if not user or not await is_admin(user.id, context):
        if update.message and is_private_chat(update):
            await update.message.reply_text(
                "⛔ Эта команда доступна только администраторам."
            )
        return False

    return True


# =====================================================
# ПОЛЬЗОВАТЕЛЬСКИЕ КОМАНДЫ
# =====================================================

async def start(update, context):
    if not is_private_chat(update):
        return

    context.user_data.clear()
    save_profile(update.effective_user, context)

    await update.message.reply_text(
        "👋 Добро пожаловать в анонимный бот «Тень Фастова»!\n\n"
        "Здесь ты можешь отправить сообщение, жалобу "
        "или предложить свою идею.\n\n"
        "👇 Выбери действие:",
        reply_markup=main_menu(),
    )


async def help_command(update, context):
    if not is_private_chat(update):
        return

    await update.message.reply_text(
        "❓ ПОМОЩЬ\n\n"
        "/start — главное меню\n"
        "/help — помощь\n"
        "/id — твой Telegram ID\n"
        "/rules — правила\n"
        "/about — о боте\n"
        "/cancel — отменить действие\n\n"
        "Команды администрации:\n"
        "/stats — статистика\n"
        "/userinfo ID — информация о пользователе\n"
        "/admin_status — состояние группы",
        reply_markup=main_menu(),
    )


async def my_id(update, context):
    if not is_private_chat(update):
        return

    await update.message.reply_text(
        f"🆔 Твой Telegram ID: {update.effective_user.id}"
    )


async def cancel(update, context):
    if not is_private_chat(update):
        return

    context.user_data.clear()

    await update.message.reply_text(
        "❌ Действие отменено.",
        reply_markup=main_menu(),
    )


async def rules(update, context):
    if not is_private_chat(update):
        return

    await update.message.reply_text(
        "📜 ПРАВИЛА\n\n"
        "1. Запрещены угрозы и травля.\n"
        "2. Запрещён незаконный контент.\n"
        "3. Запрещён спам.\n"
        "4. Не злоупотребляй жалобами.\n"
        "5. Администрация может отклонить обращение.\n"
        "6. При публикации имя отправителя не указывается.\n\n"
        "Важно: администрация видит данные отправителя.",
        reply_markup=main_menu(),
    )


async def about(update, context):
    if not is_private_chat(update):
        return

    await update.message.reply_text(
        "ℹ️ О БОТЕ\n\n"
        "👤 «Тень Фастова» — бот для анонимных обращений.\n\n"
        "🔒 Администрация видит автора обращения.\n"
        "📢 Публикации выходят без имени автора.\n"
        "🤖 Все сообщения проходят модерацию.",
        reply_markup=main_menu(),
    )


# =====================================================
# ПОДКЛЮЧЕНИЕ АДМИНСКОЙ ГРУППЫ
# =====================================================

async def setadmin(update, context):
    chat = update.effective_chat
    user = update.effective_user

    if not chat or chat.type not in ("group", "supergroup"):
        if update.message:
            await update.message.reply_text(
                "❌ Используй /setadmin в админской группе."
            )
        return

    member = await context.bot.get_chat_member(chat.id, user.id)

    if member.status not in ("administrator", "creator"):
        await update.message.reply_text(
            "⛔ Только администратор группы может настроить бота."
        )
        return

    bot_member = await context.bot.get_chat_member(
        chat.id,
        context.bot.id,
    )

    if bot_member.status not in ("administrator", "creator"):
        await update.message.reply_text(
            "❌ Сначала сделай бота администратором группы."
        )
        return

    context.application.bot_data["admin_chat_id"] = chat.id

    await update.message.reply_text(
        "✅ Админская группа подключена!\n"
        f"ID группы: {chat.id}"
    )


# =====================================================
# АДМИНСКИЕ КОМАНДЫ
# =====================================================

async def admin_status(update, context):
    if not await admin_only(update, context):
        return

    chat_id = context.application.bot_data.get("admin_chat_id")

    await update.message.reply_text(
        f"🟢 Админская группа подключена.\nID: {chat_id}"
        if chat_id else
        "🔴 Группа не настроена."
    )


async def stats(update, context):
    if not await admin_only(update, context):
        return

    requests = get_requests(context)

    total = len(requests)
    pending = sum(r["status"] == "pending" for r in requests.values())
    accepted = sum(r["status"] == "accepted" for r in requests.values())
    rejected = sum(r["status"] == "rejected" for r in requests.values())
    published = sum(r["status"] == "published" for r in requests.values())
    scheduled = sum(r["status"] == "scheduled" for r in requests.values())

    await update.message.reply_text(
        "📊 СТАТИСТИКА\n\n"
        f"📨 Всего: {total}\n"
        f"⏳ На проверке: {pending}\n"
        f"✅ Принято: {accepted}\n"
        f"❌ Отклонено: {rejected}\n"
        f"⏱ Запланировано: {scheduled}\n"
        f"📢 Опубликовано: {published}"
    )


async def user_info(update, context):
    if not await admin_only(update, context):
        return

    if not context.args:
        await update.message.reply_text(
            "Использование: /userinfo TELEGRAM_ID"
        )
        return

    uid = context.args[0]
    profiles = context.application.bot_data.get("profiles", {})
    data = profiles.get(uid)

    if not data:
        await update.message.reply_text(
            "❌ Пользователь не найден.\n"
            "Он должен хотя бы раз написать боту."
        )
        return

    username = "@" + data["username"] if data["username"] else "Не указан"

    await update.message.reply_text(
        "👤 ИНФОРМАЦИЯ О ПОЛЬЗОВАТЕЛЕ\n\n"
        f"Имя: {data['name']}\n"
        f"Username: {username}\n"
        f"ID: {data['id']}\n\n"
        f"📅 Первый запуск: {data['first_seen']}\n"
        f"🕒 Последняя активность: {data['last_seen']}\n"
        f"📨 Обращений: {data['requests']}"
    )


# =====================================================
# КНОПКИ ПОЛЬЗОВАТЕЛЬСКОГО МЕНЮ
# =====================================================

async def menu_callback(update, context):
    query = update.callback_query

    if query.message.chat.type != "private":
        await query.answer()
        return

    await query.answer()

    actions = {
        "menu_send": (
            "Анонимное сообщение",
            "📨 Напиши сообщение для администрации."
        ),
        "menu_report_message": (
            "Жалоба на сообщение",
            "⚠️ Отправь ссылку или описание сообщения и причину жалобы."
        ),
        "menu_report_chat": (
            "Жалоба на чат",
            "🚫 Отправь ссылку на чат и причину жалобы."
        ),
        "menu_suggest": (
            "Предложение",
            "💡 Напиши свою идею или предложение."
        ),
    }

    data = query.data

    if data in actions:
        action, description = actions[data]
        context.user_data["action"] = action

        await query.message.reply_text(
            description + "\n\n❌ /cancel — отмена"
        )

    elif data == "menu_rules":
        await rules_from_menu(query)

    elif data == "menu_about":
        await query.message.reply_text(
            "ℹ️ «Тень Фастова»\n\n"
            "Бот для анонимных обращений.\n"
            "Все обращения проходят модерацию.",
            reply_markup=main_menu(),
        )

    elif data == "menu_status":
        configured = context.application.bot_data.get("admin_chat_id")

        await query.message.reply_text(
            "🟢 Бот работает.\n"
            + (
                "📡 Админская группа подключена."
                if configured else
                "⚠️ Админская группа не настроена."
            ),
            reply_markup=main_menu(),
        )


async def rules_from_menu(query):
    await query.message.reply_text(
        "📜 ПРАВИЛА\n\n"
        "1. Запрещены угрозы и травля.\n"
        "2. Не отправляй спам.\n"
        "3. Не злоупотребляй жалобами.\n"
        "4. Соблюдай правила Telegram.\n"
        "5. Администрация видит автора обращения.",
        reply_markup=main_menu(),
    )


# =====================================================
# ПРИЁМ ОБРАЩЕНИЙ
# =====================================================

async def receive_message(update, context):
    # В группах и каналах бот молчит
    if not is_private_chat(update):
        return

    user = update.effective_user

    if not user:
        return

    data = save_profile(user, context)
    action = context.user_data.get("action")

    if not action:
        await update.message.reply_text(
            "Используй /start для открытия меню.",
            reply_markup=main_menu(),
        )
        return

    admin_chat = context.application.bot_data.get("admin_chat_id")

    if not admin_chat:
        await update.message.reply_text(
            "❌ Админская группа ещё не настроена.",
            reply_markup=main_menu(),
        )
        return

    message = update.message.text

    if not message or len(message) > 3500:
        await update.message.reply_text(
            "❌ Текст должен содержать не более 3500 символов."
        )
        return

    request_id = uuid.uuid4().hex[:12]
    data["requests"] += 1

    request = {
        "user_id": user.id,
        "action": action,
        "text": message,
        "status": "pending",
        "created": now(),
    }

    get_requests(context)[request_id] = request

    username = "@" + user.username if user.username else "Не указан"

    admin_text = (
        "📩 НОВОЕ ОБРАЩЕНИЕ\n\n"
        f"👤 Имя: {user.full_name}\n"
        f"🔗 Username: {username}\n"
        f"🆔 Telegram ID: {user.id}\n"
        f"📅 Первый запуск бота: {data['first_seen']}\n\n"
        f"📌 Тип: {action}\n\n"
        f"📝 Сообщение:\n{message}\n\n"
        f"🆔 ID обращения: {request_id}"
    )

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ Принять", callback_data=f"accept:{request_id}"),
            InlineKeyboardButton("❌ Отклонить", callback_data=f"reject:{request_id}"),
        ]
    ])

    try:
        await context.bot.send_message(
            chat_id=admin_chat,
            text=admin_text,
            reply_markup=keyboard,
        )

        context.user_data.clear()

        await update.message.reply_text(
            "✅ Твоё обращение отправлено администрации!\n\n"
            "После проверки ты получишь уведомление.",
            reply_markup=main_menu(),
        )

    except Exception:
        logging.exception("Ошибка отправки обращения")

        get_requests(context).pop(request_id, None)
        data["requests"] = max(0, data["requests"] - 1)

        await update.message.reply_text(
            "❌ Ошибка отправки. Попробуй позже.",
            reply_markup=main_menu(),
        )


# =====================================================
# ПУБЛИКАЦИЯ В КАНАЛ
# =====================================================

async def publish_request(context, request_id):
    request = get_requests(context).get(request_id)

    if not request or request["status"] not in ("accepted", "scheduled"):
        return

    publication = (
        "📨 АНОНИМНОЕ СООБЩЕНИЕ\n\n"
        f"{request['text']}\n\n"
        "━━━━━━━━━━━━━━\n"
        "📨 Отправлено через бота «Тень Фастова»"
    )

    try:
        await context.bot.send_message(
            chat_id=PUBLIC_CHANNEL_ID,
            text=publication,
        )

        request["status"] = "published"
        request["published_at"] = now()

        admin_chat = context.application.bot_data.get("admin_chat_id")

        if admin_chat:
            await context.bot.send_message(
                admin_chat,
                f"📢 Обращение {request_id} опубликовано!"
            )

        try:
            await context.bot.send_message(
                request["user_id"],
                "📢 Твоё обращение опубликовано!"
            )
        except Exception:
            pass

    except Exception:
        logging.exception("Ошибка публикации")


# =====================================================
# ОБРАБОТКА РЕШЕНИЙ АДМИНИСТРАТОРОВ
# =====================================================

async def handle_decision(update, context):
    query = update.callback_query

    if not await is_admin(query.from_user.id, context):
        await query.answer(
            "⛔ Нет прав администратора.",
            show_alert=True,
        )
        return

    decision, request_id = query.data.split(":", 1)
    request = get_requests(context).get(request_id)

    if not request:
        await query.answer("Обращение не найдено.", show_alert=True)
        return

    if decision == "reject":
        if request["status"] != "pending":
            await query.answer("Уже обработано.", show_alert=True)
            return

        await query.answer()
        request["status"] = "rejected"

        try:
            await context.bot.send_message(
                request["user_id"],
                "❌ Твоё обращение отклонено администрацией."
            )
        except Exception:
            pass

        await query.edit_message_reply_markup(reply_markup=None)
        await query.message.reply_text("❌ Обращение отклонено.")
        return

    if decision == "accept":
        if request["status"] != "pending":
            await query.answer("Уже обработано.", show_alert=True)
            return

        await query.answer()
        request["status"] = "accepted"

        try:
            await context.bot.send_message(
                request["user_id"],
                "✅ Твоё обращение принято администрацией!"
            )
        except Exception:
            pass

        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton(
                "📢 Опубликовать сейчас",
                callback_data=f"publish:{request_id}"
            )],
            [InlineKeyboardButton(
                "⏱ Опубликовать через минуту",
                callback_data=f"later:{request_id}"
            )],
        ])

        await query.edit_message_reply_markup(reply_markup=None)

        await query.message.reply_text(
            "✅ ОБРАЩЕНИЕ ПРИНЯТО\n\n"
            "Выбери способ публикации:",
            reply_markup=keyboard,
        )
        return

    if decision == "publish":
        if request["status"] != "accepted":
            await query.answer("Уже обработано.", show_alert=True)
            return

        await query.answer()
        await query.edit_message_reply_markup(reply_markup=None)
        await publish_request(context, request_id)
        return

    if decision == "later":
        if request["status"] != "accepted":
            await query.answer("Уже обработано.", show_alert=True)
            return

        if context.job_queue is None:
            await query.answer(
                "Планировщик не установлен.",
                show_alert=True,
            )
            return

        await query.answer()
        request["status"] = "scheduled"

        context.job_queue.run_once(
            scheduled_publication,
            when=60,
            data=request_id,
            name=f"publish_{request_id}",
        )

        await query.edit_message_reply_markup(reply_markup=None)

        await query.message.reply_text(
            "⏱ Публикация запланирована через минуту!"
        )


async def scheduled_publication(context):
    request_id = context.job.data
    await publish_request(context, request_id)


# =====================================================
# ЗАПУСК
# =====================================================

def main():
    if not TOKEN or TOKEN == "ВСТАВЬ_СЮДА_ТОКЕН":
        raise RuntimeError("❌ Вставь настоящий BOT_TOKEN в начало файла!")

    persistence = PicklePersistence(filepath="bot_data.pkl")

    app = (
        Application.builder()
        .token(TOKEN)
        .persistence(persistence)
        .build()
    )

    commands = [
        ("start", start),
        ("help", help_command),
        ("cancel", cancel),
        ("id", my_id),
        ("rules", rules),
        ("about", about),
        ("setadmin", setadmin),
        ("admin_status", admin_status),
        ("stats", stats),
        ("userinfo", user_info),
    ]

    for name, function in commands:
        app.add_handler(CommandHandler(name, function))

    app.add_handler(
        CallbackQueryHandler(
            handle_decision,
            pattern=r"^(accept|reject|publish|later):"
        )
    )

    app.add_handler(
        CallbackQueryHandler(
            menu_callback,
            pattern=r"^menu_"
        )
    )

    app.add_handler(
        MessageHandler(
            filters.ChatType.PRIVATE & filters.TEXT & ~filters.COMMAND,
            receive_message,
        )
    )

    print("🤖 Тень Фастова запущен!")
    app.run_polling()


if __name__ == "__main__":
    main()
