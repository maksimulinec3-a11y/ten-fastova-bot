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

# ============================================================
# НАСТРОЙКИ
# ============================================================

# ТОКЕН БОТА
TOKEN = "9174878200:AAGSp7w5NZmZ7GgIdWmLwO1iw8VMy9eMj2M"

# ТВОЙ OWNER ID
OWNER_ID = 8987344203

DEFAULT_CHANNEL = "@antishepotomFastiv"

BOT_NAME = "Тень Фастова 3.0"
DB_FILE = "ten_fastova.db"


logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(message)s",
    level=logging.INFO
)

log = logging.getLogger(__name__)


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
    """)

    db.commit()


# ============================================================
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# ============================================================

def now():

    return datetime.now(
        timezone.utc
    ).strftime(
        "%d.%m.%Y %H:%M UTC"
    )


def setting(
    key,
    default=""
):

    row = db.execute(
        "SELECT value FROM settings WHERE key=?",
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
        VALUES(?,?)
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


def save_user(
    user
):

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
            text=text
        )

    except Exception:

        log.warning(
            "Не удалось уведомить пользователя %s",
            user_id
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
                "ℹ️ Помощь",
                callback_data="help"
            ),

            InlineKeyboardButton(
                "📜 Правила",
                callback_data="rules"
            )

        ],

        [

            InlineKeyboardButton(
                "🎲 Случайное",
                callback_data="random_feature"
            ),

            InlineKeyboardButton(
                "👤 Мой профиль",
                callback_data="profile_me"
            )

        ]

    ])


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
                    "💡 Анонимный советчик",
                    callback_data="advice"
                )

            ],

            [

                InlineKeyboardButton(
                    "📦 Секретный ящик",
                    callback_data="secret_box"
                )

            ]

        ],

        "games": [

            [

                InlineKeyboardButton(
                    "🎡 Колесо фортуны",
                    callback_data="wheel"
                )

            ],

            [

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
# АДМИНСКИЕ КНОПКИ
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
                "👮 Администраторы",
                callback_data="adminpanel:admins"
            ),

            InlineKeyboardButton(
                "🧰 Управление",
                callback_data="adminpanel:manage"
            )

        ],

        [

            InlineKeyboardButton(
                "📣 Рассылка",
                callback_data="adminpanel:broadcast"
            ),

            InlineKeyboardButton(
                "🔧 Настройки",
                callback_data="adminpanel:settings"
            )

        ]

    ]

    if (
        user_id is not None
        and is_owner(user_id)
    ):

        buttons.append([

            InlineKeyboardButton(
                "👑 Статистика владельца",
                callback_data="adminpanel:ownerstats"
            )

        ])

    return InlineKeyboardMarkup(
        buttons
    )


def is_admin_chat(
    update
):

    chat = update.effective_chat

    admin_chat = setting(
        "admin_chat",
        ""
    )

    if not chat or not admin_chat:
        return False

    return str(chat.id) == str(
        admin_chat
    )


async def admin_command(
    update,
    context
):

    if not is_admin(
        update.effective_user.id
    ):

        return

    await admin_dashboard_message(update)


def admin_keyboard(
    request_id
):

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

        [

            InlineKeyboardButton(
                "💬 Ответить",
                callback_data=f"reply:{request_id}"
            )

        ]

    ])


# ============================================================
# /START
# ============================================================

async def start(
    update,
    context
):

    user = update.effective_user

    save_user(user)

    if not guard(update):

        await deny(update)
        return

    await update.message.reply_text(

        f"🌑 <b>{BOT_NAME}</b>\n\n"

        "Добро пожаловать в новое пространство "
        "Фастова.\n\n"

        "Здесь можно:\n"
        "• отправлять анонимные истории\n"
        "• оставлять признания\n"
        "• играть\n"
        "• советоваться\n"
        "• участвовать в рейтингах\n"
        "• создавать капсулы времени\n\n"

        "👇 <b>Выбирай раздел:</b>",

        parse_mode=ParseMode.HTML,

        reply_markup=main_keyboard()

    )


async def profile_command(
    update,
    context
):

    if not guard(update):

        await deny(update)
        return

    user = update.effective_user

    row = db.execute(
        """
        SELECT joined,
               notifications
        FROM users
        WHERE id=?
        """,
        (user.id,)
    ).fetchone()

    if not row:

        save_user(user)

        row = db.execute(
            """
            SELECT joined,
                   notifications
            FROM users
            WHERE id=?
            """,
            (user.id,)
        ).fetchone()

    count = db.execute(
        """
        SELECT COUNT(*)
        FROM requests
        WHERE user_id=?
        """,
        (user.id,)
    ).fetchone()[0]

    published = db.execute(
        """
        SELECT COUNT(*)
        FROM requests
        WHERE user_id=?
        AND status='published'
        """,
        (user.id,)
    ).fetchone()[0]

    username = (
        f"@{html.escape(user.username)}"
        if user.username
        else "не указан"
    )

    text = (

        "👤 <b>Твой профиль</b>\n\n"

        f"🆔 ID: <code>{user.id}</code>\n"

        f"👤 Username: {username}\n"

        f"📅 С нами с: {row['joined']}\n\n"

        f"📨 Отправлено обращений: <b>{count}</b>\n"

        f"📢 Опубликовано: <b>{published}</b>\n\n"

        "🏆 <b>Достижения</b>\n"

        "• Первый шаг — отправь первое обращение\n"
        "• Автор — отправь 5 обращений\n"
        "• Активист — отправь 10 обращений\n\n"

        "🔔 Уведомления: "
        + (
            "включены"
            if row["notifications"]
            else "выключены"
        )

    )

    await update.message.reply_text(

        text,

        parse_mode=ParseMode.HTML,

        reply_markup=back_keyboard()

    )


# ============================================================
# ПРАВИЛА
# ============================================================

RULES_TEXT = """

📜 <b>ПРАВИЛА «ТЕНИ ФАСТОВА»</b>

1️⃣ <b>Личные границы</b>
Не публикуйте фотографии, видео или другие материалы,
по которым можно однозначно идентифицировать человека,
без его согласия.

2️⃣ <b>Запрещённая реклама</b>
Запрещена реклама казино, азартных игр,
18+ / 16+ магазинов и других запрещённых сервисов.

3️⃣ <b>Контент</b>
Запрещены видео и изображения с тяжёлыми телесными
повреждениями, чрезмерно жестоким или откровенным
содержанием.

4️⃣ <b>Спам</b>
Не отправляйте массовый спам, повторяющиеся сообщения
и намеренный засор чата.

5️⃣ <b>Администрация</b>
Запрещены оскорбления администрации, угрозы,
шантаж и попытки давления на администрацию.

6️⃣ <b>Решения администрации</b>
Пожалуйста, соблюдайте указания администрации
и правила проекта.

7️⃣ <b>Ответственность</b>
Администрация не несёт ответственности за содержание
сообщений, отправленных пользователями.

Каждый пользователь самостоятельно отвечает за свои
публикации и соблюдение правил.

⚠️ Администрация оставляет за собой право отклонить
публикацию, если она нарушает правила проекта.
"""


def rules_keyboard():

    return InlineKeyboardMarkup([

        [

            InlineKeyboardButton(
                "⬅️ Назад",
                callback_data="home"
            )

        ]

    ])


async def show_rules(
    update,
    context
):

    message = update.effective_message

    if not message:
        return

    await message.reply_text(

        RULES_TEXT,

        parse_mode=ParseMode.HTML,

        reply_markup=rules_keyboard()

    )


# ============================================================
# ДОПОЛНИТЕЛЬНЫЕ НАСТРОЙКИ
# ============================================================

async def help_command(
    update,
    context
):

    if not guard(update):

        await deny(update)
        return

    text = (

        "ℹ️ <b>Помощь</b>\n\n"

        "📨 <b>Новое обращение</b> — "
        "отправить сообщение на модерацию.\n\n"

        "🌑 <b>Анонимность</b> — "
        "анонимные функции проекта.\n\n"

        "🎮 <b>Игры</b> — "
        "развлекательные функции.\n\n"

        "👥 <b>Сообщество</b> — "
        "истории, объявления и цитаты.\n\n"

        "🕰 <b>Время</b> — "
        "машина и капсула времени.\n\n"

        "📂 <b>Мои обращения</b> — "
        "история твоих отправок.\n\n"

        "📜 <b>Правила</b> — "
        "правила проекта.\n\n"

        "Если что-то не работает — "
        "сообщи администрации."
    )

    await update.message.reply_text(

        text,

        parse_mode=ParseMode.HTML,

        reply_markup=back_keyboard()

    )


# ============================================================
# СОЗДАНИЕ ОБРАЩЕНИЯ
# ============================================================

async def create_request(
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
        VALUES(?,?,?,?,?,?,?,?)
        """,

        (
            user_id,
            category,
            content,
            media_type,
            file_id,
            "pending",
            0,
            now()
        )

    )

    db.commit()

    return cursor.lastrowid


# ============================================================
# ОТПРАВКА НА МОДЕРАЦИЮ
# ============================================================

async def send_request_to_admins(
    request_id
):

    request = get_request(
        request_id
    )

    if not request:
        return

    admin_chat = setting(
        "admin_chat",
        ""
    )

    if not admin_chat:
        log.warning(
            "ADMIN_CHAT не настроен"
        )
        return

    text = (

        "📨 <b>НОВОЕ ОБРАЩЕНИЕ</b>\n\n"

        f"🆔 Номер: <code>#{request_id}</code>\n"

        f"📂 Категория: "
        f"<b>{html.escape(request['category'] or 'Другое')}</b>\n\n"

        "📝 <b>Текст:</b>\n"

        f"{html.escape(request['content'] or '')}\n\n"

        f"🕐 Отправлено: {request['created']}\n\n"

        "⚠️ Сообщение ожидает проверки администраторами."

    )

    try:

        await application.bot.send_message(

            chat_id=admin_chat,

            text=text,

            parse_mode=ParseMode.HTML,

            reply_markup=admin_keyboard(
                request_id
            )

        )

    except Exception as exc:

        log.exception(
            "Ошибка отправки обращения в админ-чат: %s",
            exc
        )


# ============================================================
# ПУБЛИКАЦИЯ
# ============================================================

async def publish_request(
    request_id,
    admin_id
):

    request = get_request(
        request_id
    )

    if not request:
        return False

    if request["status"] != "pending":
        return False

    target = channel()

    bot_username = ""

    try:

        me = await application.bot.get_me()

        if me and me.username:

            bot_username = (
                f"@{me.username}"
            )

    except Exception:

        bot_username = ""

    footer = (

        f"\n\n📨 Отправлено через "
        f"{bot_username}"

        if bot_username

        else
        "\n\n📨 Отправлено через бота"

    )

    post_text = (

        f"🌑 <b>{html.escape(request['category'] or 'Сообщение')}</b>\n\n"

        f"{html.escape(request['content'] or '')}"

        f"{footer}"

    )

    try:

        sent = await application.bot.send_message(

            chat_id=target,

            text=post_text,

            parse_mode=ParseMode.HTML

        )

    except Exception as exc:

        log.exception(
            "Ошибка публикации #%s: %s",
            request_id,
            exc
        )

        return False

    db.execute(

        """
        UPDATE requests
        SET status='published',
            published=?,
            admin_id=?
        WHERE id=?
        """,

        (
            now(),
            admin_id,
            request_id
        )

    )

    db.commit()

    log_action(

        admin_id,

        "publish",

        request_id

    )

    await notify_user(

        request["user_id"],

        f"✅ Твоё обращение #{request_id} "
        "прошло модерацию и опубликовано."

    )

    return True


# ============================================================
# ОТКЛОНЕНИЕ
# ============================================================

async def reject_request(
    request_id,
    admin_id,
    reason="Не соответствует правилам проекта."
):

    request = get_request(
        request_id
    )

    if not request:
        return False

    if request["status"] != "pending":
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

        request["user_id"],

        f"❌ Обращение #{request_id} "
        "отклонено модерацией.\n\n"

        f"Причина: {reason}"

    )

    return True


# ============================================================
# ПРИОРИТЕТ
# ============================================================

async def toggle_priority(
    request_id,
    admin_id
):

    request = get_request(
        request_id
    )

    if not request:
        return

    priority = 0 if request["priority"] else 1

    db.execute(

        """
        UPDATE requests
        SET priority=?
        WHERE id=?
        """,

        (
            priority,
            request_id
        )

    )

    db.commit()

    log_action(

        admin_id,

        "priority",

        request_id

    )


# ============================================================
# АДМИН-ДАШБОРД
# ============================================================

async def admin_dashboard_message(
    update
):

    user = update.effective_user

    if not user:
        return

    if not is_admin(user.id):
        return

    pending = db.execute(
        """
        SELECT COUNT(*)
        FROM requests
        WHERE status='pending'
        """
    ).fetchone()[0]

    published = db.execute(
        """
        SELECT COUNT(*)
        FROM requests
        WHERE status='published'
        """
    ).fetchone()[0]

    rejected = db.execute(
        """
        SELECT COUNT(*)
        FROM requests
        WHERE status='rejected'
        """
    ).fetchone()[0]

    users = db.execute(
        """
        SELECT COUNT(*)
        FROM users
        """
    ).fetchone()[0]

    text = (

        "🛠 <b>АДМИН-ПАНЕЛЬ</b>\n\n"

        f"📨 На проверке: <b>{pending}</b>\n"

        f"✅ Опубликовано: <b>{published}</b>\n"

        f"❌ Отклонено: <b>{rejected}</b>\n"

        f"👥 Пользователей: <b>{users}</b>\n\n"

        "Выбери нужный раздел:"
    )

    await update.message.reply_text(

        text,

        parse_mode=ParseMode.HTML,

        reply_markup=admin_panel_keyboard(
            user.id
        )

    )


# ============================================================
# СПИСОК ОЖИДАЮЩИХ
# ============================================================

async def pending_command(
    update,
    context
):

    user = update.effective_user

    if not user or not is_admin(
        user.id
    ):

        return

    rows = db.execute(

        """
        SELECT *
        FROM requests
        WHERE status='pending'
        ORDER BY priority DESC,
                 id ASC
        LIMIT 20
        """

    ).fetchall()

    if not rows:

        await update.message.reply_text(

            "📭 Сейчас нет сообщений "
            "на модерации.",

            reply_markup=admin_panel_keyboard(
                user.id
            )

        )

        return

    for request in rows:

        text = (

            "📨 <b>На проверке</b>\n\n"

            f"🆔 #{request['id']}\n"

            f"📂 {html.escape(request['category'] or 'Другое')}\n\n"

            f"{html.escape(request['content'] or '')}\n\n"

            f"🕐 {request['created']}"

        )

        await update.message.reply_text(

            text,

            parse_mode=ParseMode.HTML,

            reply_markup=admin_keyboard(
                request["id"]
            )

        )


# ============================================================
# СТАТИСТИКА
# ============================================================

async def stats_command(
    update,
    context
):

    user = update.effective_user

    if not user or not is_admin(
        user.id
    ):

        return

    total = db.execute(
        "SELECT COUNT(*) FROM requests"
    ).fetchone()[0]

    pending = db.execute(
        """
        SELECT COUNT(*)
        FROM requests
        WHERE status='pending'
        """
    ).fetchone()[0]

    published = db.execute(
        """
        SELECT COUNT(*)
        FROM requests
        WHERE status='published'
        """
    ).fetchone()[0]

    rejected = db.execute(
        """
        SELECT COUNT(*)
        FROM requests
        WHERE status='rejected'
        """
    ).fetchone()[0]

    users = db.execute(
        "SELECT COUNT(*) FROM users"
    ).fetchone()[0]

    admins = db.execute(
        "SELECT COUNT(*) FROM admins"
    ).fetchone()[0]

    await update.message.reply_text(

        "📊 <b>СТАТИСТИКА</b>\n\n"

        f"👥 Пользователей: <b>{users}</b>\n"

        f"👮 Администраторов: <b>{admins}</b>\n\n"

        f"📨 Всего обращений: <b>{total}</b>\n"

        f"⏳ На проверке: <b>{pending}</b>\n"

        f"✅ Опубликовано: <b>{published}</b>\n"

        f"❌ Отклонено: <b>{rejected}</b>",

        parse_mode=ParseMode.HTML,

        reply_markup=admin_panel_keyboard(
            user.id
        )

    )


# ============================================================
# /ID
# ============================================================

async def id_command(
    update,
    context
):

    user = update.effective_user

    if not user:
        return

    await update.message.reply_text(

        f"🆔 Твой Telegram ID:\n"
        f"<code>{user.id}</code>",

        parse_mode=ParseMode.HTML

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

    await show_rules(
        update,
        context
    )


# ============================================================
# /ABOUT
# ============================================================

async def about_command(
    update,
    context
):

    await update.message.reply_text(

        f"🌑 <b>{BOT_NAME}</b>\n\n"

        "Анонимный Telegram-бот "
        "для сообщений, историй, игр "
        "и общения жителей Фастова.\n\n"

        "Версия: <b>3.0</b>\n"

        "🛡 Все пользовательские публикации "
        "проходят модерацию.\n\n"

        "📜 Ознакомься с правилами перед "
        "использованием проекта.",

        parse_mode=ParseMode.HTML,

        reply_markup=back_keyboard()

    )


# ============================================================
# /CANCEL
# ============================================================

async def cancel_command(
    update,
    context
):

    context.user_data.clear()

    await update.message.reply_text(

        "❌ Текущее действие отменено.",

        reply_markup=main_keyboard()

    )


# ============================================================
# МОИ ОБРАЩЕНИЯ
# ============================================================

async def my_requests_command(
    update,
    context
):

    user = update.effective_user

    if not user:
        return

    rows = db.execute(

        """
        SELECT id,
               category,
               status,
               created
        FROM requests
        WHERE user_id=?
        ORDER BY id DESC
        LIMIT 20
        """,

        (user.id,)

    ).fetchall()

    if not rows:

        await update.message.reply_text(

            "📭 У тебя пока нет обращений.",

            reply_markup=back_keyboard()

        )

        return

    lines = [

        "📂 <b>Мои обращения</b>\n"

    ]

    for row in rows:

        status_names = {

            "pending": "⏳ На модерации",

            "published": "✅ Опубликовано",

            "rejected": "❌ Отклонено"

        }

        status = status_names.get(

            row["status"],

            row["status"]

        )

        lines.append(

            f"#{row['id']} — "
            f"{html.escape(row['category'] or 'Другое')}\n"
            f"{status} — {row['created']}\n"

        )

    await update.message.reply_text(

        "\n".join(lines),

        parse_mode=ParseMode.HTML,

        reply_markup=back_keyboard()

    )


# ============================================================
# ДОПОЛНИТЕЛЬНАЯ ПРОВЕРКА АДМИН-ЧАТА
# ============================================================

def admin_message_should_be_ignored(
    update
):

    user = update.effective_user

    if not user:
        return False

    if not is_admin_chat(update):
        return False

    if is_admin(user.id):
        return True

    return False


# ============================================================
# ОБРАБОТЧИК CALLBACK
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

    data = query.data or ""

    if admin_message_should_be_ignored(
        update
    ):

        if not data.startswith(
            (
                "accept:",
                "reject:",
                "priority:",
                "profile:",
                "reply:",
                "adminpanel:"
            )
        ):

            return


    # ========================================================
    # ГЛАВНОЕ МЕНЮ
    # ========================================================

    if data == "home":

        await query.edit_message_text(

            "🌑 <b>Главное меню</b>\n\n"
            "Выбери нужный раздел:",

            parse_mode=ParseMode.HTML,

            reply_markup=main_keyboard()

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

        names = {

            "anon":
                "🌑 <b>Анонимность</b>\n\n"
                "Выбери анонимную функцию:",

            "games":
                "🎮 <b>Игры</b>\n\n"
                "Выбери игру:",

            "community":
                "👥 <b>Сообщество</b>\n\n"
                "Выбери раздел:",

            "time":
                "🕰 <b>Время</b>\n\n"
                "Выбери функцию:"

        }

        await query.edit_message_text(

            names.get(
                section,
                "Выбери раздел:"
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

        context.user_data.clear()

        await query.edit_message_text(

            "📨 <b>Новое обращение</b>\n\n"
            "Выбери категорию:",

            parse_mode=ParseMode.HTML,

            reply_markup=categories_keyboard()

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

        context.user_data.clear()

        context.user_data[
            "mode"
        ] = "request"

        context.user_data[
            "category"
        ] = category

        await query.edit_message_text(

            "📨 <b>Новое обращение</b>\n\n"

            f"Категория: "
            f"<b>{html.escape(category)}</b>\n\n"

            "✍️ Теперь напиши своё сообщение.\n\n"

            "Оно будет отправлено на "
            "модерацию анонимно.",

            parse_mode=ParseMode.HTML,

            reply_markup=back_keyboard()

        )

        return


    # ========================================================
    # ПОМОЩЬ
    # ========================================================

    if data == "help":

        await query.edit_message_text(

            "ℹ️ <b>Помощь</b>\n\n"

            "📨 Новое обращение — отправить "
            "анонимное сообщение.\n\n"

            "🌑 Анонимность — специальные "
            "анонимные функции.\n\n"

            "🎮 Игры — развлечения.\n\n"

            "👥 Сообщество — истории, "
            "объявления и цитаты.\n\n"

            "🕰 Время — машина и капсула времени.\n\n"

            "📂 Мои обращения — история "
            "твоих отправок.\n\n"

            "🔎 Поиск — поиск опубликованных "
            "сообщений.\n\n"

            "⚙️ Настройки — управление "
            "уведомлениями.",

            parse_mode=ParseMode.HTML,

            reply_markup=back_keyboard()

        )

        return


    # ========================================================
    # ПРАВИЛА
    # ========================================================

    if data == "rules":

        await query.edit_message_text(

            RULES_TEXT,

            parse_mode=ParseMode.HTML,

            reply_markup=rules_keyboard()

        )

        return


    # ========================================================
    # ПРОФИЛЬ
    # ========================================================

    if data == "profile_me":

        row = db.execute(

            """
            SELECT joined,
                   notifications
            FROM users
            WHERE id=?
            """,

            (user.id,)

        ).fetchone()

        if not row:

            save_user(user)

            row = db.execute(

                """
                SELECT joined,
                       notifications
                FROM users
                WHERE id=?
                """,

                (user.id,)

            ).fetchone()

        count = db.execute(

            """
            SELECT COUNT(*)
            FROM requests
            WHERE user_id=?
            """,

            (user.id,)

        ).fetchone()[0]

        published = db.execute(

            """
            SELECT COUNT(*)
            FROM requests
            WHERE user_id=?
            AND status='published'
            """,

            (user.id,)

        ).fetchone()[0]

        await query.edit_message_text(

            "👤 <b>Мой профиль</b>\n\n"

            f"🆔 ID: <code>{user.id}</code>\n"

            f"📨 Обращений: <b>{count}</b>\n"

            f"📢 Опубликовано: <b>{published}</b>\n"

            f"📅 С нами с: {row['joined']}\n\n"

            "🏆 <b>Достижения</b>\n"

            "• Первый шаг — первое обращение\n"
            "• Автор — 5 обращений\n"
            "• Активист — 10 обращений",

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
            SELECT id,
                   category,
                   status,
                   created
            FROM requests
            WHERE user_id=?
            ORDER BY id DESC
            LIMIT 10
            """,

            (user.id,)

        ).fetchall()

        if not rows:

            await query.edit_message_text(

                "📭 У тебя пока нет обращений.",

                reply_markup=back_keyboard()

            )

            return

        statuses = {

            "pending": "⏳",

            "published": "✅",

            "rejected": "❌"

        }

        lines = [

            "📂 <b>Мои обращения</b>\n"

        ]

        for row in rows:

            lines.append(

                f"#{row['id']} "
                f"{statuses.get(row['status'], '❔')} "
                f"{html.escape(row['category'] or 'Другое')}\n"
                f"{row['created']}\n"

            )

        await query.edit_message_text(

            "\n".join(lines),

            parse_mode=ParseMode.HTML,

            reply_markup=back_keyboard()

        )

        return


    # ========================================================
    # СЛУЧАЙНОЕ
    # ========================================================

    if data == "random_feature":

        features = [

            "🌙 Сегодня хороший день "
            "для нового начала.",

            "✨ Возможно, именно сегодня "
            "тебя ждёт что-то интересное.",

            "🎲 Иногда случайность "
            "приводит к лучшему результату.",

            "💭 Не забывай отдыхать "
            "и давать себе время.",

            "🌑 Даже маленький шаг "
            "может стать началом большой истории."

        ]

        await query.edit_message_text(

            "🎲 <b>Случайное сообщение</b>\n\n"
            + random.choice(features),

            parse_mode=ParseMode.HTML,

            reply_markup=back_keyboard()

        )

        return


    # ========================================================
    # ПРИНЯТЬ
    # ========================================================

    if data.startswith(
        "accept:"
    ):

        if not is_admin(user.id):

            return

        try:

            request_id = int(
                data.split(
                    ":",
                    1
                )[1]
            )

        except ValueError:

            return

        success = await publish_request(

            request_id,

            user.id

        )

        if success:

            await query.edit_message_text(

                "✅ <b>Обращение опубликовано.</b>\n\n"
                f"Номер: #{request_id}",

                parse_mode=ParseMode.HTML

            )

        else:

            await query.answer(

                "Сообщение уже обработано "
                "или не найдено.",

                show_alert=True

            )

        return


    # ========================================================
    # ОТКЛОНИТЬ
    # ========================================================

    if data.startswith(
        "reject:"
    ):

        if not is_admin(user.id):

            return

        try:

            request_id = int(
                data.split(
                    ":",
                    1
                )[1]
            )

        except ValueError:

            return

        success = await reject_request(

            request_id,

            user.id

        )

        if success:

            await query.edit_message_text(

                "❌ <b>Обращение отклонено.</b>\n\n"
                f"Номер: #{request_id}",

                parse_mode=ParseMode.HTML

            )

        else:

            await query.answer(

                "Сообщение уже обработано "
                "или не найдено.",

                show_alert=True

            )

        return


    # ========================================================
    # ПРИОРИТЕТ
    # ========================================================

    if data.startswith(
        "priority:"
    ):

        if not is_admin(user.id):

            return

        try:

            request_id = int(
                data.split(
                    ":",
                    1
                )[1]
            )

        except ValueError:

            return

        await toggle_priority(

            request_id,

            user.id

        )

        await query.answer(
            "Приоритет изменён."
        )

        return


    # ========================================================
    # ПРОФИЛЬ АВТОРА
    # ========================================================

    if data.startswith(
        "profile:"
    ):

        if not is_admin(user.id):

            return

        try:

            request_id = int(
                data.split(
                    ":",
                    1
                )[1]
            )

        except ValueError:

            return

        request = get_request(
            request_id
        )

        if not request:

            await query.answer(
                "Обращение не найдено.",
                show_alert=True
            )

            return

        author = db.execute(

            """
            SELECT id,
                   username,
                   first_name,
                   joined
            FROM users
            WHERE id=?
            """,

            (request["user_id"],)

        ).fetchone()

        if not author:

            await query.answer(
                "Пользователь не найден.",
                show_alert=True
            )

            return

        username = (

            f"@{html.escape(author['username'])}"

            if author["username"]

            else "не указан"

        )

        await query.edit_message_text(

            "👤 <b>Профиль автора</b>\n\n"

            f"🆔 ID: <code>{author['id']}</code>\n"

            f"👤 Username: {username}\n"

            f"📛 Имя: "
            f"{html.escape(author['first_name'] or 'не указано')}\n"

            f"📅 Регистрация: {author['joined']}\n\n"

            f"📨 Обращение: #{request_id}",

            parse_mode=ParseMode.HTML,

            reply_markup=InlineKeyboardMarkup([

                [

                    InlineKeyboardButton(

                        "⬅️ К обращению",

                        callback_data=(
                            f"back_request:{request_id}"
                        )

                    )

                ]

            ])

        )

        return


    # ========================================================
    # ВОЗВРАТ К ОБРАЩЕНИЮ
    # ========================================================

    if data.startswith(
        "back_request:"
    ):

        if not is_admin(user.id):

            return

        try:

            request_id = int(
                data.split(
                    ":",
                    1
                )[1]
            )

        except ValueError:

            return

        request = get_request(
            request_id
        )

        if not request:

            await query.answer(
                "Обращение не найдено.",
                show_alert=True
            )

            return

        await query.edit_message_text(

            "📨 <b>Обращение</b>\n\n"

            f"🆔 #{request_id}\n"

            f"📂 {html.escape(request['category'] or 'Другое')}\n\n"

            f"{html.escape(request['content'] or '')}",

            parse_mode=ParseMode.HTML,

            reply_markup=admin_keyboard(
                request_id
            )

        )

        return


# ============================================================
# ОБРАБОТКА ТЕКСТА ПОЛЬЗОВАТЕЛЯ
# ============================================================

async def handle_text(
    update,
    context
):

    user = update.effective_user

    if not user:
        return

    # Никогда не обрабатываем обычные сообщения
    # администраторов в админ-чате как пользовательские.
    if is_admin_chat(update):

        if is_admin(user.id):

            return

        return

    if not guard(update):

        await deny(update)
        return

    save_user(user)

    text = (

        update.effective_message.text

        or ""

    ).strip()

    if not text:
        return

    mode = context.user_data.get(
        "mode"
    )


    # ========================================================
    # ОБРАЩЕНИЕ
    # ========================================================

    if mode == "request":

        category = context.user_data.get(
            "category",
            "Другое"
        )

        request_id = await create_request(

            user.id,

            category,

            text

        )

        await send_request_to_admins(

            request_id

        )

        context.user_data.clear()

        await update.message.reply_text(

            f"✅ Обращение #{request_id} "
            "отправлено на модерацию.\n\n"
            "После проверки ты получишь уведомление.",

            reply_markup=main_keyboard()

        )

        return


    # ========================================================
    # ДНЕВНИК
    # ========================================================

    if mode == "diary":

        db.execute(

            """
            INSERT INTO diary(
                user_id,
                content,
                created
            )
            VALUES(?,?,?)
            """,

            (
                user.id,
                text,
                now()
            )

        )

        db.commit()

        request_id = await create_request(

            user.id,

            "Анонимный дневник",

            text

        )

        await send_request_to_admins(

            request_id

        )

        context.user_data.clear()

        await update.message.reply_text(

            "📖 Запись сохранена "
            "и отправлена на модерацию.",

            reply_markup=main_keyboard()

        )

        return


    # ========================================================
    # ИСПОВЕДЬ
    # ========================================================

    if mode == "confession":

        db.execute(

            """
            INSERT INTO confessions(
                user_id,
                content,
                created
            )
            VALUES(?,?,?)
            """,

            (
                user.id,
                text,
                now()
            )

        )

        db.commit()

        request_id = await create_request(

            user.id,

            "Исповедь",

            text

        )

        await send_request_to_admins(

            request_id

        )

        context.user_data.clear()

        await update.message.reply_text(

            "🤫 Исповедь отправлена "
            "на модерацию.",

            reply_markup=main_keyboard()

        )

        return


    # ========================================================
    # СОВЕТЧИК
    # ========================================================

    if mode == "advice":

        db.execute(

            """
            INSERT INTO advice(
                user_id,
                question,
                answer,
                created
            )
            VALUES(?,?,?,?)
            """,

            (
                user.id,
                text,
                "",
                now()
            )

        )

        db.commit()

        request_id = await create_request(

            user.id,

            "Анонимный советчик",

            text

        )

        await send_request_to_admins(

            request_id

        )

        context.user_data.clear()

        await update.message.reply_text(

            "💡 Вопрос отправлен "
            "на модерацию.",

            reply_markup=main_keyboard()

        )

        return# ============================================================
# КНОПКИ МОДЕРАЦИИ
# ============================================================

def admin_keyboard(
    request_id
):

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

        [

            InlineKeyboardButton(
                "💬 Ответить",
                callback_data=f"reply:{request_id}"
            )

        ]

    ])


# ============================================================
# /START
# ============================================================

async def start(
    update,
    context
):

    user = update.effective_user

    if not user:
        return

    save_user(user)

    if not guard(update):

        await deny(update)
        return

    await update.message.reply_text(

        f"🌑 <b>{BOT_NAME}</b>\n\n"

        "Добро пожаловать в новое пространство "
        "Фастова.\n\n"

        "Здесь можно:\n"
        "• отправлять анонимные истории\n"
        "• оставлять признания\n"
        "• играть\n"
        "• советоваться\n"
        "• участвовать в рейтингах\n"
        "• создавать капсулы времени\n\n"

        "👇 <b>Выбирай раздел:</b>",

        parse_mode=ParseMode.HTML,

        reply_markup=main_keyboard()

    )


# ============================================================
# ПРОФИЛЬ
# ============================================================

def profile_keyboard():

    return InlineKeyboardMarkup([

        [

            InlineKeyboardButton(
                "🔔 Уведомления",
                callback_data="profile_notifications"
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
                "⬅️ Назад",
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

    if not row:

        return (
            "👤 <b>Профиль</b>\n\n"
            "Профиль пока не создан."
        )

    total = db.execute(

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

    rejected = db.execute(

        """
        SELECT COUNT(*)
        FROM requests
        WHERE user_id=?
        AND status='rejected'
        """,

        (user_id,)

    ).fetchone()[0]

    username = row["username"]

    if username:

        username = (
            "@"
            + html.escape(username)
        )

    else:

        username = "не указан"

    return (

        "👤 <b>Мой профиль</b>\n\n"

        f"🆔 ID: <code>{user_id}</code>\n"

        f"👤 Username: {username}\n\n"

        f"📨 Всего обращений: <b>{total}</b>\n"

        f"✅ Опубликовано: <b>{published}</b>\n"

        f"❌ Отклонено: <b>{rejected}</b>\n\n"

        f"📅 Регистрация: {row['joined']}\n\n"

        "🏆 <b>Достижения</b>\n"

        "Используй кнопку ниже, "
        "чтобы посмотреть достижения."

    )


async def profile_command(
    update,
    context
):

    user = update.effective_user

    if not user:
        return

    if not guard(update):

        await deny(update)
        return

    save_user(user)

    await update.message.reply_text(

        profile_text(user.id),

        parse_mode=ParseMode.HTML,

        reply_markup=profile_keyboard()

    )


# ============================================================
# ПРАВИЛА
# ============================================================

RULES_TEXT = """

📜 <b>ПРАВИЛА «ТЕНИ ФАСТОВА»</b>

1️⃣ <b>Личные границы</b>

Не публикуйте фотографии, видео или другие материалы,
по которым можно однозначно идентифицировать человека,
без его согласия.

2️⃣ <b>Запрещённая реклама</b>

Запрещена реклама казино, азартных игр,
18+ / 16+ магазинов и других запрещённых сервисов.

3️⃣ <b>Контент</b>

Запрещены видео и изображения с тяжёлыми телесными
повреждениями, чрезмерно жестоким или откровенным
содержанием.

4️⃣ <b>Спам</b>

Не отправляйте массовый спам, повторяющиеся сообщения
и намеренный засор чата.

5️⃣ <b>Администрация</b>

Запрещены оскорбления администрации, угрозы,
шантаж и попытки давления на администрацию.

6️⃣ <b>Решения администрации</b>

Пожалуйста, соблюдайте указания администрации
и правила проекта.

7️⃣ <b>Ответственность</b>

Администрация не несёт ответственности за содержание
сообщений, отправленных пользователями.

Каждый пользователь самостоятельно отвечает за свои
публикации и соблюдение правил.

⚠️ Администрация оставляет за собой право отклонить
публикацию, если она нарушает правила проекта.
"""


def rules_keyboard():

    return InlineKeyboardMarkup([

        [

            InlineKeyboardButton(
                "⬅️ Назад",
                callback_data="home"
            )

        ]

    ])


async def show_rules(
    update,
    context
):

    message = update.effective_message

    if not message:
        return

    await message.reply_text(

        RULES_TEXT,

        parse_mode=ParseMode.HTML,

        reply_markup=rules_keyboard()

    )


async def rules_command(
    update,
    context
):

    if not guard(update):

        await deny(update)
        return

    await show_rules(
        update,
        context
    )


# ============================================================
# HELP
# ============================================================

async def help_command(
    update,
    context
):

    if not guard(update):

        await deny(update)
        return

    await update.message.reply_text(

        "ℹ️ <b>Помощь</b>\n\n"

        "📨 <b>Новое обращение</b> — "
        "отправить сообщение на модерацию.\n\n"

        "🌑 <b>Анонимность</b> — "
        "специальные анонимные функции.\n\n"

        "🎮 <b>Игры</b> — "
        "развлекательные функции.\n\n"

        "👥 <b>Сообщество</b> — "
        "истории, объявления и цитаты.\n\n"

        "🕰 <b>Время</b> — "
        "машина и капсула времени.\n\n"

        "📂 <b>Мои обращения</b> — "
        "история твоих отправок.\n\n"

        "🔎 <b>Поиск</b> — "
        "поиск опубликованных сообщений.\n\n"

        "⚙️ <b>Настройки</b> — "
        "управление уведомлениями.",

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

    await update.message.reply_text(

        f"🌑 <b>{BOT_NAME}</b>\n\n"

        "Анонимный Telegram-бот "
        "для сообщений, историй, игр "
        "и общения жителей Фастова.\n\n"

        "Версия: <b>3.0</b>\n\n"

        "🛡 Все пользовательские публикации "
        "проходят модерацию.\n\n"

        "📜 Перед использованием обязательно "
        "ознакомься с правилами.",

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

    await update.message.reply_text(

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

    context.user_data.clear()

    await update.message.reply_text(

        "❌ Текущее действие отменено.",

        reply_markup=main_keyboard()

    )


# ============================================================
# СОЗДАНИЕ ОБРАЩЕНИЯ
# ============================================================

async def create_request(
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
        VALUES(?,?,?,?,?,?,?,?)
        """,

        (
            user_id,
            category,
            content,
            media_type,
            file_id,
            "pending",
            0,
            now()
        )

    )

    db.commit()

    return cursor.lastrowid


# ============================================================
# ОТПРАВКА В АДМИН-ЧАТ
# ============================================================

async def send_request_to_admins(
    request_id
):

    request = get_request(
        request_id
    )

    if not request:
        return

    admin_chat = setting(
        "admin_chat",
        ""
    )

    if not admin_chat:

        log.warning(
            "ADMIN_CHAT не настроен"
        )

        return

    text = (

        "📨 <b>НОВОЕ ОБРАЩЕНИЕ</b>\n\n"

        f"🆔 Номер: <code>#{request_id}</code>\n"

        f"📂 Категория: "
        f"<b>{html.escape(request['category'] or 'Другое')}</b>\n\n"

        "📝 <b>Текст:</b>\n"

        f"{html.escape(request['content'] or '')}\n\n"

        f"🕐 Отправлено: {request['created']}\n\n"

        "⚠️ Сообщение ожидает проверки администраторами."

    )

    try:

        await application.bot.send_message(

            chat_id=admin_chat,

            text=text,

            parse_mode=ParseMode.HTML,

            reply_markup=admin_keyboard(
                request_id
            )

        )

    except Exception as exc:

        log.exception(

            "Ошибка отправки обращения "
            "в админ-чат: %s",

            exc

        )


# ============================================================
# ПУБЛИКАЦИЯ
# ============================================================

async def publish_request(
    request_id,
    admin_id
):

    request = get_request(
        request_id
    )

    if not request:
        return False

    if request["status"] != "pending":
        return False

    target = channel()

    bot_username = ""

    try:

        me = await application.bot.get_me()

        if me and me.username:

            bot_username = (
                "@"
                + me.username
            )

    except Exception:

        bot_username = ""

    if bot_username:

        footer = (

            "\n\n📨 Отправлено через "
            + bot_username

        )

    else:

        footer = (
            "\n\n📨 Отправлено через бота"
        )

    post_text = (

        f"🌑 <b>"
        f"{html.escape(request['category'] or 'Сообщение')}"
        f"</b>\n\n"

        f"{html.escape(request['content'] or '')}"

        f"{footer}"

    )

    try:

        await application.bot.send_message(

            chat_id=target,

            text=post_text,

            parse_mode=ParseMode.HTML

        )

    except Exception as exc:

        log.exception(

            "Ошибка публикации #%s: %s",

            request_id,

            exc

        )

        return False

    db.execute(

        """
        UPDATE requests
        SET status='published',
            published=?,
            admin_id=?
        WHERE id=?
        """,

        (
            now(),
            admin_id,
            request_id
        )

    )

    db.commit()

    log_action(

        admin_id,

        "publish",

        request_id

    )

    await notify_user(

        request["user_id"],

        f"✅ Твоё обращение #{request_id} "
        "прошло модерацию и опубликовано."

    )

    return True


# ============================================================
# ОТКЛОНЕНИЕ
# ============================================================

async def reject_request(
    request_id,
    admin_id,
    reason="Не соответствует правилам проекта."
):

    request = get_request(
        request_id
    )

    if not request:
        return False

    if request["status"] != "pending":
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

        request["user_id"],

        f"❌ Обращение #{request_id} "
        "отклонено модерацией.\n\n"

        f"Причина: {reason}"

    )

    return True


# ============================================================
# ПРИОРИТЕТ
# ============================================================

async def toggle_priority(
    request_id,
    admin_id
):

    request = get_request(
        request_id
    )

    if not request:
        return

    priority = (

        0

        if request["priority"]

        else

        1

    )

    db.execute(

        """
        UPDATE requests
        SET priority=?
        WHERE id=?
        """,

        (
            priority,
            request_id
        )

    )

    db.commit()

    log_action(

        admin_id,

        "priority",

        request_id

    )


# ============================================================
# /PENDING
# ============================================================

async def pending_command(
    update,
    context
):

    user = update.effective_user

    if not user:
        return

    if not is_admin(
        user.id
    ):

        return

    rows = db.execute(

        """
        SELECT *
        FROM requests
        WHERE status='pending'
        ORDER BY priority DESC,
                 id ASC
        LIMIT 20
        """

    ).fetchall()

    if not rows:

        await update.message.reply_text(

            "📭 Сейчас нет сообщений "
            "на модерации.",

            reply_markup=admin_panel_keyboard(
                user.id
            )

        )

        return

    for request in rows:

        text = (

            "📨 <b>На проверке</b>\n\n"

            f"🆔 #{request['id']}\n"

            f"📂 "
            f"{html.escape(request['category'] or 'Другое')}\n\n"

            f"{html.escape(request['content'] or '')}\n\n"

            f"🕐 {request['created']}"

        )

        await update.message.reply_text(

            text,

            parse_mode=ParseMode.HTML,

            reply_markup=admin_keyboard(
                request["id"]
            )

        )


# ============================================================
# /STATS
# ============================================================

async def stats_command(
    update,
    context
):

    user = update.effective_user

    if not user:
        return

    if not is_admin(
        user.id
    ):

        return

    total = db.execute(
        "SELECT COUNT(*) FROM requests"
    ).fetchone()[0]

    pending = db.execute(

        """
        SELECT COUNT(*)
        FROM requests
        WHERE status='pending'
        """

    ).fetchone()[0]

    published = db.execute(

        """
        SELECT COUNT(*)
        FROM requests
        WHERE status='published'
        """

    ).fetchone()[0]

    rejected = db.execute(

        """
        SELECT COUNT(*)
        FROM requests
        WHERE status='rejected'
        """

    ).fetchone()[0]

    users = db.execute(

        "SELECT COUNT(*) FROM users"

    ).fetchone()[0]

    admins = db.execute(

        "SELECT COUNT(*) FROM admins"

    ).fetchone()[0]

    await update.message.reply_text(

        "📊 <b>СТАТИСТИКА</b>\n\n"

        f"👥 Пользователей: <b>{users}</b>\n"

        f"👮 Администраторов: <b>{admins}</b>\n\n"

        f"📨 Всего обращений: <b>{total}</b>\n"

        f"⏳ На проверке: <b>{pending}</b>\n"

        f"✅ Опубликовано: <b>{published}</b>\n"

        f"❌ Отклонено: <b>{rejected}</b>",

        parse_mode=ParseMode.HTML,

        reply_markup=admin_panel_keyboard(
            user.id
        )

    )


# ============================================================
# /MY_REQUESTS
# ============================================================

async def my_requests_command(
    update,
    context
):

    user = update.effective_user

    if not user:
        return

    rows = db.execute(

        """
        SELECT id,
               category,
               status,
               created
        FROM requests
        WHERE user_id=?
        ORDER BY id DESC
        LIMIT 20
        """,

        (user.id,)

    ).fetchall()

    if not rows:

        await update.message.reply_text(

            "📭 У тебя пока нет обращений.",

            reply_markup=back_keyboard()

        )

        return

    status_names = {

        "pending":
            "⏳ На модерации",

        "published":
            "✅ Опубликовано",

        "rejected":
            "❌ Отклонено"

    }

    lines = [

        "📂 <b>Мои обращения</b>\n"

    ]

    for row in rows:

        status = status_names.get(

            row["status"],

            row["status"]

        )

        lines.append(

            f"#{row['id']} — "
            f"{html.escape(row['category'] or 'Другое')}\n"

            f"{status} — {row['created']}\n"

        )

    await update.message.reply_text(

        "\n".join(lines),

        parse_mode=ParseMode.HTML,

        reply_markup=back_keyboard()

    )


# ============================================================
# ADMIN DASHBOARD
# ============================================================

async def admin_dashboard_message(
    update
):

    user = update.effective_user

    if not user:
        return

    if not is_admin(
        user.id
    ):

        return

    pending = db.execute(

        """
        SELECT COUNT(*)
        FROM requests
        WHERE status='pending'
        """

    ).fetchone()[0]

    published = db.execute(

        """
        SELECT COUNT(*)
        FROM requests
        WHERE status='published'
        """

    ).fetchone()[0]

    rejected = db.execute(

        """
        SELECT COUNT(*)
        FROM requests
        WHERE status='rejected'
        """

    ).fetchone()[0]

    users = db.execute(

        """
        SELECT COUNT(*)
        FROM users
        """

    ).fetchone()[0]

    text = (

        "🛠 <b>АДМИН-ПАНЕЛЬ</b>\n\n"

        f"📨 На проверке: <b>{pending}</b>\n"

        f"✅ Опубликовано: <b>{published}</b>\n"

        f"❌ Отклонено: <b>{rejected}</b>\n"

        f"👥 Пользователей: <b>{users}</b>\n\n"

        "Выбери нужный раздел:"

    )

    await update.message.reply_text(

        text,

        parse_mode=ParseMode.HTML,

        reply_markup=admin_panel_keyboard(
            user.id
        )

    )


# ============================================================
# ADMIN COMMAND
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

        return

    await admin_dashboard_message(update)
    if not guard(update):
        await deny(update)
        return

    await update.message.reply_text(
        RULES_TEXT,
        parse_mode=ParseMode.HTML,
        reply_markup=rules_keyboard()
    )


# ============================================================
# О БОТЕ
# ============================================================

async def about_command(
    update,
    context
):

    if not guard(update):

        await deny(update)
        return

    await update.message.reply_text(

        f"🌑 <b>{BOT_NAME}</b>\n\n"

        "Анонимное пространство, "
        "где можно рассказать то, "
        "что обычно остаётся невысказанным.\n\n"

        f"📢 Канал: {html.escape(channel())}\n\n"

        "Версия: 3.0",

        parse_mode=ParseMode.HTML,

        reply_markup=back_keyboard()

    )


# ============================================================
# ОТМЕНА
# ============================================================

async def cancel(
    update,
    context
):

    if not guard(update):

        await deny(update)
        return

    context.user_data.clear()

    await update.message.reply_text(

        "❌ Действие отменено.",

        reply_markup=main_keyboard()

    )


# ============================================================
# МОИ ОБРАЩЕНИЯ
# ============================================================

async def my_requests_command(
    update,
    context
):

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

        (
            update.effective_user.id,
        )

    ).fetchall()

    if not rows:

        await update.message.reply_text(

            "📂 У тебя пока нет обращений.",

            reply_markup=main_keyboard()

        )

        return

    statuses = {

        "pending":
            "🕓 На проверке",

        "accepted":
            "✅ Принято",

        "rejected":
            "❌ Отклонено",

        "published":
            "📢 Опубликовано",

        "deleted":
            "🗑 Удалено",

        "publishing":
            "📤 Публикуется"

    }

    text = (
        "📂 <b>Твои обращения</b>\n\n"
    )

    for r in rows:

        text += (

            f"#{r['id']} — "
            f"{html.escape(r['category'] or '')}\n"

            f"{statuses.get(r['status'], r['status'])}\n"

            f"{r['created']}\n\n"

        )

    await update.message.reply_text(

        text,

        parse_mode=ParseMode.HTML,

        reply_markup=main_keyboard()

    )


# ============================================================
# СЛУЧАЙНАЯ ПРАВДА
# ============================================================

TRUTHS = [

    "🤫 Какой секрет ты никогда никому не рассказывал?",

    "👀 Кто тебе нравится, но ты никогда ему это не скажешь?",

    "😶 О чём ты чаще всего думаешь перед сном?",

    "🔥 Какой самый безумный поступок ты совершал?",

    "💭 Какого человека из прошлого ты иногда вспоминаешь?",

    "😂 Какой самый неловкий момент произошёл с тобой?",

    "❤️ Кому ты хотел бы написать прямо сейчас?",

    "🌑 Что ты скрываешь от большинства людей?",

    "🎭 Когда ты последний раз делал вид, "
    "что всё хорошо?",

    "🕵️ Если бы никто никогда не узнал — "
    "что бы ты сделал?"

]


# ============================================================
# КОЛЕСО ФОРТУНЫ
# ============================================================

WHEEL = [

    "🎡 Напиши человеку, с которым давно не общался.",

    "🎡 Признайся кому-нибудь в симпатии.",

    "🎡 Сегодня тебе нельзя грустить.",

    "🎡 Расскажи один настоящий секрет.",

    "🎡 Сделай фотографию своего дня.",

    "🎡 Напиши анонимное доброе сообщение.",

    "🎡 Загадай желание.",

    "🎡 Отправь кому-нибудь ❤️.",

    "🎡 Сегодня удача на твоей стороне.",

    "🎡 Тебе выпадает право ничего не делать 10 минут."

]


# ============================================================
# ЦИТАТЫ
# ============================================================

QUOTES = [

    "«Иногда молчание говорит больше тысячи слов.»",

    "«То, что кажется концом, иногда оказывается началом.»",

    "«Не все истории заканчиваются там, где мы думаем.»",

    "«Будь собой. Остальные роли уже заняты.»",

    "«Самые важные разговоры иногда происходят внутри нас.»",

    "«У каждого человека есть история, которую никто не знает.»",

    "«Иногда один человек может изменить целый день.»",

    "«Не бойся начать сначала.»"

]


# ============================================================
# CALLBACK НАЧАЛО
# ============================================================

async def callbacks(
    update,
    context
):

    q = update.callback_query

    if not q:
        return

    user = q.from_user

    if not user:
        return

    data = q.data or ""

    if not guard(update):

        await q.answer(
            "🚫 Доступ запрещён.",
            show_alert=True
        )

        return

    await q.answer()

    # Кнопки правил всегда доступны из пользовательского интерфейса.
    if data == "rules":

        await q.edit_message_text(

            RULES_TEXT,

            parse_mode=ParseMode.HTML,

            reply_markup=rules_keyboard()

        )

        return


    if data == "rules_ok":

        set_setting(
            f"rules_read_{user.id}",
            now()
        )

        await q.edit_message_text(

            "✅ <b>Правила приняты.</b>\n\n"

            "Спасибо, что ознакомился. "
            "Пользуйся ботом уважительно.",

            parse_mode=ParseMode.HTML,

            reply_markup=main_keyboard()

        )

        return


    if data == "profile_me":

        row = db.execute(

            """
            SELECT joined, notifications
            FROM users
            WHERE id=?
            """,

            (
                user.id,
            )

        ).fetchone()

        await q.edit_message_text(

            "👤 <b>Мой профиль</b>\n\n"

            f"🆔 ID: <code>{user.id}</code>\n"

            f"📅 В боте с: "
            f"{html.escape(row['joined'] if row else now())}\n"

            f"🔔 Уведомления: "
            f"{'включены' if row and row['notifications'] else 'выключены'}\n\n"

            "Твои личные данные не публикуются "
            "вместе с анонимными обращениями.",

            parse_mode=ParseMode.HTML,

            reply_markup=InlineKeyboardMarkup([

                [

                    InlineKeyboardButton(
                        "⬅️ Назад",
                        callback_data="home"
                    )

                ]

            ])

        )

        return


    if data == "random_feature":

        options = [
            "wheel",
            "quote",
            "truth"
        ]

        choice = random.choice(
            options
        )

        if choice == "wheel":

            result = random.choice(
                WHEEL
            )

            text = (
                "🎡 <b>Случайный выбор</b>\n\n"
                + html.escape(result)
            )

        elif choice == "quote":

            result = random.choice(
                QUOTES
            )

            text = (
                "💬 <b>Случайная цитата</b>\n\n"
                + html.escape(result)
            )

        else:

            result = random.choice(
                TRUTHS
            )

            text = (
                "🎲 <b>Случайный вопрос</b>\n\n"
                + html.escape(result)
            )

        await q.edit_message_text(

            text,

            parse_mode=ParseMode.HTML,

            reply_markup=InlineKeyboardMarkup([

                [

                    InlineKeyboardButton(
                        "🎲 Ещё",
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
    # ГЛАВНОЕ МЕНЮ
    # ========================================================

    if data == "home":

        context.user_data.clear()

        await q.edit_message_text(

            "🌑 <b>Главное меню</b>\n\n"

            "Выбери действие:",

            parse_mode=ParseMode.HTML,

            reply_markup=main_keyboard()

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

        names = {

            "anon":
                "🌑 <b>Анонимность</b>\n\n"
                "Выбери функцию:",

            "games":
                "🎮 <b>Игры</b>\n\n"
                "Выбери игру:",

            "community":
                "👥 <b>Сообщество</b>\n\n"
                "Выбери раздел:",

            "time":
                "🕰 <b>Время</b>\n\n"
                "Выбери функцию:"

        }

        await q.edit_message_text(

            names.get(
                section,
                "Выбери раздел:"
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

        context.user_data.clear()

        await q.edit_message_text(

            "📨 <b>Новое обращение</b>\n\n"

            "Выбери категорию:",

            parse_mode=ParseMode.HTML,

            reply_markup=categories_keyboard()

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

        context.user_data.clear()

        context.user_data[
            "mode"
        ] = "request"

        context.user_data[
            "category"
        ] = category

        await q.edit_message_text(

            "📨 <b>Новое обращение</b>\n\n"

            f"Категория: "
            f"<b>{html.escape(category)}</b>\n\n"

            "✍️ Теперь напиши своё сообщение.\n\n"

            "Оно будет отправлено на "
            "модерацию анонимно.",

            parse_mode=ParseMode.HTML,

            reply_markup=back_keyboard()

        )

        return


    # ========================================================
    # ПОМОЩЬ
    # ========================================================

    if data == "help":

        await q.edit_message_text(

            "ℹ️ <b>Помощь</b>\n\n"

            "📨 Новое обращение — отправить "
            "анонимное сообщение.\n\n"

            "🌑 Анонимность — специальные "
            "анонимные функции.\n\n"

            "🎮 Игры — развлечения.\n\n"

            "👥 Сообщество — истории, "
            "объявления и цитаты.\n\n"

            "🕰 Время — машина и капсула времени.\n\n"

            "📂 Мои обращения — история "
            "твоих отправок.\n\n"

            "🔎 Поиск — поиск опубликованных "
            "сообщений.\n\n"

            "⚙️ Настройки — управление "
            "уведомлениями.",

            parse_mode=ParseMode.HTML,

            reply_markup=back_keyboard()

        )

        return


    # ========================================================
    # МАШИНА ВРЕМЕНИ
    # ========================================================

    if data == "time_machine":

        context.user_data[
            "mode"
        ] = "time_machine"

        await q.edit_message_text(

            "⏳ <b>Машина времени</b>\n\n"

            "На сколько лет назад "
            "хочешь посмотреть?\n\n"

            "Напиши число, например:\n"

            "<code>3</code>",

            parse_mode=ParseMode.HTML,

            reply_markup=back_keyboard()

        )

        return


    # ========================================================
    # КАПСУЛА ВРЕМЕНИ
    # ========================================================

    if data == "time_capsule":

        context.user_data[
            "mode"
        ] = "capsule"

        await q.edit_message_text(

            "🕰 <b>Капсула времени</b>\n\n"

            "Напиши сообщение, которое "
            "хочешь сохранить.",

            parse_mode=ParseMode.HTML,

            reply_markup=back_keyboard()

        )

        return


    # ========================================================
    # ДНЕВНИК
    # ========================================================

    if data == "diary":

        context.user_data.clear()

        context.user_data[
            "mode"
        ] = "diary"

        await q.edit_message_text(

            "📖 <b>Анонимный дневник</b>\n\n"

            "Напиши запись из своего дневника.\n\n"

            "Она будет отправлена на модерацию.",

            parse_mode=ParseMode.HTML,

            reply_markup=back_keyboard()

        )

        return


    # ========================================================
    # ИСПОВЕДЬ
    # ========================================================

    if data == "confession":

        context.user_data.clear()

        context.user_data[
            "mode"
        ] = "confession"

        await q.edit_message_text(

            "🤫 <b>Исповедь</b>\n\n"

            "Расскажи то, что давно хотел "
            "сказать.",

            parse_mode=ParseMode.HTML,

            reply_markup=back_keyboard()

        )

        return


    # ========================================================
    # СОВЕТЧИК
    # ========================================================

    if data == "advice":

        context.user_data.clear()

        context.user_data[
            "mode"
        ] = "advice"

        await q.edit_message_text(

            "🧠 <b>Анонимный советчик</b>\n\n"

            "Опиши свою ситуацию или вопрос.",

            parse_mode=ParseMode.HTML,

            reply_markup=back_keyboard()

        )

        return


    # ========================================================
    # СЕКРЕТНЫЙ ЯЩИК
    # ========================================================

    if data == "secret_box":

        context.user_data.clear()

        context.user_data[
            "mode"
        ] = "secret_box"

        await q.edit_message_text(

            "📦 <b>Секретный ящик</b>\n\n"

            "Напиши свой секрет.",

            parse_mode=ParseMode.HTML,

            reply_markup=back_keyboard()

        )

        return


    # ========================================================
    # ТАЙНАЯ КОМНАТА
    # ========================================================

    if data == "secret_room":

        await q.edit_message_text(

            "🎭 <b>Тайная комната</b>\n\n"

            "Здесь можно оставить "
            "сообщение, которое увидит "
            "только администрация.\n\n"

            "Напиши его после нажатия "
            "кнопки ниже.",

            parse_mode=ParseMode.HTML,

            reply_markup=InlineKeyboardMarkup([

                [

                    InlineKeyboardButton(
                        "✍️ Написать",
                        callback_data="secret_room_write"
                    )

                ],

                [

                    InlineKeyboardButton(
                        "⬅️ Назад",
                        callback_data="menu:anon"
                    )

                ]

            ])

        )

        return


    if data == "secret_room_write":

        context.user_data.clear()

        context.user_data[
            "mode"
        ] = "secret_room"

        await q.edit_message_text(

            "🎭 Напиши сообщение для "
            "тайной комнаты.",

            reply_markup=back_keyboard()

        )

        return


    # ========================================================
    # КОЛЕСО
    # ========================================================

    if data == "wheel":

        result = random.choice(
            WHEEL
        )

        await q.edit_message_text(

            f"🎡 <b>Колесо фортуны</b>\n\n"

            f"{html.escape(result)}",

            parse_mode=ParseMode.HTML,

            reply_markup=InlineKeyboardMarkup([

                [

                    InlineKeyboardButton(
                        "🎡 Крутить ещё",
                        callback_data="wheel"
                    )

                ],

                [

                    InlineKeyboardButton(
                        "⬅️ Назад",
                        callback_data="menu:games"
                    )

                ]

            ])

        )

        return


    # ========================================================
    # ПРАВДА
    # ========================================================

    if data == "truth":

        result = random.choice(
            TRUTHS
        )

        await q.edit_message_text(

            "🎲 <b>Случайная правда</b>\n\n"

            f"{html.escape(result)}",

            parse_mode=ParseMode.HTML,

            reply_markup=InlineKeyboardMarkup([

                [

                    InlineKeyboardButton(
                        "🎲 Ещё",
                        callback_data="truth"
                    )

                ],

                [

                    InlineKeyboardButton(
                        "⬅️ Назад",
                        callback_data="menu:games"
                    )

                ]

            ])

        )
        maintenance = setting(
                "maintenance",
                "0"
        )
        admin_chat = setting(
                "admin_chat",
                ""
        )
        await q.edit_message_text(

                "🔧 <b>Настройки бота</b>\n\n"

                f"🛠 Техработы: "
                f"{'включены' if maintenance == '1' else 'выключены'}\n"

                f"💬 Чат модерации: "
                f"<code>{html.escape(admin_chat or 'не задан')}</code>\n"

                f"📢 Канал: "
                f"{html.escape(channel())}",

                parse_mode=ParseMode.HTML,

                reply_markup=admin_panel_keyboard(
                    user.id
                )

        )

        return



    if data == "admin_back":

        if not is_admin(user.id):
            return

        await q.edit_message_text(

            "🛡 <b>Панель администратора</b>\n\n"
            "Выбери действие:",

            parse_mode=ParseMode.HTML,

            reply_markup=admin_panel_keyboard(
                user.id
            )

        )

        return


    # ========================================================
    # ПУБЛИКАЦИЯ / ОТКЛОНЕНИЕ
    # ========================================================

    if data.startswith(
        "publish:"
    ):

        if not is_admin(user.id):
            return

        try:

            request_id = int(
                data.split(
                    ":",
                    1
                )[1]
            )

        except ValueError:

            await q.answer(
                "Неверный ID.",
                show_alert=True
            )

            return

        await publish_request(
            update,
            context,
            request_id
        )

        return


    if data.startswith(
        "reject:"
    ):

        if not is_admin(user.id):
            return

        try:

            request_id = int(
                data.split(
                    ":",
                    1
                )[1]
            )

        except ValueError:

            await q.answer(
                "Неверный ID.",
                show_alert=True
            )

            return

        await reject_request(
            update,
            context,
            request_id
        )

        return


    if data.startswith(
        "priority:"
    ):

        if not is_admin(user.id):
            return

        try:

            request_id = int(
                data.split(
                    ":",
                    1
                )[1]
            )

        except ValueError:

            await q.answer(
                "Неверный ID.",
                show_alert=True
            )

            return

        row = get_request(
            request_id
        )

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
            (
                "priority_on"
                if new_priority
                else "priority_off"
            ),
            request_id
        )

        await q.answer(
            "Приоритет обновлён."
        )

        try:

            await q.edit_message_reply_markup(
                reply_markup=admin_keyboard(
                    request_id
                )
            )

        except Exception:

            pass

        return


    # ========================================================
    # ЖАЛОБЫ
    # ========================================================

    if data == "report":

        context.user_data.clear()

        context.user_data[
            "mode"
        ] = "report"

        await q.edit_message_text(

            "🚨 <b>Жалоба</b>\n\n"

            "Напиши, на что хочешь пожаловаться.\n\n"

            "Укажи максимально понятно, "
            "что именно нарушает правила.",

            parse_mode=ParseMode.HTML,

            reply_markup=back_keyboard()

        )

        return


    # ========================================================
    # НЕИЗВЕСТНАЯ КНОПКА
    # ========================================================

    await q.answer(
        "Эта кнопка больше недоступна.",
        show_alert=True
    )


# ============================================================
# АДМИНСКАЯ ПРОВЕРКА СООБЩЕНИЯ
# ============================================================

def admin_message_should_be_ignored(
    update
):

    if not update:
        return False

    user = update.effective_user

    if not user:
        return False

    if not is_admin(
        user.id
    ):

        return False

    return is_admin_chat(
        update
    )


# ============================================================
# СОЗДАНИЕ ОБРАЩЕНИЯ
# ============================================================

async def create_request(
    update,
    context,
    category=None,
    content=None,
    media_type=None,
    file_id=None
):

    user = update.effective_user

    if not user:
        return None

    if is_banned(
        user.id
    ):

        await deny(
            update
        )

        return None

    if not category:

        category = context.user_data.get(
            "category",
            "Другое"
        )

    if content is None:

        message = update.effective_message

        if not message:
            return None

        content = message.text or ""

    request_id = db.execute(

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
        VALUES(?,?,?,?,?,?,?,?)
        """,

        (
            user.id,
            category,
            content,
            media_type,
            file_id,
            "pending",
            0,
            now()
        )

    ).lastrowid

    db.commit()

    await send_request_to_admins(
        request_id
    )

    return request_id


# ============================================================
# ОТПРАВКА ОБРАЩЕНИЯ АДМИНИСТРАТОРАМ
# ============================================================

async def send_request_to_admins(
    request_id
):

    row = get_request(
        request_id
    )

    if not row:
        return

    category = html.escape(
        row["category"] or "Другое"
    )

    content = html.escape(
        row["content"] or ""
    )

    text = (

        "📨 <b>Новое обращение</b>\n\n"

        f"🆔 ID: <code>{row['id']}</code>\n"

        f"📂 Категория: <b>{category}</b>\n"

        f"🕒 Время: {html.escape(row['created'])}\n\n"

        f"💬 <b>Текст:</b>\n"
        f"{content or '—'}"

    )

    if row["priority"]:

        text += "\n\n⭐ <b>Приоритетное</b>"

    keyboard = admin_keyboard(
        request_id
    )

    admin_chat = setting(
        "admin_chat",
        ""
    )

    sent = False

    if admin_chat:

        try:

            if row["media_type"] == "photo":

                await application.bot.send_photo(

                    chat_id=admin_chat,

                    photo=row["file_id"],

                    caption=text,

                    parse_mode=ParseMode.HTML,

                    reply_markup=keyboard

                )

            elif row["media_type"] == "video":

                await application.bot.send_video(

                    chat_id=admin_chat,

                    video=row["file_id"],

                    caption=text,

                    parse_mode=ParseMode.HTML,

                    reply_markup=keyboard

                )

            else:

                await application.bot.send_message(

                    chat_id=admin_chat,

                    text=text,

                    parse_mode=ParseMode.HTML,

                    reply_markup=keyboard

                )

            sent = True

        except Exception:

            log.exception(
                "Ошибка отправки обращения в admin_chat"
            )

    if not sent:

        admin_rows = db.execute(
            "SELECT id FROM admins"
        ).fetchall()

        recipients = {
            OWNER_ID
        }

        for admin_row in admin_rows:

            recipients.add(
                admin_row["id"]
            )

        for admin_id in recipients:

            try:

                if row["media_type"] == "photo":

                    await application.bot.send_photo(

                        chat_id=admin_id,

                        photo=row["file_id"],

                        caption=text,

                        parse_mode=ParseMode.HTML,

                        reply_markup=keyboard

                    )

                elif row["media_type"] == "video":

                    await application.bot.send_video(

                        chat_id=admin_id,

                        video=row["file_id"],

                        caption=text,

                        parse_mode=ParseMode.HTML,

                        reply_markup=keyboard

                    )

                else:

                    await application.bot.send_message(

                        chat_id=admin_id,

                        text=text,

                        parse_mode=ParseMode.HTML,

                        reply_markup=keyboard

                    )

                sent = True

            except Exception:

                log.warning(
                    "Не удалось отправить обращение админу %s",
                    admin_id
                )

    if sent:

        log_action(
            OWNER_ID,
            "request_sent_to_moderation",
            request_id
        )


# ============================================================
# ПУБЛИКАЦИЯ
# ============================================================

async def publish_request(
    update,
    context,
    request_id
):

    user = update.effective_user

    if not user or not is_admin(
        user.id
    ):

        return

    row = get_request(
        request_id
    )

    if not row:

        await update.callback_query.answer(
            "Обращение не найдено.",
            show_alert=True
        )

        return

    if row["status"] == "published":

        await update.callback_query.answer(
            "Уже опубликовано.",
            show_alert=True
        )

        return

    set_status = db.execute(

        """
        UPDATE requests
        SET status='publishing',
            admin_id=?
        WHERE id=?
        """,

        (
            user.id,
            request_id
        )

    )

    db.commit()

    try:

        channel_name = channel()

        bot_username = ""

        try:

            me = await application.bot.get_me()

            bot_username = (
                me.username
                or ""
            )

        except Exception:

            pass

        footer = (

            f"\n\n📨 Отправлено через "

            f"@{bot_username}"

            if bot_username

            else
            "\n\n📨 Отправлено через бота"

        )

        text = (

            f"📢 <b>{html.escape(row['category'] or 'Другое')}</b>\n\n"

            f"{html.escape(row['content'] or '')}"

            f"{footer}"

        )

        if row["media_type"] == "photo":

            message = await application.bot.send_photo(

                chat_id=channel_name,

                photo=row["file_id"],

                caption=text,

                parse_mode=ParseMode.HTML

            )

        elif row["media_type"] == "video":

            message = await application.bot.send_video(

                chat_id=channel_name,

                video=row["file_id"],

                caption=text,

                parse_mode=ParseMode.HTML

            )

        else:

            message = await application.bot.send_message(

                chat_id=channel_name,

                text=text,

                parse_mode=ParseMode.HTML

            )

        db.execute(

            """
            UPDATE requests
            SET status='published',
                published=?
            WHERE id=?
            """,

            (
                now(),
                request_id
            )

        )

        db.commit()

        log_action(
            user.id,
            "publish",
            request_id
        )

        await notify_user(

            row["user_id"],

            "✅ Твоё обращение прошло модерацию "
            "и было опубликовано."

        )

        await update.callback_query.answer(
            "Опубликовано."
        )

        try:

            await update.callback_query.edit_message_reply_markup(
                reply_markup=admin_keyboard(
                    request_id
                )
            )

        except Exception:

            pass

        return message

    except Exception as exc:

        log.exception(
            "Ошибка публикации %s",
            request_id
        )

        db.execute(

            """
            UPDATE requests
            SET status='pending'
            WHERE id=?
            """,

            (
                request_id,
            )

        )

        db.commit()

        await update.callback_query.answer(

            "Ошибка публикации. "
            "Проверь канал и права бота.",

            show_alert=True

        )

        return None


# ============================================================
# ОТКЛОНЕНИЕ
# ============================================================

async def reject_request(
    update,
    context,
    request_id
):

    user = update.effective_user

    if not user or not is_admin(
        user.id
    ):

        return

    row = get_request(
        request_id
    )

    if not row:

        await update.callback_query.answer(
            "Обращение не найдено.",
            show_alert=True
        )

        return

    db.execute(

        """
        UPDATE requests
        SET status='rejected',
            admin_id=?
        WHERE id=?
        """,

        (
            user.id,
            request_id
        )

    )

    db.commit()

    log_action(
        user.id,
        "reject",
        request_id
    )

    await notify_user(

        row["user_id"],

        "❌ Твоё обращение не прошло модерацию."

    )

    await update.callback_query.answer(
        "Обращение отклонено."
    )

    try:

        await update.callback_query.edit_message_reply_markup(
            reply_markup=admin_keyboard(
                request_id
            )
        )

    except Exception:

        pass


# ============================================================
# ПРИОРИТЕТ
# ============================================================

async def toggle_priority(
    update,
    context
):

    if not update.callback_query:
        return

    user = update.effective_user

    if not user or not is_admin(
        user.id
    ):

        return

    data = (
        update.callback_query.data
        or ""
    )

    try:

        request_id = int(
            data.split(
                ":",
                1
            )[1]
        )

    except Exception:

        return

    row = get_request(
        request_id
    )

    if not row:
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

    await update.callback_query.answer(
        "Приоритет обновлён."
    )# ============================================================
# USERINFO
# ============================================================

async def userinfo_command(
    update,
    context
):

    if not is_admin(
        update.effective_user.id
    ):
        return

    if not context.args:

        await update.message.reply_text(
            "/userinfo ID"
        )

        return

    try:

        target_id = int(
            context.args[0]
        )

    except ValueError:

        await update.message.reply_text(
            "❌ ID должен быть числом."
        )

        return

    row = db.execute(
        """
        SELECT *
        FROM users
        WHERE id=?
        """,
        (
            target_id,
        )
    ).fetchone()

    if not row:

        await update.message.reply_text(
            "❌ Пользователь не найден."
        )

        return

    username = (
        "@"
        + row["username"]
        if row["username"]
        else "нет"
    )

    first_name = (
        row["first_name"]
        or "нет"
    )

    requests_count = db.execute(
        """
        SELECT COUNT(*) AS c
        FROM requests
        WHERE user_id=?
        """,
        (
            target_id,
        )
    ).fetchone()["c"]

    published_count = db.execute(
        """
        SELECT COUNT(*) AS c
        FROM requests
        WHERE user_id=?
        AND status='published'
        """,
        (
            target_id,
        )
    ).fetchone()["c"]

    ban = db.execute(
        """
        SELECT *
        FROM bans
        WHERE user_id=?
        """,
        (
            target_id,
        )
    ).fetchone()

    ban_text = (
        "🚫 Заблокирован"
        if ban
        else
        "✅ Не заблокирован"
    )

    text = (
        "👤 <b>Информация о пользователе</b>\n\n"

        f"🆔 ID: <code>{target_id}</code>\n"
        f"👤 Username: "
        f"{html.escape(username)}\n"
        f"📛 Имя: "
        f"{html.escape(first_name)}\n\n"

        f"📨 Обращений: {requests_count}\n"
        f"📢 Опубликовано: {published_count}\n"
        f"🔐 Статус: {ban_text}"
    )

    if ban:

        text += (
            "\n\n"
            f"Причина блокировки: "
            f"{html.escape(ban['reason'] or 'Не указана')}"
        )

    await update.message.reply_text(
        text,
        parse_mode=ParseMode.HTML
    )


# ============================================================
# УСТАНОВКА КАНАЛА
# ============================================================

async def setchannel_command(
    update,
    context
):

    if not is_owner(
        update.effective_user.id
    ):
        return

    if not context.args:

        await update.message.reply_text(
            "Использование:\n"
            "/setchannel @канал"
        )

        return

    target = (
        context.args[0]
        .strip()
    )

    if not target.startswith("@"):

        await update.message.reply_text(
            "❌ Канал должен начинаться с @."
        )

        return

    set_setting(
        "channel",
        target
    )

    log_action(
        update.effective_user.id,
        "setchannel"
    )

    await update.message.reply_text(
        "✅ Канал публикации изменён:\n"
        f"{html.escape(target)}",
        parse_mode=ParseMode.HTML
    )


# ============================================================
# УСТАНОВКА АДМИН-ЧАТА
# ============================================================

async def setadminchat_command(
    update,
    context
):

    if not is_owner(
        update.effective_user.id
    ):
        return

    if not context.args:

        await update.message.reply_text(
            "Использование:\n"
            "/setadminchat ID\n\n"
            "Например:\n"
            "/setadminchat -1001234567890"
        )

        return

    value = (
        context.args[0]
        .strip()
    )

    try:

        int(value)

    except ValueError:

        await update.message.reply_text(
            "❌ ID админ-чата должен быть числом."
        )

        return

    set_setting(
        "admin_chat",
        value
    )

    log_action(
        update.effective_user.id,
        "setadminchat"
    )

    await update.message.reply_text(
        "✅ Админ-чат установлен:\n"
        f"<code>{html.escape(value)}</code>",
        parse_mode=ParseMode.HTML
    )


# ============================================================
# ТЕХНИЧЕСКОЕ ОБСЛУЖИВАНИЕ
# ============================================================

async def maintenance_command(
    update,
    context
):

    if not is_owner(
        update.effective_user.id
    ):
        return

    current = setting(
        "maintenance",
        "0"
    )

    if current == "1":

        set_setting(
            "maintenance",
            "0"
        )

        status = (
            "выключены"
        )

    else:

        set_setting(
            "maintenance",
            "1"
        )

        status = (
            "включены"
        )

    log_action(
        update.effective_user.id,
        "maintenance"
    )

    await update.message.reply_text(
        "🛠 Технические работы "
        f"{status}."
    )


# ============================================================
# РАССЫЛКА
# ============================================================

async def broadcast_command(
    update,
    context
):

    if not is_owner(
        update.effective_user.id
    ):
        return

    context.user_data.clear()

    context.user_data[
        "mode"
    ] = "broadcast"

    await update.message.reply_text(
        "📣 <b>Рассылка</b>\n\n"
        "Напиши сообщение, которое "
        "получат пользователи.\n\n"
        "Для отмены используй /cancel.",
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
        "📋 <b>Последние действия</b>\n\n"
    )

    for row in rows:

        admin_id = (
            row["admin_id"]
            or "-"
        )

        action = (
            row["action"]
            or "-"
        )

        request_id = (
            row["request_id"]
            or "-"
        )

        created = (
            row["created"]
            or "-"
        )

        text += (
            f"🕒 {html.escape(str(created))}\n"
            f"👤 <code>{admin_id}</code>\n"
            f"⚙️ {html.escape(str(action))}\n"
            f"🆔 #{request_id}\n\n"
        )

    if len(text) > 4000:

        text = text[:3950] + "\n..."

    await update.message.reply_text(
        text,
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

        request = get_request(
            row["request_id"]
        )

        content = (
            request["content"]
            if request
            else
            "Сообщение недоступно"
        )

        if len(content) > 500:

            content = (
                content[:500]
                + "..."
            )

        text = (
            "🚨 <b>ЖАЛОБА</b>\n\n"

            f"🆔 Жалоба: #{row['id']}\n"
            f"📨 Обращение: #{row['request_id']}\n"
            f"👤 Отправитель: "
            f"<code>{row['user_id']}</code>\n"
            f"📝 Причина: "
            f"{html.escape(row['reason'] or 'Не указана')}\n\n"

            "📄 Сообщение:\n"
            f"{html.escape(content)}"
        )

        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton(
                    "✅ Закрыть",
                    callback_data=(
                        f"report_close:{row['id']}"
                    )
                ),
                InlineKeyboardButton(
                    "🗑 Удалить публикацию",
                    callback_data=(
                        f"report_delete:{row['id']}"
                    )
                )
            ]
        ])

        await update.message.reply_text(
            text,
            parse_mode=ParseMode.HTML,
            reply_markup=keyboard
        )


# ============================================================
# ДОБАВЛЕНИЕ ЖАЛОБЫ
# ============================================================

async def create_report(
    user_id,
    request_id,
    reason
):

    row = get_request(
        request_id
    )

    if not row:
        return False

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

    return True


# ============================================================
# ЗАПРОС ПРЕДЛОЖЕНИЯ
# ============================================================

async def process_suggestion(
    update,
    context
):

    user = update.effective_user

    if not user:
        return

    text = (
        update.effective_message.text
        or ""
    ).strip()

    if not text:
        return

    admin_chat = setting(
        "admin_chat",
        ""
    )

    db.execute(
        """
        INSERT INTO suggestions(
            user_id,
            content,
            status,
            created
        )
        VALUES(?,?,?,?)
        """,
        (
            user.id,
            text,
            "pending",
            now()
        )
    )

    db.commit()

    if admin_chat:

        try:

            await application.bot.send_message(
                chat_id=int(admin_chat),
                text=(
                    "💡 <b>НОВОЕ ПРЕДЛОЖЕНИЕ</b>\n\n"
                    f"{html.escape(text)}"
                ),
                parse_mode=ParseMode.HTML
            )

        except Exception:

            log.exception(
                "Ошибка отправки предложения"
            )

    context.user_data.clear()

    await update.effective_message.reply_text(
        "✅ Спасибо! Предложение отправлено "
        "администрации.",
        reply_markup=main_keyboard()
    )


# ============================================================
# ВРЕМЕННАЯ КАПСУЛА
# ============================================================

async def process_time_capsule(
    update,
    context
):

    user = update.effective_user

    if not user:
        return

    text = (
        update.effective_message.text
        or ""
    ).strip()

    if not text:
        return

    open_at = (
        datetime.now(
            timezone.utc
        )
        + timedelta(
            days=365
        )
    ).isoformat()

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
            text,
            open_at,
            now()
        )
    )

    db.commit()

    context.user_data.clear()

    await update.effective_message.reply_text(
        "🕰 <b>Капсула времени создана!</b>\n\n"
        "Я сохраню её до указанной даты.\n"
        "Открытие — через год.",
        parse_mode=ParseMode.HTML,
        reply_markup=main_keyboard()
    )


# ============================================================
# ПОИСК
# ============================================================

async def process_search(
    update,
    context
):

    user = update.effective_user

    if not user:
        return

    query = (
        update.effective_message.text
        or ""
    ).strip()

    if not query:
        return

    rows = db.execute(
        """
        SELECT *
        FROM requests
        WHERE status='published'
        AND content LIKE ?
        ORDER BY id DESC
        LIMIT 10
        """,
        (
            "%" + query + "%",
        )
    ).fetchall()

    context.user_data.clear()

    if not rows:

        await update.effective_message.reply_text(
            "🔎 По твоему запросу ничего "
            "не найдено.",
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
            f"🆔 #{row['id']}\n"
            f"{html.escape(content)}\n\n"
        )

    if len(result) > 4000:

        result = (
            result[:3950]
            + "\n..."
        )

    await update.effective_message.reply_text(
        result,
        parse_mode=ParseMode.HTML,
        reply_markup=main_keyboard()
    )


# ============================================================
# СЛУЧАЙНАЯ ФУНКЦИЯ
# ============================================================

async def random_feature_command(
    update,
    context
):

    user = update.effective_user

    if not user:
        return

    if not guard(update):

        await deny(update)
        return

    features = [
        (
            "🎲 <b>Случайный вопрос</b>\n\n"
            "Какое место в твоём городе "
            "ты бы показал гостю первым?"
        ),
        (
            "🎲 <b>Случайная мысль</b>\n\n"
            "Иногда маленькое решение "
            "меняет целый день."
        ),
        (
            "🎲 <b>Случайное задание</b>\n\n"
            "Напиши человеку, с которым "
            "давно не общался, что-нибудь доброе."
        ),
        (
            "🎲 <b>Случайная тема</b>\n\n"
            "Какой момент этого года "
            "ты хотел бы запомнить?"
        )
    ]

    await update.message.reply_text(
        random.choice(features),
        parse_mode=ParseMode.HTML,
        reply_markup=main_keyboard()
    )


# ============================================================
# ПРОФИЛЬ
# ============================================================

async def profile_command(
    update,
    context
):

    user = update.effective_user

    if not user:
        return

    if not guard(update):

        await deny(update)
        return

    save_user(user)

    await update.message.reply_text(
        profile_text(
            user.id
        ),
        parse_mode=ParseMode.HTML,
        reply_markup=profile_keyboard()
    )


# ============================================================
# ОБРАБОТКА КОМАНДЫ /START
# ============================================================

async def start_command(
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

    context.user_data.clear()

    await update.message.reply_text(
        f"🌑 <b>Добро пожаловать в "
        f"{html.escape(BOT_NAME)}</b>\n\n"
        "Здесь можно отправлять "
        "анонимные сообщения, истории, "
        "советы и пользоваться "
        "дополнительными функциями.\n\n"
        "Перед использованием обязательно "
        "ознакомься с правилами.",
        parse_mode=ParseMode.HTML,
        reply_markup=main_keyboard()
    )


# ============================================================
# /HELP
# ============================================================

async def help_command(
    update,
    context
):

    if not guard(update):

        await deny(update)
        return

    await update.message.reply_text(
        "ℹ️ <b>Помощь</b>\n\n"
        "📨 Новое обращение — отправить "
        "сообщение на модерацию.\n\n"
        "🌑 Анонимность — анонимные функции.\n\n"
        "🎮 Игры — небольшие игры.\n\n"
        "👥 Сообщество — истории и другие "
        "разделы.\n\n"
        "🕰 Время — машина и капсула времени.\n\n"
        "📂 Мои обращения — история отправок.\n\n"
        "🔎 Поиск — поиск опубликованных "
        "сообщений.\n\n"
        "⚙️ Настройки — управление "
        "уведомлениями.",
        parse_mode=ParseMode.HTML,
        reply_markup=main_keyboard()
    )


# ============================================================
# /ID
# ============================================================

async def id_command(
    update,
    context
):

    if not guard(update):

        await deny(update)
        return

    user = update.effective_user

    if not user:
        return

    await update.message.reply_text(
        "🆔 Твой Telegram ID:\n"
        f"<code>{user.id}</code>",
        parse_mode=ParseMode.HTML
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

    await update.message.reply_text(
        RULES_TEXT,
        parse_mode=ParseMode.HTML,
        reply_markup=rules_keyboard()
    )


# ============================================================
# /ABOUT
# ============================================================

async def about_command(
    update,
    context
):

    if not guard(update):

        await deny(update)
        return

    await update.message.reply_text(
        f"🌑 <b>{html.escape(BOT_NAME)}</b>\n\n"
        "Анонимный Telegram-бот "
        "сообществa.\n\n"
        "Все сообщения проходят "
        "модерацию перед публикацией.\n\n"
        "⚠️ Администрация не несёт "
        "ответственности за содержание "
        "сообщений, отправленных "
        "пользователями.",
        parse_mode=ParseMode.HTML,
        reply_markup=main_keyboard()
    )


# ============================================================
# /CANCEL
# ============================================================

async def cancel_command(
    update,
    context
):

    context.user_data.clear()

    await update.message.reply_text(
        "❌ Текущее действие отменено.",
        reply_markup=main_keyboard()
    )


# ============================================================
# /MY_REQUESTS
# ============================================================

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
        LIMIT 20
        """,
        (
            user.id,
        )
    ).fetchall()

    if not rows:

        await update.message.reply_text(
            "📂 У тебя пока нет обращений.",
            reply_markup=main_keyboard()
        )

        return

    status_names = {

        "pending":
            "🕓 На модерации",

        "accepted":
            "✅ Принято",

        "rejected":
            "❌ Отклонено",

        "published":
            "📢 Опубликовано"

    }

    result = (
        "📂 <b>Мои обращения</b>\n\n"
    )

    for row in rows:

        result += (
            f"#{row['id']} — "
            f"{html.escape(row['category'] or 'Другое')}\n"
            f"{status_names.get(row['status'], row['status'])}\n"
            f"🕒 {row['created']}\n\n"
        )

    if len(result) > 4000:

        result = (
            result[:3950]
            + "\n..."
        )

    await update.message.reply_text(
        result,
        parse_mode=ParseMode.HTML,
        reply_markup=main_keyboard()
    )# ============================================================
# РАССЫЛКА ЧЕРЕЗ КОМАНДУ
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
        "SELECT id FROM users"
    ).fetchall()

    sent = 0
    failed = 0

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
        "📣 Рассылка завершена.\n\n"
        f"✅ {sent}\n"
        f"❌ {failed}"
    )


# ============================================================
# ПРОВЕРКА ЗАПЛАНИРОВАННЫХ
# ============================================================

async def scheduled_job(
    context
):

    rows = db.execute(
        """
        SELECT *
        FROM scheduled
        """
    ).fetchall()

    current = datetime.now(
        timezone.utc
    )

    for row in rows:

        try:

            publish_at = datetime.fromisoformat(
                row["publish_at"]
            )

            if publish_at <= current:

                await publish_request(
                    row["request_id"]
                )

        except Exception as e:

            log.exception(
                "Ошибка scheduled: %s",
                e
            )


# ============================================================
# КАПСУЛЫ ВРЕМЕНИ
# ============================================================

async def capsule_job(
    context
):

    rows = db.execute(
        """
        SELECT *
        FROM time_capsules
        """
    ).fetchall()

    current = datetime.now(
        timezone.utc
    )

    for row in rows:

        try:

            open_at = datetime.fromisoformat(
                row["open_at"]
            )

            if open_at > current:
                continue

            await notify_user(
                row["user_id"],
                "🕰 <b>Капсула времени открылась!</b>\n\n"
                + html.escape(
                    row["content"]
                )
            )

            db.execute(
                """
                DELETE FROM time_capsules
                WHERE id=?
                """,
                (
                    row["id"],
                )
            )

            db.commit()

        except Exception:

            log.exception(
                "Ошибка капсулы."
            )


# ============================================================
# POST INIT
# ============================================================

async def post_init(
    app
):

    global application

    application = app

    init_db()

    if app.job_queue:

        app.job_queue.run_repeating(
            scheduled_job,
            interval=30,
            first=10
        )

        app.job_queue.run_repeating(
            capsule_job,
            interval=60,
            first=15
        )

    log.info(
        "Бот успешно запущен."
    )


# ============================================================
# ОШИБКИ
# ============================================================

async def error_handler(
    update,
    context
):

    log.exception(
        "Ошибка Telegram:",
        exc_info=context.error
    )


# ============================================================
# ДОПОЛНИТЕЛЬНЫЕ ФУНКЦИИ ОБНОВЛЕНИЯ 3.0
# ============================================================

def user_request_counts(
    user_id
):

    rows = db.execute(
        """
        SELECT status,
               COUNT(*) AS c
        FROM requests
        WHERE user_id=?
        GROUP BY status
        """,
        (
            user_id,
        )
    ).fetchall()

    result = {
        "pending": 0,
        "accepted": 0,
        "published": 0,
        "rejected": 0
    }

    for row in rows:

        if row["status"] in result:

            result[
                row["status"]
            ] = row["c"]

    return result


async def send_safe_system_notice(
    user_id,
    title,
    body
):

    text = (
        f"🔔 <b>{html.escape(title)}</b>\n\n"
        f"{html.escape(body)}"
    )

    await notify_user(
        user_id,
        text
    )


def admin_summary():

    users = db.execute(
        """
        SELECT COUNT(*) AS c
        FROM users
        """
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

    banned = db.execute(
        """
        SELECT COUNT(*) AS c
        FROM bans
        """
    ).fetchone()["c"]

    return (
        users,
        pending,
        published,
        rejected,
        banned
    )


async def admin_dashboard_message(
    update
):

    if (
        not update.effective_user
        or
        not is_admin(
            update.effective_user.id
        )
    ):
        return

    (
        users,
        pending,
        published,
        rejected,
        banned
    ) = admin_summary()

    await update.effective_message.reply_text(
        "🛡 <b>АДМИН-ЦЕНТР</b>\n\n"
        f"👥 Пользователей: <b>{users}</b>\n"
        f"🟡 На проверке: <b>{pending}</b>\n"
        f"📢 Опубликовано: <b>{published}</b>\n"
        f"❌ Отклонено: <b>{rejected}</b>\n"
        f"🚫 Заблокировано: <b>{banned}</b>",
        parse_mode=ParseMode.HTML,
        reply_markup=admin_panel_keyboard(
            update.effective_user.id
        )
    )


# ============================================================
# ЗАЩИТА АДМИН-ЧАТА
# ============================================================

def admin_chat_must_not_use_user_ui(
    update
):

    user = update.effective_user

    if not user:
        return True

    if (
        is_admin_chat(update)
        and
        is_admin(user.id)
    ):
        return True

    return False


# ============================================================
# СЛУЖЕБНАЯ ИНФОРМАЦИЯ ОБ ОБНОВЛЕНИИ
# ============================================================

UPGRADE_30_FEATURES = [

    "Новое главное меню",

    "Раздел правил",

    "Подтверждение ознакомления с правилами",

    "Профиль пользователя",

    "Случайная функция",

    "Расширенный админ-центр",

    "Защита админ-чата от пользовательского router",

    "Дополнительная статистика",

    "Публикация с подписью через бота"

]


def upgrade_info_text():

    lines = [

        "🚀 <b>Обновление 3.0</b>",

        "",

        "Добавлено:"

    ]

    for item in UPGRADE_30_FEATURES:

        lines.append(
            "• "
            + html.escape(item)
        )

    return "\n".join(
        lines
    )


async def upgrade_command(
    update,
    context
):

    if not guard(update):

        await deny(update)

        return

    await update.message.reply_text(
        upgrade_info_text(),
        parse_mode=ParseMode.HTML,
        reply_markup=main_keyboard()
    )


# ============================================================
# MAIN
# ============================================================



async def add_admin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if user.id != OWNER_ID:
        await update.message.reply_text("Только владелец может добавлять админов.")
        return

    if not context.args:
        await update.message.reply_text("Использование: /addadmin <user_id>")
        return

    try:
        new_admin_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text("ID должен быть числом. Пример: /addadmin 123456789")
        return

    db.execute("INSERT OR IGNORE INTO admins (id) VALUES (?)", (new_admin_id,))
    db.commit()
    await update.message.reply_text(f"✅ Пользователь <code>{new_admin_id}</code> добавлен в админы.", parse_mode=ParseMode.HTML)


async def del_admin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if user.id != OWNER_ID:
        await update.message.reply_text("Только владелец может удалять админов.")
        return

    if not context.args:
        await update.message.reply_text("Использование: /deladmin <user_id>")
        return

    try:
        admin_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text("ID должен быть числом. Пример: /deladmin 123456789")
        return

    db.execute("DELETE FROM admins WHERE id = ?", (admin_id,))
    db.commit()
    await update.message.reply_text(f"🗑 Пользователь <code>{admin_id}</code> удалён из админов.", parse_mode=ParseMode.HTML)
    
async def ban_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    is_db_admin = db.execute("SELECT 1 FROM admins WHERE id = ?", (user.id,)).fetchone()
    if user.id != OWNER_ID and not is_db_admin:
        await update.message.reply_text("Недостаточно прав.")
        return

    if not context.args:
        await update.message.reply_text("Использование: /ban <user_id> [причина]")
        return

    try:
        target_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text("ID должен быть числом. Пример: /ban 123456789 спам")
        return

    reason = " ".join(context.args[1:]) if len(context.args) > 1 else "Не указана"
    created = datetime.now(timezone.utc).isoformat()

    db.execute(
        "INSERT OR REPLACE INTO bans (user_id, reason, admin_id, created) VALUES (?, ?, ?, ?)",
        (target_id, reason, user.id, created)
    )
    db.commit()
    await update.message.reply_text(
        f"🚫 Пользователь <code>{target_id}</code> забанен.\nПричина: {html.escape(reason)}",
        parse_mode=ParseMode.HTML
    )
    
async def unban_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    is_db_admin = db.execute("SELECT 1 FROM admins WHERE id = ?", (user.id,)).fetchone()
    if user.id != OWNER_ID and not is_db_admin:
        await update.message.reply_text("Недостаточно прав.")
        return

    if not context.args:
        await update.message.reply_text("Использование: /unban <user_id>")
        return

    try:
        target_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text("ID должен быть числом. Пример: /unban 123456789")
        return

    db.execute("DELETE FROM bans WHERE user_id = ?", (target_id,))
    db.commit()
    await update.message.reply_text(
        f"✅ Пользователь <code>{target_id}</code> разбанен.",
        parse_mode=ParseMode.HTML
    )
    
async def handle_media(update, context):
    user = update.effective_user
    if not user:
        return

    # Те же проверки, что и в handle_text
    if is_admin_chat(update):
        if is_admin(user.id):
            return
        return

    if not guard(update):
        await deny(update)
        return

    save_user(user)

    msg = update.effective_message
    if not msg:
        return

    caption = (msg.caption or "").strip()
    mode = context.user_data.get("mode")

    if msg.photo:
        await msg.reply_text("Фото получено!")
    elif msg.video:
        await msg.reply_text("Видео получено!")
    else:
        await msg.reply_text("Медиафайл получен!")
        

async def id_command(update, context):
    chat = update.effective_chat
    if chat:
        await update.effective_message.reply_text(
            f"ID этого чата: <code>{chat.id}</code>",
            parse_mode="HTML"
        )
        
def main():

    if (
        not TOKEN
        or
        TOKEN.startswith(
            "ВСТАВЬ_СЮДА"
        )
    ):

        raise RuntimeError(
            "Не указан токен бота. "
            "Вставь токен в переменную TOKEN."
        )

    app = (
        Application
        .builder()
        .token(TOKEN)
        .post_init(post_init)
        .build()
    )


    # ========================================================
    # КОМАНДЫ ПОЛЬЗОВАТЕЛЯ
    # ========================================================

    app.add_handler(
        CommandHandler(
            "start",
            start
        )
    )

    app.add_handler(
        CommandHandler(
            "help",
            help_command
        )
    )

    app.add_handler(
        CommandHandler(
            "id",
            id_command
        )
    )

    app.add_handler(
        CommandHandler(
            "rules",
            rules_command
        )
    )

    app.add_handler(
        CommandHandler(
            "about",
            about_command
        )
    )

    app.add_handler(
        CommandHandler(
            "cancel",
            cancel
        )
    )

    app.add_handler(
        CommandHandler(
            "my_requests",
            my_requests_command
        )
    )

    app.add_handler(
        CommandHandler(
            "profile",
            profile_command
        )
    )

    app.add_handler(
        CommandHandler(
            "upgrade",
            upgrade_command
        )
    )


    # ========================================================
    # АДМИНСКИЕ КОМАНДЫ
    # ========================================================

    app.add_handler(
        CommandHandler(
            "admin",
            admin_command
        )
    )

    app.add_handler(
        CommandHandler(
            "pending",
            pending_command
        )
    )

    app.add_handler(
        CommandHandler(
            "stats",
            stats_command
        )
    )

    app.add_handler(
        CommandHandler(
            "admins",
            admin_command
        )
    )

    app.add_handler(
        CommandHandler(
            "addadmin",
            add_admin_command
        )
    )

    app.add_handler(
        CommandHandler(
            "deladmin",
            del_admin_command
        )
    )

    app.add_handler(
        CommandHandler(
            "ban",
            ban_command
        )
    )

    app.add_handler(
        CommandHandler(
            "unban",
            unban_command
        )
    )

    app.add_handler(
        CommandHandler(
            "userinfo",
            userinfo_command
        )
    )

    app.add_handler(
        CommandHandler(
            "setchannel",
            setchannel_command
        )
    )

    app.add_handler(
        CommandHandler(
            "setadminchat",
            setadminchat_command
        )
    )

    app.add_handler(
        CommandHandler(
            "maintenance",
            maintenance_command
        )
    )

    app.add_handler(
        CommandHandler(
            "broadcast",
            broadcast_command
        )
    )


    # ========================================================
    # CALLBACKS
    # ========================================================

    app.add_handler(
        CallbackQueryHandler(
            callbacks
        )
    )


    # ========================================================
    # МЕДИА
    # ========================================================

    app.add_handler(
        MessageHandler(
            (
                filters.PHOTO
                |
                filters.VIDEO
                |
                filters.Document.ALL
            )
            &
            ~filters.COMMAND,
            handle_media
        )
    )


    # ========================================================
    # ТЕКСТ
    # ========================================================

 
    app.add_handler(
    MessageHandler(
        filters.TEXT & ~filters.COMMAND,
        handle_text
    )
    )
    app.add_handler(CommandHandler("id", id_command))
    # ========================================================
    # ОШИБКИ
    # ========================================================

    app.add_error_handler(
        error_handler
    )


    # ========================================================
    # ЗАПУСК
    # ========================================================

    log.info(
        "Запуск %s...",
        BOT_NAME
    )

    app.run_polling(
        drop_pending_updates=True
    )


if __name__ == "__main__":

    main()


# ============================================================
# UPDATE 3.0
# ============================================================

# Сохранён существующий функционал.

# Сохранено меню пользователя.

# Сохранено меню администратора.

# Сохранена система модерации.

# Сохранена публикация в канал.

# Сохранена система банов.

# Сохранена система администраторов.

# Сохранена статистика.

# Сохранены пользовательские функции.

# Добавлена защита админ-чата.

# Добавлена подпись публикаций через бота.

# Добавлены правила ответственности пользователей.

# Добавлены дополнительные функции профиля.

# Добавлены дополнительные административные инструменты.
