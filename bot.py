
import os
import html
import csv
import io
import asyncio
import logging
import sqlite3

from datetime import datetime, timezone, timedelta

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup
)
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters
)


# ============================================================
# НАСТРОЙКИ
# ============================================================

TOKEN = "9174878200:AAHE13JZV5nh6hKc4uYQGYLEPthNLh9FAYw"
OWNER_ID = 8987344203

DEFAULT_CHANNEL = "@antishepotomFastiv"

BOT_NAME = "Тень Фастова 2.1"
DB_FILE = "ten_fastova.db"


logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(message)s",
    level=logging.INFO
)

log = logging.getLogger(__name__)

db = sqlite3.connect(DB_FILE, check_same_thread=False)
db.row_factory = sqlite3.Row
db.execute("PRAGMA journal_mode=WAL")
db.execute("PRAGMA busy_timeout=5000")

application = None


# ============================================================
# БАЗА ДАННЫХ
# ============================================================

def init_db():
    db.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY,
        username TEXT,
        first_name TEXT,
        joined TEXT,
        notifications INTEGER DEFAULT 1
    );

    CREATE TABLE IF NOT EXISTS settings (
        key TEXT PRIMARY KEY,
        value TEXT
    );

    CREATE TABLE IF NOT EXISTS requests (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        category TEXT,
        content TEXT,
        media_type TEXT,
        file_id TEXT,
        status TEXT DEFAULT 'pending',
        priority INTEGER DEFAULT 0,
        created TEXT,
        published TEXT,
        rejection_reason TEXT,
        admin_id INTEGER
    );

    CREATE TABLE IF NOT EXISTS admins (
        id INTEGER PRIMARY KEY
    );

    CREATE TABLE IF NOT EXISTS logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        admin_id INTEGER,
        action TEXT,
        request_id INTEGER,
        created TEXT
    );

    CREATE TABLE IF NOT EXISTS ratings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        rating INTEGER,
        review TEXT,
        created TEXT
    );

    CREATE TABLE IF NOT EXISTS admin_replies (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        admin_id INTEGER,
        message TEXT,
        created TEXT
    );

    CREATE TABLE IF NOT EXISTS bans (
        user_id INTEGER PRIMARY KEY,
        reason TEXT,
        admin_id INTEGER,
        created TEXT
    );

    CREATE TABLE IF NOT EXISTS scheduled (
        request_id INTEGER PRIMARY KEY,
        publish_at TEXT
    );

    CREATE TABLE IF NOT EXISTS polls (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        poll_id TEXT,
        chat_id INTEGER,
        message_id INTEGER,
        question TEXT,
        created TEXT
    );
    """)

    # Мягкая проверка дополнительных столбцов
    columns = {
        row["name"]
        for row in db.execute("PRAGMA table_info(requests)").fetchall()
    }

    migrations = {
        "media_type": "TEXT",
        "file_id": "TEXT",
        "status": "TEXT DEFAULT 'pending'",
        "priority": "INTEGER DEFAULT 0",
        "created": "TEXT",
        "published": "TEXT",
        "rejection_reason": "TEXT",
        "admin_id": "INTEGER"
    }

    for name, definition in migrations.items():
        if name not in columns:
            db.execute(
                f"ALTER TABLE requests ADD COLUMN {name} {definition}"
            )

    db.commit()


def now():
    return datetime.now(timezone.utc).strftime("%d.%m.%Y %H:%M UTC")


def setting(key, default=""):
    row = db.execute(
        "SELECT value FROM settings WHERE key=?",
        (key,)
    ).fetchone()

    return row["value"] if row else default


def set_setting(key, value):
    db.execute(
        "INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)",
        (key, str(value))
    )
    db.commit()


def channel():
    return setting("channel", DEFAULT_CHANNEL)


def is_owner(user_id):
    return user_id == OWNER_ID


def is_admin(user_id):
    if not user_id:
        return False

    if is_owner(user_id):
        return True

    return db.execute(
        "SELECT 1 FROM admins WHERE id=?",
        (user_id,)
    ).fetchone() is not None


def is_banned(user_id):
    return db.execute(
        "SELECT 1 FROM bans WHERE user_id=?",
        (user_id,)
    ).fetchone() is not None


def log_action(admin_id, action, request_id=None):
    db.execute(
        "INSERT INTO logs(admin_id,action,request_id,created) "
        "VALUES(?,?,?,?)",
        (admin_id, action, request_id, now())
    )
    db.commit()


def save_user(user):
    db.execute("""
        INSERT OR IGNORE INTO users(id,username,first_name,joined)
        VALUES(?,?,?,?)
    """, (user.id, user.username, user.first_name, now()))

    db.execute("""
        UPDATE users
        SET username=?, first_name=?
        WHERE id=?
    """, (user.username, user.first_name, user.id))

    db.commit()


def get_request(request_id):
    return db.execute(
        "SELECT * FROM requests WHERE id=?",
        (request_id,)
    ).fetchone()


def guard(update):
    user = update.effective_user

    if not user:
        return False

    if is_banned(user.id):
        return False

    if is_admin(user.id):
        return True

    if setting("maintenance") == "1":
        return False

    return True


async def deny(update):
    message = update.effective_message

    if not message:
        return

    user = update.effective_user

    if user and is_banned(user.id):
        await message.reply_text(
            "🚫 Тебе ограничен доступ к боту."
        )
    else:
        await message.reply_text(
            "🛠 Бот временно находится на техническом обслуживании."
        )


async def notify_user(user_id, text):
    row = db.execute(
        "SELECT notifications FROM users WHERE id=?",
        (user_id,)
    ).fetchone()

    if row and row["notifications"]:
        try:
            await application.bot.send_message(
                chat_id=user_id,
                text=text
            )
        except Exception:
            log.warning(
                "Не удалось уведомить пользователя %s",
                user_id
            )


# ============================================================
# КЛАВИАТУРЫ
# ============================================================

def main_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(
            "✉️ Отправить обращение",
            callback_data="new"
        )],
        [
            InlineKeyboardButton(
                "📂 Мои обращения",
                callback_data="mine"
            ),
            InlineKeyboardButton(
                "🔎 Поиск",
                callback_data="search"
            )
        ],
        [InlineKeyboardButton(
            "📢 История публикаций",
            callback_data="history"
        )],
        [
            InlineKeyboardButton(
                "🌑 Тайна дня",
                callback_data="secret"
            ),
            InlineKeyboardButton(
                "❓ Вопрос дня",
                callback_data="question"
            )
        ],
        [
            InlineKeyboardButton(
                "⭐ Оценить бота",
                callback_data="rate"
            ),
            InlineKeyboardButton(
                "⚙️ Настройки",
                callback_data="settings"
            )
        ],
        [InlineKeyboardButton(
            "ℹ️ Помощь",
            callback_data="help"
        )]
    ])


def back_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(
            "⬅️ В меню",
            callback_data="home"
        )]
    ])


def categories_keyboard():
    categories = [
        ("💙 Признание", "Признание"),
        ("👀 Ищу тебя", "Ищу тебя"),
        ("❓ Вопрос", "Вопрос"),
        ("😤 Накипело", "Накипело"),
        ("🤝 Знакомства", "Знакомства"),
        ("📰 Новости", "Новости"),
        ("⚠️ Жалобы", "Жалобы"),
        ("💡 Предложения", "Предложения"),
        ("📦 Другое", "Другое")
    ]

    buttons = []

    for i in range(0, len(categories), 2):
        row = [
            InlineKeyboardButton(
                categories[i][0],
                callback_data="cat:" + categories[i][1]
            )
        ]

        if i + 1 < len(categories):
            row.append(
                InlineKeyboardButton(
                    categories[i + 1][0],
                    callback_data="cat:" + categories[i + 1][1]
                )
            )

        buttons.append(row)

    buttons.append([
        InlineKeyboardButton(
            "⬅️ Назад",
            callback_data="home"
        )
    ])

    return InlineKeyboardMarkup(buttons)


def admin_keyboard(request_id):
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "✅ Принять",
                callback_data=f"accept:{request_id}"
            ),
            InlineKeyboardButton(
                "❌ Отклонить",
                callback_data=f"reject:{request_id}"
            )
        ],
        [
            InlineKeyboardButton(
                "⭐ Приоритет",
                callback_data=f"priority:{request_id}"
            ),
            InlineKeyboardButton(
                "👤 Профиль",
                callback_data=f"profile:{request_id}"
            )
        ],
        [InlineKeyboardButton(
            "💬 Ответить",
            callback_data=f"reply:{request_id}"
        )]
    ])


def user_request_keyboard(request_id):
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "✏️ Изменить",
                callback_data=f"edit:{request_id}"
            ),
            InlineKeyboardButton(
                "🗑 Удалить",
                callback_data=f"delete:{request_id}"
            )
        ]
    ])


# ============================================================
# ПОЛЬЗОВАТЕЛЬСКИЕ КОМАНДЫ
# ============================================================

async def start(update, context):
    user = update.effective_user
    save_user(user)

    if not guard(update):
        await deny(update)
        return

    await update.message.reply_text(
        f"🌑 <b>{BOT_NAME}</b>\n\n"
        "Добро пожаловать!\n"
        "Здесь можно анонимно отправить обращение "
        "для публикации в канале.\n\n"
        "Выбери нужный раздел:",
        parse_mode=ParseMode.HTML,
        reply_markup=main_keyboard()
    )


async def help_command(update, context):
    if not guard(update):
        await deny(update)
        return

    await update.message.reply_text(
        "📖 <b>Помощь</b>\n\n"
        "/start — главное меню\n"
        "/help — помощь\n"
        "/id — узнать свой ID\n"
        "/rules — правила\n"
        "/about — о боте\n"
        "/cancel — отменить действие\n"
        "/my_requests — мои обращения",
        parse_mode=ParseMode.HTML
    )


async def id_command(update, context):
    if not guard(update):
        await deny(update)
        return

    await update.message.reply_text(
        f"Твой Telegram ID: <code>{update.effective_user.id}</code>",
        parse_mode=ParseMode.HTML
    )


async def rules_command(update, context):
    if not guard(update):
        await deny(update)
        return

    await update.message.reply_text(
        "📜 <b>Правила</b>\n\n"
        "1. Не отправляй спам.\n"
        "2. Не оскорбляй других людей.\n"
        "3. Не отправляй опасный контент.\n"
        "4. Не публикуй чужие личные данные.\n"
        "5. Администрация может отклонить обращение.",
        parse_mode=ParseMode.HTML
    )


async def about_command(update, context):
    if not guard(update):
        await deny(update)
        return

    await update.message.reply_text(
        f"🌑 <b>{BOT_NAME}</b>\n"
        "Бот для анонимных обращений и публикаций.\n"
        f"Канал: {html.escape(channel())}",
        parse_mode=ParseMode.HTML
    )


async def cancel(update, context):
    if not guard(update):
        await deny(update)
        return

    context.user_data.clear()

    await update.message.reply_text(
        "Действие отменено.",
        reply_markup=main_keyboard()
    )


async def my_requests_command(update, context):
    if not guard(update):
        await deny(update)
        return

    await show_my_requests(
        update.effective_user.id,
        update.message
    )


async def show_my_requests(user_id, message):
    rows = db.execute(
        "SELECT * FROM requests WHERE user_id=? "
        "ORDER BY id DESC LIMIT 15",
        (user_id,)
    ).fetchall()

    if not rows:
        await message.reply_text(
            "У тебя пока нет обращений."
        )
        return

    statuses = {
        "pending": "🕓 На проверке",
        "accepted": "✅ Принято",
        "rejected": "❌ Отклонено",
        "published": "📢 Опубликовано",
        "deleted": "🗑 Удалено",
        "publishing": "📤 Публикуется"
    }

    for r in rows:
        text = (
            f"📂 <b>Обращение #{r['id']}</b>\n"
            f"Категория: {html.escape(r['category'] or '')}\n"
            f"Статус: {statuses.get(r['status'], r['status'])}\n"
            f"Дата: {r['created']}\n"
        )

        if r["status"] == "pending":
            await message.reply_text(
                text,
                parse_mode=ParseMode.HTML,
                reply_markup=user_request_keyboard(r["id"])
            )
        else:
            await message.reply_text(
                text,
                parse_mode=ParseMode.HTML
            )


# ============================================================
# CALLBACKS
# ============================================================

async def callbacks(update, context):
    q = update.callback_query
    user_id = q.from_user.id
    data = q.data or ""

    # Отвечаем на callback только один раз.
    if not guard(update):
        await q.answer(
            "Бот временно недоступен.",
            show_alert=True
        )
        return

    await q.answer()

    if data == "home":
        await q.edit_message_text(
            "🌑 <b>Главное меню</b>\nВыбери действие:",
            parse_mode=ParseMode.HTML,
            reply_markup=main_keyboard()
        )

    elif data == "help":
        await q.edit_message_text(
            "📖 <b>Помощь</b>\n\n"
            "Отправь обращение, выбери категорию и дождись проверки.\n"
            "Статус можно посмотреть в разделе «Мои обращения».",
            parse_mode=ParseMode.HTML,
            reply_markup=back_keyboard()
        )

    elif data == "new":
        context.user_data["mode"] = "category"

        await q.edit_message_text(
            "📁 <b>Выбери категорию обращения:</b>",
            parse_mode=ParseMode.HTML,
            reply_markup=categories_keyboard()
        )

    elif data.startswith("cat:"):
        category = data.split(":", 1)[1]

        context.user_data["category"] = category
        context.user_data["mode"] = "request"

        await q.edit_message_text(
            f"Категория: <b>{html.escape(category)}</b>\n\n"
            "Теперь отправь текст, фотографию или видео.\n"
            "Для отмены используй /cancel.",
            parse_mode=ParseMode.HTML,
            reply_markup=back_keyboard()
        )

    elif data == "mine":
        await show_my_requests(user_id, q.message)

    elif data == "search":
        context.user_data["mode"] = "search"

        await q.edit_message_text(
            "🔎 Отправь слово или часть текста "
            "для поиска своих обращений.",
            reply_markup=back_keyboard()
        )

    elif data == "history":
        rows = db.execute(
            "SELECT * FROM requests WHERE status='published' "
            "ORDER BY id DESC LIMIT 15"
        ).fetchall()

        if not rows:
            result = "Пока нет опубликованных обращений."
        else:
            result = "📢 <b>Последние публикации</b>\n\n"

            for r in rows:
                result += (
                    f"#{r['id']} · "
                    f"{html.escape(r['category'] or '')} · "
                    f"{r['published'] or ''}\n"
                )

        await q.edit_message_text(
            result,
            parse_mode=ParseMode.HTML,
            reply_markup=back_keyboard()
        )

    elif data == "secret":
        secrets = [
            "🌑 В Фастове у каждого есть своя история.",
            "🌑 Иногда самые интересные истории остаются неизвестными.",
            "🌑 Не всё, что происходит в городе, попадает в новости.",
            "🌑 У каждого места есть своя тайна."
        ]

        day = datetime.now().timetuple().tm_yday

        await q.edit_message_text(
            secrets[day % len(secrets)],
            reply_markup=back_keyboard()
        )

    elif data == "question":
        questions = [
            "❓ Какое место в Фастове тебе нравится больше всего?",
            "❓ Что бы ты изменил в нашем городе?",
            "❓ Какое событие в Фастове запомнилось тебе больше всего?",
            "❓ Чего не хватает нашему городу?"
        ]

        day = datetime.now().timetuple().tm_yday

        await q.edit_message_text(
            questions[day % len(questions)],
            reply_markup=back_keyboard()
        )

    elif data == "rate":
        context.user_data["mode"] = "rating"

        await q.edit_message_text(
            "⭐ Выбери оценку бота:",
            reply_markup=InlineKeyboardMarkup([
                [
                    InlineKeyboardButton("1", callback_data="rating:1"),
                    InlineKeyboardButton("2", callback_data="rating:2"),
                    InlineKeyboardButton("3", callback_data="rating:3"),
                    InlineKeyboardButton("4", callback_data="rating:4"),
                    InlineKeyboardButton("5", callback_data="rating:5")
                ],
                [InlineKeyboardButton(
                    "⬅️ Назад",
                    callback_data="home"
                )]
            ])
        )

    elif data == "settings":
        row = db.execute(
            "SELECT notifications FROM users WHERE id=?",
            (user_id,)
        ).fetchone()

        value = row["notifications"] if row else 1

        button = (
            "🔕 Отключить уведомления"
            if value else "🔔 Включить уведомления"
        )

        await q.edit_message_text(
            "⚙️ <b>Настройки уведомлений</b>",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton(
                    button,
                    callback_data="toggle_notifications"
                )],
                [InlineKeyboardButton(
                    "⬅️ Назад",
                    callback_data="home"
                )]
            ])
        )

    elif data == "toggle_notifications":
        row = db.execute(
            "SELECT notifications FROM users WHERE id=?",
            (user_id,)
        ).fetchone()

        new_value = 0 if row and row["notifications"] else 1

        db.execute(
            "UPDATE users SET notifications=? WHERE id=?",
            (new_value, user_id)
        )
        db.commit()

        await q.edit_message_text(
            "🔔 Уведомления включены."
            if new_value else "🔕 Уведомления отключены.",
            reply_markup=back_keyboard()
        )

    # --------------------------------------------------------
    # АДМИНСКИЕ КНОПКИ
    # --------------------------------------------------------

    elif data.startswith((
        "accept:", "reject:", "priority:", "profile:", "reply:"
    )):
        if not is_admin(user_id):
            await q.message.reply_text("Недостаточно прав.")
            return

        action, raw_id = data.split(":", 1)

        if not raw_id.isdigit():
            return

        request_id = int(raw_id)
        r = get_request(request_id)

        if not r:
            await q.message.reply_text("Обращение не найдено.")
            return

        if action == "accept":
            cur = db.execute(
                "UPDATE requests SET status='accepted',admin_id=? "
                "WHERE id=? AND status='pending'",
                (user_id, request_id)
            )
            db.commit()

            if cur.rowcount != 1:
                await q.message.reply_text(
                    "Обращение уже обработано другим администратором."
                )
                return

            log_action(user_id, "Принял обращение", request_id)

            await notify_user(
                r["user_id"],
                f"✅ Твоё обращение #{request_id} принято."
            )

            await q.edit_message_text(
                f"✅ Обращение #{request_id} принято.\n\n"
                "Выбери способ публикации:",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton(
                        "📢 Опубликовать сейчас",
                        callback_data=f"publish:{request_id}"
                    )],
                    [InlineKeyboardButton(
                        "⏱ Через минуту",
                        callback_data=f"schedule:{request_id}"
                    )]
                ])
            )

        elif action == "reject":
            if r["status"] != "pending":
                await q.message.reply_text(
                    "Обращение уже обработано."
                )
                return

            context.user_data["admin_action"] = (
                "reject",
                request_id
            )

            await q.message.reply_text(
                f"Напиши причину отклонения обращения #{request_id}."
            )

        elif action == "priority":
            new_priority = 0 if r["priority"] else 1

            db.execute(
                "UPDATE requests SET priority=? WHERE id=?",
                (new_priority, request_id)
            )
            db.commit()

            log_action(
                user_id,
                "Изменил приоритет",
                request_id
            )

            await q.message.reply_text(
                "Приоритет снят."
                if not new_priority
                else "⭐ Приоритет установлен."
            )

        elif action == "profile":
            user = db.execute(
                "SELECT * FROM users WHERE id=?",
                (r["user_id"],)
            ).fetchone()

            if user:
                await q.message.reply_text(
                    f"👤 Пользователь\n"
                    f"ID: {user['id']}\n"
                    f"Имя: {html.escape(user['first_name'] or '')}\n"
                    f"Username: @{user['username'] or 'нет'}\n"
                    f"Первый запуск: {user['joined']}"
                )

        elif action == "reply":
            context.user_data["admin_action"] = (
                "reply",
                request_id
            )

            await q.message.reply_text(
                f"Напиши личный ответ автору обращения #{request_id}."
            )

    elif data.startswith("publish:"):
        if not is_admin(user_id):
            return

        raw_id = data.split(":", 1)[1]

        if not raw_id.isdigit():
            return

        await publish_request(
            int(raw_id),
            q.message,
            context,
            user_id
        )

    elif data.startswith("schedule:"):
        if not is_admin(user_id):
            return

        raw_id = data.split(":", 1)[1]

        if not raw_id.isdigit():
            return

        request_id = int(raw_id)
        r = get_request(request_id)

        if not r or r["status"] != "accepted":
            await q.message.reply_text(
                "Сначала необходимо принять обращение."
            )
            return

        publish_at = datetime.now(timezone.utc) + timedelta(minutes=1)

        db.execute(
            "INSERT OR REPLACE INTO scheduled(request_id,publish_at) "
            "VALUES(?,?)",
            (request_id, publish_at.isoformat())
        )
        db.commit()

        context.job_queue.run_once(
            scheduled_publish,
            when=60,
            data=request_id,
            name=f"publish_{request_id}"
        )

        log_action(
            user_id,
            "Запланировал публикацию",
            request_id
        )

        await q.edit_message_text(
            f"⏱ Публикация обращения #{request_id} "
            "запланирована через минуту."
        )

    elif data.startswith("edit:"):
        raw_id = data.split(":", 1)[1]

        if not raw_id.isdigit():
            return

        request_id = int(raw_id)
        r = get_request(request_id)

        if (
            not r
            or r["user_id"] != user_id
            or r["status"] != "pending"
        ):
            await q.message.reply_text(
                "Редактирование недоступно."
            )
            return

        context.user_data["mode"] = "edit"
        context.user_data["edit_id"] = request_id

        await q.message.reply_text(
            "Отправь новый текст обращения."
        )

    elif data.startswith("delete:"):
        raw_id = data.split(":", 1)[1]

        if not raw_id.isdigit():
            return

        request_id = int(raw_id)
        r = get_request(request_id)

        if (
            not r
            or r["user_id"] != user_id
            or r["status"] != "pending"
        ):
            await q.message.reply_text(
                "Удаление недоступно."
            )
            return

        cur = db.execute(
            "UPDATE requests SET status='deleted' "
            "WHERE id=? AND user_id=? AND status='pending'",
            (request_id, user_id)
        )
        db.commit()

        if cur.rowcount != 1:
            await q.message.reply_text(
                "Не удалось удалить обращение."
            )
            return

        await q.edit_message_text(
            f"🗑 Обращение #{request_id} удалено."
        )

    elif data.startswith("rating:"):
        raw_value = data.split(":", 1)[1]

        if not raw_value.isdigit():
            return

        value = int(raw_value)

        if not 1 <= value <= 5:
            return

        db.execute(
            "INSERT INTO ratings(user_id,rating,created) "
            "VALUES(?,?,?)",
            (user_id, value, now())
        )
        db.commit()

        context.user_data["mode"] = "review"

        await q.edit_message_text(
            "Спасибо! Можешь написать отзыв или отправить /cancel."
        )


# ============================================================
# ПРИЁМ СООБЩЕНИЙ
# ============================================================

async def receive_message(update, context):
    message = update.effective_message
    user = update.effective_user

    if not message or not user:
        return

    if update.effective_chat.type != "private":
        return

    save_user(user)

    if not guard(update):
        await deny(update)
        return

    # Ответ администратора или причина отклонения
    if is_admin(user.id) and context.user_data.get("admin_action"):
        action, request_id = context.user_data.pop("admin_action")
        r = get_request(request_id)

        if not r:
            await message.reply_text("Обращение не найдено.")
            return

        if action == "reject":
            if r["status"] != "pending":
                await message.reply_text(
                    "Обращение уже обработано."
                )
                return

            reason = message.text or message.caption or "Причина не указана."

            cur = db.execute(
                "UPDATE requests SET status='rejected',"
                "rejection_reason=?,admin_id=? "
                "WHERE id=? AND status='pending'",
                (reason[:1000], user.id, request_id)
            )
            db.commit()

            if cur.rowcount != 1:
                await message.reply_text(
                    "Обращение уже обработано другим администратором."
                )
                return

            log_action(
                user.id,
                "Отклонил обращение",
                request_id
            )

            await notify_user(
                r["user_id"],
                f"❌ Обращение #{request_id} отклонено.\n"
                f"Причина: {reason[:1000]}"
            )

            await message.reply_text("Обращение отклонено.")

        elif action == "reply":
            answer = message.text or message.caption or ""

            if not answer:
                await message.reply_text(
                    "Отправь текстовый ответ."
                )
                context.user_data["admin_action"] = (
                    "reply",
                    request_id
                )
                return

            db.execute(
                "INSERT INTO admin_replies(user_id,admin_id,message,created) "
                "VALUES(?,?,?,?)",
                (r["user_id"], user.id, answer[:3500], now())
            )
            db.commit()

            try:
                await context.bot.send_message(
                    r["user_id"],
                    f"💬 Ответ администрации на обращение #{request_id}:\n\n"
                    f"{answer[:3500]}"
                )
                await message.reply_text("Ответ отправлен.")
            except Exception:
                await message.reply_text(
                    "Не удалось отправить ответ."
                )

        return

    mode = context.user_data.get("mode")

    if mode == "category":
        await message.reply_text(
            "Сначала выбери категорию в меню.",
            reply_markup=categories_keyboard()
        )
        return

    if mode == "search":
        query = (message.text or "").strip()

        if not query:
            await message.reply_text(
                "Отправь текст для поиска."
            )
            return

        rows = db.execute(
            "SELECT * FROM requests WHERE user_id=? AND content LIKE ? "
            "ORDER BY id DESC LIMIT 10",
            (user.id, f"%{query}%")
        ).fetchall()

        context.user_data.pop("mode", None)

        if not rows:
            await message.reply_text("Ничего не найдено.")
        else:
            result = "🔎 <b>Результаты поиска</b>\n\n"

            for r in rows:
                result += (
                    f"#{r['id']} · "
                    f"{html.escape(r['category'] or '')} · "
                    f"{html.escape(r['status'] or '')}\n"
                )

            await message.reply_text(
                result,
                parse_mode=ParseMode.HTML
            )

        return

    if mode == "rating":
        value = (message.text or "").strip()

        if not value.isdigit() or not 1 <= int(value) <= 5:
            await message.reply_text(
                "Отправь число от 1 до 5."
            )
            return

        db.execute(
            "INSERT INTO ratings(user_id,rating,created) "
            "VALUES(?,?,?)",
            (user.id, int(value), now())
        )
        db.commit()

        context.user_data["mode"] = "review"

        await message.reply_text(
            "Спасибо! Можешь оставить отзыв или написать /cancel."
        )
        return

    if mode == "review":
        review = message.text or message.caption or ""

        db.execute(
            "INSERT INTO ratings(user_id,rating,review,created) "
            "VALUES(?,0,?,?)",
            (user.id, review[:2000], now())
        )
        db.commit()

        context.user_data.clear()

        await message.reply_text("⭐ Спасибо за отзыв!")
        return

    if mode == "edit":
        request_id = context.user_data.get("edit_id")
        r = get_request(request_id)

        if (
            not r
            or r["user_id"] != user.id
            or r["status"] != "pending"
        ):
            context.user_data.clear()

            await message.reply_text(
                "Это обращение уже нельзя изменить."
            )
            return

        if not message.text:
            await message.reply_text(
                "Для редактирования отправь текст."
            )
            return

        db.execute(
            "UPDATE requests SET content=?,media_type=NULL,file_id=NULL "
            "WHERE id=? AND user_id=? AND status='pending'",
            (message.text[:3500], request_id, user.id)
        )
        db.commit()

        context.user_data.clear()

        await message.reply_text("✅ Обращение обновлено.")

        await send_admin_request(request_id, context)
        return

    if mode != "request":
        return

    category = context.user_data.get("category")

    if not category:
        await message.reply_text(
            "Сначала выбери категорию.",
            reply_markup=categories_keyboard()
        )
        return

    content = message.text or message.caption or ""
    media_type = None
    file_id = None

    if message.photo:
        media_type = "photo"
        file_id = message.photo[-1].file_id

    elif message.video:
        media_type = "video"
        file_id = message.video.file_id

    elif not message.text:
        await message.reply_text(
            "Можно отправить текст, фото или видео."
        )
        return

    if len(content) > 3500:
        await message.reply_text(
            "Слишком длинное обращение. Максимум 3500 символов."
        )
        return

    cur = db.execute("""
        INSERT INTO requests(
            user_id,category,content,media_type,file_id,created
        )
        VALUES(?,?,?,?,?,?)
    """, (
        user.id,
        category,
        content,
        media_type,
        file_id,
        now()
    ))

    request_id = cur.lastrowid
    db.commit()

    context.user_data.clear()

    await message.reply_text(
        f"✅ Обращение #{request_id} отправлено на проверку.\n"
        "Посмотреть статус можно в разделе «Мои обращения».",
        reply_markup=main_keyboard()
    )

    await send_admin_request(request_id, context)


# ============================================================
# ОТПРАВКА ОБРАЩЕНИЙ АДМИНИСТРАТОРАМ
# ============================================================

async def send_admin_request(request_id, context):
    admin_chat = setting("admin_chat")

    if not admin_chat:
        return

    r = get_request(request_id)

    if not r:
        return

    text = (
        f"📩 <b>Новое обращение #{request_id}</b>\n\n"
        f"Категория: {html.escape(r['category'] or '')}\n"
        f"Дата: {r['created']}\n"
        f"Автор ID: <code>{r['user_id']}</code>\n"
        f"Приоритет: {'⭐ Да' if r['priority'] else 'Нет'}\n\n"
        f"{html.escape(r['content'] or '[Медиа без текста]')}"
    )

    try:
        await context.bot.send_message(
            chat_id=int(admin_chat),
            text=text,
            parse_mode=ParseMode.HTML,
            reply_markup=admin_keyboard(request_id)
        )

        if r["media_type"] == "photo":
            await context.bot.send_photo(
                chat_id=int(admin_chat),
                photo=r["file_id"],
                caption=f"Медиа обращения #{request_id}"
            )

        elif r["media_type"] == "video":
            await context.bot.send_video(
                chat_id=int(admin_chat),
                video=r["file_id"],
                caption=f"Медиа обращения #{request_id}"
            )

    except Exception:
        log.exception(
            "Не удалось отправить обращение в админскую группу"
        )


# ============================================================
# ПУБЛИКАЦИИ
# ============================================================

async def publish_to_channel(context, r):
    text = (
        "🌑 <b>Тень Фастова</b>\n\n"
        f"{html.escape(r['content'] or '')}\n\n"
        f"📁 {html.escape(r['category'] or '')}"
    )

    target = channel()

    if r["media_type"] == "photo":
        caption = text if len(text) <= 1024 else (
            "🌑 <b>Тень Фастова</b>\n"
            f"📁 {html.escape(r['category'] or '')}"
        )

        await context.bot.send_photo(
            chat_id=target,
            photo=r["file_id"],
            caption=caption,
            parse_mode=ParseMode.HTML
        )

        if len(text) > 1024:
            await context.bot.send_message(
                chat_id=target,
                text=text,
                parse_mode=ParseMode.HTML
            )

    elif r["media_type"] == "video":
        caption = text if len(text) <= 1024 else (
            "🌑 <b>Тень Фастова</b>\n"
            f"📁 {html.escape(r['category'] or '')}"
        )

        await context.bot.send_video(
            chat_id=target,
            video=r["file_id"],
            caption=caption,
            parse_mode=ParseMode.HTML
        )

        if len(text) > 1024:
            await context.bot.send_message(
                chat_id=target,
                text=text,
                parse_mode=ParseMode.HTML
            )

    else:
        await context.bot.send_message(
            chat_id=target,
            text=text,
            parse_mode=ParseMode.HTML
        )


async def publish_request(request_id, message, context, admin_id):
    # Атомарно меняем статус: только один администратор
    # сможет начать публикацию.
    cur = db.execute(
        "UPDATE requests SET status='publishing',admin_id=? "
        "WHERE id=? AND status='accepted'",
        (admin_id, request_id)
    )
    db.commit()

    if cur.rowcount != 1:
        await message.reply_text(
            "Обращение уже обрабатывается или не принято."
        )
        return

    r = get_request(request_id)

    if not r:
        return

    try:
        await publish_to_channel(context, r)

        db.execute(
            "UPDATE requests SET status='published',published=? "
            "WHERE id=? AND status='publishing'",
            (now(), request_id)
        )

        db.execute(
            "DELETE FROM scheduled WHERE request_id=?",
            (request_id,)
        )

        db.commit()

        log_action(
            admin_id,
            "Опубликовал обращение",
            request_id
        )

        await message.reply_text(
            f"📢 Обращение #{request_id} опубликовано."
        )

        await notify_user(
            r["user_id"],
            f"📢 Твоё обращение #{request_id} опубликовано!"
        )

    except Exception:
        log.exception("Ошибка публикации")

        db.execute(
            "UPDATE requests SET status='accepted' "
            "WHERE id=? AND status='publishing'",
            (request_id,)
        )
        db.commit()

        await message.reply_text(
            "Не удалось опубликовать. Проверь права бота в канале."
        )


async def scheduled_publish(context):
    request_id = context.job.data

    cur = db.execute(
        "UPDATE requests SET status='publishing' "
        "WHERE id=? AND status='accepted'",
        (request_id,)
    )
    db.commit()

    if cur.rowcount != 1:
        db.execute(
            "DELETE FROM scheduled WHERE request_id=?",
            (request_id,)
        )
        db.commit()
        return

    r = get_request(request_id)

    if not r:
        return

    try:
        await publish_to_channel(context, r)

        db.execute(
            "UPDATE requests SET status='published',published=? "
            "WHERE id=? AND status='publishing'",
            (now(), request_id)
        )

        db.execute(
            "DELETE FROM scheduled WHERE request_id=?",
            (request_id,)
        )

        db.commit()

        log_action(
            OWNER_ID,
            "Выполнил отложенную публикацию",
            request_id
        )

        await notify_user(
            r["user_id"],
            f"📢 Твоё обращение #{request_id} опубликовано!"
        )

    except Exception:
        log.exception("Ошибка отложенной публикации")

        db.execute(
            "UPDATE requests SET status='accepted' "
            "WHERE id=? AND status='publishing'",
            (request_id,)
        )
        db.commit()


async def restore_scheduled(app):
    rows = db.execute(
        "SELECT * FROM scheduled"
    ).fetchall()

    for row in rows:
        try:
            publish_at = datetime.fromisoformat(
                row["publish_at"]
            )

            delay = max(
                0,
                (publish_at - datetime.now(timezone.utc)).total_seconds()
            )

            app.job_queue.run_once(
                scheduled_publish,
                when=delay,
                data=row["request_id"],
                name=f"publish_{row['request_id']}"
            )

        except Exception:
            log.exception(
                "Не удалось восстановить отложенную публикацию"
            )


async def post_init(app):
    await restore_scheduled(app)


# ============================================================
# АДМИНСКИЕ КОМАНДЫ
# ============================================================

async def setadmin(update, context):
    if not is_owner(update.effective_user.id):
        return

    chat = update.effective_chat

    if chat.type == "private":
        await update.message.reply_text(
            "Используй /setadmin в своей админской группе."
        )
        return

    set_setting("admin_chat", chat.id)

    await update.message.reply_text(
        f"✅ Админская группа подключена.\nID: {chat.id}"
    )


async def admin_status(update, context):
    if not is_admin(update.effective_user.id):
        return

    await update.message.reply_text(
        f"🌑 {BOT_NAME}\n"
        f"Канал: {channel()}\n"
        f"Админская группа: "
        f"{setting('admin_chat', 'не подключена')}\n"
        f"Обслуживание: "
        f"{'включено' if setting('maintenance') == '1' else 'выключено'}"
    )


async def pending(update, context):
    if not is_admin(update.effective_user.id):
        return

    rows = db.execute(
        "SELECT * FROM requests WHERE status='pending' "
        "ORDER BY priority DESC,id ASC LIMIT 20"
    ).fetchall()

    if not rows:
        await update.message.reply_text(
            "Новых обращений нет."
        )
        return

    for r in rows:
        text = (
            f"📩 <b>Обращение #{r['id']}</b>\n"
            f"Категория: {html.escape(r['category'] or '')}\n"
            f"Автор ID: <code>{r['user_id']}</code>\n"
            f"Приоритет: {'⭐' if r['priority'] else 'обычный'}\n\n"
            f"{html.escape(r['content'] or '[Медиа]')}"
        )

        await update.message.reply_text(
            text,
            parse_mode=ParseMode.HTML,
            reply_markup=admin_keyboard(r["id"])
        )


async def stats(update, context):
    if not is_admin(update.effective_user.id):
        return

    users = db.execute(
        "SELECT COUNT(*) n FROM users"
    ).fetchone()["n"]

    total = db.execute(
        "SELECT COUNT(*) n FROM requests"
    ).fetchone()["n"]

    published = db.execute(
        "SELECT COUNT(*) n FROM requests WHERE status='published'"
    ).fetchone()["n"]

    pending_count = db.execute(
        "SELECT COUNT(*) n FROM requests WHERE status='pending'"
    ).fetchone()["n"]

    complaints = db.execute(
        "SELECT COUNT(*) n FROM requests WHERE category='Жалобы'"
    ).fetchone()["n"]

    await update.message.reply_text(
        "📊 <b>Статистика</b>\n\n"
        f"Пользователей: {users}\n"
        f"Всего обращений: {total}\n"
        f"На проверке: {pending_count}\n"
        f"Опубликовано: {published}\n"
        f"Жалоб: {complaints}",
        parse_mode=ParseMode.HTML
    )


async def userinfo(update, context):
    if not is_admin(update.effective_user.id):
        return

    if not context.args or not context.args[0].isdigit():
        await update.message.reply_text(
            "Использование: /userinfo ID"
        )
        return

    uid = int(context.args[0])

    user = db.execute(
        "SELECT * FROM users WHERE id=?",
        (uid,)
    ).fetchone()

    if not user:
        await update.message.reply_text(
            "Пользователь не найден."
        )
        return

    count = db.execute(
        "SELECT COUNT(*) n FROM requests WHERE user_id=?",
        (uid,)
    ).fetchone()["n"]

    await update.message.reply_text(
        f"👤 Пользователь\n"
        f"ID: {uid}\n"
        f"Имя: {user['first_name'] or ''}\n"
        f"Username: @{user['username'] or 'нет'}\n"
        f"Первый запуск: {user['joined']}\n"
        f"Обращений: {count}\n"
        f"Заблокирован: {'да' if is_banned(uid) else 'нет'}"
    )


async def ownerstats(update, context):
    if not is_owner(update.effective_user.id):
        return

    await stats(update, context)


async def maintenance(update, context):
    if not is_owner(update.effective_user.id):
        return

    if not context.args or context.args[0] not in ("on", "off"):
        await update.message.reply_text(
            "Использование: /maintenance on или /maintenance off"
        )
        return

    value = "1" if context.args[0] == "on" else "0"

    set_setting("maintenance", value)

    log_action(
        OWNER_ID,
        "Изменил режим технических работ"
    )

    await update.message.reply_text(
        "🛠 Технические работы включены."
        if value == "1"
        else "✅ Технические работы выключены."
    )


async def setchannel(update, context):
    if not is_owner(update.effective_user.id):
        return

    if not context.args:
        await update.message.reply_text(
            "Использование: /setchannel @channel"
        )
        return

    new_channel = context.args[0]

    set_setting("channel", new_channel)

    log_action(OWNER_ID, "Изменил канал")

    await update.message.reply_text(
        f"✅ Канал изменён: {html.escape(new_channel)}"
    )


async def addadmin(update, context):
    if not is_owner(update.effective_user.id):
        return

    if not context.args or not context.args[0].isdigit():
        await update.message.reply_text(
            "Использование: /addadmin ID"
        )
        return

    uid = int(context.args[0])

    if uid == OWNER_ID:
        await update.message.reply_text(
            "Владелец уже имеет все права."
        )
        return

    db.execute(
        "INSERT OR IGNORE INTO admins(id) VALUES(?)",
        (uid,)
    )
    db.commit()

    log_action(
        OWNER_ID,
        f"Назначил администратора {uid}"
    )

    await update.message.reply_text(
        f"✅ Пользователь {uid} назначен администратором."
    )


async def deladmin(update, context):
    if not is_owner(update.effective_user.id):
        return

    if not context.args or not context.args[0].isdigit():
        await update.message.reply_text(
            "Использование: /deladmin ID"
        )
        return

    uid = int(context.args[0])

    if uid == OWNER_ID:
        await update.message.reply_text(
            "Нельзя удалить владельца."
        )
        return

    db.execute(
        "DELETE FROM admins WHERE id=?",
        (uid,)
    )
    db.commit()

    log_action(
        OWNER_ID,
        f"Снял администратора {uid}"
    )

    await update.message.reply_text(
        f"Администратор {uid} удалён."
    )


async def admins_command(update, context):
    if not is_owner(update.effective_user.id):
        return

    rows = db.execute(
        "SELECT id FROM admins ORDER BY id"
    ).fetchall()

    result = "👑 <b>Администраторы</b>\n\n"
    result += f"Владелец: <code>{OWNER_ID}</code>\n"

    for row in rows:
        result += (
            f"Администратор: <code>{row['id']}</code>\n"
        )

    await update.message.reply_text(
        result,
        parse_mode=ParseMode.HTML
    )


async def search_users(update, context):
    if not is_admin(update.effective_user.id):
        return

    if not context.args:
        await update.message.reply_text(
            "Использование: /searchuser имя или ID"
        )
        return

    query = " ".join(context.args)

    rows = db.execute(
        "SELECT * FROM users "
        "WHERE first_name LIKE ? OR username LIKE ? "
        "OR CAST(id AS TEXT)=? LIMIT 15",
        (f"%{query}%", f"%{query}%", query)
    ).fetchall()

    if not rows:
        await update.message.reply_text(
            "Пользователи не найдены."
        )
        return

    result = "🔎 <b>Пользователи</b>\n\n"

    for u in rows:
        result += (
            f"{html.escape(u['first_name'] or '')} · "
            f"@{html.escape(u['username'] or 'нет')} · "
            f"<code>{u['id']}</code>\n"
        )

    await update.message.reply_text(
        result,
        parse_mode=ParseMode.HTML
    )


async def broadcast(update, context):
    if not is_owner(update.effective_user.id):
        return

    text = " ".join(context.args)

    if not text:
        await update.message.reply_text(
            "Использование: /broadcast текст объявления"
        )
        return

    users = db.execute(
        "SELECT id FROM users WHERE notifications=1"
    ).fetchall()

    sent = 0
    failed = 0

    for row in users:
        try:
            await context.bot.send_message(
                row["id"],
                f"📢 <b>Объявление</b>\n\n{html.escape(text)}",
                parse_mode=ParseMode.HTML
            )

            sent += 1
            await asyncio.sleep(0.05)

        except Exception:
            failed += 1

    await update.message.reply_text(
        f"Рассылка завершена.\n"
        f"Отправлено: {sent}\n"
        f"Не доставлено: {failed}"
    )


async def backup(update, context):
    if not is_owner(update.effective_user.id):
        return

    db.commit()

    backup_name = (
        f"backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db"
    )

    target = sqlite3.connect(backup_name)

    try:
        db.backup(target)
    finally:
        target.close()

    try:
        with open(backup_name, "rb") as file:
            await update.message.reply_document(
                file,
                filename=backup_name
            )
    finally:
        if os.path.exists(backup_name):
            os.remove(backup_name)


async def admin_logs(update, context):
    if not is_admin(update.effective_user.id):
        return

    rows = db.execute(
        "SELECT * FROM logs ORDER BY id DESC LIMIT 20"
    ).fetchall()

    if not rows:
        await update.message.reply_text(
            "Журнал пока пуст."
        )
        return

    result = "📋 <b>Последние действия администрации</b>\n\n"

    for r in rows:
        result += (
            f"Админ: {r['admin_id']} · "
            f"{html.escape(r['action'] or '')} · "
            f"Обращение: {r['request_id']} · "
            f"{r['created']}\n"
        )

    await update.message.reply_text(
        result,
        parse_mode=ParseMode.HTML
    )


async def ban_user(update, context):
    if not is_admin(update.effective_user.id):
        return

    if not context.args or not context.args[0].isdigit():
        await update.message.reply_text(
            "Использование: /ban ID"
        )
        return

    uid = int(context.args[0])

    if is_owner(uid) or is_admin(uid):
        await update.message.reply_text(
            "Нельзя заблокировать владельца или администратора."
        )
        return

    reason = " ".join(context.args[1:]) or "Причина не указана"

    db.execute(
        "INSERT OR REPLACE INTO bans(user_id,reason,admin_id,created) "
        "VALUES(?,?,?,?)",
        (uid, reason[:500], update.effective_user.id, now())
    )
    db.commit()

    log_action(
        update.effective_user.id,
        f"Заблокировал пользователя {uid}"
    )

    await update.message.reply_text(
        f"🚫 Пользователь {uid} заблокирован."
    )


async def unban_user(update, context):
    if not is_admin(update.effective_user.id):
        return

    if not context.args or not context.args[0].isdigit():
        await update.message.reply_text(
            "Использование: /unban ID"
        )
        return

    uid = int(context.args[0])

    db.execute(
        "DELETE FROM bans WHERE user_id=?",
        (uid,)
    )
    db.commit()

    log_action(
        update.effective_user.id,
        f"Разблокировал пользователя {uid}"
    )

    await update.message.reply_text(
        f"✅ Пользователь {uid} разблокирован."
    )


# ============================================================
# АНОНИМНЫЕ ОПРОСЫ
# ============================================================

async def newpoll(update, context):
    if not is_admin(update.effective_user.id):
        return

    raw = " ".join(context.args)
    parts = [x.strip() for x in raw.split("|")]

    if len(parts) < 3 or len(parts) > 11:
        await update.message.reply_text(
            "Формат:\n"
            "/newpoll Вопрос | Вариант 1 | Вариант 2\n\n"
            "Можно добавить до 10 вариантов."
        )
        return

    question = parts[0]
    options = parts[1:]

    if len(question) > 300 or any(len(x) > 100 for x in options):
        await update.message.reply_text(
            "Слишком длинный вопрос или вариант ответа."
        )
        return

    try:
        poll_message = await context.bot.send_poll(
            chat_id=channel(),
            question=question,
            options=options,
            is_anonymous=True,
            allows_multiple_answers=False
        )

        poll = poll_message.poll

        db.execute(
            "INSERT INTO polls(poll_id,chat_id,message_id,question,created) "
            "VALUES(?,?,?,?,?)",
            (
                poll.id,
                poll_message.chat_id,
                poll_message.message_id,
                question,
                now()
            )
        )
        db.commit()

        log_action(
            update.effective_user.id,
            "Создал анонимный опрос"
        )

        await update.message.reply_text(
            f"📊 Анонимный опрос опубликован.\n"
            f"ID опроса: {poll.id}"
        )

    except Exception:
        log.exception("Ошибка создания опроса")

        await update.message.reply_text(
            "Не удалось создать опрос. Проверь права бота в канале."
        )


async def closepoll(update, context):
    if not is_admin(update.effective_user.id):
        return

    if not context.args:
        await update.message.reply_text(
            "Использование: /closepoll ID"
        )
        return

    poll_id = context.args[0]

    row = db.execute(
        "SELECT * FROM polls WHERE poll_id=?",
        (poll_id,)
    ).fetchone()

    if not row:
        await update.message.reply_text(
            "Опрос не найден."
        )
        return

    try:
        await context.bot.stop_poll(
            chat_id=row["chat_id"],
            message_id=row["message_id"]
        )

        db.execute(
            "DELETE FROM polls WHERE poll_id=?",
            (poll_id,)
        )
        db.commit()

        await update.message.reply_text(
            "✅ Опрос завершён."
        )

    except Exception:
        log.exception("Ошибка завершения опроса")

        await update.message.reply_text(
            "Не удалось завершить опрос."
        )


# ============================================================
# ЭКСПОРТ ДАННЫХ
# ============================================================

async def export_data(update, context):
    if not is_owner(update.effective_user.id):
        return

    rows = db.execute(
        "SELECT * FROM requests ORDER BY id"
    ).fetchall()

    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow([
        "ID",
        "User ID",
        "Category",
        "Content",
        "Status",
        "Created",
        "Published"
    ])

    for r in rows:
        writer.writerow([
            r["id"],
            r["user_id"],
            r["category"],
            r["content"],
            r["status"],
            r["created"],
            r["published"]
        ])

    file = io.BytesIO(
        output.getvalue().encode("utf-8-sig")
    )
    file.name = "requests_export.csv"

    await update.message.reply_document(
        file,
        filename="requests_export.csv"
    )


# ============================================================
# ОШИБКИ И ЗАПУСК
# ============================================================

async def error_handler(update, context):
    log.error(
        "Ошибка при обработке обновления",
        exc_info=context.error
    )


def main():
    global application

    if not TOKEN:
        raise RuntimeError(
            "Не задан BOT_TOKEN. Добавь новый токен "
            "в Environment Variables."
        )

    init_db()

    application = (
        Application.builder()
        .token(TOKEN)
        .post_init(post_init)
        .build()
    )

    # Пользовательские команды
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("id", id_command))
    application.add_handler(CommandHandler("rules", rules_command))
    application.add_handler(CommandHandler("about", about_command))
    application.add_handler(CommandHandler("cancel", cancel))
    application.add_handler(
        CommandHandler("my_requests", my_requests_command)
    )

    # Администраторские команды
    application.add_handler(CommandHandler("setadmin", setadmin))
    application.add_handler(CommandHandler("admin_status", admin_status))
    application.add_handler(CommandHandler("stats", stats))
    application.add_handler(CommandHandler("pending", pending))
    application.add_handler(CommandHandler("userinfo", userinfo))
    application.add_handler(CommandHandler("ownerstats", ownerstats))
    application.add_handler(CommandHandler("maintenance", maintenance))
    application.add_handler(CommandHandler("setchannel", setchannel))
    application.add_handler(CommandHandler("addadmin", addadmin))
    application.add_handler(CommandHandler("deladmin", deladmin))
    application.add_handler(CommandHandler("admins", admins_command))
    application.add_handler(CommandHandler("searchuser", search_users))
    application.add_handler(CommandHandler("broadcast", broadcast))
    application.add_handler(CommandHandler("backup", backup))
    application.add_handler(CommandHandler("logs", admin_logs))
    application.add_handler(CommandHandler("ban", ban_user))
    application.add_handler(CommandHandler("unban", unban_user))
    application.add_handler(CommandHandler("newpoll", newpoll))
    application.add_handler(CommandHandler("closepoll", closepoll))
    application.add_handler(CommandHandler("export", export_data))

    # Кнопки и сообщения
    application.add_handler(
        CallbackQueryHandler(callbacks)
    )

    application.add_handler(
        MessageHandler(
            filters.ChatType.PRIVATE & ~filters.COMMAND,
            receive_message
        )
    )

    application.add_error_handler(error_handler)

    print(f"{BOT_NAME} запущен.")

    application.run_polling()


if __name__ == "__main__":
    main()
