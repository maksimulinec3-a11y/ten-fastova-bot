# ============================================================
# ТЕНЬ ФАСТОВА 2.0
# Установка:
# python -m pip install -U "python-telegram-bot[job-queue]"
# Запуск:
# python bot.py
# ============================================================

import os
import sqlite3
import logging
import asyncio
from datetime import datetime, timezone

from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup
)
from telegram.constants import ParseMode
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, ContextTypes, filters
)

# ================= НАСТРОЙКИ =================

TOKEN = "9174878200:AAG8lB7X0wqNQBzC4ORHWr_BRHaAL_9N4nM"
OWNER_ID = 8987344203
CHANNEL = "@antishepotomFastiv"

BOT_NAME = "Тень Фастова 2.0"
DB_FILE = "ten_fastova.db"

# Не вставляй сюда токен, который уже публиковался в чате.
# Старый токен лучше отозвать через @BotFather.

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(message)s",
    level=logging.INFO
)
log = logging.getLogger(__name__)

db = sqlite3.connect(DB_FILE, check_same_thread=False)
db.row_factory = sqlite3.Row
db.execute("PRAGMA journal_mode=WAL")
db.execute("PRAGMA busy_timeout=5000")

# ================= БАЗА ДАННЫХ =================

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
    """)
    db.commit()


def now():
    return datetime.now(timezone.utc).strftime("%d.%m.%Y %H:%M UTC")


def setting(key, default=""):
    row = db.execute(
        "SELECT value FROM settings WHERE key=?", (key,)
    ).fetchone()
    return row["value"] if row else default


def set_setting(key, value):
    db.execute(
        "INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)",
        (key, str(value))
    )
    db.commit()


def is_admin(user_id):
    if user_id == OWNER_ID:
        return True
    return db.execute(
        "SELECT 1 FROM admins WHERE id=?", (user_id,)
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
    UPDATE users SET username=?, first_name=? WHERE id=?
    """, (user.username, user.first_name, user.id))
    db.commit()


def get_request(request_id):
    return db.execute(
        "SELECT * FROM requests WHERE id=?", (request_id,)
    ).fetchone()


# ================= КЛАВИАТУРЫ =================

def main_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✉️ Отправить обращение", callback_data="new"),
        ],
        [
            InlineKeyboardButton("📂 Мои обращения", callback_data="mine"),
            InlineKeyboardButton("🔎 Поиск", callback_data="search"),
        ],
        [
            InlineKeyboardButton("📢 История публикаций", callback_data="history"),
        ],
        [
            InlineKeyboardButton("⭐ Оценить бота", callback_data="rate"),
            InlineKeyboardButton("⚙️ Настройки", callback_data="settings"),
        ],
        [
            InlineKeyboardButton("ℹ️ Помощь", callback_data="help"),
        ]
    ])


def back_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⬅️ В меню", callback_data="home")]
    ])


def categories_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📰 Новости", callback_data="cat:Новости"),
            InlineKeyboardButton("⚠️ Жалобы", callback_data="cat:Жалобы"),
        ],
        [
            InlineKeyboardButton("❓ Вопросы", callback_data="cat:Вопросы"),
            InlineKeyboardButton("💡 Предложения", callback_data="cat:Предложения"),
        ],
        [InlineKeyboardButton("⬅️ Назад", callback_data="home")]
    ])


def admin_keyboard(request_id):
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ Принять", callback_data=f"accept:{request_id}"),
            InlineKeyboardButton("❌ Отклонить", callback_data=f"reject:{request_id}"),
        ],
        [
            InlineKeyboardButton("⭐ Приоритет", callback_data=f"priority:{request_id}"),
            InlineKeyboardButton("👤 Профиль", callback_data=f"profile:{request_id}"),
        ],
        [
            InlineKeyboardButton("💬 Ответить", callback_data=f"reply:{request_id}"),
        ]
    ])


# ================= СТАРТ И КОМАНДЫ =================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    save_user(user)

    if setting("maintenance") == "1" and not is_admin(user.id):
        await update.message.reply_text(
            "🛠 Сейчас бот находится на техническом обслуживании."
        )
        return

    await update.message.reply_text(
        f"🌑 <b>{BOT_NAME}</b>\n\n"
        "Добро пожаловать!\n"
        "Здесь ты можешь отправить анонимное обращение "
        "для публикации в нашем канале.\n\n"
        "Выбери нужный раздел ниже:",
        parse_mode=ParseMode.HTML,
        reply_markup=main_keyboard()
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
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


async def id_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        f"Твой Telegram ID: <code>{update.effective_user.id}</code>",
        parse_mode=ParseMode.HTML
    )


async def rules_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📜 <b>Правила</b>\n\n"
        "1. Не отправляй спам.\n"
        "2. Не оскорбляй других людей.\n"
        "3. Не отправляй незаконный или опасный контент.\n"
        "4. Не публикуй чужие личные данные.\n"
        "5. Администрация может отклонить обращение.",
        parse_mode=ParseMode.HTML
    )


async def about_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        f"🌑 <b>{BOT_NAME}</b>\n"
        "Бот для анонимных обращений и публикаций.\n"
        "Канал: " + CHANNEL,
        parse_mode=ParseMode.HTML
    )


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text(
        "Действие отменено.", reply_markup=main_keyboard()
    )


async def my_requests_command(update, context):
    await show_my_requests(update.effective_user.id, update.message)


# ================= ПОЛЬЗОВАТЕЛЬСКОЕ МЕНЮ =================

async def show_my_requests(user_id, message):
    rows = db.execute(
        "SELECT * FROM requests WHERE user_id=? ORDER BY id DESC LIMIT 15",
        (user_id,)
    ).fetchall()

    if not rows:
        await message.reply_text("У тебя пока нет обращений.")
        return

    text = "📂 <b>Твои обращения</b>\n\n"
    for r in rows:
        status = {
            "pending": "🕓 На проверке",
            "accepted": "✅ Принято",
            "rejected": "❌ Отклонено",
            "published": "📢 Опубликовано",
            "deleted": "🗑 Удалено"
        }.get(r["status"], r["status"])

        text += (
            f"#{r['id']} · {r['category']}\n"
            f"{status}\n"
            f"{r['created']}\n\n"
        )

    await message.reply_text(text, parse_mode=ParseMode.HTML)


async def callbacks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    data = q.data
    user_id = q.from_user.id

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
            f"Категория: <b>{category}</b>\n\n"
            "Теперь отправь текст, фотографию или видео.\n"
            "Для отмены используй /cancel.",
            parse_mode=ParseMode.HTML
        )

    elif data == "mine":
        await show_my_requests(user_id, q.message)

    elif data == "search":
        context.user_data["mode"] = "search"
        await q.edit_message_text(
            "🔎 Отправь слово или часть текста для поиска своих обращений."
        )

    elif data == "history":
        rows = db.execute(
            "SELECT * FROM requests WHERE status='published' "
            "ORDER BY id DESC LIMIT 10"
        ).fetchall()

        if not rows:
            text = "Пока нет опубликованных обращений."
        else:
            text = "📢 <b>Последние публикации</b>\n\n"
            for r in rows:
                text += f"#{r['id']} · {r['category']} · {r['published']}\n"

        await q.edit_message_text(
            text, parse_mode=ParseMode.HTML, reply_markup=back_keyboard()
        )

    elif data == "rate":
        context.user_data["mode"] = "rating"
        await q.edit_message_text(
            "⭐ Оцени бота числом от 1 до 5."
        )

    elif data == "settings":
        enabled = db.execute(
            "SELECT notifications FROM users WHERE id=?", (user_id,)
        ).fetchone()
        value = enabled["notifications"] if enabled else 1
        button = "🔕 Отключить уведомления" if value else "🔔 Включить уведомления"
        await q.edit_message_text(
            "⚙️ <b>Настройки уведомлений</b>",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton(button, callback_data="toggle_notifications")],
                [InlineKeyboardButton("⬅️ Назад", callback_data="home")]
            ])
        )

    elif data == "toggle_notifications":
        row = db.execute(
            "SELECT notifications FROM users WHERE id=?", (user_id,)
        ).fetchone()
        new_value = 0 if row and row["notifications"] else 1
        db.execute(
            "UPDATE users SET notifications=? WHERE id=?",
            (new_value, user_id)
        )
        db.commit()
        await q.edit_message_text(
            "🔔 Уведомления включены." if new_value
            else "🔕 Уведомления отключены.",
            reply_markup=back_keyboard()
        )

    # -------- ДЕЙСТВИЯ АДМИНИСТРАТОРОВ --------

    elif data.startswith(("accept:", "reject:", "priority:", "profile:", "reply:")):
        if not is_admin(user_id):
            await q.answer("Недостаточно прав.", show_alert=True)
            return

        action, raw_id = data.split(":")
        request_id = int(raw_id)
        r = get_request(request_id)

        if not r:
            await q.answer("Обращение не найдено.", show_alert=True)
            return

        if action == "accept":
            if r["status"] != "pending":
                await q.answer("Это обращение уже обработано.", show_alert=True)
                return

            db.execute(
                "UPDATE requests SET status='accepted',admin_id=? WHERE id=?",
                (user_id, request_id)
            )
            db.commit()
            log_action(user_id, "Принял обращение", request_id)

            await notify_user(
                r["user_id"], f"✅ Твоё обращение #{request_id} принято."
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
                await q.answer("Обращение уже обработано.", show_alert=True)
                return
            context.user_data["admin_action"] = ("reject", request_id)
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
            log_action(user_id, "Изменил приоритет", request_id)
            await q.answer(
                "Приоритет снят." if not new_priority else "Приоритет установлен."
            )

        elif action == "profile":
            user = db.execute(
                "SELECT * FROM users WHERE id=?", (r["user_id"],)
            ).fetchone()
            if user:
                await q.message.reply_text(
                    f"👤 Пользователь\n"
                    f"ID: {user['id']}\n"
                    f"Имя: {user['first_name']}\n"
                    f"Username: @{user['username'] or 'нет'}\n"
                    f"Первый запуск: {user['joined']}"
                )

        elif action == "reply":
            context.user_data["admin_action"] = ("reply", request_id)
            await q.message.reply_text(
                f"Напиши личный ответ автору обращения #{request_id}."
            )

    elif data.startswith("publish:"):
        if not is_admin(user_id):
            return
        request_id = int(data.split(":")[1])
        await publish_request(request_id, q.message, context, user_id)

    elif data.startswith("schedule:"):
        if not is_admin(user_id):
            return
        request_id = int(data.split(":")[1])
        r = get_request(request_id)
        if not r or r["status"] not in ("accepted", "pending"):
            await q.answer("Нельзя запланировать эту публикацию.", show_alert=True)
            return
        context.job_queue.run_once(
            scheduled_publish, 60, data=request_id
        )
        await q.edit_message_text(
            f"⏱ Публикация обращения #{request_id} запланирована через минуту."
        )
        log_action(user_id, "Запланировал публикацию", request_id)

    elif data.startswith("edit:"):
        request_id = int(data.split(":")[1])
        r = get_request(request_id)
        if not r or r["user_id"] != user_id or r["status"] != "pending":
            await q.answer("Редактирование недоступно.", show_alert=True)
            return
        context.user_data["mode"] = "edit"
        context.user_data["edit_id"] = request_id
        await q.message.reply_text("Отправь новый текст обращения.")

    elif data.startswith("delete:"):
        request_id = int(data.split(":")[1])
        r = get_request(request_id)
        if not r or r["user_id"] != user_id or r["status"] != "pending":
            await q.answer("Удаление недоступно.", show_alert=True)
            return
        db.execute(
            "UPDATE requests SET status='deleted' WHERE id=?", (request_id,)
        )
        db.commit()
        await q.edit_message_text(f"🗑 Обращение #{request_id} удалено.")

    elif data.startswith("rating:"):
        value = int(data.split(":")[1])
        db.execute(
            "INSERT INTO ratings(user_id,rating,created) VALUES(?,?,?)",
            (user_id, value, now())
        )
        db.commit()
        context.user_data["mode"] = "review"
        await q.edit_message_text("Спасибо! Можешь написать отзыв или отправить /cancel.")


# ================= УВЕДОМЛЕНИЯ =================

async def notify_user(user_id, text):
    row = db.execute(
        "SELECT notifications FROM users WHERE id=?", (user_id,)
    ).fetchone()
    if row and row["notifications"]:
        try:
            await application.bot.send_message(user_id, text)
        except Exception:
            log.warning("Не удалось уведомить пользователя %s", user_id)


# ================= ПРИЁМ ОБРАЩЕНИЙ =================

async def receive_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    user = update.effective_user

    if not message or not user or update.effective_chat.type != "private":
        return

    save_user(user)

    if is_admin(user.id) and context.user_data.get("admin_action"):
        action, request_id = context.user_data.pop("admin_action")
        r = get_request(request_id)

        if not r:
            await message.reply_text("Обращение не найдено.")
            return

        if action == "reject":
            reason = message.text or "Причина не указана."
            db.execute(
                "UPDATE requests SET status='rejected',rejection_reason=?,admin_id=? "
                "WHERE id=?",
                (reason, user.id, request_id)
            )
            db.commit()
            log_action(user.id, "Отклонил обращение", request_id)
            await notify_user(
                r["user_id"],
                f"❌ Обращение #{request_id} отклонено.\nПричина: {reason}"
            )
            await message.reply_text("Обращение отклонено.")

        elif action == "reply":
            answer = message.text or message.caption or ""
            db.execute(
                "INSERT INTO admin_replies(user_id,admin_id,message,created) "
                "VALUES(?,?,?,?)",
                (r["user_id"], user.id, answer, now())
            )
            db.commit()
            try:
                await context.bot.send_message(
                    r["user_id"],
                    f"💬 Ответ администрации на обращение #{request_id}:\n\n{answer}"
                )
                await message.reply_text("Ответ отправлен.")
            except Exception:
                await message.reply_text("Не удалось отправить ответ.")
        return

    mode = context.user_data.get("mode")

    if mode == "category":
        await message.reply_text(
            "Сначала выбери категорию в меню.", reply_markup=categories_keyboard()
        )
        return

    if mode == "search":
        query = (message.text or "").strip()
        rows = db.execute(
            "SELECT * FROM requests WHERE user_id=? AND content LIKE ? "
            "ORDER BY id DESC LIMIT 10",
            (user.id, f"%{query}%")
        ).fetchall()
        context.user_data.pop("mode", None)
        if not rows:
            await message.reply_text("Ничего не найдено.")
        else:
            text = "🔎 <b>Результаты поиска</b>\n\n"
            for r in rows:
                text += f"#{r['id']} · {r['category']} · {r['status']}\n"
            await message.reply_text(text, parse_mode=ParseMode.HTML)
        return

    if mode == "rating":
        value = (message.text or "").strip()
        if not value.isdigit() or not 1 <= int(value) <= 5:
            await message.reply_text("Отправь число от 1 до 5.")
            return
        db.execute(
            "INSERT INTO ratings(user_id,rating,created) VALUES(?,?,?)",
            (user.id, int(value), now())
        )
        db.commit()
        context.user_data["mode"] = "review"
        await message.reply_text("Спасибо! Можешь оставить отзыв или написать /cancel.")
        return

    if mode == "review":
        review = message.text or message.caption or ""
        db.execute(
            "INSERT INTO ratings(user_id,rating,review,created) "
            "VALUES(?,0,?,?)",
            (user.id, review, now())
        )
        db.commit()
        context.user_data.clear()
        await message.reply_text("⭐ Спасибо за отзыв!")
        return

    if mode == "edit":
        request_id = context.user_data.get("edit_id")
        r = get_request(request_id)
        if not r or r["user_id"] != user.id or r["status"] != "pending":
            context.user_data.clear()
            await message.reply_text("Это обращение уже нельзя изменить.")
            return

        if not message.text:
            await message.reply_text("Для редактирования отправь текст.")
            return

        db.execute(
            "UPDATE requests SET content=?,media_type=NULL,file_id=NULL WHERE id=?",
            (message.text[:3500], request_id)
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
        await message.reply_text("Сначала выбери категорию.", reply_markup=categories_keyboard())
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
        await message.reply_text("Можно отправить текст, фото или видео.")
        return

    if len(content) > 3500:
        await message.reply_text("Слишком длинное обращение. Максимум 3500 символов.")
        return

    cur = db.execute("""
    INSERT INTO requests(user_id,category,content,media_type,file_id,created)
    VALUES(?,?,?,?,?,?)
    """, (user.id, category, content, media_type, file_id, now()))
    request_id = cur.lastrowid
    db.commit()

    context.user_data.clear()

    await message.reply_text(
        f"✅ Обращение #{request_id} отправлено на проверку.\n"
        "Посмотреть статус можно в разделе «Мои обращения».",
        reply_markup=main_keyboard()
    )

    await send_admin_request(request_id, context)


async def send_admin_request(request_id, context):
    admin_chat = setting("admin_chat")
    if not admin_chat:
        return

    r = get_request(request_id)
    if not r:
        return

    text = (
        f"📩 <b>Новое обращение #{request_id}</b>\n\n"
        f"Категория: {r['category']}\n"
        f"Дата: {r['created']}\n"
        f"Автор ID: <code>{r['user_id']}</code>\n"
        f"Приоритет: {'⭐ Да' if r['priority'] else 'Нет'}\n\n"
        f"{r['content'] or '[Медиа без текста]'}"
    )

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


# ================= ПУБЛИКАЦИЯ =================

async def publish_request(request_id, message, context, admin_id):
    r = get_request(request_id)
    if not r or r["status"] == "published":
        await message.reply_text("Обращение уже опубликовано или не найдено.")
        return

    if r["status"] not in ("accepted", "pending"):
        await message.reply_text("Это обращение нельзя опубликовать.")
        return

    text = (
        f"🌑 <b>Тень Фастова</b>\n\n"
        f"{r['content'] or ''}\n\n"
        f"📁 {r['category']}"
    )

    try:
        if r["media_type"] == "photo":
            await context.bot.send_photo(
                CHANNEL, r["file_id"], caption=text, parse_mode=ParseMode.HTML
            )
        elif r["media_type"] == "video":
            await context.bot.send_video(
                CHANNEL, r["file_id"], caption=text, parse_mode=ParseMode.HTML
            )
        else:
            await context.bot.send_message(
                CHANNEL, text, parse_mode=ParseMode.HTML
            )

        db.execute(
            "UPDATE requests SET status='published',published=?,admin_id=? WHERE id=?",
            (now(), admin_id, request_id)
        )
        db.commit()
        log_action(admin_id, "Опубликовал обращение", request_id)

        await message.reply_text(f"📢 Обращение #{request_id} опубликовано.")
        await notify_user(
            r["user_id"], f"📢 Твоё обращение #{request_id} опубликовано!"
        )

    except Exception as e:
        log.exception("Ошибка публикации")
        await message.reply_text(
            "Не удалось опубликовать. Проверь, что бот является администратором канала."
        )


async def scheduled_publish(context: ContextTypes.DEFAULT_TYPE):
    request_id = context.job.data
    r = get_request(request_id)
    if not r or r["status"] not in ("accepted", "pending"):
        return

    try:
        if r["media_type"] == "photo":
            await context.bot.send_photo(
                CHANNEL, r["file_id"],
                caption=f"🌑 <b>Тень Фастова</b>\n\n{r['content']}\n\n📁 {r['category']}",
                parse_mode=ParseMode.HTML
            )
        elif r["media_type"] == "video":
            await context.bot.send_video(
                CHANNEL, r["file_id"],
                caption=f"🌑 <b>Тень Фастова</b>\n\n{r['content']}\n\n📁 {r['category']}",
                parse_mode=ParseMode.HTML
            )
        else:
            await context.bot.send_message(
                CHANNEL,
                f"🌑 <b>Тень Фастова</b>\n\n{r['content']}\n\n📁 {r['category']}",
                parse_mode=ParseMode.HTML
            )

        db.execute(
            "UPDATE requests SET status='published',published=? WHERE id=?",
            (now(), request_id)
        )
        db.commit()
        await notify_user(r["user_id"], f"📢 Обращение #{request_id} опубликовано!")
    except Exception:
        log.exception("Ошибка отложенной публикации")


# ================= АДМИНСКИЕ КОМАНДЫ =================

async def setadmin(update, context):
    if update.effective_user.id != OWNER_ID:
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
        f"Канал: {CHANNEL}\n"
        f"Админская группа: {setting('admin_chat', 'не подключена')}\n"
        f"Обслуживание: {'включено' if setting('maintenance') == '1' else 'выключено'}"
    )


async def pending(update, context):
    if not is_admin(update.effective_user.id):
        return
    rows = db.execute(
        "SELECT * FROM requests WHERE status='pending' "
        "ORDER BY priority DESC,id ASC LIMIT 20"
    ).fetchall()

    if not rows:
        await update.message.reply_text("Новых обращений нет.")
        return

    for r in rows:
        text = (
            f"📩 <b>Обращение #{r['id']}</b>\n"
            f"Категория: {r['category']}\n"
            f"Автор ID: <code>{r['user_id']}</code>\n"
            f"Приоритет: {'⭐' if r['priority'] else 'обычный'}\n\n"
            f"{r['content'] or '[Медиа]'}"
        )
        await update.message.reply_text(
            text, parse_mode=ParseMode.HTML,
            reply_markup=admin_keyboard(r["id"])
        )


async def stats(update, context):
    if not is_admin(update.effective_user.id):
        return

    users = db.execute("SELECT COUNT(*) n FROM users").fetchone()["n"]
    total = db.execute("SELECT COUNT(*) n FROM requests").fetchone()["n"]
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
        await update.message.reply_text("Использование: /userinfo ID")
        return

    uid = int(context.args[0])
    user = db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if not user:
        await update.message.reply_text("Пользователь не найден.")
        return

    count = db.execute(
        "SELECT COUNT(*) n FROM requests WHERE user_id=?", (uid,)
    ).fetchone()["n"]

    await update.message.reply_text(
        f"👤 Пользователь\n"
        f"ID: {uid}\n"
        f"Имя: {user['first_name']}\n"
        f"Username: @{user['username'] or 'нет'}\n"
        f"Первый запуск: {user['joined']}\n"
        f"Обращений: {count}"
    )


async def ownerstats(update, context):
    if update.effective_user.id != OWNER_ID:
        return
    await stats(update, context)


async def maintenance(update, context):
    if update.effective_user.id != OWNER_ID:
        return
    if not context.args or context.args[0] not in ("on", "off"):
        await update.message.reply_text(
            "Использование: /maintenance on или /maintenance off"
        )
        return

    value = "1" if context.args[0] == "on" else "0"
    set_setting("maintenance", value)
    await update.message.reply_text(
        "🛠 Обслуживание включено." if value == "1"
        else "✅ Обслуживание выключено."
    )


async def setchannel(update, context):
    if update.effective_user.id != OWNER_ID:
        return
    if not context.args:
        await update.message.reply_text("Использование: /setchannel @channel")
        return
    channel = context.args[0]
    set_setting("channel", channel)
    global CHANNEL
    CHANNEL = channel
    await update.message.reply_text(f"Канал изменён: {CHANNEL}")


async def search_users(update, context):
    if not is_admin(update.effective_user.id):
        return
    if not context.args:
        await update.message.reply_text("Использование: /searchuser имя или ID")
        return
    query = " ".join(context.args)
    rows = db.execute(
        "SELECT * FROM users WHERE first_name LIKE ? OR username LIKE ? OR CAST(id AS TEXT)=? LIMIT 15",
        (f"%{query}%", f"%{query}%", query)
    ).fetchall()

    if not rows:
        await update.message.reply_text("Пользователи не найдены.")
        return

    text = "🔎 <b>Пользователи</b>\n\n"
    for u in rows:
        text += f"{u['first_name']} · @{u['username'] or 'нет'} · <code>{u['id']}</code>\n"
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)


async def broadcast(update, context):
    if update.effective_user.id != OWNER_ID:
        return
    text = " ".join(context.args)
    if not text:
        await update.message.reply_text("Использование: /broadcast текст объявления")
        return

    users = db.execute(
        "SELECT id FROM users WHERE notifications=1"
    ).fetchall()

    sent = 0
    failed = 0
    for row in users:
        try:
            await context.bot.send_message(row["id"], f"📢 <b>Объявление</b>\n\n{text}",
                                           parse_mode=ParseMode.HTML)
            sent += 1
            await asyncio.sleep(0.05)
        except Exception:
            failed += 1

    await update.message.reply_text(
        f"Рассылка завершена.\nОтправлено: {sent}\nНе доставлено: {failed}"
    )


async def backup(update, context):
    if update.effective_user.id != OWNER_ID:
        return
    db.commit()
    backup_name = f"backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db"
    target = sqlite3.connect(backup_name)
    db.backup(target)
    target.close()
    try:
        with open(backup_name, "rb") as file:
            await update.message.reply_document(file, filename=backup_name)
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
        await update.message.reply_text("Журнал пока пуст.")
        return

    text = "📋 <b>Последние действия администрации</b>\n\n"
    for r in rows:
        text += (
            f"Админ: {r['admin_id']} · {r['action']} · "
            f"Обращение: {r['request_id']} · {r['created']}\n"
        )
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)


# ================= ОШИБКИ И ЗАПУСК =================

async def error_handler(update, context):
    log.exception("Ошибка при обработке обновления:", exc_info=context.error)


def main():
    init_db()

    global CHANNEL
    CHANNEL = setting("channel", CHANNEL)

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("id", id_command))
    app.add_handler(CommandHandler("rules", rules_command))
    app.add_handler(CommandHandler("about", about_command))
    app.add_handler(CommandHandler("cancel", cancel))
    app.add_handler(CommandHandler("my_requests", my_requests_command))

    app.add_handler(CommandHandler("setadmin", setadmin))
    app.add_handler(CommandHandler("admin_status", admin_status))
    app.add_handler(CommandHandler("stats", stats))
    app.add_handler(CommandHandler("pending", pending))
    app.add_handler(CommandHandler("userinfo", userinfo))
    app.add_handler(CommandHandler("ownerstats", ownerstats))
    app.add_handler(CommandHandler("maintenance", maintenance))
    app.add_handler(CommandHandler("setchannel", setchannel))
    app.add_handler(CommandHandler("searchuser", search_users))
    app.add_handler(CommandHandler("broadcast", broadcast))
    app.add_handler(CommandHandler("backup", backup))
    app.add_handler(CommandHandler("logs", admin_logs))

    app.add_handler(CallbackQueryHandler(callbacks))
    app.add_handler(MessageHandler(
        filters.ChatType.PRIVATE & ~filters.COMMAND,
        receive_message
    ))

    app.add_error_handler(error_handler)

    print(f"{BOT_NAME} запущен.")
    app.run_polling()


if __name__ == "__main__":
    main()
