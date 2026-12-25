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

# ВСТАВЬ СЮДА СВОЙ ТОКЕН
TOKEN = "9174878200:AAGZKmzVEFAX1cIH3e8ovkufKvEmC0NMUFY"

# ТВОЙ OWNER ID — НЕ МЕНЯЛ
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
    return datetime.now(timezone.utc).strftime(
        "%d.%m.%Y %H:%M UTC"
    )


def setting(key, default=""):
    row = db.execute(
        "SELECT value FROM settings WHERE key=?",
        (key,)
    ).fetchone()

    if row:
        return row["value"]

    return default


def set_setting(key, value):
    db.execute(
        "INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)",
        (key, str(value))
    )
    db.commit()


def channel():
    return setting(
        "channel",
        DEFAULT_CHANNEL
    )


def is_owner(user_id):
    return user_id == OWNER_ID


def is_admin(user_id):
    if not user_id:
        return False

    if is_owner(user_id):
        return True

    row = db.execute(
        "SELECT 1 FROM admins WHERE id=?",
        (user_id,)
    ).fetchone()

    return row is not None


def is_banned(user_id):
    row = db.execute(
        "SELECT 1 FROM bans WHERE user_id=?",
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


def save_user(user):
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
                "📨 Отправить обращение",
                callback_data="new"
            )
        ],

        [
            InlineKeyboardButton(
                "📖 Анонимный дневник",
                callback_data="diary"
            ),
            InlineKeyboardButton(
                "🤫 Исповедь",
                callback_data="confession"
            )
        ],

        [
            InlineKeyboardButton(
                "📚 Продолжи историю",
                callback_data="story"
            ),
            InlineKeyboardButton(
                "🎡 Колесо фортуны",
                callback_data="wheel"
            )
        ],

        [
            InlineKeyboardButton(
                "📸 Битва фотографий",
                callback_data="photo_battle"
            ),
            InlineKeyboardButton(
                "🧠 Анонимный советчик",
                callback_data="advice"
            )
        ],

        [
            InlineKeyboardButton(
                "💬 Цитата дня",
                callback_data="quote"
            ),
            InlineKeyboardButton(
                "🏆 Анонимный рейтинг",
                callback_data="rating_board"
            )
        ],

        [
            InlineKeyboardButton(
                "📦 Секретный ящик",
                callback_data="secret_box"
            ),
            InlineKeyboardButton(
                "⏳ Машина времени",
                callback_data="time_machine"
            )
        ],

        [
            InlineKeyboardButton(
                "🎲 Случайная правда",
                callback_data="truth"
            ),
            InlineKeyboardButton(
                "🚪 Тайная комната",
                callback_data="secret_room"
            )
        ],

        [
            InlineKeyboardButton(
                "📌 Доска объявлений",
                callback_data="notice_board"
            ),
            InlineKeyboardButton(
                "📚 История подписчика",
                callback_data="subscriber_story"
            )
        ],

        [
            InlineKeyboardButton(
                "🕵️ Угадай место",
                callback_data="guess_place"
            ),
            InlineKeyboardButton(
                "🕰 Капсула времени",
                callback_data="time_capsule"
            )
        ],

        [
            InlineKeyboardButton(
                "📂 Мои обращения",
                callback_data="mine"
            )
        ],

        [
            InlineKeyboardButton(
                "🔎 Поиск",
                callback_data="search"
            ),
            InlineKeyboardButton(
                "⚙️ Настройки",
                callback_data="settings"
            )
        ],

        [
            InlineKeyboardButton(
                "⭐ Оценить бота",
                callback_data="rate"
            ),
            InlineKeyboardButton(
                "ℹ️ Помощь",
                callback_data="help"
            )
        ]
    ])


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

    for i in range(
        0,
        len(categories),
        2
    ):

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


# ============================================================
# АДМИНСКИЕ КНОПКИ
# ============================================================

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
        (update.effective_user.id,)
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

    text = "📂 <b>Твои обращения</b>\n\n"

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

    user_id = q.from_user.id
    data = q.data or ""

    if not guard(update):

        await q.answer(
            "🚫 Доступ ограничен.",
            show_alert=True
        )

        return

    await q.answer()

    # --------------------------------------------------------
    # ГЛАВНОЕ МЕНЮ
    # --------------------------------------------------------

    if data == "home":

        context.user_data.clear()

        await q.edit_message_text(

            "🌑 <b>Тень Фастова</b>\n\n"
            "Главное меню.\n"
            "Выбирай раздел 👇",

            parse_mode=ParseMode.HTML,
            reply_markup=main_keyboard()
        )

        return


    # --------------------------------------------------------
    # ПОМОЩЬ
    # --------------------------------------------------------

    if data == "help":

        await q.edit_message_text(

            "📖 <b>Как пользоваться ботом?</b>\n\n"

            "Выбирай любой раздел из меню.\n"
            "Большинство функций полностью анонимны.\n\n"

            "Если хочешь вернуться — нажми кнопку ниже.",

            parse_mode=ParseMode.HTML,
            reply_markup=back_keyboard()
        )

        return


    # --------------------------------------------------------
    # СЛУЧАЙНАЯ ПРАВДА
    # --------------------------------------------------------

    if data == "truth":

        await q.edit_message_text(

            random.choice(TRUTHS),

            reply_markup=InlineKeyboardMarkup([

                [
                    InlineKeyboardButton(
                        "🎲 Ещё правда",
                        callback_data="truth"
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


    # --------------------------------------------------------
    # КОЛЕСО
    # --------------------------------------------------------

    if data == "wheel":

        await q.edit_message_text(

            "🎡 <b>Колесо фортуны</b>\n\n"
            + random.choice(WHEEL),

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
                        callback_data="home"
                    )
                ]

            ])
        )

        return


    # --------------------------------------------------------
    # ЦИТАТА ДНЯ
    # --------------------------------------------------------

    if data == "quote":

        day = datetime.now().timetuple().tm_yday

        quote = QUOTES[
            day % len(QUOTES)
        ]

        await q.edit_message_text(

            "💬 <b>Цитата дня</b>\n\n"
            + quote,

            parse_mode=ParseMode.HTML,

            reply_markup=InlineKeyboardMarkup([

                [
                    InlineKeyboardButton(
                        "🔄 Другая",
                        callback_data="quote"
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


    # --------------------------------------------------------
    # АНАЛОГ СЕКРЕТНОЙ КОМНАТЫ
    # --------------------------------------------------------

    if data == "secret_room":

        secrets = [

            "🚪 За этой дверью никто не знает, "
            "что ты здесь был.",

            "🚪 Тайная комната открывается только "
            "тем, кто умеет хранить секреты.",

            "🚪 Здесь можно оставить мысль, "
            "которую никогда не скажешь вслух.",

            "🚪 Иногда лучший секрет — тот, "
            "который никому не причинил вреда."
        ]

        await q.edit_message_text(

            random.choice(secrets),

            reply_markup=InlineKeyboardMarkup([

                [
                    InlineKeyboardButton(
                        "🚪 Открыть ещё",
                        callback_data="secret_room"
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


    # --------------------------------------------------------
    # НАЧАЛО ДНЕВНИКА
    # --------------------------------------------------------

    if data == "diary":

        context.user_data["mode"] = "diary"

        await q.edit_message_text(

            "📖 <b>Анонимный дневник</b>\n\n"

            "Напиши сюда всё, что хочется выплеснуть.\n"
            "Запись сохранится анонимно.\n\n"

            "Можно написать мысли о сегодняшнем дне, "
            "переживания или просто историю.\n\n"

            "Для отмены: /cancel",

            parse_mode=ParseMode.HTML,
            reply_markup=back_keyboard()
        )

        return


    # --------------------------------------------------------
    # ИСПОВЕДЬ
    # --------------------------------------------------------

    if data == "confession":

        context.user_data["mode"] = "confession"

        await q.edit_message_text(

            "🤫 <b>Исповедь</b>\n\n"

            "Признайся в том, о чём давно молчишь.\n\n"
            "Никаких имён и личных данных.\n\n"
            "Для отмены: /cancel",

            parse_mode=ParseMode.HTML,
            reply_markup=back_keyboard()
        )

        return


    # --------------------------------------------------------
    # ПРОДОЛЖИ ИСТОРИЮ
    # --------------------------------------------------------

    if data == "story":

        context.user_data["mode"] = "story"

        await q.edit_message_text(

            "📚 <b>Продолжи историю</b>\n\n"

            "Напиши 1–3 предложения продолжения.\n\n"

            "Начало истории:\n\n"

            "«Он открыл дверь и увидел на пороге "
            "конверт без обратного адреса...»\n\n"

            "Твоя очередь 👀",

            parse_mode=ParseMode.HTML,
            reply_markup=back_keyboard()
        )

        return


    # --------------------------------------------------------
    # СОВЕТЧИК
    # --------------------------------------------------------

    if data == "advice":

        context.user_data["mode"] = "advice"

        await q.edit_message_text(

            "🧠 <b>Анонимный советчик</b>\n\n"

            "Опиши ситуацию, в которой тебе нужен совет.\n"
            "Не указывай личные данные.\n\n"

            "Администрация сможет ответить тебе анонимно.",

            parse_mode=ParseMode.HTML,
            reply_markup=back_keyboard()
        )

        return


    # --------------------------------------------------------
    # СЕКРЕТНЫЙ ЯЩИК
    # --------------------------------------------------------

    if data == "secret_box":

        context.user_data["mode"] = "secret_box"

        await q.edit_message_text(

            "📦 <b>Секретный ящик</b>\n\n"

            "Положи сюда любой секрет.\n"
            "Он будет сохранён анонимно.\n\n"

            "Не отправляй пароли, адреса и другие "
            "личные данные.",

            parse_mode=ParseMode.HTML,
            reply_markup=back_keyboard()
        )

        return    # --------------------------------------------------------
    # МАШИНА ВРЕМЕНИ
    # --------------------------------------------------------

    if data == "time_machine":

        context.user_data["mode"] = "time_machine"

        await q.edit_message_text(

            "⏳ <b>Машина времени</b>\n\n"

            "Напиши сообщение самому себе в будущее.\n"
            "Например:\n"
            "«Надеюсь, к тому времени я уже поступил "
            "туда, куда хотел».\n\n"

            "Через некоторое время это сообщение "
            "можно будет получить обратно.\n\n"

            "Для отмены: /cancel",

            parse_mode=ParseMode.HTML,
            reply_markup=back_keyboard()
        )

        return


    # --------------------------------------------------------
    # КАПСУЛА ВРЕМЕНИ
    # --------------------------------------------------------

    if data == "time_capsule":

        context.user_data["mode"] = "capsule"

        await q.edit_message_text(

            "🕰 <b>Капсула времени</b>\n\n"

            "Напиши послание самому себе.\n"
            "Это может быть мечта, обещание или "
            "воспоминание.\n\n"

            "После этого бот попросит указать, "
            "когда открыть капсулу.\n\n"

            "Для отмены: /cancel",

            parse_mode=ParseMode.HTML,
            reply_markup=back_keyboard()
        )

        return


    # --------------------------------------------------------
    # ДОСКА ОБЪЯВЛЕНИЙ
    # --------------------------------------------------------

    if data == "notice_board":

        context.user_data["mode"] = "notice"

        await q.edit_message_text(

            "📌 <b>Доска объявлений</b>\n\n"

            "Здесь можно оставить короткое объявление:\n\n"

            "• потеряна вещь\n"
            "• найден предмет\n"
            "• ищу компанию\n"
            "• хочу что-то продать\n"
            "• мероприятие\n"
            "• другое\n\n"

            "Объявление сначала проверит администрация.",

            parse_mode=ParseMode.HTML,
            reply_markup=back_keyboard()
        )

        return


    # --------------------------------------------------------
    # ИСТОРИЯ ПОДПИСЧИКА
    # --------------------------------------------------------

    if data == "subscriber_story":

        context.user_data["mode"] = "subscriber_story"

        await q.edit_message_text(

            "📚 <b>История подписчика</b>\n\n"

            "Расскажи реальную или интересную историю, "
            "связанную с Фастовом.\n\n"

            "Например:\n"
            "«Однажды зимой я случайно встретил "
            "старого друга...»\n\n"

            "Самые интересные истории могут попасть "
            "в отдельную рубрику.",

            parse_mode=ParseMode.HTML,
            reply_markup=back_keyboard()
        )

        return


    # --------------------------------------------------------
    # УГАДАЙ МЕСТО
    # --------------------------------------------------------

    if data == "guess_place":

        places = db.execute(
            """
            SELECT *
            FROM places
            ORDER BY RANDOM()
            LIMIT 1
            """
        ).fetchone()

        if not places:

            await q.edit_message_text(

                "🕵️ <b>Угадай место</b>\n\n"
                "Пока администратор не добавил "
                "ни одного места.\n\n"
                "Скоро здесь появятся загадки!",

                parse_mode=ParseMode.HTML,
                reply_markup=back_keyboard()
            )

            return

        context.user_data["guess_place_id"] = places["id"]
        context.user_data["mode"] = "guess_place"

        await q.edit_message_text(

            "🕵️ <b>Угадай место</b>\n\n"

            f"💡 Подсказка:\n"
            f"{html.escape(places['hint'])}\n\n"

            "Напиши свой вариант.",

            parse_mode=ParseMode.HTML,
            reply_markup=back_keyboard()
        )

        return


    # --------------------------------------------------------
    # БИТВА ФОТО
    # --------------------------------------------------------

    if data == "photo_battle":

        context.user_data["mode"] = "photo_battle"

        await q.edit_message_text(

            "📸 <b>Битва фотографий</b>\n\n"

            "Отправь фотографию.\n\n"

            "Бот поставит её в очередь на битву "
            "с другой фотографией.\n\n"

            "После появления соперника пользователи "
            "смогут проголосовать.\n\n"

            "Для отмены: /cancel",

            parse_mode=ParseMode.HTML,
            reply_markup=back_keyboard()
        )

        return


    # --------------------------------------------------------
    # АНОНИМНЫЙ РЕЙТИНГ
    # --------------------------------------------------------

    if data == "rating_board":

        rows = db.execute(
            """
            SELECT
                ROUND(AVG(rating), 2) AS avg_rating,
                COUNT(*) AS total
            FROM ratings
            """
        ).fetchone()

        if not rows or not rows["total"]:

            result = (
                "🏆 <b>Анонимный рейтинг</b>\n\n"
                "Пока никто не оставил оценку."
            )

        else:

            result = (
                "🏆 <b>Анонимный рейтинг бота</b>\n\n"
                f"⭐ Средняя оценка: "
                f"<b>{rows['avg_rating']}/5</b>\n"
                f"👥 Всего оценок: "
                f"<b>{rows['total']}</b>"
            )

        await q.edit_message_text(

            result,

            parse_mode=ParseMode.HTML,

            reply_markup=InlineKeyboardMarkup([

                [
                    InlineKeyboardButton(
                        "⭐ Поставить оценку",
                        callback_data="rate"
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


    # --------------------------------------------------------
    # ОЦЕНКА
    # --------------------------------------------------------

    if data == "rate":

        await q.edit_message_text(

            "⭐ <b>Оцени бота</b>\n\n"
            "Насколько тебе нравится «Тень Фастова»?",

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
                    )
                ],

                [
                    InlineKeyboardButton(
                        "3 ⭐",
                        callback_data="rating:3"
                    ),

                    InlineKeyboardButton(
                        "4 ⭐",
                        callback_data="rating:4"
                    )
                ],

                [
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


    # --------------------------------------------------------
    # ВЫБОР ОЦЕНКИ
    # --------------------------------------------------------

    if data.startswith("rating:"):

        value = data.split(":", 1)[1]

        if not value.isdigit():

            return

        rating = int(value)

        if rating < 1 or rating > 5:

            return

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
                user_id,
                rating,
                "",
                now()
            )
        )

        db.commit()

        context.user_data["mode"] = "rating_review"
        context.user_data["rating"] = rating

        await q.edit_message_text(

            f"⭐ Ты поставил оценку <b>{rating}/5</b>.\n\n"
            "Если хочешь, напиши короткий отзыв.\n"
            "Если не хочешь — отправь /skip.",

            parse_mode=ParseMode.HTML,
            reply_markup=back_keyboard()
        )

        return


    # --------------------------------------------------------
    # НАСТРОЙКИ
    # --------------------------------------------------------

    if data == "settings":

        row = db.execute(
            """
            SELECT notifications
            FROM users
            WHERE id=?
            """,
            (user_id,)
        ).fetchone()

        notifications = (
            row["notifications"]
            if row
            else 1
        )

        button_text = (

            "🔕 Выключить уведомления"
            if notifications

            else

            "🔔 Включить уведомления"
        )

        await q.edit_message_text(

            "⚙️ <b>Настройки</b>\n\n"
            "Уведомления нужны для того, "
            "чтобы бот мог сообщить тебе "
            "об изменении статуса обращения.",

            parse_mode=ParseMode.HTML,

            reply_markup=InlineKeyboardMarkup([

                [
                    InlineKeyboardButton(
                        button_text,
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


    # --------------------------------------------------------
    # УВЕДОМЛЕНИЯ
    # --------------------------------------------------------

    if data == "toggle_notifications":

        row = db.execute(
            """
            SELECT notifications
            FROM users
            WHERE id=?
            """,
            (user_id,)
        ).fetchone()

        current = (
            row["notifications"]
            if row
            else 1
        )

        new_value = 0 if current else 1

        db.execute(
            """
            UPDATE users
            SET notifications=?
            WHERE id=?
            """,
            (
                new_value,
                user_id
            )
        )

        db.commit()

        await q.edit_message_text(

            "🔔 Уведомления включены."
            if new_value

            else

            "🔕 Уведомления выключены.",

            reply_markup=back_keyboard()
        )

        return


    # --------------------------------------------------------
    # МОИ ОБРАЩЕНИЯ
    # --------------------------------------------------------

    if data == "mine":

        rows = db.execute(
            """
            SELECT *
            FROM requests
            WHERE user_id=?
            ORDER BY id DESC
            LIMIT 10
            """,
            (user_id,)
        ).fetchall()

        if not rows:

            await q.edit_message_text(

                "📂 У тебя пока нет обращений.",

                reply_markup=back_keyboard()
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
                "📢 Опубликовано"
        }

        text = "📂 <b>Мои обращения</b>\n\n"

        for row in rows:

            text += (
                f"#{row['id']} — "
                f"{html.escape(row['category'] or '')}\n"
                f"{statuses.get(row['status'], row['status'])}\n\n"
            )

        await q.edit_message_text(

            text,

            parse_mode=ParseMode.HTML,
            reply_markup=back_keyboard()
        )

        return


    # --------------------------------------------------------
    # ПОИСК
    # --------------------------------------------------------

    if data == "search":

        context.user_data["mode"] = "search"

        await q.edit_message_text(

            "🔎 <b>Поиск</b>\n\n"
            "Отправь слово или фразу, "
            "которую хочешь найти среди "
            "своих обращений.",

            parse_mode=ParseMode.HTML,
            reply_markup=back_keyboard()
        )

        return


    # --------------------------------------------------------
    # НОВОЕ ОБРАЩЕНИЕ
    # --------------------------------------------------------

    if data == "new":

        context.user_data["mode"] = "category"

        await q.edit_message_text(

            "📨 <b>Новое обращение</b>\n\n"
            "Выбери категорию:",

            parse_mode=ParseMode.HTML,
            reply_markup=categories_keyboard()
        )

        return


    # --------------------------------------------------------
    # ВЫБОР КАТЕГОРИИ
    # --------------------------------------------------------

    if data.startswith("cat:"):

        category = data.split(
            ":",
            1
        )[1]

        context.user_data["category"] = category
        context.user_data["mode"] = "request"

        await q.edit_message_text(

            f"📁 Категория: "
            f"<b>{html.escape(category)}</b>\n\n"

            "Теперь отправь:\n"
            "📝 текст\n"
            "📷 фотографию\n"
            "🎥 видео\n\n"

            "Для отмены: /cancel",

            parse_mode=ParseMode.HTML,
            reply_markup=back_keyboard()
        )

        return


    # --------------------------------------------------------
    # ИСТОРИЯ ПУБЛИКАЦИЙ
    # --------------------------------------------------------

    if data == "history":

        rows = db.execute(
            """
            SELECT *
            FROM requests
            WHERE status='published'
            ORDER BY id DESC
            LIMIT 15
            """
        ).fetchall()

        if not rows:

            text = (
                "📢 <b>История публикаций</b>\n\n"
                "Пока здесь ничего нет."
            )

        else:

            text = (
                "📢 <b>Последние публикации</b>\n\n"
            )

            for row in rows:

                text += (
                    f"#{row['id']} · "
                    f"{html.escape(row['category'] or '')}\n"
                    f"{row['published'] or ''}\n\n"
                )

        await q.edit_message_text(

            text,

            parse_mode=ParseMode.HTML,
            reply_markup=back_keyboard()
        )

        return


# ============================================================
# ПОЛУЧЕНИЕ ФОТО
# ============================================================

async def handle_photo_battle(
    update,
    context
):

    user = update.effective_user

    if not user:
        return

    if not update.message.photo:
        return

    photo = update.message.photo[-1]

    file_id = photo.file_id

    waiting = db.execute(
        """
        SELECT *
        FROM photo_battles
        WHERE status='waiting'
        AND user1 != ?
        ORDER BY id ASC
        LIMIT 1
        """,
        (user.id,)
    ).fetchone()

    if not waiting:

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

        await update.message.reply_text(

            "📸 Фотография принята!\n\n"
            "Теперь ждём соперника.\n"
            "Когда найдётся вторая фотография, "
            "начнётся битва.",

            reply_markup=main_keyboard()
        )

        return


    db.execute(
        """
        UPDATE photo_battles
        SET user2=?,
            photo2=?,
            status='active'
        WHERE id=?
        """,
        (
            user.id,
            file_id,
            waiting["id"]
        )
    )

    db.commit()

    battle_id = waiting["id"]

    try:

        await application.bot.send_photo(
            chat_id=waiting["user1"],
            photo=waiting["photo1"],
            caption=(
                "📸 <b>Битва фотографий!</b>\n\n"
                "Появился соперник.\n"
                "Попроси друзей проголосовать."
            ),
            parse_mode=ParseMode.HTML
        )

        await application.bot.send_photo(
            chat_id=user.id,
            photo=file_id,
            caption=(
                "📸 <b>Битва фотографий!</b>\n\n"
                "Твоя фотография участвует в битве."
            ),
            parse_mode=ParseMode.HTML
        )

    except Exception as e:

        log.error(
            "Ошибка отправки фото-битвы: %s",
            e
        )

    await update.message.reply_text(

        f"⚔️ Битва #{battle_id} создана!\n\n"
        "Обе фотографии отправлены участникам.",

        reply_markup=main_keyboard()
    )


# ============================================================
# СОЗДАНИЕ ОБРАЩЕНИЯ
# ============================================================

async def create_request(
    update,
    context,
    content,
    media_type=None,
    file_id=None
):

    user = update.effective_user

    category = context.user_data.get(
        "category",
        "Другое"
    )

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
            user.id,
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

    request_id = cursor.lastrowid

    context.user_data.clear()

    await update.message.reply_text(

        f"✅ Обращение <b>#{request_id}</b> "
        "отправлено на проверку.\n\n"
        "После решения администрации ты "
        "получишь уведомление.",

        parse_mode=ParseMode.HTML,
        reply_markup=main_keyboard()
    )

    await send_admin_request(request_id)


# ============================================================
# ОТПРАВКА АДМИНАМ
# ============================================================

async def send_admin_request(
    request_id
):

    row = get_request(request_id)

    if not row:
        return

    admin_chat = setting(
        "admin_chat",
        ""
    )

    if not admin_chat:

        log.warning(
            "Не задан admin_chat"
        )

        return

    try:

        category = html.escape(
            row["category"] or "Другое"
        )

        text = (
            "📨 <b>Новое обращение</b>\n\n"

            f"🆔 #{row['id']}\n"
            f"📁 {category}\n"
            f"🕐 {row['created']}\n"
        )

        if row["priority"]:

            text += "⭐ <b>ПРИОРИТЕТ</b>\n"

        text += "\n"

        if row["content"]:

            text += html.escape(
                row["content"]
            )

        await application.bot.send_message(

            chat_id=admin_chat,

            text=text,

            parse_mode=ParseMode.HTML,

            reply_markup=admin_keyboard(
                request_id
            )
        )

        if row["media_type"] == "photo":

            await application.bot.send_photo(
                chat_id=admin_chat,
                photo=row["file_id"]
            )

        elif row["media_type"] == "video":

            await application.bot.send_video(
                chat_id=admin_chat,
                video=row["file_id"]
            )

    except Exception as e:

        log.error(
            "Ошибка отправки админу: %s",
            e
        )


# ============================================================
# ОБРАБОТКА ТЕКСТА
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

    text = update.message.text.strip()

    mode = context.user_data.get(
        "mode"
    )

    # --------------------------------------------------------
    # ДНЕВНИК
    # --------------------------------------------------------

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

        context.user_data.clear()

        await update.message.reply_text(

            "📖 Запись сохранена.\n\n"
            "Она останется анонимной.",

            reply_markup=main_keyboard()
        )

        return


    # --------------------------------------------------------
    # ИСПОВЕДЬ
    # --------------------------------------------------------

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

        context.user_data.clear()

        await update.message.reply_text(

            "🤫 Исповедь принята.\n\n"
            "Иногда становится легче, "
            "если просто высказаться.",

            reply_markup=main_keyboard()
        )

        return


    # --------------------------------------------------------
    # ПРОДОЛЖЕНИЕ ИСТОРИИ
    # --------------------------------------------------------

    if mode == "story":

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

        context.user_data.clear()

        await update.message.reply_text(

            "📚 Продолжение добавлено!\n\n"
            "Возможно, именно твой вариант "
            "станет частью большой истории.",

            reply_markup=main_keyboard()
        )

        return


    # --------------------------------------------------------
    # СОВЕТЧИК
    # --------------------------------------------------------

    if mode == "advice":

        cursor = db.execute(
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

        advice_id = cursor.lastrowid

        context.user_data.clear()

        await update.message.reply_text(

            f"🧠 Вопрос #{advice_id} отправлен.\n\n"
            "Когда администрация ответит, "
            "ты получишь уведомление.",

            reply_markup=main_keyboard()
        )

        admin_chat = setting(
            "admin_chat",
            ""
        )

        if admin_chat:

            try:

                await application.bot.send_message(

                    chat_id=admin_chat,

                    text=(
                        "🧠 <b>Новый вопрос советчику</b>\n\n"
                        f"ID: #{advice_id}\n\n"
                        f"{html.escape(text)}"
                    ),

                    parse_mode=ParseMode.HTML
                )

            except Exception as e:

                log.error(
                    "Ошибка отправки совета админу: %s",
                    e
                )

        return


    # --------------------------------------------------------
    # СЕКРЕТНЫЙ ЯЩИК
    # --------------------------------------------------------

    if mode == "secret_box":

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
                "📦 " + text,
                now()
            )
        )

        db.commit()

        context.user_data.clear()

        await update.message.reply_text(

            "📦 Секрет помещён в ящик.\n\n"
            "Никто не увидит твоё имя.",

            reply_markup=main_keyboard()
        )

        return


    # --------------------------------------------------------
    # ИСТОРИЯ ПОДПИСЧИКА
    # --------------------------------------------------------

    if mode == "subscriber_story":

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

        context.user_data.clear()

        await update.message.reply_text(

            "📚 История сохранена!\n\n"
            "Администрация сможет выбрать её "
            "для публикации.",

            reply_markup=main_keyboard()
        )

        return


    # --------------------------------------------------------
    # ОБЪЯВЛЕНИЕ
    # --------------------------------------------------------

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

        context.user_data.clear()

        await update.message.reply_text(

            "📌 Объявление отправлено "
            "на проверку администрации.",

            reply_markup=main_keyboard()
        )

        return


    # --------------------------------------------------------
    # УГАДАЙ МЕСТО
    # --------------------------------------------------------

    if mode == "guess_place":

        place_id = context.user_data.get(
            "guess_place_id"
        )

        place = None

        if place_id:

            place = db.execute(
                """
                SELECT *
                FROM places
                WHERE id=?
                """,
                (place_id,)
            ).fetchone()

        context.user_data.clear()

        if not place:

            await update.message.reply_text(
                "Загадка уже недоступна.",
                reply_markup=main_keyboard()
            )

            return

        answer = (
            place["answer"]
            or place["name"]
            or ""
        )

        if text.lower().strip() == answer.lower().strip():

            await update.message.reply_text(

                "🎉 <b>Правильно!</b>\n\n"
                f"Это: <b>{html.escape(answer)}</b>",

                parse_mode=ParseMode.HTML,
                reply_markup=main_keyboard()
            )

        else:

            await update.message.reply_text(

                "❌ Не угадал.\n\n"
                f"Правильный ответ: "
                f"<b>{html.escape(answer)}</b>",

                parse_mode=ParseMode.HTML,
                reply_markup=main_keyboard()
            )

        return


    # --------------------------------------------------------
    # ОЦЕНКА + ОТЗЫВ
    # --------------------------------------------------------

    if mode == "rating_review":

        if text.lower() == "/skip":

            context.user_data.clear()

            await update.message.reply_text(

                "⭐ Спасибо за оценку!",

                reply_markup=main_keyboard()
            )

            return

        rating = context.user_data.get(
            "rating"
        )

        if rating:

            db.execute(
                """
                UPDATE ratings
                SET review=?
                WHERE id=(
                    SELECT id
                    FROM ratings
                    WHERE user_id=?
                    ORDER BY id DESC
                    LIMIT 1
                )
                """,
                (
                    text,
                    user.id
                )
            )

            db.commit()

        context.user_data.clear()

        await update.message.reply_text(

            "⭐ Спасибо за оценку и отзыв!",

            reply_markup=main_keyboard()
        )

        return


    # --------------------------------------------------------
    # ПОИСК
    # --------------------------------------------------------

    if mode == "search":

        rows = db.execute(
            """
            SELECT *
            FROM requests
            WHERE user_id=?
            AND content LIKE ?
            ORDER BY id DESC
            LIMIT 10
            """,
            (
                user.id,
                "%" + text + "%"
            )
        ).fetchall()

        if not rows:

            await update.message.reply_text(

                "🔎 Ничего не найдено.",

                reply_markup=main_keyboard()
            )

            return

        result = "🔎 <b>Результаты поиска:</b>\n\n"

        for row in rows:

            result += (
                f"#{row['id']} — "
                f"{html.escape(row['category'] or '')}\n"
                f"{row['created']}\n\n"
            )

        context.user_data.clear()

        await update.message.reply_text(

            result,

            parse_mode=ParseMode.HTML,
            reply_markup=main_keyboard()
        )

        return


    # --------------------------------------------------------
    # МАШИНА ВРЕМЕНИ
    # --------------------------------------------------------

    if mode == "time_machine":

        context.user_data["capsule_text"] = text
        context.user_data["mode"] = "time_machine_date"

        await update.message.reply_text(

            "⏳ Хорошо.\n\n"
            "Теперь напиши дату, когда открыть "
            "сообщение в формате:\n\n"
            "<code>01.01.2027</code>\n\n"
            "Для отмены: /cancel",

            parse_mode=ParseMode.HTML
        )

        return


    # --------------------------------------------------------
    # КАПСУЛА
    # --------------------------------------------------------

    if mode == "capsule":

        context.user_data["capsule_text"] = text
        context.user_data["mode"] = "capsule_date"

        await update.message.reply_text(

            "🕰 Послание сохранено.\n\n"
            "Теперь введи дату открытия:\n\n"
            "<code>01.01.2027</code>",

            parse_mode=ParseMode.HTML
        )

        return


    # --------------------------------------------------------
    # ДАТА МАШИНЫ ВРЕМЕНИ
    # --------------------------------------------------------

    if mode == "time_machine_date":

        await save_capsule(
            update,
            context,
            text
        )

        return


    # --------------------------------------------------------
    # ДАТА КАПСУЛЫ
    # --------------------------------------------------------

    if mode == "capsule_date":

        await save_capsule(
            update,
            context,
            text
        )

        return


    # --------------------------------------------------------
    # ОБЫЧНОЕ ОБРАЩЕНИЕ
    # --------------------------------------------------------

    if mode == "request":

        await create_request(
            update,
            context,
            text
        )

        return


    # --------------------------------------------------------
    # ЕСЛИ РЕЖИМ НЕ ВЫБРАН
    # --------------------------------------------------------

    await update.message.reply_text(

        "🌑 Выбери действие в меню:",

        reply_markup=main_keyboard()
    )


# ============================================================
# СОХРАНЕНИЕ КАПСУЛЫ
# ============================================================

async def save_capsule(
    update,
    context,
    date_text
):

    user = update.effective_user

    try:

        unlock_date = datetime.strptime(
            date_text.strip(),
            "%d.%m.%Y"
        )

        unlock_date = unlock_date.replace(
            tzinfo=timezone.utc
        )

    except ValueError:

        await update.message.reply_text(

            "❌ Неверный формат даты.\n\n"
            "Используй, например:\n"
            "<code>01.01.2027</code>",

            parse_mode=ParseMode.HTML
        )

        return

    if unlock_date <= datetime.now(timezone.utc):

        await update.message.reply_text(

            "❌ Дата должна быть в будущем.",

            reply_markup=main_keyboard()
        )

        return

    content = context.user_data.get(
        "capsule_text",
        ""
    )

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
            content,
            unlock_date.isoformat(),
            now()
        )
    )

    db.commit()

    context.user_data.clear()

    await update.message.reply_text(

        "🕰 <b>Капсула создана!</b>\n\n"
        f"🔓 Откроется: "
        f"<b>{unlock_date.strftime('%d.%m.%Y')}</b>\n\n"
        "Когда придёт время, бот отправит "
        "тебе сообщение.",

        parse_mode=ParseMode.HTML,
        reply_markup=main_keyboard()
    )


# ============================================================
# ФОТО / ВИДЕО / МЕДИА
# ============================================================

async def handle_media(
    update,
    context
):

    if not guard(update):

        await deny(update)
        return

    user = update.effective_user

    if not user:
        return

    save_user(user)

    mode = context.user_data.get(
        "mode"
    )

    # --------------------------------------------------------
    # БИТВА ФОТО
    # --------------------------------------------------------

    if mode == "photo_battle":

        if update.message.photo:

            await handle_photo_battle(
                update,
                context
            )

            context.user_data.clear()

            return

        await update.message.reply_text(
            "📸 Для битвы нужна именно фотография."
        )

        return


    # --------------------------------------------------------
    # ОБЫЧНОЕ ОБРАЩЕНИЕ С ФОТО
    # --------------------------------------------------------

    if mode == "request":

        if update.message.photo:

            photo = update.message.photo[-1]

            await create_request(

                update,
                context,

                content=(
                    update.message.caption
                    or ""
                ),

                media_type="photo",

                file_id=photo.file_id
            )

            return

        if update.message.video:

            await create_request(

                update,
                context,

                content=(
                    update.message.caption
                    or ""
                ),

                media_type="video",

                file_id=update.message.video.file_id
            )

            return


    await update.message.reply_text(

        "📎 Этот раздел сейчас ожидает текстовое "
        "сообщение.",

        reply_markup=main_keyboard()
    )


# ============================================================
# КОМАНДА ПРОПУСКА ОТЗЫВА
# ============================================================

async def skip_command(
    update,
    context
):

    if not guard(update):

        await deny(update)
        return

    if context.user_data.get(
        "mode"
    ) != "rating_review":

        await update.message.reply_text(
            "Сейчас нечего пропускать."
        )

        return

    context.user_data.clear()

    await update.message.reply_text(

        "⭐ Спасибо за оценку!",

        reply_markup=main_keyboard()
    )# ============================================================
# АДМИН: ПРИНЯТИЕ / ОТКЛОНЕНИЕ
# ============================================================

async def admin_accept(
    update,
    context,
    request_id
):

    user_id = update.effective_user.id

    if not is_admin(user_id):
        return

    row = get_request(request_id)

    if not row:
        await update.callback_query.message.reply_text(
            "❌ Обращение не найдено."
        )
        return

    if row["status"] != "pending":

        await update.callback_query.message.reply_text(
            "⚠️ Это обращение уже обработано."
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
            user_id,
            request_id
        )
    )

    db.commit()

    log_action(
        user_id,
        "Принял обращение",
        request_id
    )

    await notify_user(
        row["user_id"],
        f"✅ Твоё обращение #{request_id} принято администрацией."
    )

    await update.callback_query.message.reply_text(

        f"✅ Обращение #{request_id} принято.\n\n"
        "Что сделать дальше?",

        reply_markup=InlineKeyboardMarkup([

            [
                InlineKeyboardButton(
                    "📢 Опубликовать",
                    callback_data=f"publish:{request_id}"
                )
            ],

            [
                InlineKeyboardButton(
                    "⏱ Опубликовать через минуту",
                    callback_data=f"schedule:{request_id}"
                )
            ]

        ])
    )


async def admin_reject(
    update,
    context,
    request_id
):

    user_id = update.effective_user.id

    if not is_admin(user_id):
        return

    row = get_request(request_id)

    if not row:
        return

    if row["status"] != "pending":

        await update.callback_query.message.reply_text(
            "⚠️ Обращение уже обработано."
        )

        return

    context.user_data["admin_action"] = (
        "reject",
        request_id
    )

    await update.callback_query.message.reply_text(

        f"❌ Напиши причину отклонения "
        f"обращения #{request_id}.\n\n"
        "Или отправь /skip, чтобы отклонить "
        "без причины."
    )


# ============================================================
# ПУБЛИКАЦИЯ В КАНАЛ
# ============================================================

async def publish_request(
    request_id,
    message,
    context,
    admin_id
):

    row = get_request(request_id)

    if not row:

        await message.reply_text(
            "❌ Обращение не найдено."
        )

        return

    if row["status"] not in (
        "accepted",
        "pending"
    ):

        await message.reply_text(
            "⚠️ Это обращение нельзя опубликовать."
        )

        return

    try:

        caption = ""

        if row["content"]:

            caption = html.escape(
                row["content"]
            )

        category = html.escape(
            row["category"] or "Другое"
        )

        final_text = (
            f"🌑 <b>Тень Фастова</b>\n\n"
            f"📁 {category}\n\n"
            f"{caption}"
        )

        if row["media_type"] == "photo":

            await application.bot.send_photo(

                chat_id=channel(),

                photo=row["file_id"],

                caption=final_text,

                parse_mode=ParseMode.HTML
            )

        elif row["media_type"] == "video":

            await application.bot.send_video(

                chat_id=channel(),

                video=row["file_id"],

                caption=final_text,

                parse_mode=ParseMode.HTML
            )

        else:

            await application.bot.send_message(

                chat_id=channel(),

                text=final_text,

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

        db.execute(
            """
            DELETE FROM scheduled
            WHERE request_id=?
            """,
            (request_id,)
        )

        db.commit()

        log_action(
            admin_id,
            "Опубликовал обращение",
            request_id
        )

        await notify_user(

            row["user_id"],

            f"📢 Твоё обращение #{request_id} "
            "опубликовано."
        )

        await message.reply_text(

            f"✅ Обращение #{request_id} "
            "успешно опубликовано!"
        )

    except Exception as e:

        log.exception(
            "Ошибка публикации #%s",
            request_id
        )

        await message.reply_text(

            "❌ Не удалось опубликовать.\n\n"
            f"Ошибка: {e}"
        )


# ============================================================
# ПЛАНОВАЯ ПУБЛИКАЦИЯ
# ============================================================

async def scheduled_publish(
    context
):

    request_id = None

    if context.job:

        request_id = context.job.data

    if not request_id:
        return

    row = get_request(request_id)

    if not row:
        return

    if row["status"] != "accepted":
        return

    class FakeMessage:

        async def reply_text(
            self,
            text,
            **kwargs
        ):
            log.info(text)

    await publish_request(

        request_id,

        FakeMessage(),

        context,

        OWNER_ID
    )


# ============================================================
# ВОССТАНОВЛЕНИЕ ЗАПЛАНИРОВАННЫХ ПУБЛИКАЦИЙ
# ============================================================

async def restore_scheduled(
    app
):

    rows = db.execute(
        """
        SELECT *
        FROM scheduled
        """
    ).fetchall()

    for row in rows:

        try:

            publish_at = datetime.fromisoformat(
                row["publish_at"]
            )

            delay = (
                publish_at
                - datetime.now(timezone.utc)
            ).total_seconds()

            if delay < 0:
                delay = 0

            app.job_queue.run_once(

                scheduled_publish,

                when=delay,

                data=row["request_id"],

                name=f"publish_{row['request_id']}"
            )

        except Exception as e:

            log.error(
                "Ошибка восстановления задачи: %s",
                e
            )


# ============================================================
# КАПСУЛЫ ВРЕМЕНИ
# ============================================================

async def check_capsules(
    context
):

    rows = db.execute(
        """
        SELECT *
        FROM time_capsules
        WHERE open_at <= ?
        """,
        (
            datetime.now(timezone.utc).isoformat(),
        )
    ).fetchall()

    for row in rows:

        try:

            await application.bot.send_message(

                chat_id=row["user_id"],

                text=(
                    "🕰 <b>Твоя капсула времени открылась!</b>\n\n"
                    f"{html.escape(row['content'])}"
                ),

                parse_mode=ParseMode.HTML
            )

            db.execute(
                """
                DELETE FROM time_capsules
                WHERE id=?
                """,
                (row["id"],)
            )

            db.commit()

        except Exception as e:

            log.error(
                "Ошибка капсулы #%s: %s",
                row["id"],
                e
            )


# ============================================================
# АДМИН: ОТВЕТ НА СООБЩЕНИЕ
# ============================================================

async def process_admin_action(
    update,
    context
):

    if not is_admin(
        update.effective_user.id
    ):
        return False

    action_data = context.user_data.get(
        "admin_action"
    )

    if not action_data:
        return False

    action, request_id = action_data

    row = get_request(request_id)

    if not row:
        context.user_data.pop(
            "admin_action",
            None
        )
        return False

    text = update.message.text.strip()

    # --------------------------------------------------------
    # ОТКЛОНЕНИЕ
    # --------------------------------------------------------

    if action == "reject":

        reason = ""

        if text.lower() != "/skip":

            reason = text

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
                update.effective_user.id,
                request_id
            )
        )

        db.commit()

        log_action(
            update.effective_user.id,
            "Отклонил обращение",
            request_id
        )

        if reason:

            notification = (
                f"❌ Обращение #{request_id} отклонено.\n\n"
                f"Причина: {reason}"
            )

        else:

            notification = (
                f"❌ Обращение #{request_id} отклонено."
            )

        await notify_user(
            row["user_id"],
            notification
        )

        context.user_data.pop(
            "admin_action",
            None
        )

        await update.message.reply_text(

            f"❌ Обращение #{request_id} отклонено.",

            reply_markup=main_keyboard()
        )

        return True

    # --------------------------------------------------------
    # ОТВЕТ ПОЛЬЗОВАТЕЛЮ
    # --------------------------------------------------------

    if action == "reply":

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
                row["user_id"],
                update.effective_user.id,
                text,
                now()
            )
        )

        db.commit()

        await notify_user(

            row["user_id"],

            "💬 <b>Ответ администрации</b>\n\n"
            + html.escape(text)
        )

        log_action(
            update.effective_user.id,
            "Ответил пользователю",
            request_id
        )

        context.user_data.pop(
            "admin_action",
            None
        )

        await update.message.reply_text(

            "✅ Ответ отправлен пользователю.",

            parse_mode=ParseMode.HTML
        )

        return True

    return False


# ============================================================
# КНОПКИ АДМИНИСТРАТОРА
# ============================================================

async def admin_callbacks(
    update,
    context
):

    q = update.callback_query

    user_id = q.from_user.id
    data = q.data or ""

    if not is_admin(user_id):

        await q.answer(
            "Недостаточно прав.",
            show_alert=True
        )

        return

    await q.answer()

    if data.startswith("accept:"):

        request_id = data.split(
            ":",
            1
        )[1]

        if request_id.isdigit():

            await admin_accept(
                update,
                context,
                int(request_id)
            )

        return

    if data.startswith("reject:"):

        request_id = data.split(
            ":",
            1
        )[1]

        if request_id.isdigit():

            await admin_reject(
                update,
                context,
                int(request_id)
            )

        return

    if data.startswith("publish:"):

        request_id = data.split(
            ":",
            1
        )[1]

        if request_id.isdigit():

            await publish_request(

                int(request_id),

                q.message,

                context,

                user_id
            )

        return

    if data.startswith("schedule:"):

        request_id = data.split(
            ":",
            1
        )[1]

        if not request_id.isdigit():
            return

        request_id = int(request_id)

        publish_at = (
            datetime.now(timezone.utc)
            + timedelta(minutes=1)
        )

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
                publish_at.isoformat()
            )
        )

        db.commit()

        context.job_queue.run_once(

            scheduled_publish,

            when=60,

            data=request_id,

            name=f"publish_{request_id}"
        )

        await q.message.reply_text(

            f"⏱ Публикация #{request_id} "
            "запланирована через минуту."
        )

        return

    if data.startswith("priority:"):

        request_id = data.split(
            ":",
            1
        )[1]

        if not request_id.isdigit():
            return

        request_id = int(request_id)

        row = get_request(request_id)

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

        await q.message.reply_text(

            "⭐ Приоритет установлен."
            if new_priority

            else

            "Приоритет снят."
        )

        return

    if data.startswith("profile:"):

        request_id = data.split(
            ":",
            1
        )[1]

        if not request_id.isdigit():
            return

        row = get_request(
            int(request_id)
        )

        if not row:
            return

        user = db.execute(
            """
            SELECT *
            FROM users
            WHERE id=?
            """,
            (row["user_id"],)
        ).fetchone()

        if not user:
            return

        await q.message.reply_text(

            "👤 <b>Профиль автора</b>\n\n"
            f"ID: <code>{user['id']}</code>\n"
            f"Имя: "
            f"{html.escape(user['first_name'] or '')}\n"
            f"Username: "
            f"@{html.escape(user['username'] or 'нет')}\n"
            f"Регистрация: {user['joined']}",

            parse_mode=ParseMode.HTML
        )

        return

    if data.startswith("reply:"):

        request_id = data.split(
            ":",
            1
        )[1]

        if not request_id.isdigit():
            return

        context.user_data["admin_action"] = (
            "reply",
            int(request_id)
        )

        await q.message.reply_text(

            f"💬 Напиши ответ пользователю "
            f"по обращению #{request_id}."
        )

        return


# ============================================================
# АДМИНСКИЕ КОМАНДЫ
# ============================================================

async def setadmin_command(
    update,
    context
):

    if not is_owner(
        update.effective_user.id
    ):
        return

    if not context.args:

        await update.message.reply_text(
            "Использование:\n/setadmin ID"
        )

        return

    try:

        admin_id = int(
            context.args[0]
        )

    except ValueError:

        await update.message.reply_text(
            "❌ ID должен быть числом."
        )

        return

    db.execute(
        "INSERT OR IGNORE INTO admins(id) VALUES(?)",
        (admin_id,)
    )

    db.commit()

    await update.message.reply_text(

        f"✅ Пользователь <code>{admin_id}</code> "
        "назначен администратором.",

        parse_mode=ParseMode.HTML
    )


async def deladmin_command(
    update,
    context
):

    if not is_owner(
        update.effective_user.id
    ):
        return

    if not context.args:

        await update.message.reply_text(
            "Использование:\n/deladmin ID"
        )

        return

    try:

        admin_id = int(
            context.args[0]
        )

    except ValueError:

        await update.message.reply_text(
            "❌ ID должен быть числом."
        )

        return

    db.execute(
        "DELETE FROM admins WHERE id=?",
        (admin_id,)
    )

    db.commit()

    await update.message.reply_text(
        "✅ Администратор удалён."
    )


async def admins_command(
    update,
    context
):

    if not is_admin(
        update.effective_user.id
    ):
        return

    rows = db.execute(
        "SELECT id FROM admins ORDER BY id"
    ).fetchall()

    text = "👮 <b>Администраторы</b>\n\n"

    text += (
        f"👑 Владелец: "
        f"<code>{OWNER_ID}</code>\n\n"
    )

    if not rows:

        text += "Дополнительных администраторов нет."

    else:

        for row in rows:

            text += (
                f"• <code>{row['id']}</code>\n"
            )

    await update.message.reply_text(
        text,
        parse_mode=ParseMode.HTML
    )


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
        WHERE status='pending'
        ORDER BY priority DESC, id ASC
        LIMIT 20
        """
    ).fetchall()

    if not rows:

        await update.message.reply_text(
            "📭 Новых обращений нет."
        )

        return

    await update.message.reply_text(
        f"📨 На проверке: {len(rows)}"
    )

    for row in rows:

        text = (

            "📨 <b>Обращение</b>\n\n"

            f"🆔 #{row['id']}\n"
            f"📁 {html.escape(row['category'] or '')}\n"
            f"🕐 {row['created']}\n\n"

            f"{html.escape(row['content'] or '')}"
        )

        await update.message.reply_text(

            text,

            parse_mode=ParseMode.HTML,

            reply_markup=admin_keyboard(
                row["id"]
            )
        )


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

    requests = db.execute(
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

    ratings = db.execute(
        """
        SELECT
            ROUND(AVG(rating),2) AS avg,
            COUNT(*) AS count
        FROM ratings
        """
    ).fetchone()

    await update.message.reply_text(

        "📊 <b>Статистика</b>\n\n"

        f"👥 Пользователей: <b>{users}</b>\n"
        f"📨 Обращений: <b>{requests}</b>\n"
        f"🕓 На проверке: <b>{pending}</b>\n"
        f"📢 Опубликовано: <b>{published}</b>\n"
        f"⭐ Оценок: <b>{ratings['count']}</b>\n"
        f"⭐ Средняя оценка: "
        f"<b>{ratings['avg'] or 0}/5</b>",

        parse_mode=ParseMode.HTML
    )


async def ownerstats_command(
    update,
    context
):

    if not is_owner(
        update.effective_user.id
    ):
        return

    tables = [
        "users",
        "requests",
        "diary",
        "confessions",
        "stories",
        "advice",
        "ratings",
        "time_capsules",
        "photo_battles",
        "notices"
    ]

    text = "👑 <b>Расширенная статистика</b>\n\n"

    for table in tables:

        row = db.execute(
            f"SELECT COUNT(*) AS c FROM {table}"
        ).fetchone()

        text += (
            f"• {table}: "
            f"<b>{row['c']}</b>\n"
        )

    await update.message.reply_text(
        text,
        parse_mode=ParseMode.HTML
    )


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
            "/setchannel @channel"
        )

        return

    new_channel = context.args[0].strip()

    set_setting(
        "channel",
        new_channel
    )

    await update.message.reply_text(

        f"✅ Канал изменён на "
        f"<code>{html.escape(new_channel)}</code>",

        parse_mode=ParseMode.HTML
    )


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
            "/setadminchat ID_ЧАТА"
        )

        return

    value = context.args[0]

    set_setting(
        "admin_chat",
        value
    )

    await update.message.reply_text(

        f"✅ Админ-чат установлен:\n"
        f"<code>{html.escape(value)}</code>",

        parse_mode=ParseMode.HTML
    )


# ============================================================
# ОБСЛУЖИВАНИЕ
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

    new_value = (
        "0"
        if current == "1"
        else "1"
    )

    set_setting(
        "maintenance",
        new_value
    )

    await update.message.reply_text(

        "🛠 Технический режим: "
        + (
            "ВКЛЮЧЁН"
            if new_value == "1"
            else "ВЫКЛЮЧЕН"
        )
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
            "Использование:\n/ban ID [причина]"
        )

        return

    try:

        user_id = int(
            context.args[0]
        )

    except ValueError:

        await update.message.reply_text(
            "❌ Неверный ID."
        )

        return

    reason = " ".join(
        context.args[1:]
    )

    if not reason:
        reason = "Без причины"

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
            user_id,
            reason,
            update.effective_user.id,
            now()
        )
    )

    db.commit()

    await update.message.reply_text(
        f"🚫 Пользователь {user_id} заблокирован."
    )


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
            "Использование:\n/unban ID"
        )

        return

    try:

        user_id = int(
            context.args[0]
        )

    except ValueError:

        await update.message.reply_text(
            "❌ Неверный ID."
        )

        return

    db.execute(
        "DELETE FROM bans WHERE user_id=?",
        (user_id,)
    )

    db.commit()

    await update.message.reply_text(
        f"✅ Пользователь {user_id} разблокирован."
    )


# ============================================================
# ДОБАВЛЕНИЕ ЦИТАТЫ
# ============================================================

async def addquote_command(
    update,
    context
):

    if not is_admin(
        update.effective_user.id
    ):
        return

    text = update.message.text

    parts = text.split(
        " ",
        1
    )

    if len(parts) < 2:

        await update.message.reply_text(

            "Использование:\n"
            "/addquote Текст цитаты"
        )

        return

    quote = parts[1].strip()

    db.execute(
        """
        INSERT INTO quotes(
            content,
            author,
            created
        )
        VALUES(?,?,?)
        """,
        (
            quote,
            "",
            now()
        )
    )

    db.commit()

    await update.message.reply_text(
        "✅ Цитата добавлена."
    )


# ============================================================
# ДОБАВЛЕНИЕ МЕСТА
# ============================================================

async def addplace_command(
    update,
    context
):

    if not is_admin(
        update.effective_user.id
    ):
        return

    text = update.message.text

    parts = text.split(
        "|",
        2
    )

    if len(parts) != 3:

        await update.message.reply_text(

            "Использование:\n\n"
            "/addplace Место | Подсказка | Ответ"
        )

        return

    name = parts[0].replace(
        "/addplace",
        "",
        1
    ).strip()

    hint = parts[1].strip()
    answer = parts[2].strip()

    db.execute(
        """
        INSERT INTO places(
            name,
            hint,
            answer,
            created
        )
        VALUES(?,?,?,?)
        """,
        (
            name,
            hint,
            answer,
            now()
        )
    )

    db.commit()

    await update.message.reply_text(
        "🕵️ Место добавлено."
    )


# ============================================================
# ОТВЕТ СОВЕТЧИКА
# ============================================================

async def answer_advice_command(
    update,
    context
):

    if not is_admin(
        update.effective_user.id
    ):
        return

    if len(context.args) < 2:

        await update.message.reply_text(

            "Использование:\n"
            "/answer ID текст ответа"
        )

        return

    try:

        advice_id = int(
            context.args[0]
        )

    except ValueError:

        await update.message.reply_text(
            "❌ Неверный ID."
        )

        return

    answer = " ".join(
        context.args[1:]
    )

    row = db.execute(
        """
        SELECT *
        FROM advice
        WHERE id=?
        """,
        (advice_id,)
    ).fetchone()

    if not row:

        await update.message.reply_text(
            "❌ Вопрос не найден."
        )

        return

    db.execute(
        """
        UPDATE advice
        SET answer=?
        WHERE id=?
        """,
        (
            answer,
            advice_id
        )
    )

    db.commit()

    await notify_user(

        row["user_id"],

        "🧠 <b>Ответ советчика</b>\n\n"
        + html.escape(answer)
    )

    await update.message.reply_text(
        "✅ Ответ отправлен."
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

    if not context.args:

        await update.message.reply_text(
            "Использование:\n/broadcast текст"
        )

        return

    text = " ".join(
        context.args
    )

    rows = db.execute(
        "SELECT id FROM users"
    ).fetchall()

    sent = 0

    for row in rows:

        try:

            await application.bot.send_message(

                chat_id=row["id"],

                text=text
            )

            sent += 1

            await asyncio.sleep(
                0.1
            )

        except Exception:
            pass

    await update.message.reply_text(

        f"📢 Рассылка завершена.\n"
        f"Отправлено: {sent}"
    )


# ============================================================
# ПОИСК ПОЛЬЗОВАТЕЛЯ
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
            "Использование:\n/userinfo ID"
        )

        return

    try:

        user_id = int(
            context.args[0]
        )

    except ValueError:

        await update.message.reply_text(
            "❌ Неверный ID."
        )

        return

    user = db.execute(
        """
        SELECT *
        FROM users
        WHERE id=?
        """,
        (user_id,)
    ).fetchone()

    if not user:

        await update.message.reply_text(
            "❌ Пользователь не найден."
        )

        return

    requests_count = db.execute(
        """
        SELECT COUNT(*) AS c
        FROM requests
        WHERE user_id=?
        """,
        (user_id,)
    ).fetchone()["c"]

    await update.message.reply_text(

        "👤 <b>Пользователь</b>\n\n"

        f"ID: <code>{user['id']}</code>\n"
        f"Имя: {html.escape(user['first_name'] or '')}\n"
        f"Username: @{html.escape(user['username'] or 'нет')}\n"
        f"Дата регистрации: {user['joined']}\n"
        f"Обращений: {requests_count}\n"
        f"Заблокирован: "
        f"{'да' if is_banned(user_id) else 'нет'}",

        parse_mode=ParseMode.HTML
    )


# ============================================================
# ПРОВЕРКА КОМАНДЫ /ID
# ============================================================

async def admin_status_command(
    update,
    context
):

    user_id = update.effective_user.id

    await update.message.reply_text(

        "🔐 <b>Статус</b>\n\n"

        f"ID: <code>{user_id}</code>\n"

        f"Владелец: "
        f"{'✅' if is_owner(user_id) else '❌'}\n"

        f"Администратор: "
        f"{'✅' if is_admin(user_id) else '❌'}",

        parse_mode=ParseMode.HTML
    )


# ============================================================
# ОШИБКИ
# ============================================================

async def error_handler(
    update,
    context
):

    log.exception(
        "Ошибка Telegram",
        exc_info=context.error
    )


# ============================================================
# ЗАПУСК
# ============================================================

async def post_init(
    app
):

    global application

    application = app

    init_db()

    await restore_scheduled(
        app
    )

    if app.job_queue:

        app.job_queue.run_repeating(
            check_capsules,
            interval=60,
            first=10
        )

    log.info(
        "%s запущен",
        BOT_NAME
    )


# ============================================================
# MAIN
# ============================================================

def main():

    if not TOKEN or TOKEN == "ВСТАВЬ_СЮДА_СВОЙ_ТОКЕН":

        raise RuntimeError(
            "Не указан TOKEN. "
            "Вставь токен бота в переменную TOKEN."
        )

    init_db()

    global application

    application = (
        Application
        .builder()
        .token(TOKEN)
        .post_init(post_init)
        .build()
    )

    # --------------------------------------------------------
    # ОСНОВНЫЕ КОМАНДЫ
    # --------------------------------------------------------

    application.add_handler(
        CommandHandler(
            "start",
            start
        )
    )

    application.add_handler(
        CommandHandler(
            "help",
            help_command
        )
    )

    application.add_handler(
        CommandHandler(
            "id",
            id_command
        )
    )

    application.add_handler(
        CommandHandler(
            "rules",
            rules_command
        )
    )

    application.add_handler(
        CommandHandler(
            "about",
            about_command
        )
    )

    application.add_handler(
        CommandHandler(
            "cancel",
            cancel
        )
    )

    application.add_handler(
        CommandHandler(
            "skip",
            skip_command
        )

    )

    application.add_handler(
        CommandHandler(
            "my_requests",
            my_requests_command
        )
    )

    # --------------------------------------------------------
    # АДМИНСКИЕ КОМАНДЫ
    # --------------------------------------------------------

    application.add_handler(
        CommandHandler(
            "setadmin",
            setadmin_command
        )
    )

    application.add_handler(
        CommandHandler(
            "deladmin",
            deladmin_command
        )
    )

    application.add_handler(
        CommandHandler(
            "admins",
            admins_command
        )
    )

    application.add_handler(
        CommandHandler(
            "pending",
            pending_command
        )
    )

    application.add_handler(
        CommandHandler(
            "stats",
            stats_command
        )
    )

    application.add_handler(
        CommandHandler(
            "ownerstats",
            ownerstats_command
        )
    )

    application.add_handler(
        CommandHandler(
            "setchannel",
            setchannel_command
        )
    )

    application.add_handler(
        CommandHandler(
            "setadminchat",
            setadminchat_command
        )
    )

    application.add_handler(
        CommandHandler(
            "maintenance",
            maintenance_command
        )
    )

    application.add_handler(
        CommandHandler(
            "ban",
            ban_command
        )
    )

    application.add_handler(
        CommandHandler(
            "unban",
            unban_command
        )
    )

    application.add_handler(
        CommandHandler(
            "addquote",
            addquote_command
        )
    )

    application.add_handler(
        CommandHandler(
            "addplace",
            addplace_command
        )
    )

    application.add_handler(
        CommandHandler(
            "answer",
            answer_advice_command
        )
    )

    application.add_handler(
        CommandHandler(
            "broadcast",
            broadcast_command
        )
    )

    application.add_handler(
        CommandHandler(
            "userinfo",
            userinfo_command
        )
    )

    application.add_handler(
        CommandHandler(
            "admin_status",
            admin_status_command
        )
    )

    # --------------------------------------------------------
    # CALLBACK-КНОПКИ
    # --------------------------------------------------------

    application.add_handler(
        CallbackQueryHandler(
            admin_callbacks,
            pattern=r"^(accept|reject|publish|schedule|priority|profile|reply):"
        )
    )

    application.add_handler(
        CallbackQueryHandler(
            callbacks
        )
    )

    # --------------------------------------------------------
    # ФОТО И ВИДЕО
    # --------------------------------------------------------

    application.add_handler(
        MessageHandler(
            filters.PHOTO | filters.VIDEO,
            handle_media
        )
    )

    # --------------------------------------------------------
    # ТЕКСТ
    # --------------------------------------------------------

    application.add_handler(
        MessageHandler(
            filters.TEXT
            & ~filters.COMMAND,
            process_text_router
        )
    )

    # --------------------------------------------------------
    # ОШИБКИ
    # --------------------------------------------------------

    application.add_error_handler(
        error_handler
    )

    log.info(
        "Бот запускается..."
    )

    application.run_polling(
        allowed_updates=Update.ALL_TYPES
    )


# ============================================================
# РОУТЕР ТЕКСТА
# ============================================================

async def process_text_router(
    update,
    context
):

    # Сначала проверяем действие администратора
    if is_admin(
        update.effective_user.id
    ):

        handled = await process_admin_action(
            update,
            context
        )

        if handled:
            return

    # Затем обычные пользовательские режимы
    await handle_text(
        update,
        context
    )


# ============================================================
# ТОЧКА ВХОДА
# ============================================================

if __name__ == "__main__":

    main()
