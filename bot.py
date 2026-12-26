import os
import html
import csv
import io
import asyncio
import logging
import sqlite3
import random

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

TOKEN = "9174878200:AAGSp7w5NZmZ7GgIdWmLwO1iw8VMy9eMj2M"

OWNER_ID = 8987344203

DEFAULT_CHANNEL = "@antishepotomFastiv"

BOT_NAME = "Тень Фастова 3.0"

DB_FILE = "ten_fastova.db"


# ============================================================
# ЛОГИ
# ============================================================

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(message)s",
    level=logging.INFO
)

log = logging.getLogger(__name__)


# ============================================================
# БАЗА ДАННЫХ
# ============================================================

db = sqlite3.connect(
    DB_FILE,
    check_same_thread=False
)

db.row_factory = sqlite3.Row

db.execute(
    "PRAGMA journal_mode=WAL"
)

db.execute(
    "PRAGMA busy_timeout=5000"
)

application = None


# ============================================================
# ИНИЦИАЛИЗАЦИЯ БД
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

    CREATE TABLE IF NOT EXISTS diary (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        content TEXT,
        created TEXT
    );

    CREATE TABLE IF NOT EXISTS confessions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        content TEXT,
        created TEXT
    );

    CREATE TABLE IF NOT EXISTS stories (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        content TEXT,
        created TEXT
    );

    CREATE TABLE IF NOT EXISTS quotes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        content TEXT,
        author TEXT,
        created TEXT
    );

    CREATE TABLE IF NOT EXISTS advice (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        question TEXT,
        answer TEXT,
        created TEXT
    );

    CREATE TABLE IF NOT EXISTS announcements (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        content TEXT,
        created TEXT
    );

    CREATE TABLE IF NOT EXISTS time_capsules (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        content TEXT,
        open_at TEXT,
        created TEXT
    );

    CREATE TABLE IF NOT EXISTS photo_battles (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user1 INTEGER,
        photo1 TEXT,
        user2 INTEGER,
        photo2 TEXT,
        votes1 INTEGER DEFAULT 0,
        votes2 INTEGER DEFAULT 0,
        status TEXT DEFAULT 'waiting',
        created TEXT
    );

    CREATE TABLE IF NOT EXISTS places (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT,
        hint TEXT,
        answer TEXT,
        created TEXT
    );

    CREATE TABLE IF NOT EXISTS notices (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        content TEXT,
        created TEXT
    );

    CREATE TABLE IF NOT EXISTS reports (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        request_id INTEGER,
        reason TEXT,
        status TEXT DEFAULT 'pending',
        created TEXT,
        admin_id INTEGER
    );

    CREATE TABLE IF NOT EXISTS favorites (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        request_id INTEGER,
        created TEXT
    );

    CREATE TABLE IF NOT EXISTS reactions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        request_id INTEGER,
        reaction TEXT,
        created TEXT,
        UNIQUE(user_id, request_id)
    );

    CREATE TABLE IF NOT EXISTS suggestions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        content TEXT,
        status TEXT DEFAULT 'pending',
        created TEXT,
        admin_id INTEGER
    );

    CREATE TABLE IF NOT EXISTS achievements (
        user_id INTEGER PRIMARY KEY,
        sent_count INTEGER DEFAULT 0,
        published_count INTEGER DEFAULT 0,
        games_count INTEGER DEFAULT 0,
        diary_count INTEGER DEFAULT 0,
        rating_count INTEGER DEFAULT 0,
        last_updated TEXT
    );

    CREATE TABLE IF NOT EXISTS drafts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        category TEXT,
        content TEXT,
        created TEXT,
        updated TEXT
    );

    CREATE TABLE IF NOT EXISTS admin_notes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        admin_id INTEGER,
        user_id INTEGER,
        note TEXT,
        created TEXT
    );

    CREATE TABLE IF NOT EXISTS admin_permissions (
        user_id INTEGER PRIMARY KEY,
        can_moderate INTEGER DEFAULT 1,
        can_ban INTEGER DEFAULT 0,
        can_broadcast INTEGER DEFAULT 0,
        can_manage_admins INTEGER DEFAULT 0,
        can_settings INTEGER DEFAULT 0
    );

    CREATE TABLE IF NOT EXISTS daily_stats (
        date TEXT PRIMARY KEY,
        users INTEGER DEFAULT 0,
        requests INTEGER DEFAULT 0,
        published INTEGER DEFAULT 0,
        rejected INTEGER DEFAULT 0
    );

    CREATE TABLE IF NOT EXISTS user_actions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        action TEXT,
        created TEXT
    );

    CREATE TABLE IF NOT EXISTS daily_questions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        question TEXT,
        answer TEXT,
        created TEXT
    );

    CREATE TABLE IF NOT EXISTS secret_tasks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        task TEXT,
        created TEXT
    );

    CREATE TABLE IF NOT EXISTS reports_public (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        request_id INTEGER,
        reason TEXT,
        created TEXT
    );
    """)

    db.commit()


# ============================================================
# ВРЕМЯ
# ============================================================

def now():

    return datetime.now(
        timezone.utc
    ).strftime(
        "%d.%m.%Y %H:%M UTC"
    )


def iso_now():

    return datetime.now(
        timezone.utc
    ).isoformat()


# ============================================================
# НАСТРОЙКИ
# ============================================================

def setting(
    key,
    default=""
):

    row = db.execute(
        """
        SELECT value
        FROM settings
        WHERE key=?
        """,
        (key,)
    ).fetchone()

    if row:
        return row["value"]

    return default


def set_setting(
    key,
    value
):

    db.execute(
        """
        INSERT OR REPLACE INTO settings(
            key,
            value
        )
        VALUES(?, ?)
        """,
        (
            key,
            str(value)
        )
    )

    db.commit()


def channel():

    return setting(
        "channel",
        DEFAULT_CHANNEL
    )


# ============================================================
# ПРОВЕРКИ
# ============================================================

def is_owner(
    user_id
):

    return user_id == OWNER_ID


def is_admin(
    user_id
):

    if not user_id:
        return False

    if is_owner(user_id):
        return True

    row = db.execute(
        """
        SELECT 1
        FROM admins
        WHERE id=?
        """,
        (user_id,)
    ).fetchone()

    return row is not None


def is_banned(
    user_id
):

    row = db.execute(
        """
        SELECT 1
        FROM bans
        WHERE user_id=?
        """,
        (user_id,)
    ).fetchone()

    return row is not None


def is_admin_chat(
    update
):

    chat = update.effective_chat

    admin_chat = setting(
        "admin_chat",
        ""
    )

    if not chat:
        return False

    if not admin_chat:
        return False

    return str(chat.id) == str(
        admin_chat
    )


# ============================================================
# ЖУРНАЛ АДМИНИСТРАТОРОВ
# ============================================================

def log_action(
    admin_id,
    action,
    request_id=None
):

    db.execute(
        """
        INSERT INTO logs(
            admin_id,
            action,
            request_id,
            created
        )
        VALUES(?,?,?,?)
        """,
        (
            admin_id,
            action,
            request_id,
            now()
        )
    )

    db.commit()


# ============================================================
# СОХРАНЕНИЕ ПОЛЬЗОВАТЕЛЯ
# ============================================================

def save_user(
    user
):

    if not user:
        return

    db.execute(
        """
        INSERT OR IGNORE INTO users(
            id,
            username,
            first_name,
            joined
        )
        VALUES(?,?,?,?)
        """,
        (
            user.id,
            user.username,
            user.first_name,
            now()
        )
    )

    db.execute(
        """
        UPDATE users
        SET username=?,
            first_name=?
        WHERE id=?
        """,
        (
            user.username,
            user.first_name,
            user.id
        )
    )

    db.commit()


# ============================================================
# ЗАПРОС
# ============================================================

def get_request(
    request_id
):

    return db.execute(
        """
        SELECT *
        FROM requests
        WHERE id=?
        """,
        (request_id,)
    ).fetchone()


# ============================================================
# GUARD
# ============================================================

def guard(
    update
):

    user = update.effective_user

    if not user:
        return False

    if is_banned(user.id):
        return False

    if is_admin(user.id):
        return True

    if setting(
        "maintenance"
    ) == "1":

        return False

    return True


# ============================================================
# ЗАЩИТА АДМИН-ЧАТА
# ============================================================

def admin_message_should_be_ignored(
    update
):

    if not is_admin_chat(update):
        return False

    user = update.effective_user

    if not user:
        return True

    if is_admin(user.id):
        return True

    return False


# ============================================================
# ОТКАЗ
# ============================================================

async def deny(
    update
):

    message = update.effective_message

    if not message:
        return

    user = update.effective_user

    if user and is_banned(
        user.id
    ):

        await message.reply_text(
            "🚫 Тебе ограничен доступ к боту."
        )

    else:

        await message.reply_text(
            "🛠 Бот временно находится "
            "на техническом обслуживании."
        )


# ============================================================
# УВЕДОМЛЕНИЕ
# ============================================================

async def notify_user(
    user_id,
    text
):

    row = db.execute(
        """
        SELECT notifications
        FROM users
        WHERE id=?
        """,
        (user_id,)
    ).fetchone()

    if not row:
        return

    if not row["notifications"]:
        return

    try:

        await application.bot.send_message(
            chat_id=user_id,
            text=text,
            parse_mode=ParseMode.HTML
        )

    except Exception:

        log.warning(
            "Не удалось уведомить пользователя %s",
            user_id
        )


# ============================================================
# ПРАВИЛА
# ============================================================

RULES_TEXT = (
    "📜 <b>ПРАВИЛА «ТЕНИ ФАСТОВА»</b>\n\n"

    "1. <b>Не нарушать личные границы.</b>\n"
    "Не публиковать фото и видео с конкретными "
    "людьми без их согласия.\n\n"

    "2. <b>Не заниматься незаконной рекламой.</b>\n"
    "Запрещена реклама казино, магазинов и сервисов "
    "18+/16+ и другого подобного контента.\n\n"

    "3. <b>Не использовать запрещённые материалы.</b>\n"
    "Запрещены видео с тяжёлыми телесными травмами, "
    "а также материалы откровенного характера.\n\n"

    "4. <b>Не спамить и не засорять чат.</b>\n"
    "Не отправляйте одинаковые сообщения и не "
    "создавайте лишнюю нагрузку на бота.\n\n"

    "5. <b>Не унижать администрацию и не использовать "
    "шантаж.</b>\n"
    "Оскорбления, давление и угрозы администрации "
    "не допускаются.\n\n"

    "6. <b>Следовать правилам и инструкциям администрации.</b>\n"
    "Администрация может отклонить публикацию, если "
    "она нарушает правила проекта.\n\n"

    "7. <b>Ответственность за сообщение несёт его автор.</b>\n"
    "Администрация не отвечает за содержание сообщений, "
    "которые отправляют пользователи. Каждый пользователь "
    "самостоятельно отвечает за свои публикации.\n\n"

    "⚠️ <b>Важно:</b> сообщение может быть отклонено "
    "без публикации, если оно нарушает правила проекта "
    "или требования администрации."
)


def rules_keyboard():

    return InlineKeyboardMarkup([

        [
            InlineKeyboardButton(
                "✅ Я ознакомился",
                callback_data="rules_accept"
            )
        ],

        [
            InlineKeyboardButton(
                "⬅️ В главное меню",
                callback_data="home"
            )
        ]

    ])


async def show_rules(
    update,
    edit=False
):

    text = RULES_TEXT

    if edit:

        query = update.callback_query

        await query.edit_message_text(
            text,
            parse_mode=ParseMode.HTML,
            reply_markup=rules_keyboard()
        )

    else:

        await update.effective_message.reply_text(
            text,
            parse_mode=ParseMode.HTML,
            reply_markup=rules_keyboard()
        )


# ============================================================
# ГЛАВНОЕ МЕНЮ
# ============================================================

def main_keyboard():

    return InlineKeyboardMarkup([

        [
            InlineKeyboardButton(
                "📨 Новое обращение",
                callback_data="new"
            )
        ],

        [
            InlineKeyboardButton(
                "🌑 Анонимность",
                callback_data="menu:anon"
            ),

            InlineKeyboardButton(
                "🎮 Игры",
                callback_data="menu:games"
            )
        ],

        [
            InlineKeyboardButton(
                "👥 Сообщество",
                callback_data="menu:community"
            ),

            InlineKeyboardButton(
                "🕰 Время",
                callback_data="menu:time"
            )
        ],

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

        [
            InlineKeyboardButton(
                "👤 Мой профиль",
                callback_data="profile"
            ),

            InlineKeyboardButton(
                "🎲 Случайное",
                callback_data="random_feature"
            )
        ],

        [
            InlineKeyboardButton(
                "⚙️ Настройки",
                callback_data="settings"
            ),

            InlineKeyboardButton(
                "⭐ Оценить",
                callback_data="rate"
            )
        ],

        [
            InlineKeyboardButton(
                "📜 Правила",
                callback_data="rules"
            ),

            InlineKeyboardButton(
                "ℹ️ Помощь",
                callback_data="help"
            )
        ]

    ])


# ============================================================
# МЕНЮ РАЗДЕЛОВ
# ============================================================

def section_keyboard(
    section
):

    menus = {

        "anon": [

            [
                InlineKeyboardButton(
                    "📖 Анонимный дневник",
                    callback_data="diary"
                )
            ],

            [
                InlineKeyboardButton(
                    "🤫 Исповедь",
                    callback_data="confession"
                )
            ],

            [
                InlineKeyboardButton(
                    "🧠 Анонимный советчик",
                    callback_data="advice"
                )
            ],

            [
                InlineKeyboardButton(
                    "📦 Секретный ящик",
                    callback_data="secret_box"
                )
            ],

            [
                InlineKeyboardButton(
                    "🎭 Тайная комната",
                    callback_data="secret_room"
                )
            ]

        ],

        "games": [

            [

                InlineKeyboardButton(
                    "🎡 Колесо фортуны",
                    callback_data="wheel"
                ),

                InlineKeyboardButton(
                    "🎲 Случайная правда",
                    callback_data="truth"
                )

            ],

            [

                InlineKeyboardButton(
                    "📸 Битва фотографий",
                    callback_data="photo_battle"
                )

            ],

            [

                InlineKeyboardButton(
                    "🕵️ Угадай место",
                    callback_data="guess_place"
                )

            ],

            [

                InlineKeyboardButton(
                    "🏆 Анонимный рейтинг",
                    callback_data="rating_board"
                )

            ]

        ],

        "community": [

            [

                InlineKeyboardButton(
                    "📚 Продолжи историю",
                    callback_data="story"
                )

            ],

            [

                InlineKeyboardButton(
                    "📚 История подписчика",
                    callback_data="subscriber_story"
                )

            ],

            [

                InlineKeyboardButton(
                    "📌 Доска объявлений",
                    callback_data="notice_board"
                )

            ],

            [

                InlineKeyboardButton(
                    "💬 Цитата дня",
                    callback_data="quote"
                )

            ],

            [

                InlineKeyboardButton(
                    "💡 Предложить функцию",
                    callback_data="suggestion"
                )

            ]

        ],

        "time": [

            [

                InlineKeyboardButton(
                    "⏳ Машина времени",
                    callback_data="time_machine"
                )

            ],

            [

                InlineKeyboardButton(
                    "🕰 Капсула времени",
                    callback_data="time_capsule"
                )

            ]

        ]

    }

    buttons = menus.get(
        section,
        []
    )

    buttons.append([

        InlineKeyboardButton(
            "⬅️ В главное меню",
            callback_data="home"
        )

    ])

    return InlineKeyboardMarkup(
        buttons
    )


def back_keyboard():

    return InlineKeyboardMarkup([

        [

            InlineKeyboardButton(
                "⬅️ В главное меню",
                callback_data="home"
            )

        ]

    ])


# ============================================================
# КАТЕГОРИИ
# ============================================================

def categories_keyboard():

    categories = [

        (
            "💙 Признание",
            "Признание"
        ),

        (
            "👀 Ищу тебя",
            "Ищу тебя"
        ),

        (
            "❓ Вопрос",
            "Вопрос"
        ),

        (
            "😤 Накипело",
            "Накипело"
        ),

        (
            "🤝 Знакомства",
            "Знакомства"
        ),

        (
            "📰 Новости",
            "Новости"
        ),

        (
            "⚠️ Жалобы",
            "Жалобы"
        ),

        (
            "💡 Предложения",
            "Предложения"
        ),

        (
            "📦 Другое",
            "Другое"
        )

    ]

    buttons = []

    for i in range(
        0,
        len(categories),
        2
    ):

        row = [

            InlineKeyboardButton(
                categories[i][0],
                callback_data=(
                    "cat:"
                    + categories[i][1]
                )
            )

        ]

        if i + 1 < len(categories):

            row.append(

                InlineKeyboardButton(
                    categories[i + 1][0],
                    callback_data=(
                        "cat:"
                        + categories[i + 1][1]
                    )
                )

            )

        buttons.append(row)

    buttons.append([

        InlineKeyboardButton(
            "⬅️ Назад",
            callback_data="home"
        )

    ])

    return InlineKeyboardMarkup(
        buttons
    )


# ============================================================
# АДМИН-ПАНЕЛЬ
# ============================================================

def admin_panel_keyboard(
    user_id=None
):

    buttons = [

        [

            InlineKeyboardButton(
                "📨 На проверке",
                callback_data="adminpanel:pending"
            ),

            InlineKeyboardButton(
                "📊 Статистика",
                callback_data="adminpanel:stats"
            )

        ],

        [

            InlineKeyboardButton(
                "🚨 Жалобы",
                callback_data="adminpanel:reports"
            ),

            InlineKeyboardButton(
                "👮 Администраторы",
                callback_data="adminpanel:admins"
            )

        ],

        [

            InlineKeyboardButton(
                "📋 Журнал",
                callback_data="adminpanel:logs"
            ),

            InlineKeyboardButton(
                "⏰ Отложенные",
                callback_data="adminpanel:scheduled"
            )

        ],

        [

            InlineKeyboardButton(
                "🧰 Управление",
                callback_data="adminpanel:manage"
            ),

            InlineKeyboardButton(
                "⚙️ Настройки",
                callback_data="adminpanel:settings"
            )

        ],

        [

            InlineKeyboardButton(
                "📣 Рассылка",
                callback_data="adminpanel:broadcast"
            )

        ]

    ]

    if (
        user_id is not None
        and is_owner(user_id)
    ):

        buttons.append([

            InlineKeyboardButton(
                "👑 OWNER",
                callback_data="adminpanel:owner"
            )

        ])

    return InlineKeyboardMarkup(
        buttons
    )


def admin_keyboard(
    request_id
):

    return InlineKeyboardMarkup([

        [

            InlineKeyboardButton(
                "✅ ПРИНЯТЬ",
                callback_data=(
                    f"approve:{request_id}"
                )
            ),

            InlineKeyboardButton(
                "❌ ОТКЛОНИТЬ",
                callback_data=(
                    f"reject:{request_id}"
                )
            )

        ],

        [

            InlineKeyboardButton(
                "📝 Причина",
                callback_data=(
                    f"reject_reason:{request_id}"
                )
            ),

            InlineKeyboardButton(
                "🚫 Заблокировать",
                callback_data=(
                    f"ban_request:{request_id}"
                )
            )

        ],

        [

            InlineKeyboardButton(
                "👤 Пользователь",
                callback_data=(
                    f"user_request:{request_id}"
                )
            )

        ]

    ])


# ============================================================
# КОМАНДА RULES
# ============================================================

async def rules_command(
    update,
    context
):

    user = update.effective_user

    if user:
        save_user(user)

    if not guard(update):

        await deny(update)

        return

    await show_rules(update)


# ============================================================
# ПРОФИЛЬ
# ============================================================

def profile_keyboard():

    return InlineKeyboardMarkup([

        [

            InlineKeyboardButton(
                "📂 Мои обращения",
                callback_data="mine"
            )

        ],

        [

            InlineKeyboardButton(
                "🏆 Достижения",
                callback_data="achievements"
            )

        ],

        [

            InlineKeyboardButton(
                "⚙️ Настройки",
                callback_data="settings"
            )

        ],

        [

            InlineKeyboardButton(
                "⬅️ В главное меню",
                callback_data="home"
            )

        ]

    ])


def profile_text(
    user_id
):

    row = db.execute(
        """
        SELECT *
        FROM users
        WHERE id=?
        """,
        (user_id,)
    ).fetchone()

    sent = db.execute(
        """
        SELECT COUNT(*)
        FROM requests
        WHERE user_id=?
        """,
        (user_id,)
    ).fetchone()[0]

    published = db.execute(
        """
        SELECT COUNT(*)
        FROM requests
        WHERE user_id=?
        AND status='published'
        """,
        (user_id,)
    ).fetchone()[0]

    if not row:
        return (
            "👤 <b>Мой профиль</b>\n\n"
            "Профиль пока не создан."
        )

    first_name = html.escape(
        row["first_name"] or "Пользователь"
    )

    notifications = (
        "🔔 включены"
        if row["notifications"]
        else "🔕 выключены"
    )

    return (
        "👤 <b>Мой профиль</b>\n\n"
        f"Имя: <b>{first_name}</b>\n"
        f"ID: <code>{user_id}</code>\n\n"
        f"📨 Отправлено: <b>{sent}</b>\n"
        f"✅ Опубликовано: <b>{published}</b>\n"
        f"🔔 Уведомления: <b>{notifications}</b>\n\n"
        "🔒 Личные данные пользователя не "
        "показываются в опубликованных сообщениях."
    )


async def profile_command(
    update,
    context
):

    if not guard(update):

        await deny(update)

        return

    user = update.effective_user

    save_user(user)

    await update.effective_message.reply_text(

        profile_text(
            user.id
        ),

        parse_mode=ParseMode.HTML,

        reply_markup=profile_keyboard()

    )# ============================================================
# ДОСТИЖЕНИЯ
# ============================================================

def ensure_achievements(
    user_id
):

    row = db.execute(
        """
        SELECT user_id
        FROM achievements
        WHERE user_id=?
        """,
        (user_id,)
    ).fetchone()

    if not row:

        db.execute(
            """
            INSERT INTO achievements(
                user_id,
                last_updated
            )
            VALUES(?,?)
            """,
            (
                user_id,
                now()
            )
        )

        db.commit()


def update_achievements(
    user_id
):

    ensure_achievements(
        user_id
    )

    sent = db.execute(
        """
        SELECT COUNT(*)
        FROM requests
        WHERE user_id=?
        """,
        (user_id,)
    ).fetchone()[0]

    published = db.execute(
        """
        SELECT COUNT(*)
        FROM requests
        WHERE user_id=?
        AND status='published'
        """,
        (user_id,)
    ).fetchone()[0]

    games = db.execute(
        """
        SELECT COUNT(*)
        FROM user_actions
        WHERE user_id=?
        AND action LIKE 'game:%'
        """,
        (user_id,)
    ).fetchone()[0]

    diary = db.execute(
        """
        SELECT COUNT(*)
        FROM diary
        WHERE user_id=?
        """,
        (user_id,)
    ).fetchone()[0]

    ratings = db.execute(
        """
        SELECT COUNT(*)
        FROM ratings
        WHERE user_id=?
        """,
        (user_id,)
    ).fetchone()[0]

    db.execute(
        """
        UPDATE achievements
        SET sent_count=?,
            published_count=?,
            games_count=?,
            diary_count=?,
            rating_count=?,
            last_updated=?
        WHERE user_id=?
        """,
        (
            sent,
            published,
            games,
            diary,
            ratings,
            now(),
            user_id
        )
    )

    db.commit()


def achievements_text(
    user_id
):

    update_achievements(
        user_id
    )

    row = db.execute(
        """
        SELECT *
        FROM achievements
        WHERE user_id=?
        """,
        (user_id,)
    ).fetchone()

    if not row:

        return (
            "🏆 <b>Достижения</b>\n\n"
            "Пока достижений нет."
        )

    achievements = []

    if row["sent_count"] >= 1:

        achievements.append(
            "📨 Первое обращение"
        )

    if row["sent_count"] >= 10:

        achievements.append(
            "📨 10 обращений"
        )

    if row["published_count"] >= 1:

        achievements.append(
            "⭐ Первая публикация"
        )

    if row["published_count"] >= 10:

        achievements.append(
            "⭐ 10 публикаций"
        )

    if row["games_count"] >= 5:

        achievements.append(
            "🎮 Игрок"
        )

    if row["games_count"] >= 25:

        achievements.append(
            "🎮 Игроман"
        )

    if row["diary_count"] >= 1:

        achievements.append(
            "📖 Первая запись в дневнике"
        )

    if row["rating_count"] >= 1:

        achievements.append(
            "⭐ Первый отзыв"
        )

    if not achievements:

        achievements.append(
            "🔒 Пока достижений нет"
        )

    return (
        "🏆 <b>ТВОИ ДОСТИЖЕНИЯ</b>\n\n"
        + "\n".join(
            f"• {item}"
            for item in achievements
        )
        + "\n\n"
        f"📨 Обращений: {row['sent_count']}\n"
        f"⭐ Публикаций: {row['published_count']}\n"
        f"🎮 Игр: {row['games_count']}\n"
        f"📖 Записей дневника: {row['diary_count']}\n"
        f"💬 Отзывов: {row['rating_count']}"
    )


# ============================================================
# СЛУЧАЙНАЯ ФУНКЦИЯ
# ============================================================

RANDOM_FEATURES = [

    (
        "🎡 Колесо фортуны",
        [
            "Сегодня тебе повезёт.",
            "Попробуй ещё раз позже.",
            "Тебя ждёт приятный сюрприз.",
            "Сегодня хороший день для нового решения.",
            "Лучше немного подождать.",
            "Всё может измениться неожиданно.",
            "Попробуй сделать первый шаг.",
            "Сегодня стоит довериться интуиции."
        ]
    ),

    (
        "💭 Мысль дня",
        [
            "Иногда маленький шаг важнее большого плана.",
            "Не каждая история заканчивается там, где ты ожидаешь.",
            "Хорошие идеи часто начинаются с простого вопроса.",
            "Иногда полезно просто остановиться и подумать.",
            "Каждый день может стать началом чего-то нового."
        ]
    ),

    (
        "🎲 Случайный совет",
        [
            "Не откладывай важный разговор надолго.",
            "Попробуй сегодня сделать что-нибудь по-новому.",
            "Если сомневаешься — сначала собери больше информации.",
            "Не бойся попросить помощи, когда она нужна.",
            "Иногда лучший выбор — немного отдохнуть."
        ]
    )

]


def random_feature():

    name, values = random.choice(
        RANDOM_FEATURES
    )

    return (
        f"<b>{name}</b>\n\n"
        + random.choice(values)
    )


async def random_feature_command(
    update,
    context
):

    if not guard(update):

        await deny(update)

        return

    user = update.effective_user

    db.execute(
        """
        INSERT INTO user_actions(
            user_id,
            action,
            created
        )
        VALUES(?,?,?)
        """,
        (
            user.id,
            "random_feature",
            now()
        )
    )

    db.commit()

    await update.effective_message.reply_text(

        random_feature(),

        parse_mode=ParseMode.HTML,

        reply_markup=InlineKeyboardMarkup([

            [

                InlineKeyboardButton(
                    "🎲 Ещё раз",
                    callback_data="random_feature"
                )

            ],

            [

                InlineKeyboardButton(
                    "⬅️ В меню",
                    callback_data="home"
                )

            ]

        ])

    )


# ============================================================
# КОМАНДА START
# ============================================================

async def start_command(
    update,
    context
):

    user = update.effective_user

    if not user:
        return

    save_user(user)

    if is_banned(
        user.id
    ):

        await update.effective_message.reply_text(
            "🚫 Тебе ограничен доступ к боту."
        )

        return

    if setting(
        "maintenance"
    ) == "1" and not is_admin(
        user.id
    ):

        await update.effective_message.reply_text(
            "🛠 Бот временно находится "
            "на техническом обслуживании."
        )

        return

    text = (
        "🌑 <b>ТЕНЬ ФАСТОВА 3.0</b>\n\n"
        f"Привет, <b>{html.escape(user.first_name or 'друг')}</b>!\n\n"
        "Здесь ты можешь отправлять анонимные "
        "сообщения, участвовать в играх, читать "
        "истории и пользоваться другими функциями.\n\n"
        "🔒 Перед использованием обязательно "
        "ознакомься с правилами проекта."
    )

    await update.effective_message.reply_text(

        text,

        parse_mode=ParseMode.HTML,

        reply_markup=main_keyboard()

    )


# ============================================================
# HELP
# ============================================================

async def help_command(
    update,
    context
):

    user = update.effective_user

    if user:
        save_user(user)

    if not guard(update):

        await deny(update)

        return

    text = (
        "ℹ️ <b>ПОМОЩЬ</b>\n\n"
        "📨 <b>Новое обращение</b> — отправить "
        "сообщение на модерацию.\n\n"
        "📂 <b>Мои обращения</b> — посмотреть "
        "историю отправленных сообщений.\n\n"
        "🌑 <b>Анонимность</b> — дневник, исповедь, "
        "советчик и другие анонимные функции.\n\n"
        "🎮 <b>Игры</b> — небольшие развлечения.\n\n"
        "👥 <b>Сообщество</b> — истории, цитаты "
        "и предложения.\n\n"
        "🕰 <b>Время</b> — машина и капсула времени.\n\n"
        "📜 <b>Правила</b> — обязательные правила "
        "проекта.\n\n"
        "Если возникла проблема — используй "
        "команду /id и сообщи администрации свой ID."
    )

    await update.effective_message.reply_text(

        text,

        parse_mode=ParseMode.HTML,

        reply_markup=back_keyboard()

    )


# ============================================================
# ABOUT
# ============================================================

async def about_command(
    update,
    context
):

    if not guard(update):

        await deny(update)

        return

    text = (
        "🌑 <b>ТЕНЬ ФАСТОВА</b>\n\n"
        "Версия: <b>3.0</b>\n"
        "Анонимный проект для общения "
        "и публикации сообщений.\n\n"
        "📨 Все пользовательские сообщения "
        "проходят модерацию перед публикацией.\n\n"
        "⚠️ Администрация не несёт ответственности "
        "за содержание пользовательских сообщений."
    )

    await update.effective_message.reply_text(

        text,

        parse_mode=ParseMode.HTML,

        reply_markup=back_keyboard()

    )


# ============================================================
# ID
# ============================================================

async def id_command(
    update,
    context
):

    user = update.effective_user

    if not user:
        return

    save_user(user)

    await update.effective_message.reply_text(

        "🆔 <b>Твой Telegram ID:</b>\n\n"
        f"<code>{user.id}</code>",

        parse_mode=ParseMode.HTML

    )


# ============================================================
# CANCEL
# ============================================================

async def cancel_command(
    update,
    context
):

    user = update.effective_user

    if user:

        context.user_data.clear()

    await update.effective_message.reply_text(

        "❌ Текущее действие отменено.",

        reply_markup=main_keyboard()

    )


# ============================================================
# МОИ ОБРАЩЕНИЯ
# ============================================================

def requests_status_text(
    status
):

    statuses = {

        "pending": "🟡 На модерации",

        "published": "🟢 Опубликовано",

        "rejected": "🔴 Отклонено",

        "scheduled": "⏰ Запланировано"

    }

    return statuses.get(
        status,
        status
    )


async def my_requests_command(
    update,
    context
):

    user = update.effective_user

    if not user:
        return

    if not guard(update):

        await deny(update)

        return

    rows = db.execute(
        """
        SELECT *
        FROM requests
        WHERE user_id=?
        ORDER BY id DESC
        LIMIT 15
        """,
        (user.id,)
    ).fetchall()

    if not rows:

        await update.effective_message.reply_text(

            "📂 <b>Мои обращения</b>\n\n"
            "Ты ещё ничего не отправлял.",

            parse_mode=ParseMode.HTML,

            reply_markup=back_keyboard()

        )

        return

    lines = [

        "📂 <b>МОИ ОБРАЩЕНИЯ</b>\n"

    ]

    for row in rows:

        content = (
            row["content"]
            or "Медиа"
        )

        content = html.escape(
            content[:70]
        )

        lines.append(

            f"#{row['id']} • "
            f"{requests_status_text(row['status'])}\n"
            f"📌 {html.escape(row['category'] or 'Другое')}\n"
            f"💬 {content}\n"

        )

    await update.effective_message.reply_text(

        "\n".join(lines),

        parse_mode=ParseMode.HTML,

        reply_markup=back_keyboard()

    )


# ============================================================
# НОВОЕ ОБРАЩЕНИЕ
# ============================================================

async def new_request(
    update,
    context
):

    if not guard(update):

        await deny(update)

        return

    context.user_data["mode"] = "choose_category"

    text = (
        "📨 <b>НОВОЕ ОБРАЩЕНИЕ</b>\n\n"
        "Выбери категорию сообщения:"
    )

    if update.callback_query:

        await update.callback_query.edit_message_text(

            text,

            parse_mode=ParseMode.HTML,

            reply_markup=categories_keyboard()

        )

    else:

        await update.effective_message.reply_text(

            text,

            parse_mode=ParseMode.HTML,

            reply_markup=categories_keyboard()

        )


# ============================================================
# СОЗДАНИЕ ОБРАЩЕНИЯ
# ============================================================

def create_request(
    user_id,
    category,
    content,
    media_type=None,
    file_id=None
):

    cursor = db.execute(
        """
        INSERT INTO requests(
            user_id,
            category,
            content,
            media_type,
            file_id,
            status,
            priority,
            created
        )
        VALUES(?,?,?,?,?,'pending',0,?)
        """,
        (
            user_id,
            category,
            content,
            media_type,
            file_id,
            now()
        )
    )

    request_id = cursor.lastrowid

    db.commit()

    update_achievements(
        user_id
    )

    return request_id


# ============================================================
# ФОРМАТ ОБРАЩЕНИЯ ДЛЯ АДМИНА
# ============================================================

def request_admin_text(
    row
):

    request_id = row["id"]

    category = html.escape(
        row["category"]
        or "Другое"
    )

    content = row["content"]

    if not content:

        content = "📎 Медиафайл"

    content = html.escape(
        str(content)
    )

    status = requests_status_text(
        row["status"]
    )

    return (
        "🛡 <b>НОВОЕ ОБРАЩЕНИЕ</b>\n\n"
        f"🆔 Заявка: <code>#{request_id}</code>\n"
        f"📌 Категория: <b>{category}</b>\n"
        f"📊 Статус: {status}\n"
        f"🕐 Создано: {html.escape(row['created'] or '')}\n\n"
        "💬 <b>Содержание:</b>\n"
        f"{content}\n\n"
        "⚠️ Проверь сообщение перед публикацией."
    )


# ============================================================
# ОТПРАВКА В АДМИН-ЧАТ
# ============================================================

async def send_request_to_admins(
    request_id
):

    row = get_request(
        request_id
    )

    if not row:
        return False

    admin_chat = setting(
        "admin_chat",
        ""
    )

    if not admin_chat:
        log.warning(
            "ADMIN_CHAT не настроен"
        )
        return False

    text = request_admin_text(
        row
    )

    try:

        if row["media_type"] == "photo":

            await application.bot.send_photo(

                chat_id=int(admin_chat),

                photo=row["file_id"],

                caption=text,

                parse_mode=ParseMode.HTML,

                reply_markup=admin_keyboard(
                    request_id
                )

            )

        elif row["media_type"] == "video":

            await application.bot.send_video(

                chat_id=int(admin_chat),

                video=row["file_id"],

                caption=text,

                parse_mode=ParseMode.HTML,

                reply_markup=admin_keyboard(
                    request_id
                )

            )

        elif row["media_type"] == "document":

            await application.bot.send_document(

                chat_id=int(admin_chat),

                document=row["file_id"],

                caption=text,

                parse_mode=ParseMode.HTML,

                reply_markup=admin_keyboard(
                    request_id
                )

            )

        else:

            await application.bot.send_message(

                chat_id=int(admin_chat),

                text=text,

                parse_mode=ParseMode.HTML,

                reply_markup=admin_keyboard(
                    request_id
                )

            )

        return True

    except Exception as exc:

        log.exception(
            "Ошибка отправки заявки в админ-чат: %s",
            exc
        )

        return False


# ============================================================
# ОБРАБОТКА КАТЕГОРИИ
# ============================================================

async def choose_category(
    update,
    context,
    category
):

    query = update.callback_query

    await query.answer()

    if not guard(update):

        await query.edit_message_text(
            "🚫 Доступ ограничен."
        )

        return

    context.user_data[
        "category"
    ] = category

    context.user_data[
        "mode"
    ] = "waiting_request"

    await query.edit_message_text(

        "📨 <b>Категория выбрана:</b> "
        f"{html.escape(category)}\n\n"
        "Теперь отправь текст, фото, видео "
        "или документ.\n\n"
        "❌ Для отмены используй /cancel.",

        parse_mode=ParseMode.HTML

    )


# ============================================================
# ПОЛУЧЕНИЕ ПОЛЬЗОВАТЕЛЬСКОГО ТЕКСТА
# ============================================================

async def create_text_request(
    update,
    context
):

    user = update.effective_user

    if not user:
        return

    if not guard(update):

        await deny(update)

        return

    category = context.user_data.get(
        "category",
        "Другое"
    )

    content = (
        update.effective_message.text
        or ""
    ).strip()

    if not content:

        await update.effective_message.reply_text(
            "❌ Сообщение не может быть пустым."
        )

        return

    if len(content) > 4000:

        await update.effective_message.reply_text(
            "❌ Сообщение слишком длинное. "
            "Максимальная длина — 4000 символов."
        )

        return

    request_id = create_request(

        user.id,

        category,

        content

    )

    context.user_data.clear()

    sent = await send_request_to_admins(
        request_id
    )

    if sent:

        await update.effective_message.reply_text(

            "✅ <b>Сообщение отправлено!</b>\n\n"
            "Оно передано администрации "
            "на модерацию.\n\n"
            f"🆔 Номер обращения: <code>#{request_id}</code>",

            parse_mode=ParseMode.HTML,

            reply_markup=main_keyboard()

        )

    else:

        await update.effective_message.reply_text(

            "⚠️ Сообщение сохранено, но сейчас "
            "не удалось передать его администрации.\n\n"
            f"🆔 Номер обращения: <code>#{request_id}</code>",

            parse_mode=ParseMode.HTML,

            reply_markup=main_keyboard()

        )


# ============================================================
# ОБРАБОТКА МЕДИА
# ============================================================

async def create_media_request(
    update,
    context,
    media_type,
    file_id
):

    user = update.effective_user

    if not user:
        return

    if not guard(update):

        await deny(update)

        return

    category = context.user_data.get(
        "category",
        "Другое"
    )

    caption = (
        update.effective_message.caption
        or ""
    ).strip()

    request_id = create_request(

        user.id,

        category,

        caption,

        media_type,

        file_id

    )

    context.user_data.clear()

    sent = await send_request_to_admins(
        request_id
    )

    if sent:

        await update.effective_message.reply_text(

            "✅ <b>Материал отправлен!</b>\n\n"
            "Он передан администрации "
            "на модерацию.\n\n"
            f"🆔 Номер обращения: <code>#{request_id}</code>",

            parse_mode=ParseMode.HTML,

            reply_markup=main_keyboard()

        )

    else:

        await update.effective_message.reply_text(

            "⚠️ Материал сохранён, но "
            "не удалось передать его администрации.\n\n"
            f"🆔 Номер обращения: <code>#{request_id}</code>",

            parse_mode=ParseMode.HTML,

            reply_markup=main_keyboard()

        )


# ============================================================
# ОБРАБОТЧИК МЕДИА
# ============================================================

async def handle_media(
    update,
    context
):

    if admin_message_should_be_ignored(
        update
    ):

        return

    if not guard(update):

        await deny(update)

        return

    message = update.effective_message

    if not message:
        return

    if message.photo:

        file_id = message.photo[-1].file_id

        await create_media_request(

            update,
            context,
            "photo",
            file_id

        )

        return

    if message.video:

        file_id = message.video.file_id

        await create_media_request(

            update,
            context,
            "video",
            file_id

        )

        return

    if message.document:

        file_id = message.document.file_id

        await create_media_request(

            update,
            context,
            "document",
            file_id

        )

        return


# ============================================================
# ОБРАБОТКА ТЕКСТА
# ============================================================

async def process_text_router(
    update,
    context
):

    if admin_message_should_be_ignored(
        update
    ):

        return

    if not update.effective_message:
        return

    if not guard(update):

        await deny(update)

        return

    mode = context.user_data.get(
        "mode"
    )

    if mode == "waiting_request":

        await create_text_request(
            update,
            context
        )

        return

    if mode == "diary":

        await process_diary(
            update,
            context
        )

        return

    if mode == "confession":

        await process_confession(
            update,
            context
        )

        return

    if mode == "advice":

        await process_advice(
            update,
            context
        )

        return

    if mode == "story":

        await process_story(
            update,
            context
        )

        return

    if mode == "suggestion":

        await process_suggestion(
            update,
            context
        )

        return

    if mode == "time_capsule":

        await process_time_capsule(
            update,
            context
        )

        return

    if mode == "search":

        await process_search(
            update,
            context
        )

        return

    await update.effective_message.reply_text(

        "Выбери действие в меню:",

        reply_markup=main_keyboard()

    )            f"💡 Подсказка:\n"
            f"{html.escape(row['hint'])}\n\n"

            "Напиши свой ответ.",

            parse_mode=ParseMode.HTML,

            reply_markup=back_keyboard()

        )

        return


    # ========================================================
    # БИТВА ФОТОГРАФИЙ
    # ========================================================

    if data == "photo_battle":

        context.user_data.clear()

        context.user_data[
            "mode"
        ] = "photo_battle"

        await q.edit_message_text(

            "📸 <b>Битва фотографий</b>\n\n"

            "Пришли фотографию следующим "
            "сообщением.",

            parse_mode=ParseMode.HTML,

            reply_markup=back_keyboard()

        )

        return


    # ========================================================
    # РЕЙТИНГ
    # ========================================================

    if data == "rating_board":

        rows = db.execute(

            """
            SELECT
                category,
                COUNT(*) AS count
            FROM requests
            WHERE status='published'
            GROUP BY category
            ORDER BY count DESC
            LIMIT 10
            """

        ).fetchall()

        text = (
            "🏆 <b>Анонимный рейтинг</b>\n\n"
        )

        if not rows:

            text += "Пока нет данных."

        else:

            for i, row in enumerate(
                rows,
                1
            ):

                text += (

                    f"{i}. "
                    f"{html.escape(row['category'])} — "
                    f"{row['count']}\n"

                )

        await q.edit_message_text(

            text,

            parse_mode=ParseMode.HTML,

            reply_markup=back_keyboard()

        )

        return


    # ========================================================
    # МОИ ОБРАЩЕНИЯ
    # ========================================================

    if data == "mine":

        rows = db.execute(

            """
            SELECT *
            FROM requests
            WHERE user_id=?
            ORDER BY id DESC
            LIMIT 10
            """,

            (
                user.id,
            )

        ).fetchall()

        if not rows:

            await q.edit_message_text(

                "📂 <b>Мои обращения</b>\n\n"
                "У тебя пока нет обращений.",

                parse_mode=ParseMode.HTML,

                reply_markup=back_keyboard()

            )

            return

        text = (
            "📂 <b>Мои обращения</b>\n\n"
        )

        status_names = {

            "pending":
                "🕓 На проверке",

            "accepted":
                "✅ Принято",

            "rejected":
                "❌ Отклонено",

            "published":
                "📢 Опубликовано"

        }

        for row in rows:

            text += (

                f"#{row['id']} — "
                f"{html.escape(row['category'] or '')}\n"

                f"{status_names.get(row['status'], row['status'])}\n"

                f"🕒 {row['created']}\n\n"

            )

        await q.edit_message_text(

            text,

            parse_mode=ParseMode.HTML,

            reply_markup=back_keyboard()

        )

        return


    # ========================================================
    # ПОИСК
    # ========================================================

    if data == "search":

        context.user_data.clear()

        context.user_data[
            "mode"
        ] = "search"

        await q.edit_message_text(

            "🔎 <b>Поиск</b>\n\n"

            "Напиши слово или фразу, "
            "которую хочешь найти "
            "среди опубликованных сообщений.",

            parse_mode=ParseMode.HTML,

            reply_markup=back_keyboard()

        )

        return


    # ========================================================
    # НАСТРОЙКИ
    # ========================================================

    if data == "settings":

        row = db.execute(

            """
            SELECT notifications
            FROM users
            WHERE id=?
            """,

            (
                user.id,
            )

        ).fetchone()

        notifications = (
            row["notifications"]
            if row
            else 1
        )

        status = (
            "🔔 Включены"
            if notifications
            else "🔕 Выключены"
        )

        await q.edit_message_text(

            "⚙️ <b>Настройки</b>\n\n"

            f"Уведомления: {status}",

            parse_mode=ParseMode.HTML,

            reply_markup=InlineKeyboardMarkup([

                [

                    InlineKeyboardButton(
                        "🔔 Переключить",
                        callback_data="toggle_notifications"
                    )

                ],

                [

                    InlineKeyboardButton(
                        "⬅️ Назад",
                        callback_data="home"
                    )

                ]

            ])

        )

        return


    # ========================================================
    # УВЕДОМЛЕНИЯ
    # ========================================================

    if data == "toggle_notifications":

        row = db.execute(

            """
            SELECT notifications
            FROM users
            WHERE id=?
            """,

            (
                user.id,
            )

        ).fetchone()

        current = (
            row["notifications"]
            if row
            else 1
        )

        new_value = (
            0
            if current
            else 1
        )

        db.execute(

            """
            UPDATE users
            SET notifications=?
            WHERE id=?
            """,

            (
                new_value,
                user.id
            )

        )

        db.commit()

        await q.edit_message_text(

            "⚙️ <b>Настройки</b>\n\n"

            + (

                "🔔 Уведомления включены."
                if new_value
                else
                "🔕 Уведомления выключены."

            ),

            parse_mode=ParseMode.HTML,

            reply_markup=back_keyboard()

        )

        return


    # ========================================================
    # ОЦЕНКА
    # ========================================================

    if data == "rate":

        await q.edit_message_text(

            "⭐ <b>Оцени бота</b>\n\n"
            "Выбери оценку:",

            parse_mode=ParseMode.HTML,

            reply_markup=InlineKeyboardMarkup([

                [

                    InlineKeyboardButton(
                        "1 ⭐",
                        callback_data="rating:1"
                    ),

                    InlineKeyboardButton(
                        "2 ⭐",
                        callback_data="rating:2"
                    ),

                    InlineKeyboardButton(
                        "3 ⭐",
                        callback_data="rating:3"
                    )

                ],

                [

                    InlineKeyboardButton(
                        "4 ⭐",
                        callback_data="rating:4"
                    ),

                    InlineKeyboardButton(
                        "5 ⭐",
                        callback_data="rating:5"
                    )

                ],

                [

                    InlineKeyboardButton(
                        "⬅️ Назад",
                        callback_data="home"
                    )

                ]

            ])

        )

        return


    # ========================================================
    # ВЫБОР ОЦЕНКИ
    # ========================================================

    if data.startswith(
        "rating:"
    ):

        try:

            rating = int(
                data.split(
                    ":",
                    1
                )[1]
            )

        except ValueError:

            await q.answer(
                "Ошибка.",
                show_alert=True
            )

            return

        if rating < 1 or rating > 5:

            await q.answer(
                "Неверная оценка.",
                show_alert=True
            )

            return

        context.user_data.clear()

        context.user_data[
            "mode"
        ] = "rating_review"

        context.user_data[
            "rating_value"
        ] = rating

        await q.edit_message_text(

            f"⭐ Ты поставил оценку "
            f"<b>{rating}/5</b>.\n\n"

            "Если хочешь, напиши отзыв.\n"
            "Он будет отправлен администрации.\n\n"

            "Если отзыв не нужен — нажми "
            "«Пропустить».",

            parse_mode=ParseMode.HTML,

            reply_markup=InlineKeyboardMarkup([

                [

                    InlineKeyboardButton(
                        "⏭ Пропустить",
                        callback_data="rating_skip"
                    )

                ],

                [

                    InlineKeyboardButton(
                        "⬅️ Назад",
                        callback_data="home"
                    )

                ]

            ])

        )

        return


    # ========================================================
    # ПРОПУСК ОТЗЫВА
    # ========================================================

    if data == "rating_skip":

        rating = context.user_data.get(
            "rating_value",
            5
        )

        db.execute(

            """
            INSERT INTO ratings(
                user_id,
                rating,
                review,
                created
            )
            VALUES(?,?,?,?)
            """,

            (
                user.id,
                rating,
                "",
                now()
            )

        )

        db.commit()

        context.user_data.clear()

        await q.edit_message_text(

            "⭐ Спасибо за оценку!",

            reply_markup=main_keyboard()

        )

        return


# ========================================================
# АДМИН-ПАНЕЛЬ
# ========================================================

    if data == "admin":

        if not is_admin(user.id):
            return

        await q.edit_message_text(
            "🛡 <b>Панель администратора</b>\n\n"
            "Выбери действие:",
            parse_mode=ParseMode.HTML,
            reply_markup=admin_panel_keyboard(user.id)
        )

        return


    # ========================================================
    # АДМИНСКИЕ РАЗДЕЛЫ
    # ========================================================

    if data.startswith("adminpanel:"):

        if not is_admin(user.id):
            return

        action = data.split(":", 1)[1]

        if action == "pending":

            rows = db.execute(
                """
                SELECT *
                FROM requests
                WHERE status='pending'
                ORDER BY priority DESC, id ASC
                LIMIT 20
                """
            ).fetchall()

            if not rows:

                await q.edit_message_text(
                    "📨 <b>На проверке</b>\n\n"
                    "Новых обращений нет.",
                    parse_mode=ParseMode.HTML,
                    reply_markup=admin_panel_keyboard(user.id)
                )

                return

            text = "📨 <b>Последние обращения</b>\n\n"

            for row in rows:

                preview = row["content"] or ""

                preview = preview.replace(
                    "\n",
                    " "
                )

                if len(preview) > 70:
                    preview = preview[:70] + "..."

                priority = (
                    "⭐ "
                    if row["priority"]
                    else ""
                )

                text += (
                    f"{priority}"
                    f"#{row['id']} — "
                    f"{html.escape(row['category'] or 'Другое')}\n"
                    f"{html.escape(preview)}\n\n"
                )

            await q.edit_message_text(
                text,
                parse_mode=ParseMode.HTML,
                reply_markup=admin_panel_keyboard(user.id)
            )

            return


        if action == "stats":

            total = db.execute(
                "SELECT COUNT(*) AS c FROM requests"
            ).fetchone()["c"]

            pending = db.execute(
                """
                SELECT COUNT(*) AS c
                FROM requests
                WHERE status='pending'
                """
            ).fetchone()["c"]

            published = db.execute(
                """
                SELECT COUNT(*) AS c
                FROM requests
                WHERE status='published'
                """
            ).fetchone()["c"]

            rejected = db.execute(
                """
                SELECT COUNT(*) AS c
                FROM requests
                WHERE status='rejected'
                """
            ).fetchone()["c"]

            users = db.execute(
                """
                SELECT COUNT(*) AS c
                FROM users
                """
            ).fetchone()["c"]

            await q.edit_message_text(
                "📊 <b>Статистика</b>\n\n"
                f"👥 Пользователей: <b>{users}</b>\n"
                f"📨 Всего обращений: <b>{total}</b>\n"
                f"🕓 На проверке: <b>{pending}</b>\n"
                f"📢 Опубликовано: <b>{published}</b>\n"
                f"❌ Отклонено: <b>{rejected}</b>",
                parse_mode=ParseMode.HTML,
                reply_markup=admin_panel_keyboard(user.id)
            )

            return


        if action == "ownerstats":

            if not is_owner(user.id):
                return

            users = db.execute(
                "SELECT COUNT(*) AS c FROM users"
            ).fetchone()["c"]

            admins = db.execute(
                "SELECT COUNT(*) AS c FROM admins"
            ).fetchone()["c"]

            requests = db.execute(
                "SELECT COUNT(*) AS c FROM requests"
            ).fetchone()["c"]

            ratings = db.execute(
                "SELECT COUNT(*) AS c FROM ratings"
            ).fetchone()["c"]

            logs = db.execute(
                "SELECT COUNT(*) AS c FROM logs"
            ).fetchone()["c"]

            await q.edit_message_text(
                "👑 <b>Статистика владельца</b>\n\n"
                f"👥 Пользователей: {users}\n"
                f"👮 Администраторов: {admins}\n"
                f"📨 Обращений: {requests}\n"
                f"⭐ Оценок: {ratings}\n"
                f"📋 Логов: {logs}\n\n"
                f"🆔 Owner ID: <code>{OWNER_ID}</code>",
                parse_mode=ParseMode.HTML,
                reply_markup=admin_panel_keyboard(user.id)
            )

            return


        if action == "admins":

            rows = db.execute(
                """
                SELECT id
                FROM admins
                ORDER BY id
                """
            ).fetchall()

            text = "👮 <b>Администраторы</b>\n\n"

            if not rows:
                text += "Дополнительных администраторов нет."

            else:

                for row in rows:
                    text += (
                        f"• <code>{row['id']}</code>\n"
                    )

            text += (
                "\n👑 Владелец:\n"
                f"<code>{OWNER_ID}</code>"
            )

            await q.edit_message_text(
                text,
                parse_mode=ParseMode.HTML,
                reply_markup=admin_panel_keyboard(user.id)
            )

            return


        if action == "manage":

            await q.edit_message_text(
                "🧰 <b>Управление</b>\n\n"
                "/addadmin ID — добавить администратора\n"
                "/deladmin ID — удалить администратора\n"
                "/ban ID — заблокировать пользователя\n"
                "/unban ID — снять блокировку\n"
                "/userinfo ID — информация о пользователе\n"
                "/pending — показать обращения\n"
                "/broadcast текст — рассылка\n"
                "/setchannel @channel — канал публикации\n"
                "/setadminchat ID — чат модерации\n"
                "/maintenance on/off — техработы",
                parse_mode=ParseMode.HTML,
                reply_markup=admin_panel_keyboard(user.id)
            )

            return


        if action == "broadcast":

            context.user_data.clear()

            context.user_data["mode"] = "broadcast"

            await q.edit_message_text(
                "📣 <b>Рассылка</b>\n\n"
                "Напиши текст рассылки следующим сообщением.",
                parse_mode=ParseMode.HTML,
                reply_markup=back_keyboard()
            )

            return


        if action == "settings":

            maintenance = setting(
                "maintenance",
                "0"
            )

            admin_chat = setting(
                "admin_chat",
                "не задан"
            )

            await q.edit_message_text(
                "🔧 <b>Настройки</b>\n\n"
                f"🛠 Техработы: "
                f"{'включены' if maintenance == '1' else 'выключены'}\n"
                f"📢 Канал: {html.escape(channel())}\n"
                f"💬 Админ-чат: "
                f"<code>{html.escape(str(admin_chat))}</code>",
                parse_mode=ParseMode.HTML,
                reply_markup=admin_panel_keyboard(user.id)
            )

            return


    # ========================================================
    # ПРИОРИТЕТ
    # ========================================================

    if data.startswith("priority:"):

        if not is_admin(user.id):
            return

        try:
            request_id = int(
                data.split(":", 1)[1]
            )
        except ValueError:
            return

        row = get_request(request_id)

        if not row:
            await q.answer(
                "Обращение не найдено.",
                show_alert=True
            )
            return

        new_priority = (
            0
            if row["priority"]
            else 1
        )

        db.execute(
            """
            UPDATE requests
            SET priority=?
            WHERE id=?
            """,
            (
                new_priority,
                request_id
            )
        )

        db.commit()

        log_action(
            user.id,
            "priority",
            request_id
        )

        await q.answer(
            "⭐ Приоритет включён."
            if new_priority
            else
            "Приоритет снят."
        )

        return


    # ========================================================
    # ПРОФИЛЬ
    # ========================================================

    if data.startswith("profile:"):

        if not is_admin(user.id):
            return

        try:
            request_id = int(
                data.split(":", 1)[1]
            )
        except ValueError:
            return

        row = get_request(request_id)

        if not row:
            await q.answer(
                "Обращение не найдено.",
                show_alert=True
            )
            return

        target_id = row["user_id"]

        user_row = db.execute(
            """
            SELECT *
            FROM users
            WHERE id=?
            """,
            (target_id,)
        ).fetchone()

        if not user_row:

            text = (
                "👤 <b>Профиль</b>\n\n"
                f"ID: <code>{target_id}</code>"
            )

        else:

            username = (
                "@"
                + user_row["username"]
                if user_row["username"]
                else "нет"
            )

            text = (
                "👤 <b>Профиль</b>\n\n"
                f"🆔 ID: <code>{target_id}</code>\n"
                f"👤 Username: {html.escape(username)}\n"
                f"📛 Имя: "
                f"{html.escape(user_row['first_name'] or 'нет')}"
            )

        await q.answer()

        await q.message.reply_text(
            text,
            parse_mode=ParseMode.HTML
        )

        return


    # ========================================================
    # ОТВЕТ АДМИНИСТРАТОРА
    # ========================================================

    if data.startswith("reply:"):

        if not is_admin(user.id):
            return

        try:
            request_id = int(
                data.split(":", 1)[1]
            )
        except ValueError:
            return

        row = get_request(request_id)

        if not row:
            await q.answer(
                "Обращение не найдено.",
                show_alert=True
            )
            return

        context.user_data.clear()

        context.user_data["mode"] = (
            "admin_reply"
        )

        context.user_data["reply_user_id"] = (
            row["user_id"]
        )

        context.user_data["reply_request_id"] = (
            request_id
        )

        await q.message.reply_text(
            f"💬 Напиши ответ пользователю "
            f"по обращению #{request_id}.\n\n"
            f"После отправки сообщение будет "
            f"передано анонимно."
        )

        return            (
                user.id,
                text,
                now()
            )
        )

        db.commit()

        request_id = await create_request(
            user.id,
            "История",
            text
        )

        await send_request_to_admins(
            request_id
        )

        context.user_data.clear()

        await update.message.reply_text(
            "📚 История отправлена "
            "на модерацию.",
            reply_markup=main_keyboard()
        )

        return


    # ========================================================
    # ПРЕДЛОЖЕНИЕ ФУНКЦИИ
    # ========================================================

    if mode == "suggestion":

        request_id = await create_request(
            user.id,
            "Предложение функции",
            text
        )

        await send_request_to_admins(
            request_id
        )

        context.user_data.clear()

        await update.message.reply_text(
            "💡 Предложение отправлено "
            "администрации.",
            reply_markup=main_keyboard()
        )

        return


    # ========================================================
    # КАПСУЛА ВРЕМЕНИ
    # ========================================================

    if mode == "time_capsule":

        context.user_data["capsule_text"] = text

        context.user_data["mode"] = (
            "time_capsule_date"
        )

        await update.message.reply_text(
            "🕰 Теперь напиши дату, "
            "когда открыть капсулу.\n\n"
            "Формат:\n"
            "<code>31.12.2027 20:00</code>",
            parse_mode=ParseMode.HTML,
            reply_markup=back_keyboard()
        )

        return


    # ========================================================
    # ДАТА КАПСУЛЫ
    # ========================================================

    if mode == "time_capsule_date":

        capsule_text = context.user_data.get(
            "capsule_text",
            ""
        )

        try:

            open_date = datetime.strptime(
                text,
                "%d.%m.%Y %H:%M"
            ).replace(
                tzinfo=timezone.utc
            )

        except ValueError:

            await update.message.reply_text(
                "❌ Неверный формат даты.\n\n"
                "Используй:\n"
                "<code>31.12.2027 20:00</code>",
                parse_mode=ParseMode.HTML
            )

            return

        if open_date <= datetime.now(
            timezone.utc
        ):

            await update.message.reply_text(
                "❌ Дата должна быть в будущем."
            )

            return

        db.execute(
            """
            INSERT INTO time_capsules(
                user_id,
                content,
                open_at,
                created
            )
            VALUES(?,?,?,?)
            """,
            (
                user.id,
                capsule_text,
                open_date.isoformat(),
                now()
            )
        )

        db.commit()

        context.user_data.clear()

        await update.message.reply_text(
            "🕰 <b>Капсула создана!</b>\n\n"
            f"Она откроется: "
            f"<b>{open_date.strftime('%d.%m.%Y %H:%M UTC')}</b>",
            parse_mode=ParseMode.HTML,
            reply_markup=main_keyboard()
        )

        return


    # ========================================================
    # ПОИСК
    # ========================================================

    if mode == "search":

        query = text.lower()

        rows = db.execute(
            """
            SELECT *
            FROM requests
            WHERE status='published'
            AND LOWER(content) LIKE ?
            ORDER BY id DESC
            LIMIT 10
            """,
            (
                f"%{query}%",
            )
        ).fetchall()

        context.user_data.clear()

        if not rows:

            await update.message.reply_text(
                "🔎 Ничего не найдено.",
                reply_markup=main_keyboard()
            )

            return

        result = (
            "🔎 <b>Результаты поиска</b>\n\n"
        )

        for row in rows:

            content = (
                row["content"]
                or ""
            )

            if len(content) > 200:

                content = (
                    content[:200]
                    + "..."
                )

            result += (
                f"#{row['id']}\n"
                f"{html.escape(content)}\n\n"
            )

        await update.message.reply_text(
            result,
            parse_mode=ParseMode.HTML,
            reply_markup=main_keyboard()
        )

        return


    # ========================================================
    # ОТЗЫВ
    # ========================================================

    if mode == "rating_review":

        rating = context.user_data.get(
            "rating_value",
            5
        )

        db.execute(
            """
            INSERT INTO ratings(
                user_id,
                rating,
                review,
                created
            )
            VALUES(?,?,?,?)
            """,
            (
                user.id,
                rating,
                text,
                now()
            )
        )

        db.commit()

        context.user_data.clear()

        await update.message.reply_text(
            "⭐ Спасибо! Твоя оценка "
            "и отзыв сохранены.",
            reply_markup=main_keyboard()
        )

        return


    # ========================================================
    # ИГРА — УГАДАЙ МЕСТО
    # ========================================================

    if mode == "guess_place":

        answer = context.user_data.get(
            "place_answer"
        )

        if not answer:

            context.user_data.clear()

            await update.message.reply_text(
                "❌ Игра завершилась.",
                reply_markup=main_keyboard()
            )

            return

        if text.lower() == answer.lower():

            await update.message.reply_text(
                "🎉 <b>Правильно!</b>\n\n"
                "Ты угадал место!",
                parse_mode=ParseMode.HTML,
                reply_markup=main_keyboard()
            )

        else:

            await update.message.reply_text(
                "❌ Неправильно.\n\n"
                "Попробуй ещё раз или нажми "
                "«В главное меню».",
                reply_markup=back_keyboard()
            )

            return

        context.user_data.clear()

        return


    # ========================================================
    # БИТВА ФОТОГРАФИЙ
    # ========================================================

    if mode == "photo_battle":

        context.user_data.clear()

        await update.message.reply_text(
            "📸 Для битвы нужно отправить "
            "именно фотографию.",
            reply_markup=main_keyboard()
        )

        return


    # ========================================================
    # ЕСЛИ РЕЖИМ НЕ ВЫБРАН
    # ========================================================

    await update.message.reply_text(
        "Выбери действие в главном меню.",
        reply_markup=main_keyboard()
    )


# ============================================================
# ОБРАБОТКА ФОТО
# ============================================================

async def handle_media(
    update,
    context
):

    user = update.effective_user

    if not user:
        return

    if is_admin_chat(update):

        if is_admin(user.id):
            return

    if not guard(update):

        await deny(update)

        return

    save_user(user)

    message = update.effective_message

    if not message:
        return


    # ========================================================
    # БИТВА ФОТОГРАФИЙ
    # ========================================================

    if (
        context.user_data.get("mode")
        == "photo_battle"
    ):

        if not message.photo:

            await message.reply_text(
                "📸 Для этой функции "
                "нужна фотография."
            )

            return

        file_id = (
            message.photo[-1].file_id
        )

        context.user_data.clear()

        await message.reply_text(
            "📸 Фотография получена!\n\n"
            "Функция битвы фотографий "
            "находится в подготовке.",
            reply_markup=main_keyboard()
        )

        return


    # ========================================================
    # ОБЫЧНОЕ МЕДИА-ОБРАЩЕНИЕ
    # ========================================================

    category = context.user_data.get(
        "category",
        "Другое"
    )

    if message.photo:

        file_id = (
            message.photo[-1].file_id
        )

        media_type = "photo"

    elif message.video:

        file_id = (
            message.video.file_id
        )

        media_type = "video"

    elif message.document:

        file_id = (
            message.document.file_id
        )

        media_type = "document"

    else:

        await message.reply_text(
            "❌ Этот тип файла "
            "не поддерживается."
        )

        return

    caption = (
        message.caption
        or ""
    ).strip()

    request_id = await create_request(
        user.id,
        category,
        caption,
        media_type,
        file_id
    )

    context.user_data.clear()

    await send_request_to_admins(
        request_id
    )

    await message.reply_text(
        f"✅ Материал #{request_id} "
        "отправлен на модерацию.",
        reply_markup=main_keyboard()
    )


# ============================================================
# ПУБЛИКАЦИЯ И ОТКЛОНЕНИЕ
# ============================================================

async def accept_request(
    request_id,
    admin_id
):

    row = get_request(
        request_id
    )

    if not row:
        return False

    if row["status"] != "pending":

        return False

    db.execute(
        """
        UPDATE requests
        SET status='accepted',
            admin_id=?
        WHERE id=?
        """,
        (
            admin_id,
            request_id
        )
    )

    db.commit()

    log_action(
        admin_id,
        "accept",
        request_id
    )

    return True


async def reject_request(
    request_id,
    admin_id,
    reason
):

    row = get_request(
        request_id
    )

    if not row:
        return False

    db.execute(
        """
        UPDATE requests
        SET status='rejected',
            rejection_reason=?,
            admin_id=?
        WHERE id=?
        """,
        (
            reason,
            admin_id,
            request_id
        )
    )

    db.commit()

    log_action(
        admin_id,
        "reject",
        request_id
    )

    await notify_user(
        row["user_id"],
        f"❌ Обращение #{request_id} "
        "отклонено.\n\n"
        f"Причина: {reason}"
    )

    return True


# ============================================================
# КНОПКИ МОДЕРАЦИИ
# ============================================================

def admin_keyboard(
    request_id
):

    return InlineKeyboardMarkup([

        [

            InlineKeyboardButton(
                "✅ Принять",
                callback_data=(
                    f"accept:{request_id}"
                )
            ),

            InlineKeyboardButton(
                "❌ Отклонить",
                callback_data=(
                    f"reject:{request_id}"
                )
            )

        ],

        [

            InlineKeyboardButton(
                "📢 Опубликовать",
                callback_data=(
                    f"publish:{request_id}"
                )
            )

        ],

        [

            InlineKeyboardButton(
                "⏰ Отложить",
                callback_data=(
                    f"schedule:{request_id}"
                )
            ),

            InlineKeyboardButton(
                "⭐ Приоритет",
                callback_data=(
                    f"priority:{request_id}"
                )
            )

        ],

        [

            InlineKeyboardButton(
                "👤 Профиль",
                callback_data=(
                    f"profile:{request_id}"
                )
            ),

            InlineKeyboardButton(
                "💬 Ответить",
                callback_data=(
                    f"reply:{request_id}"
                )
            )

        ]

    ])


# ============================================================
# CALLBACK HANDLER
# ============================================================

async def callback_handler(
    update,
    context
):

    query = update.callback_query

    if not query:
        return

    await query.answer()

    user = update.effective_user

    if not user:
        return

    save_user(user)

    data = query.data or ""


    # ========================================================
    # ГЛАВНОЕ МЕНЮ
    # ========================================================

    if data == "home":

        context.user_data.clear()

        await query.edit_message_text(
            "🌑 <b>ТЕНЬ ФАСТОВА 3.0</b>\n\n"
            "Выбери нужный раздел:",
            parse_mode=ParseMode.HTML,
            reply_markup=main_keyboard()
        )

        return


    # ========================================================
    # ПРАВИЛА
    # ========================================================

    if data == "rules":

        await show_rules(
            update,
            context
        )

        return


    # ========================================================
    # ПРОФИЛЬ ПОЛЬЗОВАТЕЛЯ
    # ========================================================

    if data == "profile_me":

        text = profile_text(
            user.id
        )

        await query.edit_message_text(
            text,
            parse_mode=ParseMode.HTML,
            reply_markup=profile_keyboard()
        )

        return


    # ========================================================
    # ДОСТИЖЕНИЯ
    # ========================================================

    if data == "achievements":

        await query.edit_message_text(
            achievements_text(
                user.id
            ),
            parse_mode=ParseMode.HTML,
            reply_markup=profile_keyboard()
        )

        return


    # ========================================================
    # СЛУЧАЙНОЕ
    # ========================================================

    if data == "random_feature":

        await query.edit_message_text(
            random_feature(),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([

                [

                    InlineKeyboardButton(
                        "🎲 Ещё раз",
                        callback_data="random_feature"
                    )

                ],

                [

                    InlineKeyboardButton(
                        "⬅️ В меню",
                        callback_data="home"
                    )

                ]

            ])
        )

        return


    # ========================================================
    # РАЗДЕЛЫ
    # ========================================================

    if data.startswith(
        "menu:"
    ):

        section = data.split(
            ":",
            1
        )[1]

        titles = {

            "anon":
                "🌑 <b>АНОНИМНОСТЬ</b>",

            "games":
                "🎮 <b>ИГРЫ</b>",

            "community":
                "👥 <b>СООБЩЕСТВО</b>",

            "time":
                "🕰 <b>ВРЕМЯ</b>"

        }

        await query.edit_message_text(
            titles.get(
                section,
                "Раздел"
            ),
            parse_mode=ParseMode.HTML,
            reply_markup=section_keyboard(
                section
            )
        )

        return


    # ========================================================
    # НОВОЕ ОБРАЩЕНИЕ
    # ========================================================

    if data == "new":

        await new_request(
            update,
            context
        )

        return


    # ========================================================
    # КАТЕГОРИЯ
    # ========================================================

    if data.startswith(
        "cat:"
    ):

        category = data.split(
            ":",
            1
        )[1]

        await choose_category(
            update,
            context,
            category
        )

        return


    # ========================================================
    # ДНЕВНИК
    # ========================================================

    if data == "diary":

        context.user_data.clear()

        context.user_data["mode"] = (
            "diary"
        )

        await query.edit_message_text(
            "📖 <b>Анонимный дневник</b>\n\n"
            "Напиши запись, которую хочешь "
            "сохранить.",
            parse_mode=ParseMode.HTML,
            reply_markup=back_keyboard()
        )

        return


    # ========================================================
    # ИСПОВЕДЬ
    # ========================================================

    if data == "confession":

        context.user_data.clear()

        context.user_data["mode"] = (
            "confession"
        )

        await query.edit_message_text(
            "🤫 <b>Исповедь</b>\n\n"
            "Напиши свою исповедь следующим "
            "сообщением.",
            parse_mode=ParseMode.HTML,
            reply_markup=back_keyboard()
        )

        return


    # ========================================================
    # СОВЕТЧИК
    # ========================================================

    if data == "advice":

        context.user_data.clear()

        context.user_data["mode"] = (
            "advice"
        )

        await query.edit_message_text(
            "🧠 <b>Анонимный советчик</b>\n\n"
            "Напиши вопрос или ситуацию, "
            "в которой нужен совет.",
            parse_mode=ParseMode.HTML,
            reply_markup=back_keyboard()
        )

        return


    # ========================================================
    # СЕКРЕТНЫЙ ЯЩИК
    # ========================================================

    if data == "secret_box":

        context.user_data.clear()

        context.user_data["mode"] = (
            "secret_box"
        )

        await query.edit_message_text(
            "📦 <b>Секретный ящик</b>\n\n"
            "Напиши секрет. Он будет "
            "отправлен администрации "
            "на модерацию.",
            parse_mode=ParseMode.HTML,
            reply_markup=back_keyboard()
        )

        return


    # ========================================================
    # ТАЙНАЯ КОМНАТА
    # ========================================================

    if data == "secret_room":

        context.user_data.clear()

        context.user_data["mode"] = (
            "secret_room"
        )

        await query.edit_message_text(
            "🎭 <b>Тайная комната</b>\n\n"
            "Напиши сообщение, которое "
            "хочешь передать администрации.",
            parse_mode=ParseMode.HTML,
            reply_markup=back_keyboard()
        )

        return


    # ========================================================
    # ИСТОРИЯ
    # ========================================================

    if data in (
        "story",
        "subscriber_story"
    ):

        context.user_data.clear()

        context.user_data["mode"] = (
            data
        )

        await query.edit_message_text(
            "📚 <b>Продолжи историю</b>\n\n"
            "Напиши продолжение истории.",
            parse_mode=ParseMode.HTML,
            reply_markup=back_keyboard()
        )

        return


    # ========================================================
    # ПРЕДЛОЖЕНИЕ ФУНКЦИИ
    # ========================================================

    if data == "suggestion":

        context.user_data.clear()

        context.user_data["mode"] = (
            "suggestion"
        )

        await query.edit_message_text(
            "💡 <b>Предложить функцию</b>\n\n"
            "Напиши, какую функцию ты хотел "
            "бы увидеть в боте.",
            parse_mode=ParseMode.HTML,
            reply_markup=back_keyboard()
        )

        return


    # ========================================================
    # ЦИТАТА
    # ========================================================

    if data == "quote":

        row = db.execute(
            """
            SELECT *
            FROM quotes
            ORDER BY RANDOM()
            LIMIT 1
            """
        ).fetchone()

        if row:

            quote_text = (
                "💬 <b>Цитата дня</b>\n\n"
                f"«{html.escape(row['content'])}»"
            )

            if row["author"]:

                quote_text += (
                    "\n\n— "
                    + html.escape(
                        row["author"]
                    )
                )

        else:

            quote_text = (
                "💬 <b>Цитата дня</b>\n\n"
                "Цитат пока нет."
            )

        await query.edit_message_text(
            quote_text,
            parse_mode=ParseMode.HTML,
            reply_markup=back_keyboard()
        )

        return


    # ========================================================
    # ДОСКА ОБЪЯВЛЕНИЙ
    # ========================================================

    if data == "notice_board":

        rows = db.execute(
            """
            SELECT *
            FROM notices
            ORDER BY id DESC
            LIMIT 10
            """
        ).fetchall()

        if not rows:

            text = (
                "📌 <b>Доска объявлений</b>\n\n"
                "Объявлений пока нет."
            )

        else:

            text = (
                "📌 <b>Доска объявлений</b>\n\n"
            )

            for row in rows:

                text += (
                    f"• {html.escape(row['content'])}\n"
                    f"🕒 {row['created']}\n\n"
                )

        await query.edit_message_text(
            text,
            parse_mode=ParseMode.HTML,
            reply_markup=back_keyboard()
        )

        return        "включены."
        if value == "on"
        else
        "🟢 Техработы выключены."
    )


# ============================================================
# РАССЫЛКА
# ============================================================

async def broadcast_command(
    update,
    context
):

    if not is_admin(
        update.effective_user.id
    ):
        return

    if not context.args:

        await update.message.reply_text(
            "/broadcast текст"
        )

        return

    text = " ".join(
        context.args
    )

    rows = db.execute(
        """
        SELECT id
        FROM users
        """
    ).fetchall()

    sent = 0
    failed = 0

    await update.message.reply_text(
        "📣 Начинаю рассылку..."
    )

    for row in rows:

        try:

            await application.bot.send_message(
                chat_id=row["id"],
                text=text
            )

            sent += 1

            await asyncio.sleep(
                0.04
            )

        except Exception:

            failed += 1

    await update.message.reply_text(

        "📣 <b>Рассылка завершена</b>\n\n"
        f"✅ Успешно: {sent}\n"
        f"❌ Ошибок: {failed}",

        parse_mode=ParseMode.HTML

    )


# ============================================================
# КОМАНДА /ADMIN
# ============================================================

async def admin_command(
    update,
    context
):

    user = update.effective_user

    if not user:
        return

    if not is_admin(
        user.id
    ):

        await update.message.reply_text(
            "🚫 У тебя нет доступа "
            "к панели администратора."
        )

        return

    await update.message.reply_text(

        "🛡 <b>ПАНЕЛЬ АДМИНИСТРАТОРА</b>\n\n"
        "Выбери нужный раздел:",

        parse_mode=ParseMode.HTML,

        reply_markup=admin_panel_keyboard(
            user.id
        )

    )


# ============================================================
# /RULES
# ============================================================

async def rules_command(
    update,
    context
):

    if not guard(update):

        await deny(update)

        return

    await update.effective_message.reply_text(

        RULES_TEXT,

        parse_mode=ParseMode.HTML,

        reply_markup=rules_keyboard()

    )


# ============================================================
# ОТЛОЖЕННЫЕ ПУБЛИКАЦИИ
# ============================================================

async def scheduled_command(
    update,
    context
):

    if not is_admin(
        update.effective_user.id
    ):
        return

    rows = db.execute(
        """
        SELECT
            scheduled.*,
            requests.category,
            requests.content
        FROM scheduled
        LEFT JOIN requests
        ON requests.id=scheduled.request_id
        ORDER BY scheduled.publish_at ASC
        LIMIT 30
        """
    ).fetchall()

    if not rows:

        await update.message.reply_text(
            "⏰ Отложенных публикаций нет."
        )

        return

    text = (
        "⏰ <b>ОТЛОЖЕННЫЕ ПУБЛИКАЦИИ</b>\n\n"
    )

    for row in rows:

        preview = (
            row["content"]
            or ""
        )

        preview = preview.replace(
            "\n",
            " "
        )

        if len(preview) > 80:

            preview = (
                preview[:80]
                + "..."
            )

        text += (

            f"🆔 #{row['request_id']}\n"
            f"📂 {html.escape(row['category'] or 'Другое')}\n"
            f"⏰ {html.escape(row['publish_at'])}\n"
            f"📝 {html.escape(preview)}\n\n"

        )

    await update.message.reply_text(
        text,
        parse_mode=ParseMode.HTML
    )


# ============================================================
# ЖУРНАЛ
# ============================================================

async def logs_command(
    update,
    context
):

    if not is_admin(
        update.effective_user.id
    ):
        return

    rows = db.execute(
        """
        SELECT *
        FROM logs
        ORDER BY id DESC
        LIMIT 30
        """
    ).fetchall()

    if not rows:

        await update.message.reply_text(
            "📋 Журнал пока пуст."
        )

        return

    text = (
        "📋 <b>ЖУРНАЛ ДЕЙСТВИЙ</b>\n\n"
    )

    for row in rows:

        text += (

            f"#{row['id']} "
            f"👤 <code>{row['user_id']}</code>\n"
            f"🔧 {html.escape(row['action'] or '')}\n"
            f"🕒 {html.escape(row['created'] or '')}\n\n"

        )

    await update.message.reply_text(
        text[:4000],
        parse_mode=ParseMode.HTML
    )


# ============================================================
# ЖАЛОБЫ
# ============================================================

async def reports_command(
    update,
    context
):

    if not is_admin(
        update.effective_user.id
    ):
        return

    rows = db.execute(
        """
        SELECT *
        FROM reports
        WHERE status='pending'
        ORDER BY id DESC
        LIMIT 20
        """
    ).fetchall()

    if not rows:

        await update.message.reply_text(
            "🚨 Новых жалоб нет."
        )

        return

    for row in rows:

        text = (

            "🚨 <b>ЖАЛОБА</b>\n\n"

            f"🆔 Жалоба: <code>#{row['id']}</code>\n"
            f"👤 Пользователь: "
            f"<code>{row['user_id']}</code>\n"
            f"📨 Обращение: "
            f"<code>#{row['request_id']}</code>\n\n"

            f"📝 "
            f"{html.escape(row['reason'] or 'Причина не указана')}"

        )

        await update.message.reply_text(

            text,

            parse_mode=ParseMode.HTML,

            reply_markup=InlineKeyboardMarkup([

                [

                    InlineKeyboardButton(
                        "✅ Рассмотрено",
                        callback_data=(
                            f"report_done:{row['id']}"
                        )
                    )

                ]

            ])

        )


# ============================================================
# ОБРАБОТКА ЖАЛОБ
# ============================================================

async def process_report(
    report_id,
    admin_id
):

    row = db.execute(
        """
        SELECT *
        FROM reports
        WHERE id=?
        """,
        (
            report_id,
        )
    ).fetchone()

    if not row:
        return False

    db.execute(
        """
        UPDATE reports
        SET status='resolved',
            admin_id=?,
            resolved=?
        WHERE id=?
        """,
        (
            admin_id,
            now(),
            report_id
        )
    )

    db.commit()

    log_action(
        admin_id,
        "report_resolved",
        report_id
    )

    return True


# ============================================================
# СОЗДАНИЕ ЖАЛОБЫ
# ============================================================

async def create_report(
    user_id,
    request_id,
    reason
):

    db.execute(
        """
        INSERT INTO reports(
            user_id,
            request_id,
            reason,
            status,
            created
        )
        VALUES(?,?,?,'pending',?)
        """,
        (
            user_id,
            request_id,
            reason,
            now()
        )
    )

    db.commit()


# ============================================================
# CALLBACK ДЛЯ ЖАЛОБ
# ============================================================

async def report_callback(
    update,
    context
):

    query = update.callback_query

    if not query:
        return

    user = update.effective_user

    if not user:
        return

    if not is_admin(
        user.id
    ):
        await query.answer(
            "Нет доступа.",
            show_alert=True
        )
        return

    data = query.data or ""

    if not data.startswith(
        "report_done:"
    ):
        return

    try:

        report_id = int(
            data.split(
                ":",
                1
            )[1]
        )

    except ValueError:

        await query.answer(
            "Ошибка.",
            show_alert=True
        )

        return

    success = await process_report(
        report_id,
        user.id
    )

    if not success:

        await query.answer(
            "Жалоба не найдена.",
            show_alert=True
        )

        return

    await query.answer(
        "Жалоба отмечена как рассмотренная."
    )

    try:

        await query.edit_message_reply_markup(
            reply_markup=None
        )

    except Exception:

        pass


# ============================================================
# ПОЛЬЗОВАТЕЛЬСКАЯ ЖАЛОБА
# ============================================================

async def report_request(
    update,
    context,
    request_id
):

    user = update.effective_user

    if not user:
        return

    row = get_request(
        request_id
    )

    if not row:

        await update.effective_message.reply_text(
            "❌ Обращение не найдено."
        )

        return

    context.user_data.clear()

    context.user_data[
        "mode"
    ] = "report_reason"

    context.user_data[
        "report_request_id"
    ] = request_id

    await update.effective_message.reply_text(

        f"🚨 <b>Жалоба на обращение #{request_id}</b>\n\n"
        "Напиши причину жалобы.",

        parse_mode=ParseMode.HTML,

        reply_markup=back_keyboard()

    )


# ============================================================
# ОБРАБОТКА ЖАЛОБЫ ПОЛЬЗОВАТЕЛЯ
# ============================================================

async def process_report_text(
    update,
    context
):

    user = update.effective_user

    if not user:
        return False

    request_id = context.user_data.get(
        "report_request_id"
    )

    if not request_id:
        context.user_data.clear()
        return True

    reason = (
        update.effective_message.text
        or ""
    ).strip()

    if not reason:

        await update.effective_message.reply_text(
            "❌ Причина не может быть пустой."
        )

        return True

    await create_report(
        user.id,
        request_id,
        reason
    )

    admin_chat = setting(
        "admin_chat",
        ""
    )

    if admin_chat:

        try:

            await application.bot.send_message(

                chat_id=int(admin_chat),

                text=(

                    "🚨 <b>НОВАЯ ЖАЛОБА</b>\n\n"

                    f"📨 Обращение: "
                    f"<code>#{request_id}</code>\n"

                    f"👤 Пользователь: "
                    f"<code>{user.id}</code>\n\n"

                    f"📝 Причина:\n"
                    f"{html.escape(reason)}"

                ),

                parse_mode=ParseMode.HTML

            )

        except Exception:

            pass

    context.user_data.clear()

    await update.effective_message.reply_text(

        "✅ Жалоба отправлена "
        "администрации.",

        reply_markup=main_keyboard()

    )

    return True


# ============================================================
# ПРЕДЛОЖЕНИЯ
# ============================================================

async def suggestions_command(
    update,
    context
):

    if not is_admin(
        update.effective_user.id
    ):
        return

    rows = db.execute(
        """
        SELECT *
        FROM suggestions
        ORDER BY id DESC
        LIMIT 20
        """
    ).fetchall()

    if not rows:

        await update.message.reply_text(
            "💡 Предложений пока нет."
        )

        return

    text = (
        "💡 <b>ПРЕДЛОЖЕНИЯ</b>\n\n"
    )

    for row in rows:

        text += (

            f"#{row['id']} — "
            f"<code>{row['user_id']}</code>\n"
            f"{html.escape(row['content'])}\n"
            f"🕒 {row['created']}\n\n"

        )

    await update.message.reply_text(
        text[:4000],
        parse_mode=ParseMode.HTML
    )


# ============================================================
# DAILY QUESTION
# ============================================================

async def daily_question_command(
    update,
    context
):

    if not guard(update):

        await deny(update)

        return

    row = db.execute(
        """
        SELECT *
        FROM daily_questions
        ORDER BY RANDOM()
        LIMIT 1
        """
    ).fetchone()

    if not row:

        question = (
            "Какое событие сегодня "
            "ты запомнишь лучше всего?"
        )

    else:

        question = row["question"]

    await update.effective_message.reply_text(

        "❓ <b>Вопрос дня</b>\n\n"
        f"{html.escape(question)}",

        parse_mode=ParseMode.HTML,

        reply_markup=back_keyboard()

    )


# ============================================================
# СЕКРЕТНОЕ ЗАДАНИЕ
# ============================================================

async def secret_task_command(
    update,
    context
):

    if not guard(update):

        await deny(update)

        return

    row = db.execute(
        """
        SELECT *
        FROM secret_tasks
        ORDER BY RANDOM()
        LIMIT 1
        """
    ).fetchone()

    if not row:

        task = (
            "Напиши сегодня кому-нибудь "
            "что-то хорошее."
        )

    else:

        task = row["task"]

    await update.effective_message.reply_text(

        "🎯 <b>Секретное задание</b>\n\n"
        f"{html.escape(task)}",

        parse_mode=ParseMode.HTML,

        reply_markup=back_keyboard()

    )


# ============================================================
# ЭКСПОРТ СТАТИСТИКИ
# ============================================================

async def export_command(
    update,
    context
):

    if not is_owner(
        update.effective_user.id
    ):
        return

    rows = db.execute(
        """
        SELECT
            id,
            user_id,
            category,
            status,
            created,
            published
        FROM requests
        ORDER BY id DESC
        """
    ).fetchall()

    output = io.StringIO()

    writer = csv.writer(
        output
    )

    writer.writerow([

        "id",
        "user_id",
        "category",
        "status",
        "created",
        "published"

    ])

    for row in rows:

        writer.writerow([

            row["id"],
            row["user_id"],
            row["category"],
            row["status"],
            row["created"],
            row["published"]

        ])

    data = output.getvalue().encode(
        "utf-8-sig"
    )

    document = io.BytesIO(
        data
    )

    document.name = (
        "requests_export.csv"
    )

    await update.message.reply_document(

        document=document,

        caption=(
            "📊 Экспорт обращений."
        )

    )


# ============================================================
# ОЧИСТКА СТАРЫХ ЛОГОВ
# ============================================================

async def cleanup_command(
    update,
    context
):

    if not is_owner(
        update.effective_user.id
    ):
        return

    days = 30

    if context.args:

        try:

            days = int(
                context.args[0]
            )

        except ValueError:

            await update.message.reply_text(
                "❌ Количество дней должно "
                "быть числом."
            )

            return

    if days < 1:

        days = 1

    cutoff = (
        datetime.now(
            timezone.utc
        )
        - timedelta(
            days=days
        )
    ).isoformat()

    cursor = db.execute(
        """
        DELETE FROM logs
        WHERE created < ?
        """,
        (
            cutoff,
        )
    )

    deleted = cursor.rowcount

    db.commit()

    await update.message.reply_text(
        f"🧹 Удалено старых логов: {deleted}"
    )


# ============================================================
# ПРОВЕРКА ОТЛОЖЕННЫХ ПУБЛИКАЦИЙ
# ============================================================

async def scheduled_job(
    context
):

    rows = db.execute(
        """
        SELECT request_id
        FROM scheduled
        WHERE publish_at <= ?
        ORDER BY publish_at ASC
        LIMIT 20
        """,
        (
            datetime.now(
                timezone.utc
            ).isoformat(),
        )
    ).fetchall()

    for row in rows:

        request_id = row[
            "request_id"
        ]

        await publish_request(
            request_id,
            None
        )


# ============================================================
# ОТКРЫТИЕ КАПСУЛ
# ============================================================

async def time_capsule_job(
    context
):

    rows = db.execute(
        """
        SELECT *
        FROM time_capsules
        WHERE open_at <= ?
        AND opened=0
        LIMIT 30
        """,
        (
            datetime.now(
                timezone.utc
            ).isoformat(),
        )
    ).fetchall()

    for row in rows:

        try:

            await application.bot.send_message(

                chat_id=row["user_id"],

                text=(

                    "🕰 <b>ТВОЯ КАПСУЛА ВРЕМЕНИ</b>\n\n"
                    f"{html.escape(row['content'])}"

                ),

                parse_mode=ParseMode.HTML

            )

            db.execute(
                """
                UPDATE time_capsules
                SET opened=1
                WHERE id=?
                """,
                (
                    row["id"],
                )
            )

            db.commit()

        except Exception:

            pass


# ============================================================
# ЕЖЕДНЕВНАЯ СТАТИСТИКА
# ============================================================

async def daily_stats_job(
    context
):

    today = (
        datetime.now(
            timezone.utc
        ).strftime(
            "%Y-%m-%d"
        )
    )

    users = db.execute(
        """
        SELECT COUNT(*) AS c
        FROM users
        WHERE DATE(created)=?
        """,
        (
            today,
        )
    ).fetchone()["c"]

    requests_count = db.execute(
        """
        SELECT COUNT(*) AS c
        FROM requests
        WHERE DATE(created)=?
        """,
        (
            today,
        )
    ).fetchone()["c"]

    published = db.execute(
        """
        SELECT COUNT(*) AS c
        FROM requests
        WHERE DATE(published)=?
        """,
        (
            today,
        )
    ).fetchone()["c"]

    db.execute(
        """
        INSERT OR REPLACE INTO daily_stats(
            day,
            users,
            requests,
            published
        )
        VALUES(?,?,?,?)
        """,
        (
            today,
            users,
            requests_count,
            published
        )
    )

    db.commit()


# ============================================================
# АВТОМАТИЧЕСКАЯ ОЧИСТКА ВРЕМЕННЫХ ДАННЫХ
# ============================================================

async def maintenance_job(
    context
):

    cutoff = (
        datetime.now(
            timezone.utc
        )
        - timedelta(
            days=90
        )
    ).isoformat()

    try:

        db.execute(
            """
            DELETE FROM user_actions
            WHERE created < ?
            """,
            (
                cutoff,
            )
        )

        db.commit()

    except Exception:

        log.exception(
            "Ошибка автоматической очистки"
        )# ============================================================
# КОНЕЦ ФАЙЛА
# ============================================================

# Версия:
# Тень Фастова 3.0
#
# Основные изменения:
# - расширенное меню
# - правила
# - профиль
# - достижения
# - случайная функция
# - расширенная модерация
# - жалобы
# - админ-панель
# - статистика
# - журнал действий
# - отложенные публикации
# - бан / разбан
# - управление администраторами
# - рассылка
# - экспорт статистики
# - машина времени
# - капсулы времени
# - фото-битвы
# - предложения пользователей
# - защита админ-чата
# - BOT_TOKEN через переменную окружения
#
# Важно:
# реальный токен бота в коде не публикуется.
# Используй BOT_TOKEN на хостинге либо вставь свой токен
# в предназначенное для этого место.


# ============================================================
# ДОПОЛНИТЕЛЬНАЯ ЗАЩИТА
# ============================================================

def final_security_check(update):

    user = update.effective_user

    if not user:
        return False

    # Админский чат никогда не должен попадать
    # в пользовательский интерфейс.

    if is_admin_chat(update):

        if is_admin(user.id):
            return False

    # Заблокированные пользователи
    # не могут пользоваться ботом.

    if is_banned(user.id):
        return False

    return True


# ============================================================
# ФИНАЛЬНАЯ ПРОВЕРКА НАСТРОЕК
# ============================================================

def verify_settings():

    defaults = {

        "channel":
            DEFAULT_CHANNEL,

        "admin_chat":
            "",

        "maintenance":
            "0"

    }

    for key, value in defaults.items():

        if setting(
            key,
            None
        ) is None:

            set_setting(
                key,
                value
            )


# ============================================================
# ДОПОЛНИТЕЛЬНАЯ ИНИЦИАЛИЗАЦИЯ
# ============================================================

def initialize_version_30():

    try:

        init_db()

        verify_settings()

        log.info(
            "Версия 3.0 инициализирована."
        )

    except Exception:

        log.exception(
            "Ошибка инициализации версии 3.0."
        )


# ============================================================
# ЗАЩИЩЁННЫЙ ЗАПУСК
# ============================================================

def safe_start():

    try:

        initialize_version_30()

        main()

    except KeyboardInterrupt:

        log.info(
            "Бот остановлен пользователем."
        )

    except Exception:

        log.exception(
            "Критическая ошибка запуска бота."
        )

        raise


# ============================================================
# ИНФОРМАЦИЯ О ВЕРСИИ
# ============================================================

VERSION = "3.0"

VERSION_INFO = (
    "Тень Фастова 3.0"
)


# ============================================================
# ФИНАЛ
# ============================================================

# Запуск производится через main(),
# определённую выше в этом файле.
#
# Не добавляй второй вызов main(),
# если он уже присутствует в конце файла.

# ============================================================
# END
# ============================================================
