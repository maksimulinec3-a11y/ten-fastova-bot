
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

# ==========================================
# НАСТРОЙКИ
# ==========================================

TOKEN = "9174878200:AAG8lB7X0wqNQBzC4ORHWr_BRHaAL_9N4nM"

OWNER_ID = 8987344203
OWNER_USERNAME = "Msktvn3437"

PUBLIC_CHANNEL_ID = "@antishepotomFastiv"
BOT_NAME = "Тень Фастова"

logging.basicConfig(
    format="%(asctime)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

# ==========================================
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# ==========================================

def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def is_private(update):
    return (
        update.effective_chat is not None
        and update.effective_chat.type == "private"
    )


def get_requests(context):
    return context.application.bot_data.setdefault("requests", {})


def get_profiles(context):
    return context.application.bot_data.setdefault("profiles", {})


def get_channel(context):
    return context.application.bot_data.get(
        "public_channel_id", PUBLIC_CHANNEL_ID
    )


def is_owner(user):
    if not user:
        return False
    return user.id == OWNER_ID or (
        user.username and user.username.lower() == OWNER_USERNAME.lower()
    )


def status_info(status):
    return {
        "pending": "🟡 На проверке",
        "accepted": "🟢 Принято",
        "rejected": "🔴 Отклонено",
        "scheduled": "⏱ Запланировано",
        "published": "📢 Опубликовано",
    }.get(status, "❔ Неизвестно")


def main_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📨 Отправить сообщение", callback_data="menu_send")],
        [
            InlineKeyboardButton("⚠️ Жалоба на сообщение", callback_data="menu_report_message"),
            InlineKeyboardButton("🚫 Жалоба на чат", callback_data="menu_report_chat"),
        ],
        [InlineKeyboardButton("💡 Предложить идею", callback_data="menu_suggest")],
        [InlineKeyboardButton("📂 Мои обращения", callback_data="menu_my_requests")],
        [
            InlineKeyboardButton("📜 Правила", callback_data="menu_rules"),
            InlineKeyboardButton("ℹ️ О боте", callback_data="menu_about"),
        ],
        [InlineKeyboardButton("📊 Статус бота", callback_data="menu_status")],
    ])


def save_profile(user, context):
    profiles = get_profiles(context)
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


async def is_admin(user_id, context):
    if user_id == OWNER_ID:
        return True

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

    if not user or not (
        is_owner(user) or await is_admin(user.id, context)
    ):
        if update.effective_message:
            await update.effective_message.reply_text(
                "⛔ Команда доступна только администрации."
            )
        return False

    return True


async def owner_only(update, context):
    if not is_owner(update.effective_user):
        if update.effective_message:
            await update.effective_message.reply_text(
                "⛔ Команда доступна только владельцу."
            )
        return False
    return True


# ==========================================
# ПОЛЬЗОВАТЕЛЬСКИЕ КОМАНДЫ
# ==========================================

async def start(update, context):
    if not is_private(update):
        return

    user = update.effective_user
    save_profile(user, context)

    if context.application.bot_data.get("maintenance") and not is_owner(user):
        await update.message.reply_text("🛠 Бот временно на техническом обслуживании.")
        return

    await update.message.reply_text(
        f"👋 Добро пожаловать в «{BOT_NAME}»!\n\n"
        "Здесь можно отправить анонимное сообщение, пожаловаться "
        "или предложить идею.\n\n"
        "🔐 Публикации выходят без имени автора.\n"
        "📂 Статус обращений доступен в личном кабинете.\n\n"
        "👇 Выбери действие:",
        reply_markup=main_menu(),
    )


async def my_id(update, context):
    if is_private(update):
        await update.message.reply_text(
            f"🆔 Твой Telegram ID: {update.effective_user.id}"
        )


async def help_command(update, context):
    if is_private(update):
        await update.message.reply_text(
            "📚 КОМАНДЫ\n\n"
            "/start — меню\n"
            "/id — мой ID\n"
            "/help — помощь\n"
            "/my_requests — мои обращения\n"
            "/cancel — отменить действие\n\n"
            "Команды администрации:\n"
            "/stats, /pending, /admin_status, /userinfo ID\n\n"
            "Команды владельца:\n"
            "/ownerstats, /maintenance on/off, /setchannel @channel",
            reply_markup=main_menu(),
        )


async def cancel(update, context):
    if not is_private(update):
        return

    context.user_data.clear()
    await update.message.reply_text(
        "❌ Действие отменено.",
        reply_markup=main_menu(),
    )


async def rules(update, context):
    if is_private(update):
        await update.message.reply_text(
            "📜 ПРАВИЛА\n\n"
            "1. Запрещены угрозы и травля.\n"
            "2. Не отправляй спам.\n"
            "3. Не злоупотребляй жалобами.\n"
            "4. Соблюдай правила Telegram.\n"
            "5. Администрация видит автора обращения."
        )


async def about(update, context):
    if is_private(update):
        await update.message.reply_text(
            f"ℹ️ «{BOT_NAME}»\n\n"
            "Анонимная платформа для обращений жителей.\n"
            "📨 Сообщения\n⚠️ Жалобы\n💡 Предложения\n📂 История обращений"
        )


# ==========================================
# ИСТОРИЯ ОБРАЩЕНИЙ
# ==========================================

async def show_my_requests(update, context):
    user = update.effective_user
    requests = get_requests(context)

    own = [
        (rid, req) for rid, req in requests.items()
        if req.get("user_id") == user.id
    ]
    own.sort(key=lambda x: x[1].get("created", ""), reverse=True)

    if not own:
        await update.effective_message.reply_text(
            "📂 У тебя пока нет обращений.",
            reply_markup=main_menu(),
        )
        return

    keyboard = []

    for rid, req in own[:10]:
        preview = req.get("text", "").replace("\n", " ")
        label = f"{status_info(req['status'])} · {preview[:25]}"
        keyboard.append([
            InlineKeyboardButton(label[:60], callback_data=f"myreq:{rid}")
        ])

    keyboard.append([
        InlineKeyboardButton("⬅️ Главное меню", callback_data="menu_home")
    ])

    await update.effective_message.reply_text(
        f"📂 МОИ ОБРАЩЕНИЯ\n\nВсего: {len(own)}\nВыбери обращение:",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


async def my_requests_command(update, context):
    if is_private(update):
        await show_my_requests(update, context)


async def show_request_details(query, context, rid):
    req = get_requests(context).get(rid)

    if not req or req.get("user_id") != query.from_user.id:
        await query.answer("Обращение не найдено.", show_alert=True)
        return

    text = (
        f"📄 ОБРАЩЕНИЕ {rid}\n\n"
        f"📌 Тип: {req['action']}\n"
        f"📊 Статус: {status_info(req['status'])}\n"
        f"🕒 Дата: {req['created']}\n\n"
        f"📝 Текст:\n{req['text']}"
    )

    if req.get("published_at"):
        text += f"\n\n📢 Опубликовано: {req['published_at']}"

    await query.message.reply_text(
        text,
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("🔄 Обновить", callback_data=f"myreq:{rid}")],
            [InlineKeyboardButton("⬅️ К списку", callback_data="menu_my_requests")],
        ]),
    )


# ==========================================
# ПОДКЛЮЧЕНИЕ АДМИНСКОЙ ГРУППЫ
# ==========================================

async def setadmin(update, context):
    chat = update.effective_chat
    user = update.effective_user

    if not chat or chat.type not in ("group", "supergroup"):
        await update.effective_message.reply_text(
            "Используй /setadmin внутри админской группы."
        )
        return

    member = await context.bot.get_chat_member(chat.id, user.id)
    if member.status not in ("administrator", "creator"):
        await update.effective_message.reply_text("⛔ Ты не администратор группы.")
        return

    bot_member = await context.bot.get_chat_member(chat.id, context.bot.id)
    if bot_member.status not in ("administrator", "creator"):
        await update.effective_message.reply_text(
            "❌ Сначала сделай бота администратором группы."
        )
        return

    context.application.bot_data["admin_chat_id"] = chat.id
    await update.effective_message.reply_text("🛡 Админская группа подключена!")


# ==========================================
# ПРИЁМ ОБРАЩЕНИЙ
# ==========================================

async def receive_message(update, context):
    if not is_private(update):
        return

    user = update.effective_user

    if context.application.bot_data.get("maintenance") and not is_owner(user):
        await update.message.reply_text("🛠 Бот временно на обслуживании.")
        return

    action = context.user_data.get("action")

    if not action:
        await update.message.reply_text(
            "Используй /start, чтобы открыть меню.",
            reply_markup=main_menu(),
        )
        return

    message = update.message.text

    if not message or len(message) > 3500:
        await update.message.reply_text("❌ Максимум 3500 символов.")
        return

    admin_chat = context.application.bot_data.get("admin_chat_id")
    if not admin_chat:
        await update.message.reply_text("❌ Админская группа не подключена.")
        return

    data = save_profile(user, context)
    rid = uuid.uuid4().hex[:12]

    req = {
        "user_id": user.id,
        "action": action,
        "text": message,
        "status": "pending",
        "created": now(),
    }
    get_requests(context)[rid] = req

    username = f"@{user.username}" if user.username else "Не указан"

    admin_text = (
        "📩 НОВОЕ ОБРАЩЕНИЕ\n\n"
        f"👤 Имя: {user.full_name}\n"
        f"🔗 Username: {username}\n"
        f"🆔 ID: {user.id}\n"
        f"📌 Тип: {action}\n\n"
        f"📝 Сообщение:\n{message}\n\n"
        f"🆔 Номер: {rid}"
    )

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ Принять", callback_data=f"accept:{rid}"),
            InlineKeyboardButton("❌ Отклонить", callback_data=f"reject:{rid}"),
        ]
    ])

    try:
        await context.bot.send_message(
            admin_chat, admin_text, reply_markup=keyboard
        )
        data["requests"] += 1
        context.user_data.clear()
        await update.message.reply_text(
            f"✅ Обращение отправлено!\nНомер: {rid}",
            reply_markup=main_menu(),
        )
    except Exception:
        logging.exception("Ошибка отправки обращения")
        get_requests(context).pop(rid, None)
        await update.message.reply_text("❌ Ошибка отправки. Попробуй позже.")


# ==========================================
# ПУБЛИКАЦИЯ
# ==========================================

async def publish_request(context, rid):
    req = get_requests(context).get(rid)

    if not req or req["status"] not in ("accepted", "scheduled"):
        return

    publication = (
        "📨 АНОНИМНОЕ СООБЩЕНИЕ\n\n"
        f"{req['text']}\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "📨 Через бота «Тень Фастова»"
    )

    try:
        await context.bot.send_message(
            chat_id=get_channel(context),
            text=publication,
        )
        req["status"] = "published"
        req["published_at"] = now()

        await context.bot.send_message(
            req["user_id"],
            "📢 Твоё обращение опубликовано!"
        )
    except Exception:
        logging.exception("Ошибка публикации")


async def scheduled_publication(context):
    await publish_request(context, context.job.data)


# ==========================================
# РЕШЕНИЯ АДМИНИСТРАЦИИ
# ==========================================

async def handle_decision(update, context):
    query = update.callback_query
    admin_chat = context.application.bot_data.get("admin_chat_id")

    if not query.message or query.message.chat.id != admin_chat:
        await query.answer("Не та группа.", show_alert=True)
        return

    if not (
        is_owner(query.from_user)
        or await is_admin(query.from_user.id, context)
    ):
        await query.answer("Нет прав.", show_alert=True)
        return

    decision, rid = query.data.split(":", 1)
    req = get_requests(context).get(rid)

    if not req:
        await query.answer("Обращение не найдено.", show_alert=True)
        return

    if decision == "reject":
        if req["status"] != "pending":
            await query.answer("Уже обработано.")
            return

        req["status"] = "rejected"
        await query.answer("Отклонено.")
        await query.edit_message_reply_markup(reply_markup=None)

        try:
            await context.bot.send_message(
                req["user_id"], "🔴 Твоё обращение отклонено."
            )
        except Exception:
            pass

        return

    if decision == "accept":
        if req["status"] != "pending":
            await query.answer("Уже обработано.")
            return

        req["status"] = "accepted"
        await query.answer("Принято.")
        await query.edit_message_reply_markup(reply_markup=None)

        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("📢 Опубликовать сейчас", callback_data=f"publish:{rid}")],
            [InlineKeyboardButton("⏱ Через минуту", callback_data=f"later:{rid}")],
        ])

        await query.message.reply_text(
            f"🟢 Обращение {rid} принято. Выбери публикацию:",
            reply_markup=keyboard,
        )
        return

    if decision == "publish":
        if req["status"] != "accepted":
            await query.answer("Уже обработано.")
            return

        await query.answer("Публикую...")
        await publish_request(context, rid)
        await query.edit_message_reply_markup(reply_markup=None)
        return

    if decision == "later":
        if req["status"] != "accepted":
            await query.answer("Уже обработано.")
            return

        if not context.job_queue:
            await query.answer("Планировщик не установлен.", show_alert=True)
            return

        req["status"] = "scheduled"
        context.job_queue.run_once(
            scheduled_publication, 60, data=rid
        )
        await query.answer("Запланировано через минуту.")
        await query.edit_message_reply_markup(reply_markup=None)


# ==========================================
# МЕНЮ
# ==========================================

async def menu_callback(update, context):
    query = update.callback_query
    await query.answer()

    if not query.message or query.message.chat.type != "private":
        return

    if context.application.bot_data.get("maintenance") and not is_owner(query.from_user):
        await query.message.reply_text("🛠 Техническое обслуживание.")
        return

    data = query.data

    actions = {
        "menu_send": ("📨 Анонимное сообщение", "Анонимное сообщение"),
        "menu_report_message": ("⚠️ Жалоба на сообщение", "Жалоба на сообщение"),
        "menu_report_chat": ("🚫 Жалоба на чат", "Жалоба на чат"),
        "menu_suggest": ("💡 Предложение", "Предложение"),
    }

    if data in actions:
        title, action = actions[data]
        context.user_data["action"] = action
        await query.message.reply_text(
            f"{title}\n\nНапиши текст одним сообщением.\nДля отмены: /cancel"
        )

    elif data == "menu_rules":
        await rules_from_menu(query)

    elif data == "menu_about":
        await query.message.reply_text(
            f"ℹ️ {BOT_NAME}\nАнонимная платформа для обращений.",
            reply_markup=main_menu(),
        )

    elif data == "menu_status":
        await query.message.reply_text(
            "📊 Бот запущен.\n"
            + (
                "🛡 Админская группа подключена."
                if context.application.bot_data.get("admin_chat_id")
                else "🟡 Админская группа не подключена."
            ),
            reply_markup=main_menu(),
        )

    elif data == "menu_my_requests":
        await show_my_requests(update, context)

    elif data == "menu_home":
        await query.message.reply_text(
            "🏠 Главное меню:",
            reply_markup=main_menu(),
        )


async def rules_from_menu(query):
    await query.message.reply_text(
        "📜 ПРАВИЛА\n\n"
        "1. Запрещены угрозы и травля.\n"
        "2. Не отправляй спам.\n"
        "3. Не злоупотребляй жалобами.\n"
        "4. Администрация видит автора обращения.",
        reply_markup=main_menu(),
    )


async def personal_request_callback(update, context):
    query = update.callback_query
    await query.answer()

    if not query.message or query.message.chat.type != "private":
        return

    rid = query.data.split(":", 1)[1]
    await show_request_details(query, context, rid)


# ==========================================
# АДМИНСКИЕ КОМАНДЫ
# ==========================================

async def admin_status(update, context):
    if not await admin_only(update, context):
        return

    chat_id = context.application.bot_data.get("admin_chat_id")
    await update.effective_message.reply_text(
        f"🛡 Админская группа: {chat_id or 'Не подключена'}\n"
        f"📢 Канал: {get_channel(context)}"
    )


async def stats(update, context):
    if not await admin_only(update, context):
        return

    reqs = get_requests(context)
    await update.effective_message.reply_text(
        f"📊 Всего обращений: {len(reqs)}\n"
        f"🟡 На проверке: {sum(r['status']=='pending' for r in reqs.values())}\n"
        f"🟢 Принято: {sum(r['status']=='accepted' for r in reqs.values())}\n"
        f"🔴 Отклонено: {sum(r['status']=='rejected' for r in reqs.values())}\n"
        f"📢 Опубликовано: {sum(r['status']=='published' for r in reqs.values())}\n"
        f"⏱ Запланировано: {sum(r['status']=='scheduled' for r in reqs.values())}"
    )


async def pending(update, context):
    if not await admin_only(update, context):
        return

    items = [
        (rid, req) for rid, req in get_requests(context).items()
        if req["status"] == "pending"
    ]

    if not items:
        await update.effective_message.reply_text("✅ Нет обращений на проверке.")
        return

    lines = ["🟡 ОБРАЩЕНИЯ НА ПРОВЕРКЕ\n"]
    for rid, req in items[:15]:
        lines.append(f"ID: {rid}\nТип: {req['action']}\nТекст: {req['text'][:100]}\n")

    await update.effective_message.reply_text("\n".join(lines))


async def user_info(update, context):
    if not await admin_only(update, context):
        return

    if not context.args:
        await update.effective_message.reply_text("Использование: /userinfo ID")
        return

    data = get_profiles(context).get(context.args[0])
    if not data:
        await update.effective_message.reply_text("Пользователь не найден.")
        return

    await update.effective_message.reply_text(
        f"👤 {data['name']}\n"
        f"ID: {data['id']}\n"
        f"Username: @{data['username'] or 'не указан'}\n"
        f"Обращений: {data['requests']}"
    )


# ==========================================
# КОМАНДЫ ВЛАДЕЛЬЦА
# ==========================================

async def owner_stats(update, context):
    if not await owner_only(update, context):
        return

    await update.effective_message.reply_text(
        f"👑 Пользователей: {len(get_profiles(context))}\n"
        f"📨 Обращений: {len(get_requests(context))}\n"
        f"📢 Канал: {get_channel(context)}"
    )


async def maintenance(update, context):
    if not await owner_only(update, context):
        return

    if not context.args or context.args[0].lower() not in ("on", "off"):
        await update.effective_message.reply_text(
            "/maintenance on или /maintenance off"
        )
        return

    enabled = context.args[0].lower() == "on"
    context.application.bot_data["maintenance"] = enabled

    await update.effective_message.reply_text(
        "🛠 Техработы включены." if enabled else "✅ Техработы выключены."
    )


async def setchannel(update, context):
    if not await owner_only(update, context):
        return

    if not context.args:
        await update.effective_message.reply_text("/setchannel @channel")
        return

    channel = context.args[0]

    try:
        chat = await context.bot.get_chat(channel)
        member = await context.bot.get_chat_member(chat.id, context.bot.id)

        if chat.type != "channel" or member.status not in ("administrator", "creator"):
            await update.effective_message.reply_text(
                "❌ Проверь канал и права администратора бота."
            )
            return

        if not getattr(member, "can_post_messages", False):
            await update.effective_message.reply_text(
                "❌ Нет права публикации сообщений."
            )
            return

        context.application.bot_data["public_channel_id"] = chat.id
        await update.effective_message.reply_text(
            f"✅ Канал изменён: {chat.title}"
        )

    except Exception:
        logging.exception("Ошибка смены канала")
        await update.effective_message.reply_text("❌ Не удалось подключить канал.")


# ==========================================
# ОБРАБОТКА ОШИБОК
# ==========================================

async def error_handler(update, context):
    logging.error("Ошибка обработки обновления", exc_info=context.error)


# ==========================================
# ЗАПУСК
# ==========================================

def main():
    if not TOKEN or TOKEN == "ВСТАВЬ_НОВЫЙ_ТОКЕН":
        raise RuntimeError("Вставь новый токен в TOKEN!")

    persistence = PicklePersistence(filepath="bot_data.pkl")

    app = (
        Application.builder()
        .token(TOKEN)
        .persistence(persistence)
        .build()
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("id", my_id))
    app.add_handler(CommandHandler("cancel", cancel))
    app.add_handler(CommandHandler("rules", rules))
    app.add_handler(CommandHandler("about", about))
    app.add_handler(CommandHandler("my_requests", my_requests_command))

    app.add_handler(CommandHandler("setadmin", setadmin))
    app.add_handler(CommandHandler("admin_status", admin_status))
    app.add_handler(CommandHandler("stats", stats))
    app.add_handler(CommandHandler("pending", pending))
    app.add_handler(CommandHandler("userinfo", user_info))

    app.add_handler(CommandHandler("ownerstats", owner_stats))
    app.add_handler(CommandHandler("maintenance", maintenance))
    app.add_handler(CommandHandler("setchannel", setchannel))

    app.add_handler(
        CallbackQueryHandler(
            handle_decision,
            pattern=r"^(accept|reject|publish|later):",
        )
    )
    app.add_handler(
        CallbackQueryHandler(
            personal_request_callback,
            pattern=r"^myreq:"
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

    app.add_error_handler(error_handler)

    print(f"🤖 {BOT_NAME} запущен!")
    app.run_polling()


if __name__ == "__main__":
    main()
