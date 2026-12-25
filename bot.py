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
TOKEN = "9174878200:AAEDSD5qo9-hjkaTwiZKeDPC3FN7AMKzyFc"

# ТВОЙ OWNER ID
OWNER_ID = 8987344203

DEFAULT_CHANNEL = "@antishepotomFastiv"

BOT_NAME = "Тень Фастова 2.1"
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

    await update.message.reply_text(

        "🛡 <b>Панель администратора</b>\n\n"
        "Здесь собраны основные действия "
        "для модерации бота.",

        parse_mode=ParseMode.HTML,

        reply_markup=admin_panel_keyboard(
            update.effective_user.id
        )

    )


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


# ============================================================
# ПОМОЩЬ
# ============================================================

async def help_command(
    update,
    context
):

    if not guard(update):

        await deny(update)
        return

    await update.message.reply_text(

        "📖 <b>Помощь</b>\n\n"

        "/start — главное меню\n"
        "/help — помощь\n"
        "/id — узнать свой ID\n"
        "/rules — правила\n"
        "/about — информация о боте\n"
        "/cancel — отменить действие\n"
        "/my_requests — мои обращения\n\n"

        "Все специальные разделы находятся "
        "в главном меню.",

        parse_mode=ParseMode.HTML,

        reply_markup=main_keyboard()

    )


# ============================================================
# ID
# ============================================================

async def id_command(
    update,
    context
):

    if not guard(update):

        await deny(update)
        return

    await update.message.reply_text(

        f"🆔 Твой Telegram ID:\n"
        f"<code>{update.effective_user.id}</code>",

        parse_mode=ParseMode.HTML

    )


# ============================================================
# ПРАВИЛА
# ============================================================

async def rules_command(
    update,
    context
):

    if not guard(update):

        await deny(update)
        return

    await update.message.reply_text(

        "📜 <b>Правила Тени Фастова</b>\n\n"

        "1️⃣ Не отправляй спам.\n"
        "2️⃣ Не публикуй личные данные других людей.\n"
        "3️⃣ Не угрожай людям.\n"
        "4️⃣ Не отправляй незаконный контент.\n"
        "5️⃣ Не выдавай слухи за подтверждённые факты.\n"
        "6️⃣ Администрация может отклонить публикацию.\n"
        "7️⃣ Анонимность не означает безответственность.\n\n"

        "🌑 Береги других — и тебя будут беречь.",

        parse_mode=ParseMode.HTML,

        reply_markup=back_keyboard()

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

        "Версия: 2.1",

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

        return


    # ========================================================
    # ЦИТАТА
    # ========================================================

    if data == "quote":

        quote = random.choice(
            QUOTES
        )

        await q.edit_message_text(

            "💬 <b>Цитата дня</b>\n\n"
            f"{html.escape(quote)}",

            parse_mode=ParseMode.HTML,

            reply_markup=InlineKeyboardMarkup([

                [

                    InlineKeyboardButton(
                        "💬 Другая",
                        callback_data="quote"
                    )

                ],

                [

                    InlineKeyboardButton(
                        "⬅️ Назад",
                        callback_data="menu:community"
                    )

                ]

            ])

        )

        return


    # ========================================================
    # ИСТОРИЯ
    # ========================================================

    if data == "story":

        context.user_data.clear()

        context.user_data[
            "mode"
        ] = "story"

        await q.edit_message_text(

            "📚 <b>Продолжи историю</b>\n\n"

            "Напиши продолжение истории.\n\n"

            "Начало истории появится "
            "в следующем сообщении.",

            parse_mode=ParseMode.HTML,

            reply_markup=back_keyboard()

        )

        return


    # ========================================================
    # ИСТОРИЯ ПОДПИСЧИКА
    # ========================================================

    if data == "subscriber_story":

        context.user_data.clear()

        context.user_data[
            "mode"
        ] = "subscriber_story"

        await q.edit_message_text(

            "📚 <b>История подписчика</b>\n\n"

            "Расскажи свою историю.",

            parse_mode=ParseMode.HTML,

            reply_markup=back_keyboard()

        )

        return


    # ========================================================
    # ДОСКА ОБЪЯВЛЕНИЙ
    # ========================================================

    if data == "notice_board":

        context.user_data.clear()

        context.user_data[
            "mode"
        ] = "notice"

        await q.edit_message_text(

            "📌 <b>Доска объявлений</b>\n\n"

            "Напиши своё объявление.",

            parse_mode=ParseMode.HTML,

            reply_markup=back_keyboard()

        )

        return


    # ========================================================
    # УГАДАЙ МЕСТО
    # ========================================================

    if data == "guess_place":

        row = db.execute(

            """
            SELECT *
            FROM places
            ORDER BY RANDOM()
            LIMIT 1
            """

        ).fetchone()

        if not row:

            await q.edit_message_text(

                "🕵️ Пока нет добавленных мест.",

                reply_markup=back_keyboard()

            )

            return

        context.user_data.clear()

        context.user_data[
            "mode"
        ] = "guess_place"

        context.user_data[
            "place_id"
        ] = row["id"]

        await q.edit_message_text(

            "🕵️ <b>Угадай место</b>\n\n"

            f"💡 Подсказка:\n"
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

                f"{status_names.get("
                f"row['status'], "
                f"row['status'])}\n"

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

        return    # ========================================================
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

        return


    # ========================================================
    # ПРИНЯТЬ
    # ========================================================

    if data.startswith("accept:"):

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

        if row["status"] != "pending":

            await q.answer(
                "Это обращение уже обработано.",
                show_alert=True
            )

            return

        db.execute(
            """
            UPDATE requests
            SET status='accepted',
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
            "accept",
            request_id
        )

        await notify_user(
            row["user_id"],
            f"✅ Твоё обращение #{request_id} "
            "прошло модерацию и принято."
        )

        await q.edit_message_reply_markup(
            reply_markup=InlineKeyboardMarkup([
                [
                    InlineKeyboardButton(
                        "📢 Опубликовать",
                        callback_data=(
                            f"publish:{request_id}"
                        )
                    ),
                    InlineKeyboardButton(
                        "⏰ Запланировать",
                        callback_data=(
                            f"schedule:{request_id}"
                        )
                    )
                ],
                [
                    InlineKeyboardButton(
                        "❌ Отклонить",
                        callback_data=(
                            f"reject:{request_id}"
                        )
                    )
                ]
            ])
        )

        await q.answer(
            "Обращение принято."
        )

        return


    # ========================================================
    # ОТКЛОНИТЬ
    # ========================================================

    if data.startswith("reject:"):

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
            "reject_reason"
        )

        context.user_data["reject_request_id"] = (
            request_id
        )

        await q.message.reply_text(
            f"❌ Укажи причину отклонения "
            f"обращения #{request_id}.\n\n"
            "Можно написать коротко."
        )

        await q.answer()

        return


    # ========================================================
    # ОПУБЛИКОВАТЬ
    # ========================================================

    if data.startswith("publish:"):

        if not is_admin(user.id):
            return

        try:
            request_id = int(
                data.split(":", 1)[1]
            )
        except ValueError:
            return

        success = await publish_request(
            request_id,
            user.id
        )

        if success:

            await q.answer(
                "📢 Опубликовано!"
            )

            try:
                await q.edit_message_reply_markup(
                    reply_markup=None
                )
            except Exception:
                pass

        else:

            await q.answer(
                "Не удалось опубликовать.",
                show_alert=True
            )

        return


    # ========================================================
    # ЗАПЛАНИРОВАТЬ
    # ========================================================

    if data.startswith("schedule:"):

        if not is_admin(user.id):
            return

        try:
            request_id = int(
                data.split(":", 1)[1]
            )
        except ValueError:
            return

        context.user_data.clear()

        context.user_data["mode"] = (
            "schedule"
        )

        context.user_data["schedule_request_id"] = (
            request_id
        )

        await q.message.reply_text(
            f"⏰ Укажи через сколько минут "
            f"опубликовать обращение #{request_id}.\n\n"
            "Например: <code>30</code>",
            parse_mode=ParseMode.HTML
        )

        return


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

    db.commit()

    return cursor.lastrowid


# ============================================================
# ОТПРАВКА ОБРАЩЕНИЯ АДМИНАМ
# ============================================================

async def send_request_to_admins(
    request_id
):

    row = get_request(
        request_id
    )

    if not row:
        return

    admin_chat = setting(
        "admin_chat",
        ""
    )

    if not admin_chat:
        return

    preview = row["content"] or ""

    text = (
        "📨 <b>НОВОЕ ОБРАЩЕНИЕ</b>\n\n"

        f"🆔 #{row['id']}\n"
        f"📂 Категория: "
        f"{html.escape(row['category'] or 'Другое')}\n"
        f"🕒 {row['created']}\n\n"

        f"📝 <b>Сообщение:</b>\n"
        f"{html.escape(preview)}"
    )

    if row["priority"]:
        text = "⭐ <b>ПРИОРИТЕТ</b>\n\n" + text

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

    except Exception as e:

        log.exception(
            "Ошибка отправки обращения админу: %s",
            e
        )


# ============================================================
# ПУБЛИКАЦИЯ
# ============================================================

async def publish_request(
    request_id,
    admin_id=None
):

    row = get_request(
        request_id
    )

    if not row:
        return False

    if row["status"] not in (
        "pending",
        "accepted",
        "publishing"
    ):
        return False

    target = channel()

    if not target:
        return False

    try:

        bot_info = await application.bot.get_me()

        if bot_info.username:
            bot_username = (
                "@"
                + bot_info.username
            )
        else:
            bot_username = "бота"

        footer = (
            "\n\n"
            "📨 Отправлено через "
            f"{bot_username}"
        )

        content = (
            row["content"]
            or ""
        )

        public_text = (
            content
            + footer
        )

        if row["media_type"] == "photo":

            await application.bot.send_photo(
                chat_id=target,
                photo=row["file_id"],
                caption=public_text[:1024]
            )

        elif row["media_type"] == "video":

            await application.bot.send_video(
                chat_id=target,
                video=row["file_id"],
                caption=public_text[:1024]
            )

        elif row["media_type"] == "document":

            await application.bot.send_document(
                chat_id=target,
                document=row["file_id"],
                caption=public_text[:1024]
            )

        else:

            await application.bot.send_message(
                chat_id=target,
                text=public_text
            )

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

        db.execute(
            """
            DELETE FROM scheduled
            WHERE request_id=?
            """,
            (
                request_id,
            )
        )

        db.commit()

        log_action(
            admin_id,
            "publish",
            request_id
        )

        await notify_user(
            row["user_id"],
            f"📢 Твоё обращение #{request_id} "
            "опубликовано!"
        )

        return True

    except Exception as e:

        log.exception(
            "Ошибка публикации #%s: %s",
            request_id,
            e
        )

        return False


# ============================================================
# ТЕКСТОВЫЙ РОУТЕР
# ============================================================

async def process_text_router(
    update,
    context
):

    user = update.effective_user

    if not user:
        return

    if is_admin(user.id):

        handled = await process_admin_action(
            update,
            context
        )

        if handled:
            return

        if is_admin_chat(update):
            return

    await handle_text(
        update,
        context
    )


# ============================================================
# АДМИНСКИЕ ДЕЙСТВИЯ
# ============================================================

async def process_admin_action(
    update,
    context
):

    user = update.effective_user

    if not user or not is_admin(
        user.id
    ):
        return False

    mode = context.user_data.get(
        "mode"
    )

    if mode == "reject_reason":

        request_id = context.user_data.get(
            "reject_request_id"
        )

        if not request_id:
            context.user_data.clear()
            return False

        reason = (
            update.effective_message.text
            or "Без причины"
        )

        row = get_request(
            request_id
        )

        if not row:
            context.user_data.clear()
            return True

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
            f"❌ Твоё обращение #{request_id} "
            "отклонено.\n\n"
            f"Причина: {reason}"
        )

        await update.effective_message.reply_text(
            f"❌ Обращение #{request_id} "
            "отклонено."
        )

        context.user_data.clear()

        return True


    if mode == "admin_reply":

        target_id = context.user_data.get(
            "reply_user_id"
        )

        request_id = context.user_data.get(
            "reply_request_id"
        )

        message = (
            update.effective_message.text
            or ""
        )

        if not target_id:
            context.user_data.clear()
            return True

        try:

            await application.bot.send_message(
                chat_id=target_id,
                text=(
                    "💬 <b>Ответ администрации</b>\n\n"
                    + html.escape(message)
                ),
                parse_mode=ParseMode.HTML
            )

            db.execute(
                """
                INSERT INTO admin_replies(
                    user_id,
                    admin_id,
                    message,
                    created
                )
                VALUES(?,?,?,?)
                """,
                (
                    target_id,
                    user.id,
                    message,
                    now()
                )
            )

            db.commit()

            log_action(
                user.id,
                "reply",
                request_id
            )

            await update.effective_message.reply_text(
                "✅ Ответ отправлен пользователю."
            )

        except Exception:

            await update.effective_message.reply_text(
                "❌ Не удалось отправить ответ."
            )

        context.user_data.clear()

        return True


    if mode == "schedule":

        request_id = context.user_data.get(
            "schedule_request_id"
        )

        try:

            minutes = int(
                update.effective_message.text
            )

        except (
            ValueError,
            TypeError
        ):

            await update.effective_message.reply_text(
                "❌ Введи число минут."
            )

            return True

        if minutes < 1:

            await update.effective_message.reply_text(
                "❌ Минимум 1 минута."
            )

            return True

        publish_at = (
            datetime.now(
                timezone.utc
            )
            + timedelta(
                minutes=minutes
            )
        ).isoformat()

        db.execute(
            """
            INSERT OR REPLACE INTO scheduled(
                request_id,
                publish_at
            )
            VALUES(?,?)
            """,
            (
                request_id,
                publish_at
            )
        )

        db.commit()

        await update.effective_message.reply_text(
            f"⏰ Обращение #{request_id} "
            f"запланировано через {minutes} мин."
        )

        context.user_data.clear()

        return True


    if mode == "broadcast":

        text = (
            update.effective_message.text
            or ""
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

        await update.effective_message.reply_text(
            "📣 <b>Рассылка завершена</b>\n\n"
            f"✅ Отправлено: {sent}\n"
            f"❌ Ошибок: {failed}",
            parse_mode=ParseMode.HTML
        )

        log_action(
            user.id,
            "broadcast"
        )

        context.user_data.clear()

        return True


    return False


# ============================================================
# ТЕКСТ ПОЛЬЗОВАТЕЛЯ
# ============================================================

async def handle_text(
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
            "🧠 Вопрос отправлен "
            "на модерацию.",
            reply_markup=main_keyboard()
        )

        return


    # ========================================================
    # СЕКРЕТНЫЙ ЯЩИК
    # ========================================================

    if mode == "secret_box":

        request_id = await create_request(
            user.id,
            "Секретный ящик",
            text
        )

        await send_request_to_admins(
            request_id
        )

        context.user_data.clear()

        await update.message.reply_text(
            "📦 Секрет помещён "
            "в ящик и отправлен модерации.",
            reply_markup=main_keyboard()
        )

        return


    # ========================================================
    # ТАЙНАЯ КОМНАТА
    # ========================================================

    if mode == "secret_room":

        admin_chat = setting(
            "admin_chat",
            ""
        )

        if admin_chat:

            try:

                await application.bot.send_message(
                    chat_id=int(admin_chat),
                    text=(
                        "🎭 <b>ТАЙНАЯ КОМНАТА</b>\n\n"
                        f"{html.escape(text)}"
                    ),
                    parse_mode=ParseMode.HTML
                )

            except Exception:
                pass

        context.user_data.clear()

        await update.message.reply_text(
            "🎭 Сообщение отправлено "
            "в тайную комнату.",
            reply_markup=main_keyboard()
        )

        return


    # ========================================================
    # ИСТОРИЯ
    # ========================================================

    if mode in (
        "story",
        "subscriber_story"
    ):

        db.execute(
            """
            INSERT INTO stories(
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
            "Продолжи историю",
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
    # ОБЪЯВЛЕНИЕ
    # ========================================================

    if mode == "notice":

        db.execute(
            """
            INSERT INTO notices(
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
            "Доска объявлений",
            text
        )

        await send_request_to_admins(
            request_id
        )

        context.user_data.clear()

        await update.message.reply_text(
            "📌 Объявление отправлено "
            "на модерацию.",
            reply_markup=main_keyboard()
        )

        return


    # ========================================================
    # УГАДАЙ МЕСТО
    # ========================================================

    if mode == "guess_place":

        place_id = context.user_data.get(
            "place_id"
        )

        row = db.execute(
            """
            SELECT *
            FROM places
            WHERE id=?
            """,
            (
                place_id,
            )
        ).fetchone()

        context.user_data.clear()

        if not row:

            await update.message.reply_text(
                "❌ Игра больше недоступна.",
                reply_markup=main_keyboard()
            )

            return

        if text.lower().strip() == row["answer"].lower().strip():

            await update.message.reply_text(
                "🎉 <b>Правильно!</b>\n\n"
                f"Это было: "
                f"<b>{html.escape(row['name'])}</b>",
                parse_mode=ParseMode.HTML,
                reply_markup=main_keyboard()
            )

        else:

            await update.message.reply_text(
                "❌ Неправильно.\n\n"
                f"Правильный ответ: "
                f"<b>{html.escape(row['answer'])}</b>",
                parse_mode=ParseMode.HTML,
                reply_markup=main_keyboard()
            )

        return


    # ========================================================
    # МАШИНА ВРЕМЕНИ
    # ========================================================

    if mode == "time_machine":

        try:
            years = int(text)
        except ValueError:

            await update.message.reply_text(
                "❌ Напиши количество лет числом."
            )

            return

        if years < 1 or years > 100:

            await update.message.reply_text(
                "❌ Можно указать от 1 до 100 лет."
            )

            return

        target_year = (
            datetime.now().year
            - years
        )

        context.user_data.clear()

        await update.message.reply_text(
            f"⏳ Машина времени\n\n"
            f"Ты отправляешься в <b>{target_year}</b> год.\n\n"
            "Представь, каким был твой город, "
            "твои друзья и ты сам.",
            parse_mode=ParseMode.HTML,
            reply_markup=main_keyboard()
        )

        return


    # ========================================================
    # КАПСУЛА
    # ========================================================

    if mode == "capsule":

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

        await update.message.reply_text(
            "🕰 Капсула создана!\n\n"
            "Она будет доступна через год.",
            reply_markup=main_keyboard()
        )

        return


    # ========================================================
    # ПОИСК
    # ========================================================

    if mode == "search":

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
                "%" + text + "%",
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

            content = row["content"] or ""

            if len(content) > 150:
                content = content[:150] + "..."

            result += (
                f"#{row['id']} "
                f"— {html.escape(content)}\n\n"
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
            "⭐ Спасибо за оценку и отзыв!",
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
# МЕДИА
# ============================================================

async def handle_media(
    update,
    context
):

    user = update.effective_user

    if not user:
        return

    if is_admin_chat(update):
        return

    if not guard(update):

        await deny(update)
        return

    save_user(user)

    mode = context.user_data.get(
        "mode"
    )

    message = update.effective_message

    media_type = None
    file_id = None
    caption = (
        message.caption
        or ""
    ).strip()

    if message.photo:

        media_type = "photo"

        file_id = (
            message.photo[-1].file_id
        )

    elif message.video:

        media_type = "video"

        file_id = (
            message.video.file_id
        )

    elif message.document:

        media_type = "document"

        file_id = (
            message.document.file_id
        )

    else:

        return


    # ========================================================
    # ФОТО-БИТВА
    # ========================================================

    if mode == "photo_battle":

        db.execute(
            """
            INSERT INTO photo_battles(
                user1,
                photo1,
                status,
                created
            )
            VALUES(?,?,?,?)
            """,
            (
                user.id,
                file_id,
                "waiting",
                now()
            )
        )

        db.commit()

        context.user_data.clear()

        await message.reply_text(
            "📸 Фотография принята!\n\n"
            "Ты участвуешь в следующей "
            "битве фотографий.",
            reply_markup=main_keyboard()
        )

        return


    # ========================================================
    # ОБЫЧНОЕ ОБРАЩЕНИЕ С МЕДИА
    # ========================================================

    category = context.user_data.get(
        "category",
        "Другое"
    )

    if mode != "request":

        category = {
            "diary":
                "Анонимный дневник",

            "confession":
                "Исповедь",

            "secret_box":
                "Секретный ящик",

            "subscriber_story":
                "История подписчика",

            "notice":
                "Доска объявлений"

        }.get(
            mode,
            category
        )

    request_id = await create_request(
        user.id,
        category,
        caption or "Медиа без текста",
        media_type,
        file_id
    )

    await send_request_to_admins(
        request_id
    )

    context.user_data.clear()

    await message.reply_text(
        f"✅ Обращение #{request_id} "
        "с медиа отправлено на модерацию.",
        reply_markup=main_keyboard()
    )


# ============================================================
# КОМАНДА /PENDING
# ============================================================

async def pending_command(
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
        FROM requests
        WHERE status IN ('pending','accepted')
        ORDER BY priority DESC, id ASC
        LIMIT 20
        """
    ).fetchall()

    if not rows:

        await update.message.reply_text(
            "📨 Нет обращений на проверке."
        )

        return

    for row in rows:

        text = (
            "📨 <b>Обращение</b>\n\n"
            f"🆔 #{row['id']}\n"
            f"📂 {html.escape(row['category'] or 'Другое')}\n"
            f"🕒 {row['created']}\n\n"
            f"{html.escape(row['content'] or '')}"
        )

        await update.message.reply_text(
            text,
            parse_mode=ParseMode.HTML,
            reply_markup=admin_keyboard(
                row["id"]
            )
        )


# ============================================================
# /STATS
# ============================================================

async def stats_command(
    update,
    context
):

    if not is_admin(
        update.effective_user.id
    ):
        return

    users = db.execute(
        "SELECT COUNT(*) AS c FROM users"
    ).fetchone()["c"]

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

    await update.message.reply_text(
        "📊 <b>Статистика</b>\n\n"
        f"👥 Пользователи: {users}\n"
        f"📨 Обращения: {total}\n"
        f"🕓 На проверке: {pending}\n"
        f"📢 Опубликовано: {published}\n"
        f"❌ Отклонено: {rejected}",
        parse_mode=ParseMode.HTML
    )


# ============================================================
# ДОБАВИТЬ АДМИНИСТРАТОРА
# ============================================================

async def add_admin_command(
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
            "/addadmin ID"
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

    db.execute(
        """
        INSERT OR IGNORE INTO admins(id)
        VALUES(?)
        """,
        (
            target_id,
        )
    )

    db.commit()

    log_action(
        update.effective_user.id,
        "addadmin"
    )

    await update.message.reply_text(
        f"✅ Пользователь "
        f"<code>{target_id}</code> "
        "назначен администратором.",
        parse_mode=ParseMode.HTML
    )


# ============================================================
# УДАЛИТЬ АДМИНИСТРАТОРА
# ============================================================

async def del_admin_command(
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
            "/deladmin ID"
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

    db.execute(
        """
        DELETE FROM admins
        WHERE id=?
        """,
        (
            target_id,
        )
    )

    db.commit()

    log_action(
        update.effective_user.id,
        "deladmin"
    )

    await update.message.reply_text(
        f"✅ Администратор "
        f"<code>{target_id}</code> удалён.",
        parse_mode=ParseMode.HTML
    )


# ============================================================
# СПИСОК АДМИНОВ
# ============================================================

async def admins_command(
    update,
    context
):

    if not is_admin(
        update.effective_user.id
    ):
        return

    rows = db.execute(
        """
        SELECT id
        FROM admins
        ORDER BY id
        """
    ).fetchall()

    text = "👮 <b>Администраторы</b>\n\n"

    if not rows:

        text += "Дополнительных администраторов нет.\n"

    else:

        for row in rows:

            text += (
                f"• <code>{row['id']}</code>\n"
            )

    text += (
        "\n👑 Владелец:\n"
        f"<code>{OWNER_ID}</code>"
    )

    await update.message.reply_text(
        text,
        parse_mode=ParseMode.HTML
    )


# ============================================================
# БАН
# ============================================================

async def ban_command(
    update,
    context
):

    if not is_admin(
        update.effective_user.id
    ):
        return

    if not context.args:

        await update.message.reply_text(
            "/ban ID [причина]"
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

    if target_id == OWNER_ID:

        await update.message.reply_text(
            "❌ Нельзя заблокировать владельца."
        )

        return

    reason = (
        " ".join(
            context.args[1:]
        )
        or "Не указана"
    )

    db.execute(
        """
        INSERT OR REPLACE INTO bans(
            user_id,
            reason,
            admin_id,
            created
        )
        VALUES(?,?,?,?)
        """,
        (
            target_id,
            reason,
            update.effective_user.id,
            now()
        )
    )

    db.commit()

    await update.message.reply_text(
        f"🚫 Пользователь "
        f"<code>{target_id}</code> "
        "заблокирован.",
        parse_mode=ParseMode.HTML
    )


# ============================================================
# РАЗБАН
# ============================================================

async def unban_command(
    update,
    context
):

    if not is_admin(
        update.effective_user.id
    ):
        return

    if not context.args:

        await update.message.reply_text(
            "/unban ID"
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

    db.execute(
        """
        DELETE FROM bans
        WHERE user_id=?
        """,
        (
            target_id,
        )
    )

    db.commit()

    await update.message.reply_text(
        f"✅ Блокировка с "
        f"<code>{target_id}</code> снята.",
        parse_mode=ParseMode.HTML
    )


# ============================================================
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

    await update.message.reply_text(

        "👤 <b>Информация</b>\n\n"

        f"🆔 ID: <code>{target_id}</code>\n"
        f"👤 Username: {html.escape(username)}\n"
        f"📛 Имя: "
        f"{html.escape(row['first_name'] or 'нет')}\n"
        f"📨 Обращений: {requests_count}\n"
        f"🚫 Заблокирован: "
        f"{'да' if is_banned(target_id) else 'нет'}",

        parse_mode=ParseMode.HTML

    )


# ============================================================
# КАНАЛ
# ============================================================

async def set_channel_command(
    update,
    context
):

    if not is_owner(
        update.effective_user.id
    ):
        return

    if not context.args:

        await update.message.reply_text(
            "/setchannel @channel"
        )

        return

    value = context.args[0]

    set_setting(
        "channel",
        value
    )

    await update.message.reply_text(
        f"✅ Канал публикации изменён:\n"
        f"{html.escape(value)}",
        parse_mode=ParseMode.HTML
    )


# ============================================================
# АДМИН-ЧАТ
# ============================================================

async def set_admin_chat_command(
    update,
    context
):

    if not is_owner(
        update.effective_user.id
    ):
        return

    if not context.args:

        await update.message.reply_text(
            "/setadminchat ID"
        )

        return

    try:
        chat_id = int(
            context.args[0]
        )
    except ValueError:

        await update.message.reply_text(
            "❌ ID должен быть числом."
        )

        return

    set_setting(
        "admin_chat",
        chat_id
    )

    await update.message.reply_text(
        f"✅ Админ-чат установлен:\n"
        f"<code>{chat_id}</code>",
        parse_mode=ParseMode.HTML
    )


# ============================================================
# ТЕХРАБОТЫ
# ============================================================

async def maintenance_command(
    update,
    context
):

    if not is_owner(
        update.effective_user.id
    ):
        return

    if not context.args:

        await update.message.reply_text(
            "/maintenance on\n"
            "/maintenance off"
        )

        return

    value = context.args[0].lower()

    if value not in (
        "on",
        "off"
    ):

        await update.message.reply_text(
            "❌ Используй on или off."
        )

        return

    set_setting(
        "maintenance",
        "1" if value == "on" else "0"
    )

    await update.message.reply_text(
        "🛠 Техработы "
        + (
            "включены."
            if value == "on"
            else
            "выключены."
        )
    )


# ============================================================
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
# MAIN
# ============================================================

def main():

    if (
        not TOKEN
        or TOKEN.startswith(
            "ВСТАВЬ_СЮДА"
        )
    ):

        raise RuntimeError(
            "Не указан BOT_TOKEN. "
            "Добавь токен через переменную "
            "BOT_TOKEN или вставь его в TOKEN."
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
            admins_command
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
            set_channel_command
        )
    )

    app.add_handler(
        CommandHandler(
            "setadminchat",
            set_admin_chat_command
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
                | filters.VIDEO
                | filters.Document.ALL
            )
            & ~filters.COMMAND,
            handle_media
        )
    )


    # ========================================================
    # ТЕКСТ
    # ========================================================

    app.add_handler(
        MessageHandler(
            filters.TEXT
            & ~filters.COMMAND,
            process_text_router
        )
    )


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
