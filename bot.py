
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
# НАСТРОЙКИ — ЗАПОЛНИ ЭТИ ПОЛЯ
# =====================================================

TOKEN = "9174878200:AAGNI7Shurf0nrX-PDimy_PfZNt1JrI1TLs"
OWNER_ID = 123456789  # ЗАМЕНИ НА СВОЙ TELEGRAM ID

PUBLIC_CHANNEL_ID = "@antishepotomFastiv"

BOT_NAME = "Тень Фастова"

logging.basicConfig(
    format="%(asctime)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

# =====================================================
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# =====================================================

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
        "public_channel_id",
        PUBLIC_CHANNEL_ID,
    )


def is_owner(user):
    return user is not None and user.id == OWNER_ID


def status_info(status):
    statuses = {
        "pending": "🟡 На проверке",
        "accepted": "🟢 Принято, ожидает публикации",
        "rejected": "🔴 Отклонено",
        "scheduled": "⏱ Запланировано",
        "published": "📢 Опубликовано",
    }
    return statuses.get(status, "❔ Неизвестный статус")


def main_menu():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "📨 Отправить сообщение",
                callback_data="menu_send",
            )
        ],
        [
            InlineKeyboardButton(
                "⚠️ Жалоба на сообщение",
                callback_data="menu_report_message",
            ),
            InlineKeyboardButton(
                "🚫 Жалоба на чат",
                callback_data="menu_report_chat",
            ),
        ],
        [
            InlineKeyboardButton(
                "💡 Предложить идею",
                callback_data="menu_suggest",
            )
        ],
        [
            InlineKeyboardButton(
                "📂 Мои обращения",
                callback_data="menu_my_requests",
            )
        ],
        [
            InlineKeyboardButton(
                "📜 Правила",
                callback_data="menu_rules",
            ),
            InlineKeyboardButton(
                "ℹ️ О боте",
                callback_data="menu_about",
            ),
        ],
        [
            InlineKeyboardButton(
                "📊 Статус бота",
                callback_data="menu_status",
            )
        ],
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


# =====================================================
# ПРОВЕРКА АДМИНИСТРАТОРОВ
# =====================================================

async def is_admin(user_id, context):
    if user_id == OWNER_ID:
        return True

    admin_chat = context.application.bot_data.get("admin_chat_id")

    if not admin_chat:
        return False

    try:
        member = await context.bot.get_chat_member(
            admin_chat,
            user_id,
        )
        return member.status in ("administrator", "creator")
    except Exception:
        return False


async def admin_only(update, context):
    user = update.effective_user

    if not user or not await is_admin(user.id, context):
        if update.message and is_private(update):
            await update.message.reply_text(
                "⛔ Эта команда доступна только администрации."
            )
        return False

    return True


async def owner_only(update, context):
    if not is_owner(update.effective_user):
        if update.message and is_private(update):
            await update.message.reply_text(
                "⛔ Эта команда доступна только владельцу бота."
            )
        return False

    return True


# =====================================================
# ПОЛЬЗОВАТЕЛЬСКИЕ КОМАНДЫ
# =====================================================

async def start(update, context):
    if not is_private(update):
        return

    user = update.effective_user
    save_profile(user, context)

    if context.application.bot_data.get("maintenance") and not is_owner(user):
        await update.message.reply_text(
            "🛠 Сейчас проводятся технические работы.\n"
            "Попробуй воспользоваться ботом немного позже."
        )
        return

    context.user_data.clear()

    await update.message.reply_text(
        f"👋 Добро пожаловать в «{BOT_NAME}»!\n\n"
        "Здесь ты можешь анонимно отправить сообщение, "
        "пожаловаться или предложить свою идею.\n\n"
        "🔐 Твои публикации выходят без имени автора.\n"
        "📂 В разделе «Мои обращения» можно следить за их статусом.\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "👇 ВЫБЕРИ НУЖНОЕ ДЕЙСТВИЕ:",
        reply_markup=main_menu(),
    )


async def help_command(update, context):
    if not is_private(update):
        return

    await update.message.reply_text(
        "📚 СПРАВОЧНЫЙ ЦЕНТР\n\n"
        "👤 КОМАНДЫ ПОЛЬЗОВАТЕЛЯ\n"
        "/start — главное меню\n"
        "/help — помощь\n"
        "/id — твой Telegram ID\n"
        "/my_requests — история обращений\n"
        "/rules — правила\n"
        "/about — о боте\n"
        "/cancel — отменить действие\n\n"
        "🛡 КОМАНДЫ АДМИНИСТРАЦИИ\n"
        "/stats — статистика\n"
        "/pending — обращения на проверке\n"
        "/userinfo ID — информация о пользователе\n"
        "/admin_status — состояние группы\n\n"
        "🔑 КОМАНДЫ ВЛАДЕЛЬЦА\n"
        "/ownerstats — расширенная статистика\n"
        "/maintenance on/off — техобслуживание\n"
        "/setchannel @channel — сменить канал",
        reply_markup=main_menu(),
    )


async def my_id(update, context):
    if not is_private(update):
        return

    await update.message.reply_text(
        f"🆔 Твой Telegram ID:\n{update.effective_user.id}"
    )


async def cancel(update, context):
    if not is_private(update):
        return

    context.user_data.clear()

    await update.message.reply_text(
        "❌ Действие отменено.\n\n"
        "Ты вернулся в главное меню.",
        reply_markup=main_menu(),
    )


async def rules(update, context):
    if not is_private(update):
        return

    await update.message.reply_text(
        "📜 ПРАВИЛА БОТА\n\n"
        "1. Запрещены угрозы и травля.\n"
        "2. Запрещён незаконный контент.\n"
        "3. Не отправляй спам.\n"
        "4. Не злоупотребляй жалобами.\n"
        "5. Администрация может отклонить обращение.\n"
        "6. При публикации имя автора не указывается.\n\n"
        "⚠️ Важно: администрация видит данные отправителя.",
        reply_markup=main_menu(),
    )


async def about(update, context):
    if not is_private(update):
        return

    await update.message.reply_text(
        f"ℹ️ О ПРОЕКТЕ «{BOT_NAME}»\n\n"
        "Анонимная платформа для обращений жителей.\n\n"
        "📨 Сообщения и предложения\n"
        "⚠️ Жалобы на сообщения и чаты\n"
        "🔐 Анонимная публикация\n"
        "📂 Личная история обращений\n"
        "🛡 Проверка администрацией\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Спасибо, что пользуешься ботом!",
        reply_markup=main_menu(),
    )


# =====================================================
# ИСТОРИЯ ОБРАЩЕНИЙ ПОЛЬЗОВАТЕЛЯ
# =====================================================

async def show_my_requests(update, context):
    user = update.effective_user
    requests = get_requests(context)

    own_requests = [
        (rid, req)
        for rid, req in requests.items()
        if req.get("user_id") == user.id
    ]

    own_requests.sort(
        key=lambda item: item[1].get("created", ""),
        reverse=True,
    )

    if not own_requests:
        text = (
            "📂 МОИ ОБРАЩЕНИЯ\n\n"
            "Пока ты ещё ничего не отправлял.\n\n"
            "Когда отправишь сообщение, здесь появится "
            "его статус и история."
        )

        await update.effective_message.reply_text(
            text,
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton(
                    "📨 Создать обращение",
                    callback_data="menu_send",
                )],
                [InlineKeyboardButton(
                    "⬅️ Главное меню",
                    callback_data="menu_home",
                )],
            ]),
        )
        return

    keyboard = []

    for rid, req in own_requests[:10]:
        preview = req.get("text", "").replace("\n", " ")
        if len(preview) > 28:
            preview = preview[:28] + "..."

        label = f"{status_info(req['status'])} · {preview}"

        keyboard.append([
            InlineKeyboardButton(
                label[:60],
                callback_data=f"myreq:{rid}",
            )
        ])

    keyboard.append([
        InlineKeyboardButton(
            "⬅️ Главное меню",
            callback_data="menu_home",
        )
    ])

    await update.effective_message.reply_text(
        "📂 МОИ ОБРАЩЕНИЯ\n\n"
        f"Всего отправлено: {len(own_requests)}\n\n"
        "Выбери обращение, чтобы прочитать его полностью "
        "и посмотреть статус.\n\n"
        "Показаны последние 10 обращений:",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


async def my_requests_command(update, context):
    if not is_private(update):
        return

    await show_my_requests(update, context)


async def show_request_details(query, context, request_id):
    request = get_requests(context).get(request_id)

    if not request or request.get("user_id") != query.from_user.id:
        await query.answer(
            "Обращение не найдено.",
            show_alert=True,
        )
        return

    created = request.get("created", "Неизвестно")

    text = (
        "📄 КАРТОЧКА ОБРАЩЕНИЯ\n\n"
        f"🆔 Номер: {request_id}\n"
        f"📌 Тип: {request['action']}\n"
        f"📊 Статус: {status_info(request['status'])}\n"
        f"🕒 Дата: {created}\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "📝 ТВОЙ ТЕКСТ:\n\n"
        f"{request['text']}\n\n"
        "━━━━━━━━━━━━━━━━━━"
    )

    if request.get("published_at"):
        text += f"\n📢 Опубликовано: {request['published_at']}"

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "🔄 Обновить статус",
                callback_data=f"myreq:{request_id}",
            )
        ],
        [
            InlineKeyboardButton(
                "⬅️ К списку обращений",
                callback_data="menu_my_requests",
            )
        ],
    ])

    await query.message.reply_text(
        text,
        reply_markup=keyboard,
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
                "❌ Используй /setadmin внутри админской группы."
            )
        return

    member = await context.bot.get_chat_member(chat.id, user.id)

    if member.status not in ("administrator", "creator"):
        await update.message.reply_text(
            "⛔ Только администратор группы может подключить её."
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
        "🛡 АДМИНСКАЯ ГРУППА ПОДКЛЮЧЕНА!\n\n"
        f"🆔 ID группы: {chat.id}\n"
        "📡 Бот готов принимать обращения."
    )


# =====================================================
# АДМИНСКИЕ КОМАНДЫ
# =====================================================

async def admin_status(update, context):
    if not await admin_only(update, context):
        return

    chat_id = context.application.bot_data.get("admin_chat_id")

    if chat_id:
        text = (
            "🟢 АДМИНСКАЯ ГРУППА ПОДКЛЮЧЕНА\n\n"
            f"🆔 ID: {chat_id}\n"
            f"📢 Канал: {get_channel(context)}"
        )
    else:
        text = "🔴 Админская группа ещё не настроена."

    await update.effective_message.reply_text(text)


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

    await update.effective_message.reply_text(
        "📊 СТАТИСТИКА ОБРАЩЕНИЙ\n\n"
        f"📨 Всего: {total}\n"
        f"🟡 На проверке: {pending}\n"
        f"🟢 Принято: {accepted}\n"
        f"🔴 Отклонено: {rejected}\n"
        f"⏱ Запланировано: {scheduled}\n"
        f"📢 Опубликовано: {published}"
    )


async def pending(update, context):
    if not await admin_only(update, context):
        return

    requests = get_requests(context)

    items = [
        (rid, req)
        for rid, req in requests.items()
        if req["status"] == "pending"
    ]

    if not items:
        await update.effective_message.reply_text(
            "✅ Сейчас нет обращений, ожидающих проверки."
        )
        return

    items.sort(
        key=lambda item: item[1].get("created", ""),
        reverse=True,
    )

    lines = ["🟡 ОБРАЩЕНИЯ НА ПРОВЕРКЕ\n"]

    for rid, req in items[:15]:
        preview = req["text"].replace("\n", " ")
        if len(preview) > 55:
            preview = preview[:55] + "..."

        lines.append(
            f"🆔 {rid}\n"
            f"📌 {req['action']}\n"
            f"📝 {preview}\n"
        )

    lines.append(
        f"\nПоказано: {min(len(items), 15)} из {len(items)}"
    )

    await update.effective_message.reply_text("\n".join(lines))


async def user_info(update, context):
    if not await admin_only(update, context):
        return

    if not context.args:
        await update.effective_message.reply_text(
            "Использование:\n/userinfo TELEGRAM_ID"
        )
        return

    uid = context.args[0]
    data = get_profiles(context).get(uid)

    if not data:
        await update.effective_message.reply_text(
            "❌ Пользователь не найден.\n"
            "Он должен хотя бы раз написать боту."
        )
        return

    username = (
        "@" + data["username"]
        if data.get("username")
        else "Не указан"
    )

    await update.effective_message.reply_text(
        "👤 ИНФОРМАЦИЯ О ПОЛЬЗОВАТЕЛЕ\n\n"
        f"Имя: {data['name']}\n"
        f"Username: {username}\n"
        f"ID: {data['id']}\n\n"
        f"📅 Первый запуск: {data['first_seen']}\n"
        f"🕒 Последняя активность: {data['last_seen']}\n"
        f"📨 Обращений: {data['requests']}"
    )


# =====================================================
# КОМАНДЫ ВЛАДЕЛЬЦА
# =====================================================

async def owner_stats(update, context):
    if not await owner_only(update, context):
        return

    requests = get_requests(context)
    profiles = get_profiles(context)

    total_users = len(profiles)
    total_requests = len(requests)

    pending_count = sum(
        r["status"] == "pending"
        for r in requests.values()
    )

    published_count = sum(
        r["status"] == "published"
        for r in requests.values()
    )

    rejected_count = sum(
        r["status"] == "rejected"
        for r in requests.values()
    )

    await update.effective_message.reply_text(
        "👑 ПАНЕЛЬ ВЛАДЕЛЬЦА\n\n"
        f"👥 Пользователей: {total_users}\n"
        f"📨 Всего обращений: {total_requests}\n"
        f"🟡 Ожидают проверки: {pending_count}\n"
        f"📢 Опубликовано: {published_count}\n"
        f"🔴 Отклонено: {rejected_count}\n\n"
        f"🛠 Техработы: "
        f"{'ВКЛЮЧЕНЫ' if context.application.bot_data.get('maintenance') else 'ВЫКЛЮЧЕНЫ'}\n"
        f"📡 Канал: {get_channel(context)}\n"
        f"🛡 Админская группа: "
        f"{context.application.bot_data.get('admin_chat_id', 'Не подключена')}"
    )


async def maintenance(update, context):
    if not await owner_only(update, context):
        return

    if not context.args or context.args[0].lower() not in ("on", "off"):
        await update.effective_message.reply_text(
            "Использование:\n"
            "/maintenance on — включить техработы\n"
            "/maintenance off — выключить техработы"
        )
        return

    enabled = context.args[0].lower() == "on"

    context.application.bot_data["maintenance"] = enabled

    if enabled:
        await update.effective_message.reply_text(
            "🛠 ТЕХНИЧЕСКИЕ РАБОТЫ ВКЛЮЧЕНЫ.\n"
            "Обычные пользователи временно не смогут отправлять обращения."
        )
    else:
        await update.effective_message.reply_text(
            "✅ ТЕХНИЧЕСКИЕ РАБОТЫ ВЫКЛЮЧЕНЫ.\n"
            "Бот снова доступен пользователям."
        )


async def setchannel(update, context):
    if not await owner_only(update, context):
        return

    if not context.args:
        await update.effective_message.reply_text(
            "Укажи канал:\n/setchannel @название"
        )
        return

    channel = context.args[0]

    try:
        chat = await context.bot.get_chat(channel)

        if chat.type != "channel":
            await update.effective_message.reply_text(
                "❌ Это не канал Telegram."
            )
            return

        member = await context.bot.get_chat_member(
            chat.id,
            context.bot.id,
        )

        if member.status not in ("administrator", "creator"):
            await update.effective_message.reply_text(
                "❌ Сначала добавь бота в канал "
                "и выдай ему право публиковать сообщения."
            )
            return

        if not getattr(member, "can_post_messages", False):
            await update.effective_message.reply_text(
                "❌ У бота нет права публиковать сообщения."
            )
            return

        context.application.bot_data["public_channel_id"] = chat.id

        await update.effective_message.reply_text(
            "✅ КАНАЛ УСПЕШНО ИЗМЕНЁН!\n\n"
            f"📢 Новый канал: {chat.title}\n"
            f"🆔 ID: {chat.id}"
        )

    except Exception:
        logging.exception("Ошибка смены канала")
        await update.effective_message.reply_text(
            "❌ Не удалось подключить канал.\n"
            "Проверь название и права бота."
        )


# =====================================================
# ПОЛЬЗОВАТЕЛЬСКИЕ КНОПКИ
# =====================================================

async def menu_callback(update, context):
    query = update.callback_query

    if not query.message or query.message.chat.type != "private":
        await query.answer()
        return

    await query.answer()

    if context.application.bot_data.get("maintenance") and not is_owner(query.from_user):
        await query.message.reply_text(
            "🛠 Сейчас проводятся технические работы."
        )
        return

    data = query.data

    actions = {
        "menu_send": (
            "📨 АНОНИМНОЕ СООБЩЕНИЕ",
            "Напиши сообщение для администрации.",
            "Анонимное сообщение",
        ),
        "menu_report_message": (
            "⚠️ ЖАЛОБА НА СООБЩЕНИЕ",
            "Отправь ссылку или описание сообщения и причину жалобы.",
            "Жалоба на сообщение",
        ),
        "menu_report_chat": (
            "🚫 ЖАЛОБА НА ЧАТ",
            "Отправь ссылку на чат и причину жалобы.",
            "Жалоба на чат",
        ),
        "menu_suggest": (
            "💡 ПРЕДЛОЖЕНИЕ",
            "Напиши свою идею или предложение.",
            "Предложение",
        ),
    }

    if data in actions:
        title, description, action = actions[data]
        context.user_data["action"] = action

        await query.message.reply_text(
            f"{title}\n\n"
            f"{description}\n\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "✍️ Напиши текст одним сообщением.\n"
            "❌ Для отмены введи /cancel"
        )

    elif data == "menu_rules":
        await query.message.reply_text(
            "📜 ПРАВИЛА\n\n"
            "1. Запрещены угрозы и травля.\n"
            "2. Не отправляй спам.\n"
            "3. Не злоупотребляй жалобами.\n"
            "4. Соблюдай правила Telegram.\n"
            "5. Администрация видит автора обращения.",
            reply_markup=main_menu(),
        )

    elif data == "menu_about":
        await about_from_menu(query)

    elif data == "menu_status":
        configured = context.application.bot_data.get("admin_chat_id")

        await query.message.reply_text(
            "📊 СТАТУС СИСТЕМЫ\n\n"
            "🟢 Бот запущен.\n"
            + (
                "🛡 Админская группа подключена.\n"
                if configured
                else "🟡 Админская группа не настроена.\n"
            )
            + (
                "🛠 Технические работы."
                if context.application.bot_data.get("maintenance")
                else "✅ Приём обращений доступен."
            ),
            reply_markup=main_menu(),
        )

    elif data == "menu_my_requests":
        await show_my_requests(update, context)

    elif data == "menu_home":
        await query.message.reply_text(
            "🏠 ГЛАВНОЕ МЕНЮ\n\nВыбери нужное действие:",
            reply_markup=main_menu(),
        )


async def about_from_menu(query):
    await query.message.reply_text(
        "ℹ️ «ТЕНЬ ФАСТОВА»\n\n"
        "Анонимный бот для обращений.\n\n"
        "📨 Сообщения\n"
        "⚠️ Жалобы\n"
        "💡 Предложения\n"
        "📂 История обращений\n"
        "🔐 Анонимные публикации",
        reply_markup=main_menu(),
    )


async def personal_request_callback(update, context):
    query = update.callback_query

    if not query.message or query.message.chat.type != "private":
        await query.answer()
        return

    await query.answer()

    request_id = query.data.split(":", 1)[1]

    await show_request_details(
        query,
        context,
        request_id,
    )


# =====================================================
# ПРИЁМ ОБРАЩЕНИЙ
# =====================================================

async def receive_message(update, context):
    if not is_private(update):
        return

    user = update.effective_user

    if not user:
        return

    if context.application.bot_data.get("maintenance") and not is_owner(user):
        await update.message.reply_text(
            "🛠 Бот временно находится на техническом обслуживании."
        )
        return

    data = save_profile(user, context)
    action = context.user_data.get("action")

    if not action:
        await update.message.reply_text(
            "Используй /start, чтобы открыть главное меню.",
            reply_markup=main_menu(),
        )
        return

    message = update.message.text

    if not message or len(message) > 3500:
        await update.message.reply_text(
            "❌ Текст должен содержать не более 3500 символов."
        )
        return

    admin_chat = context.application.bot_data.get("admin_chat_id")

    if not admin_chat:
        await update.message.reply_text(
            "❌ Админская группа ещё не настроена.",
            reply_markup=main_menu(),
        )
        return

    request_id = uuid.uuid4().hex[:12]

    request = {
        "user_id": user.id,
        "action": action,
        "text": message,
        "status": "pending",
        "created": now(),
    }

    get_requests(context)[request_id] = request

    username = (
        "@" + user.username
        if user.username
        else "Не указан"
    )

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
            InlineKeyboardButton(
                "✅ Принять",
                callback_data=f"accept:{request_id}",
            ),
            InlineKeyboardButton(
                "❌ Отклонить",
                callback_data=f"reject:{request_id}",
            ),
        ]
    ])

    try:
        await context.bot.send_message(
            chat_id=admin_chat,
            text=admin_text,
            reply_markup=keyboard,
        )

        data["requests"] += 1
        context.user_data.clear()

        await update.message.reply_text(
            "✅ ОБРАЩЕНИЕ ОТПРАВЛЕНО!\n\n"
            "Твоя заявка передана администрации.\n"
            "Её статус можно проверить в разделе «Мои обращения».\n\n"
            f"🆔 Номер обращения: {request_id}",
            reply_markup=main_menu(),
        )

    except Exception:
        logging.exception("Ошибка отправки обращения")

        get_requests(context).pop(request_id, None)

        await update.message.reply_text(
            "❌ Не удалось отправить обращение.\n"
            "Попробуй позже.",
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
        "━━━━━━━━━━━━━━━━━━\n"
        "📨 Отправлено через бота «Тень Фастова»"
    )

    try:
        await context.bot.send_message(
            chat_id=get_channel(context),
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
                "📢 Твоё обращение опубликовано!\n\n"
                "Проверить его статус можно в разделе «Мои обращения»."
            )
        except Exception:
            pass

    except Exception:
        logging.exception("Ошибка публикации обращения")

        admin_chat = context.application.bot_data.get("admin_chat_id")

        if admin_chat:
            try:
                await context.bot.send_message(
                    admin_chat,
                    f"⚠️ Не удалось опубликовать обращение {request_id}."
                )
            except Exception:
                pass


async def scheduled_publication(context):
    request_id = context.job.data
    await publish_request(context, request_id)


# =====================================================
# ОБРАБОТКА РЕШЕНИЙ АДМИНИСТРАТОРОВ
# =====================================================

async def handle_decision(update, context):
    query = update.callback_query

    admin_chat = context.application.bot_data.get("admin_chat_id")

    if not query.message or query.message.chat.id != admin_chat:
        await query.answer(
            "⛔ Эта кнопка работает только в админской группе.",
            show_alert=True,
        )
        return

    if not await is_admin(query.from_user.id, context):
        await query.answer(
            "⛔ Нет прав администратора.",
            show_alert=True,
        )
        return

    decision, request_id = query.data.split(":", 1)
    request = get_requests(context).get(request_id)

    if not request:
        await query.answer(
            "Обращение не найдено.",
            show_alert=True,
        )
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
                "❌ Твоё обращение отклонено администрацией.\n"
                "Посмотреть статус можно в разделе «Мои обращения»."
            )
        except Exception:
            pass

        await query.edit_message_reply_markup(reply_markup=None)
        await query.message.reply_text(
            f"🔴 Обращение {request_id} отклонено."
        )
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
                "🟢 Твоё обращение принято администрацией!"
            )
        except Exception:
            pass

        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton(
                    "📢 Опубликовать сейчас",
                    callback_data=f"publish:{request_id}",
                )
            ],
            [
                InlineKeyboardButton(
                    "⏱ Через минуту",
                    callback_data=f"later:{request_id}",
                )
            ],
        ])

        await query.edit_message_reply_markup(reply_markup=None)

        await query.message.reply_text(
            "🟢 ОБРАЩЕНИЕ ПРИНЯТО\n\n"
            "Выбери способ публикации:",
            reply_markup=keyboard,
        )
        return

    if decision == "publish":
        if request["status"] != "accepted":
            await query.answer("Уже обработано.", show_alert=True)
            return

        await query.answer()
        await publish_request(context, request_id)

        if request["status"] == "published":
            await query.edit_message_reply_markup(reply_markup=None)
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
            f"⏱ Публикация обращения {request_id} запланирована через минуту."
        )


# =====================================================
# ЗАПУСК
# =====================================================

def main():
    if not TOKEN or TOKEN == "ВСТАВЬ_НОВЫЙ_ТОКЕН":
        raise RuntimeError("Вставь токен бота в начало файла!")

    if OWNER_ID == 123456789:
        raise RuntimeError("Замени OWNER_ID на свой Telegram ID!")

    persistence = PicklePersistence(
        filepath="bot_data.pkl"
    )

    app = (
        Application.builder()
        .token(TOKEN)
        .persistence(persistence)
        .build()
    )

    # Пользовательские команды
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("cancel", cancel))
    app.add_handler(CommandHandler("id", my_id))
    app.add_handler(CommandHandler("rules", rules))
    app.add_handler(CommandHandler("about", about))
    app.add_handler(CommandHandler("my_requests", my_requests_command))

    # Админские команды
    app.add_handler(CommandHandler("setadmin", setadmin))
    app.add_handler(CommandHandler("admin_status", admin_status))
    app.add_handler(CommandHandler("stats", stats))
    app.add_handler(CommandHandler("pending", pending))
    app.add_handler(CommandHandler("userinfo", user_info))

    # Команды владельца
    app.add_handler(CommandHandler("ownerstats", owner_stats))
    app.add_handler(CommandHandler("maintenance", maintenance))
    app.add_handler(CommandHandler("setchannel", setchannel))

    # Кнопки модерации
    app.add_handler(
        CallbackQueryHandler(
            handle_decision,
            pattern=r"^(accept|reject|publish|later):",
        )
    )

    # История обращений
    app.add_handler(
        CallbackQueryHandler(
            personal_request_callback,
            pattern=r"^myreq:",
        )
    )

    # Главное меню
    app.add_handler(
        CallbackQueryHandler(
            menu_callback,
            pattern=r"^menu_",
        )
    )

    # Приём только личных текстовых сообщений
    app.add_handler(
        MessageHandler(
            filters.ChatType.PRIVATE
            & filters.TEXT
            & ~filters.COMMAND,
            receive_message,
        )
    )

    print(f"🤖 {BOT_NAME} запущен!")
    app.run_polling()


if __name__ == "__main__":
    main()
