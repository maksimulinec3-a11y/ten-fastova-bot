# ============================================================
# ТЕНЬ ФАСТОВА 3.0
# Полная переработанная версия
# ЧАСТЬ 1 — ОСНОВА ПРОЕКТА И БАЗА ДАННЫХ
# ============================================================

import os
import re
import html
import csv
import io
import json
import time
import math
import asyncio
import logging
import sqlite3
import random
import secrets
import traceback

from pathlib import Path
from datetime import datetime, timezone, timedelta
from contextlib import contextmanager
from typing import Optional, Any

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaPhoto,
    InputMediaVideo,
)

from telegram.constants import ParseMode

from telegram.error import (
    TelegramError,
    Forbidden,
    BadRequest,
    RetryAfter,
)

from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)


# ============================================================
# 1. ОСНОВНЫЕ НАСТРОЙКИ
# ============================================================

BOT_NAME = "Тень Фастова 3.0"

TOKEN = "9174878200:AAHRDSHmy8bUG96YaR0-hUl8pBWjyKrixDE"

OWNER_ID = 8987344203

DEFAULT_CHANNEL = "@antishepotomFastiv"

DB_FILE = "ten_fastova.db"
DB_PATH = DB_FILE  # Совместимость со старыми настройками.

TIMEZONE = timezone.utc

MAX_MESSAGE_LENGTH = 3000

MAX_MEDIA_SIZE_MB = 20

MAX_SEARCH_RESULTS = 20

REQUESTS_PER_PAGE = 8

ADMIN_REQUESTS_PER_PAGE = 10

WARNING_LIMIT = 3

WARNING_RESTRICTION_HOURS = 24

DEFAULT_LANGUAGE = "ru"

SUPPORTED_LANGUAGES = (
    "ru",
    "uk",
    "pl",
    "be",
    "en",
)

# Включать подробный журнал только при отладке.
DEBUG_MODE = False

# Ограничение на частоту отправки новых обращений.
REQUEST_COOLDOWN_SECONDS = 15

# Ограничение на частоту команд.
COMMAND_COOLDOWN_SECONDS = 2

# Публичный канал можно изменить командой владельца.
# Значение по умолчанию хранится в настройках БД.


# ============================================================
# 2. ЛОГИРОВАНИЕ
# ============================================================

LOG_FORMAT = (
    "%(asctime)s | "
    "%(levelname)s | "
    "%(name)s | "
    "%(message)s"
)

logging.basicConfig(
    level=(
        logging.DEBUG
        if DEBUG_MODE
        else logging.INFO
    ),
    format=LOG_FORMAT,
)

log = logging.getLogger("ten_fastova")


# ============================================================
# 3. ГЛОБАЛЬНЫЕ ПЕРЕМЕННЫЕ
# ============================================================

application: Optional[Application] = None

BOT_STARTED_AT = None

SHUTDOWN_EVENT = asyncio.Event()

USER_LOCKS = {}

USER_LAST_ACTION = {}

DATABASE_LOCK = asyncio.Lock()


# ============================================================
# 4. ПРОВЕРКА КОНФИГУРАЦИИ
# ============================================================

def validate_config():
    """
    Проверяет обязательные параметры запуска.
    """

    errors = []

    if not TOKEN:
        errors.append(
            "Не указан токен Telegram."
        )

    if TOKEN == "ВСТАВЬ_НОВЫЙ_ТОКЕН_СЮДА":
        errors.append(
            "Вставь новый токен в переменную TOKEN."
        )

    if not isinstance(OWNER_ID, int):
        errors.append(
            "OWNER_ID должен быть целым числом."
        )

    if OWNER_ID <= 0:
        errors.append(
            "OWNER_ID указан неправильно."
        )

    if not DB_FILE:
        errors.append(
            "Не указано имя файла базы данных."
        )

    if errors:
        for error in errors:
            log.error(error)

        return False

    return True


# ============================================================
# 5. ВРЕМЯ И ДАТЫ
# ============================================================

def utc_now():
    """
    Возвращает текущее время в UTC.
    """

    return datetime.now(
        timezone.utc
    )


def utc_iso(value=None):
    """
    Преобразует время в ISO-формат.
    """

    if value is None:
        value = utc_now()

    if value.tzinfo is None:
        value = value.replace(
            tzinfo=timezone.utc
        )

    return value.astimezone(
        timezone.utc
    ).isoformat(
        timespec="seconds"
    )


def parse_datetime(value):
    """
    Безопасно разбирает дату из базы.
    """

    if not value:
        return None

    try:
        result = datetime.fromisoformat(
            str(value)
        )

        if result.tzinfo is None:
            result = result.replace(
                tzinfo=timezone.utc
            )

        return result.astimezone(
            timezone.utc
        )

    except (
        ValueError,
        TypeError,
        OverflowError,
    ):
        return None


def format_datetime(value):
    """
    Форматирует дату для отображения.
    """

    parsed = parse_datetime(value)

    if parsed is None:
        return "Неизвестно"

    return parsed.strftime(
        "%d.%m.%Y %H:%M UTC"
    )


def date_after_hours(hours):
    """
    Возвращает ISO-дату через указанное число часов.
    """

    return utc_iso(
        utc_now() + timedelta(
            hours=hours
        )
    )


def date_after_minutes(minutes):
    """
    Возвращает ISO-дату через указанное число минут.
    """

    return utc_iso(
        utc_now() + timedelta(
            minutes=minutes
        )
    )


# ============================================================
# 6. ПОДКЛЮЧЕНИЕ К SQLITE
# ============================================================

def get_db_connection():
    """
    Создаёт отдельное соединение SQLite.

    Отдельные соединения помогают избежать проблем,
    когда несколько обработчиков работают одновременно.
    """

    connection = sqlite3.connect(
        DB_FILE,
        timeout=30,
        isolation_level=None,
    )

    connection.row_factory = sqlite3.Row

    connection.execute(
        "PRAGMA foreign_keys = ON"
    )

    connection.execute(
        "PRAGMA busy_timeout = 30000"
    )

    connection.execute(
        "PRAGMA journal_mode = WAL"
    )

    connection.execute(
        "PRAGMA synchronous = NORMAL"
    )

    return connection


@contextmanager
def db_connection():
    """
    Контекстный менеджер для работы с базой.
    """

    connection = get_db_connection()

    try:
        yield connection

    finally:
        connection.close()


@contextmanager
def db_transaction():
    """
    Транзакция с автоматическим откатом при ошибке.
    """

    connection = get_db_connection()

    try:
        connection.execute(
            "BEGIN IMMEDIATE"
        )

        yield connection

        connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


def db_execute(
    query,
    parameters=(),
):
    """
    Выполняет запрос без возврата результата.
    """

    with db_connection() as connection:
        cursor = connection.execute(
            query,
            parameters,
        )

        return cursor.rowcount


def db_fetchone(
    query,
    parameters=(),
):
    """
    Получает одну запись.
    """

    with db_connection() as connection:
        return connection.execute(
            query,
            parameters,
        ).fetchone()


def db_fetchall(
    query,
    parameters=(),
):
    """
    Получает список записей.
    """

    with db_connection() as connection:
        return connection.execute(
            query,
            parameters,
        ).fetchall()


def db_insert(
    query,
    parameters=(),
):
    """
    Добавляет запись и возвращает её ID.
    """

    with db_connection() as connection:
        cursor = connection.execute(
            query,
            parameters,
        )

        return cursor.lastrowid


# ============================================================
# 7. ПРОВЕРКА И МИГРАЦИИ СХЕМЫ
# ============================================================

def table_exists(
    connection,
    table_name,
):
    """
    Проверяет существование таблицы.
    """

    row = connection.execute(
        """
        SELECT 1
        FROM sqlite_master
        WHERE type = 'table'
          AND name = ?
        """,
        (table_name,),
    ).fetchone()

    return row is not None


def get_table_columns(
    connection,
    table_name,
):
    """
    Возвращает названия колонок таблицы.
    """

    if not table_exists(
        connection,
        table_name,
    ):
        return set()

    rows = connection.execute(
        f'PRAGMA table_info("{table_name}")'
    ).fetchall()

    return {
        row["name"]
        for row in rows
    }


def ensure_column(
    connection,
    table_name,
    column_name,
    column_definition,
):
    """
    Добавляет колонку, если её ещё нет.
    """

    columns = get_table_columns(
        connection,
        table_name,
    )

    if column_name in columns:
        return False

    connection.execute(
        f'ALTER TABLE "{table_name}" '
        f'ADD COLUMN "{column_name}" '
        f'{column_definition}'
    )

    log.info(
        "Добавлена колонка %s.%s",
        table_name,
        column_name,
    )

    return True


def ensure_index(
    connection,
    index_name,
    table_name,
    columns,
    unique=False,
):
    """
    Создаёт индекс, если он отсутствует.
    """

    unique_sql = (
        "UNIQUE "
        if unique
        else ""
    )

    columns_sql = ", ".join(
        f'"{column}"'
        for column in columns
    )

    connection.execute(
        f"""
        CREATE {unique_sql}INDEX IF NOT EXISTS
        "{index_name}"
        ON "{table_name}" ({columns_sql})
        """
    )


# ============================================================
# 8. СОЗДАНИЕ ОСНОВНЫХ ТАБЛИЦ
# ============================================================

def create_core_tables(connection):

    connection.executescript(
        """

        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY,

            username TEXT,

            first_name TEXT,

            joined TEXT NOT NULL,

            last_seen TEXT,

            language TEXT DEFAULT 'ru',

            notifications INTEGER DEFAULT 1,

            discussion_notifications INTEGER DEFAULT 1,

            is_banned INTEGER DEFAULT 0,

            total_requests INTEGER DEFAULT 0,

            total_published INTEGER DEFAULT 0,

            total_rejected INTEGER DEFAULT 0,

            last_request_at TEXT,

            profile_private INTEGER DEFAULT 0
        );


        CREATE TABLE IF NOT EXISTS admins (
            id INTEGER PRIMARY KEY,

            added_by INTEGER,

            added_at TEXT NOT NULL,

            role TEXT DEFAULT 'admin',

            active INTEGER DEFAULT 1
        );


        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,

            value TEXT
        );


        CREATE TABLE IF NOT EXISTS requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            user_id INTEGER NOT NULL,

            category TEXT NOT NULL,

            content TEXT,

            media_type TEXT,

            file_id TEXT,

            file_unique_id TEXT,

            status TEXT DEFAULT 'pending',

            priority INTEGER DEFAULT 0,

            created TEXT NOT NULL,

            updated TEXT,

            published_at TEXT,

            moderator_id INTEGER,

            moderated_at TEXT,

            rejection_reason TEXT,

            channel_message_id INTEGER,

            channel_chat_id INTEGER,

            scheduled_at TEXT,

            deleted_at TEXT,

            deleted_by INTEGER,

            edit_version INTEGER DEFAULT 0,

            is_anonymous INTEGER DEFAULT 1,

            views INTEGER DEFAULT 0,

            likes INTEGER DEFAULT 0,

            dislikes INTEGER DEFAULT 0,

            FOREIGN KEY(user_id)
                REFERENCES users(id)
        );


        CREATE TABLE IF NOT EXISTS logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            admin_id INTEGER,

            action TEXT NOT NULL,

            details TEXT,

            request_id INTEGER,

            target_user_id INTEGER,

            created TEXT NOT NULL
        );


        CREATE TABLE IF NOT EXISTS bans (
            user_id INTEGER PRIMARY KEY,

            reason TEXT,

            admin_id INTEGER,

            created TEXT NOT NULL,

            expires_at TEXT
        );


        CREATE TABLE IF NOT EXISTS warnings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            user_id INTEGER NOT NULL,

            admin_id INTEGER NOT NULL,

            reason TEXT NOT NULL,

            warning_number INTEGER NOT NULL,

            created TEXT NOT NULL,

            active INTEGER DEFAULT 1
        );


        CREATE TABLE IF NOT EXISTS restrictions (
            user_id INTEGER PRIMARY KEY,

            restricted_until TEXT NOT NULL,

            reason TEXT,

            created TEXT NOT NULL,

            admin_id INTEGER,

            active INTEGER DEFAULT 1
        );


        CREATE TABLE IF NOT EXISTS scheduled (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            request_id INTEGER NOT NULL UNIQUE,

            publish_at TEXT NOT NULL,

            created_by INTEGER,

            created TEXT NOT NULL,

            status TEXT DEFAULT 'waiting'
        );


        CREATE TABLE IF NOT EXISTS admin_replies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            user_id INTEGER NOT NULL,

            admin_id INTEGER NOT NULL,

            request_id INTEGER,

            message TEXT NOT NULL,

            created TEXT NOT NULL,

            delivered INTEGER DEFAULT 0
        );


        CREATE TABLE IF NOT EXISTS saved_posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            user_id INTEGER NOT NULL,

            request_id INTEGER NOT NULL,

            created TEXT NOT NULL,

            UNIQUE(user_id, request_id)
        );


        CREATE TABLE IF NOT EXISTS discussions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            request_id INTEGER,

            user_id INTEGER NOT NULL,

            content TEXT NOT NULL,

            status TEXT DEFAULT 'pending',

            created TEXT NOT NULL,

            moderator_id INTEGER,

            moderated_at TEXT
        );


        CREATE TABLE IF NOT EXISTS discussion_notifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            user_id INTEGER NOT NULL,

            discussion_id INTEGER NOT NULL,

            created TEXT NOT NULL,

            delivered INTEGER DEFAULT 0
        );


        CREATE TABLE IF NOT EXISTS ratings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            user_id INTEGER NOT NULL,

            rating INTEGER NOT NULL,

            review TEXT,

            created TEXT NOT NULL
        );


        CREATE TABLE IF NOT EXISTS polls (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            poll_id TEXT,

            chat_id INTEGER,

            message_id INTEGER,

            question TEXT,

            created TEXT NOT NULL,

            is_anonymous INTEGER DEFAULT 1
        );


        CREATE TABLE IF NOT EXISTS suggestions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            user_id INTEGER NOT NULL,

            content TEXT NOT NULL,

            status TEXT DEFAULT 'pending',

            created TEXT NOT NULL,

            moderator_id INTEGER,

            moderated_at TEXT,

            votes INTEGER DEFAULT 0
        );


        CREATE TABLE IF NOT EXISTS suggestion_votes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            suggestion_id INTEGER NOT NULL,

            user_id INTEGER NOT NULL,

            vote INTEGER NOT NULL,

            created TEXT NOT NULL,

            UNIQUE(suggestion_id, user_id)
        );


        CREATE TABLE IF NOT EXISTS resident_polls (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            question TEXT NOT NULL,

            options TEXT NOT NULL,

            status TEXT DEFAULT 'active',

            created_by INTEGER,

            created TEXT NOT NULL,

            closes_at TEXT
        );


        CREATE TABLE IF NOT EXISTS resident_poll_votes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            poll_id INTEGER NOT NULL,

            user_id INTEGER NOT NULL,

            option_index INTEGER NOT NULL,

            created TEXT NOT NULL,

            UNIQUE(poll_id, user_id)
        );


        CREATE TABLE IF NOT EXISTS diary (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            user_id INTEGER NOT NULL,

            content TEXT NOT NULL,

            created TEXT NOT NULL,

            private INTEGER DEFAULT 1
        );


        CREATE TABLE IF NOT EXISTS confessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            user_id INTEGER NOT NULL,

            content TEXT NOT NULL,

            status TEXT DEFAULT 'pending',

            created TEXT NOT NULL,

            moderator_id INTEGER,

            moderated_at TEXT
        );


        CREATE TABLE IF NOT EXISTS stories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            user_id INTEGER NOT NULL,

            content TEXT NOT NULL,

            status TEXT DEFAULT 'pending',

            created TEXT NOT NULL,

            moderator_id INTEGER,

            moderated_at TEXT,

            parent_id INTEGER
        );


        CREATE TABLE IF NOT EXISTS quotes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            content TEXT NOT NULL,

            author TEXT,

            created TEXT NOT NULL,

            active INTEGER DEFAULT 1
        );


        CREATE TABLE IF NOT EXISTS advice (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            user_id INTEGER NOT NULL,

            question TEXT NOT NULL,

            answer TEXT,

            status TEXT DEFAULT 'pending',

            created TEXT NOT NULL,

            answered_at TEXT
        );


        CREATE TABLE IF NOT EXISTS announcements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            user_id INTEGER,

            content TEXT NOT NULL,

            status TEXT DEFAULT 'pending',

            created TEXT NOT NULL,

            moderator_id INTEGER,

            moderated_at TEXT
        );


        CREATE TABLE IF NOT EXISTS time_capsules (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            user_id INTEGER NOT NULL,

            content TEXT NOT NULL,

            open_at TEXT NOT NULL,

            created TEXT NOT NULL,

            opened INTEGER DEFAULT 0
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

            created TEXT NOT NULL,

            winner INTEGER
        );


        CREATE TABLE IF NOT EXISTS photo_battle_votes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            battle_id INTEGER NOT NULL,

            user_id INTEGER NOT NULL,

            choice INTEGER NOT NULL,

            created TEXT NOT NULL,

            UNIQUE(battle_id, user_id)
        );


        CREATE TABLE IF NOT EXISTS places (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            name TEXT NOT NULL,

            hint TEXT NOT NULL,

            answer TEXT NOT NULL,

            created TEXT NOT NULL,

            active INTEGER DEFAULT 1
        );


        CREATE TABLE IF NOT EXISTS notices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            user_id INTEGER,

            content TEXT NOT NULL,

            status TEXT DEFAULT 'pending',

            created TEXT NOT NULL,

            expires_at TEXT
        );


        CREATE TABLE IF NOT EXISTS subscriber_stories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            user_id INTEGER NOT NULL,

            content TEXT NOT NULL,

            status TEXT DEFAULT 'pending',

            created TEXT NOT NULL,

            moderator_id INTEGER,

            moderated_at TEXT
        );


        CREATE TABLE IF NOT EXISTS publication_votes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            request_id INTEGER NOT NULL,

            user_id INTEGER NOT NULL,

            vote INTEGER NOT NULL,

            created TEXT NOT NULL,

            UNIQUE(request_id, user_id)
        );


        CREATE TABLE IF NOT EXISTS daily_content (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            content_type TEXT NOT NULL,

            content TEXT NOT NULL,

            answer TEXT,

            active INTEGER DEFAULT 1,

            created TEXT NOT NULL
        );


        CREATE TABLE IF NOT EXISTS user_sessions (
            user_id INTEGER PRIMARY KEY,

            mode TEXT,

            data TEXT,

            updated TEXT NOT NULL
        );


        CREATE TABLE IF NOT EXISTS rate_limits (
            user_id INTEGER NOT NULL,

            action TEXT NOT NULL,

            last_action TEXT NOT NULL,

            PRIMARY KEY(user_id, action)
        );


        CREATE TABLE IF NOT EXISTS deleted_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            original_request_id INTEGER NOT NULL,

            user_id INTEGER NOT NULL,

            category TEXT,

            content TEXT,

            deleted_by INTEGER,

            deleted_at TEXT NOT NULL,

            reason TEXT
        );


        CREATE TABLE IF NOT EXISTS moderation_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            request_id INTEGER NOT NULL,

            moderator_id INTEGER NOT NULL,

            action TEXT NOT NULL,

            reason TEXT,

            created TEXT NOT NULL
        );


        CREATE TABLE IF NOT EXISTS anonymous_polls (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            question TEXT NOT NULL,

            options TEXT NOT NULL,

            created_by INTEGER,

            created TEXT NOT NULL,

            status TEXT DEFAULT 'active',

            closes_at TEXT
        );


        CREATE TABLE IF NOT EXISTS anonymous_poll_votes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            poll_id INTEGER NOT NULL,

            user_id INTEGER NOT NULL,

            option_index INTEGER NOT NULL,

            created TEXT NOT NULL,

            UNIQUE(poll_id, user_id)
        );


        CREATE TABLE IF NOT EXISTS user_favorites (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            user_id INTEGER NOT NULL,

            item_type TEXT NOT NULL,

            item_id INTEGER NOT NULL,

            created TEXT NOT NULL,

            UNIQUE(user_id, item_type, item_id)
        );


        CREATE TABLE IF NOT EXISTS user_reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            reporter_id INTEGER NOT NULL,

            target_type TEXT NOT NULL,

            target_id INTEGER NOT NULL,

            reason TEXT NOT NULL,

            status TEXT DEFAULT 'pending',

            created TEXT NOT NULL,

            moderator_id INTEGER,

            moderated_at TEXT
        );


        CREATE TABLE IF NOT EXISTS system_backups (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            created_by INTEGER NOT NULL,

            file_name TEXT NOT NULL,

            created TEXT NOT NULL,

            description TEXT
        );


        CREATE TABLE IF NOT EXISTS user_statistics (
            user_id INTEGER PRIMARY KEY,

            submitted INTEGER DEFAULT 0,

            published INTEGER DEFAULT 0,

            rejected INTEGER DEFAULT 0,

            comments INTEGER DEFAULT 0,

            votes INTEGER DEFAULT 0,

            last_updated TEXT NOT NULL
        );

        """
    )


# ============================================================
# 9. МИГРАЦИЯ СТАРЫХ ТАБЛИЦ
# ============================================================

def migrate_legacy_schema(connection):
    """
    Добавляет поля, которых может не быть в старой БД.

    Старые записи не удаляются.
    """

    migrations = {

        "users": {
            "last_seen": "TEXT",
            "language": "TEXT DEFAULT 'ru'",
            "discussion_notifications": "INTEGER DEFAULT 1",
            "is_banned": "INTEGER DEFAULT 0",
            "total_requests": "INTEGER DEFAULT 0",
            "total_published": "INTEGER DEFAULT 0",
            "total_rejected": "INTEGER DEFAULT 0",
            "last_request_at": "TEXT",
            "profile_private": "INTEGER DEFAULT 0",
        },

        "admins": {
            "added_by": "INTEGER",
            "added_at": "TEXT",
            "role": "TEXT DEFAULT 'admin'",
            "active": "INTEGER DEFAULT 1",
        },

        "requests": {
            "file_unique_id": "TEXT",
            "updated": "TEXT",
            "published_at": "TEXT",
            "moderator_id": "INTEGER",
            "moderated_at": "TEXT",
            "channel_message_id": "INTEGER",
            "channel_chat_id": "INTEGER",
            "scheduled_at": "TEXT",
            "deleted_at": "TEXT",
            "deleted_by": "INTEGER",
            "edit_version": "INTEGER DEFAULT 0",
            "is_anonymous": "INTEGER DEFAULT 1",
            "views": "INTEGER DEFAULT 0",
            "likes": "INTEGER DEFAULT 0",
            "dislikes": "INTEGER DEFAULT 0",
        },

        "logs": {
            "details": "TEXT",
            "target_user_id": "INTEGER",
        },

        "warnings": {
            "active": "INTEGER DEFAULT 1",
        },

        "restrictions": {
            "active": "INTEGER DEFAULT 1",
        },

        "discussions": {
            "moderator_id": "INTEGER",
            "moderated_at": "TEXT",
            "request_id": "INTEGER",
        },

        "diary": {
            "private": "INTEGER DEFAULT 1",
        },

        "stories": {
            "status": "TEXT DEFAULT 'pending'",
            "moderator_id": "INTEGER",
            "moderated_at": "TEXT",
            "parent_id": "INTEGER",
        },

        "announcements": {
            "user_id": "INTEGER",
            "status": "TEXT DEFAULT 'pending'",
            "moderator_id": "INTEGER",
            "moderated_at": "TEXT",
        },

        "time_capsules": {
            "opened": "INTEGER DEFAULT 0",
        },

        "photo_battles": {
            "winner": "INTEGER",
        },

        "places": {
            "active": "INTEGER DEFAULT 1",
        },

        "notices": {
            "status": "TEXT DEFAULT 'pending'",
            "expires_at": "TEXT",
        },

        "scheduled": {
            "created_by": "INTEGER",
            "created": "TEXT",
            "status": "TEXT DEFAULT 'waiting'",
        },

        "admin_replies": {
            "request_id": "INTEGER",
            "delivered": "INTEGER DEFAULT 0",
        },

    }

    for table_name, columns in migrations.items():

        if not table_exists(
            connection,
            table_name,
        ):
            continue

        for column_name, definition in columns.items():

            ensure_column(
                connection,
                table_name,
                column_name,
                definition,
            )


# ============================================================
# 10. ИНДЕКСЫ
# ============================================================

def create_database_indexes(connection):

    indexes = [

        (
            "idx_requests_user",
            "requests",
            ["user_id"],
            False,
        ),

        (
            "idx_requests_status",
            "requests",
            ["status"],
            False,
        ),

        (
            "idx_requests_created",
            "requests",
            ["created"],
            False,
        ),

        (
            "idx_requests_priority",
            "requests",
            ["priority", "created"],
            False,
        ),

        (
            "idx_warnings_user",
            "warnings",
            ["user_id", "created"],
            False,
        ),

        (
            "idx_logs_admin",
            "logs",
            ["admin_id", "created"],
            False,
        ),

        (
            "idx_logs_target",
            "logs",
            ["target_user_id"],
            False,
        ),

        (
            "idx_discussions_request",
            "discussions",
            ["request_id", "created"],
            False,
        ),

        (
            "idx_suggestions_status",
            "suggestions",
            ["status", "created"],
            False,
        ),

        (
            "idx_stories_status",
            "stories",
            ["status", "created"],
            False,
        ),

        (
            "idx_capsules_user",
            "time_capsules",
            ["user_id", "open_at"],
            False,
        ),

        (
            "idx_moderation_request",
            "moderation_history",
            ["request_id", "created"],
            False,
        ),

        (
            "idx_reports_status",
            "user_reports",
            ["status", "created"],
            False,
        ),

    ]

    for (
        index_name,
        table_name,
        columns,
        unique,
    ) in indexes:

        ensure_index(
            connection,
            index_name,
            table_name,
            columns,
            unique,
        )


# ============================================================
# 11. НАЧАЛЬНЫЕ НАСТРОЙКИ БАЗЫ
# ============================================================

def insert_default_settings(connection):

    defaults = {

        "channel": DEFAULT_CHANNEL,

        "maintenance": "0",

        "maintenance_message": (
            "🛠 Бот временно находится "
            "на техническом обслуживании."
        ),

        "registration_enabled": "1",

        "requests_enabled": "1",

        "comments_enabled": "1",

        "polls_enabled": "1",

        "anonymous_mode": "1",

        "default_language": DEFAULT_LANGUAGE,

        "warnings_enabled": "1",

        "warning_limit": str(WARNING_LIMIT),

        "restriction_hours": str(
            WARNING_RESTRICTION_HOURS
        ),

        "admin_chat": "",

        "publication_footer": (
            "\n\n🌑 Отправлено через "
            "«Тень Фастова»"
        ),

        "bot_version": "4.0",

        "last_database_migration": utc_iso(),

    }

    for key, value in defaults.items():

        connection.execute(
            """
            INSERT OR IGNORE INTO settings(
                key,
                value
            )
            VALUES(?, ?)
            """,
            (
                key,
                value,
            ),
        )


# ============================================================
# 12. ИНИЦИАЛИЗАЦИЯ БАЗЫ
# ============================================================

def init_db():
    """
    Полная инициализация базы данных.

    Порядок:
    1. Создание таблиц.
    2. Миграция старых колонок.
    3. Создание индексов.
    4. Начальные настройки.
    """

    log.info(
        "Начинается инициализация SQLite."
    )

    with db_connection() as connection:

        connection.execute(
            "BEGIN IMMEDIATE"
        )

        try:

            create_core_tables(
                connection
            )

            migrate_legacy_schema(
                connection
            )

            create_database_indexes(
                connection
            )

            insert_default_settings(
                connection
            )

            connection.execute(
                """
                INSERT OR IGNORE INTO admins(
                    id,
                    added_by,
                    added_at,
                    role,
                    active
                )
                VALUES(?, ?, ?, ?, 1)
                """,
                (
                    OWNER_ID,
                    OWNER_ID,
                    utc_iso(),
                    "owner",
                ),
            )

            connection.execute(
                """
                INSERT OR IGNORE INTO user_statistics(
                    user_id,
                    last_updated
                )
                VALUES(?, ?)
                """,
                (
                    OWNER_ID,
                    utc_iso(),
                ),
            )

            connection.commit()

        except Exception:

            connection.rollback()

            log.exception(
                "Ошибка инициализации базы данных."
            )

            raise

    log.info(
        "База данных успешно инициализирована."
    )


# ============================================================
# 13. НАСТРОЙКИ БОТА
# ============================================================

def get_setting(
    key,
    default=None,
):
    """
    Получает настройку.
    """

    row = db_fetchone(
        """
        SELECT value
        FROM settings
        WHERE key = ?
        """,
        (key,),
    )

    if row is None:
        return default

    return row["value"]


def set_setting(
    key,
    value,
):
    """
    Сохраняет настройку.
    """

    db_execute(
        """
        INSERT INTO settings(
            key,
            value
        )
        VALUES(?, ?)

        ON CONFLICT(key)
        DO UPDATE SET value = excluded.value
        """,
        (
            str(key),
            str(value),
        ),
    )


def get_channel():
    """
    Возвращает канал публикации.
    """

    return get_setting(
        "channel",
        DEFAULT_CHANNEL,
    )


def maintenance_enabled():
    """
    Проверяет режим технических работ.
    """

    return get_setting(
        "maintenance",
        "0",
    ) == "1"


# ============================================================
# 14. ПРОВЕРКА ПОЛЬЗОВАТЕЛЕЙ И АДМИНИСТРАТОРОВ
# ============================================================

def is_owner(user_id):
    """
    Проверяет владельца.
    """

    if user_id is None:
        return False

    return int(user_id) == OWNER_ID


def is_admin(user_id):
    """
    Проверяет администратора.

    Владелец автоматически имеет права администратора.
    """

    if user_id is None:
        return False

    if is_owner(user_id):
        return True

    row = db_fetchone(
        """
        SELECT 1
        FROM admins
        WHERE id = ?
          AND active = 1
        """,
        (int(user_id),),
    )

    return row is not None


def get_admin_ids():
    """
    Возвращает ID всех активных администраторов.
    """

    rows = db_fetchall(
        """
        SELECT id
        FROM admins
        WHERE active = 1
        """
    )

    result = {
        int(row["id"])
        for row in rows
    }

    result.add(
        OWNER_ID
    )

    return sorted(result)


def add_admin(
    user_id,
    added_by,
    role="admin",
):
    """
    Добавляет администратора.
    """

    if not user_id:
        raise ValueError(
            "Не указан ID администратора."
        )

    if int(user_id) == OWNER_ID:
        return False

    db_execute(
        """
        INSERT INTO admins(
            id,
            added_by,
            added_at,
            role,
            active
        )
        VALUES(?, ?, ?, ?, 1)

        ON CONFLICT(id)
        DO UPDATE SET
            added_by = excluded.added_by,
            added_at = excluded.added_at,
            role = excluded.role,
            active = 1
        """,
        (
            int(user_id),
            int(added_by),
            utc_iso(),
            role,
        ),
    )

    return True


def remove_admin(user_id):
    """
    Удаляет администратора.

    Владельца удалить таким способом нельзя.
    """

    if not user_id:
        return False

    if int(user_id) == OWNER_ID:
        return False

    affected = db_execute(
        """
        UPDATE admins
        SET active = 0
        WHERE id = ?
        """,
        (int(user_id),),
    )

    return affected > 0


# ============================================================
# 15. ЖУРНАЛ ДЕЙСТВИЙ
# ============================================================

def log_action(
    admin_id,
    action,
    details=None,
    request_id=None,
    target_user_id=None,
):
    """
    Записывает действие в журнал.
    """

    db_execute(
        """
        INSERT INTO logs(
            admin_id,
            action,
            details,
            request_id,
            target_user_id,
            created
        )
        VALUES(?, ?, ?, ?, ?, ?)
        """,
        (
            admin_id,
            str(action),
            details,
            request_id,
            target_user_id,
            utc_iso(),
        ),
    )


def log_moderation(
    request_id,
    moderator_id,
    action,
    reason=None,
):
    """
    Записывает отдельную запись истории модерации.
    """

    db_execute(
        """
        INSERT INTO moderation_history(
            request_id,
            moderator_id,
            action,
            reason,
            created
        )
        VALUES(?, ?, ?, ?, ?)
        """,
        (
            int(request_id),
            int(moderator_id),
            str(action),
            reason,
            utc_iso(),
        ),
    )


# ============================================================
# 16. РЕГИСТРАЦИЯ ПОЛЬЗОВАТЕЛЯ
# ============================================================

def register_user(user):
    """
    Создаёт пользователя или обновляет его данные.
    Выбранный пользователем язык не перезаписывается Telegram language_code.
    """
    if user is None:
        return False

    user_id = int(user.id)
    username = user.username or ""
    first_name = user.first_name or ""
    telegram_language = (user.language_code or DEFAULT_LANGUAGE).lower()
    if telegram_language not in SUPPORTED_LANGUAGES:
        telegram_language = DEFAULT_LANGUAGE
    current_time = utc_iso()

    with db_transaction() as connection:
        existing = connection.execute(
            "SELECT language FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()

        if existing is None:
            connection.execute(
                """
                INSERT INTO users(
                    id, user_id, username, first_name, joined, last_seen, language
                )
                VALUES(?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id, user_id, username, first_name,
                    current_time, current_time, telegram_language,
                ),
            )
        else:
            connection.execute(
                """
                UPDATE users
                SET user_id = ?, username = ?, first_name = ?, last_seen = ?
                WHERE id = ?
                """,
                (user_id, username, first_name, current_time, user_id),
            )

        connection.execute(
            """
            INSERT OR IGNORE INTO user_statistics(user_id, last_updated)
            VALUES(?, ?)
            """,
            (user_id, current_time),
        )
    return True

def get_user(user_id):
    """
    Получает профиль пользователя.
    """

    return db_fetchone(
        """
        SELECT *
        FROM users
        WHERE id = ?
        """,
        (int(user_id),),
    )


def update_user_language(
    user_id,
    language,
):
    """
    Меняет язык интерфейса.
    """

    if language not in SUPPORTED_LANGUAGES:
        return False

    db_execute(
        """
        UPDATE users
        SET language = ?
        WHERE id = ?
        """,
        (
            language,
            int(user_id),
        ),
    )

    return True


# ============================================================
# 17. ПРОВЕРКА БАНА
# ============================================================

def is_banned(user_id):
    """
    Проверяет активный бан.
    """

    row = db_fetchone(
        """
        SELECT *
        FROM bans
        WHERE user_id = ?
        """,
        (int(user_id),),
    )

    if row is None:
        return False

    expires_at = parse_datetime(
        row["expires_at"]
    )

    if expires_at is None:
        return True

    if expires_at <= utc_now():

        db_execute(
            """
            DELETE FROM bans
            WHERE user_id = ?
            """,
            (int(user_id),),
        )

        db_execute(
            """
            UPDATE users
            SET is_banned = 0
            WHERE id = ?
            """,
            (int(user_id),),
        )

        return False

    return True


def ban_user(
    user_id,
    admin_id,
    reason,
    hours=None,
):
    """
    Выдаёт бан.

    Если hours не задано, бан бессрочный.
    """

    if int(user_id) == OWNER_ID:
        return False

    expires_at = None

    if hours is not None:
        expires_at = date_after_hours(
            int(hours)
        )

    with db_transaction() as connection:

        connection.execute(
            """
            INSERT INTO bans(
                user_id,
                reason,
                admin_id,
                created,
                expires_at
            )
            VALUES(?, ?, ?, ?, ?)

            ON CONFLICT(user_id)
            DO UPDATE SET
                reason = excluded.reason,
                admin_id = excluded.admin_id,
                created = excluded.created,
                expires_at = excluded.expires_at
            """,
            (
                int(user_id),
                str(reason),
                int(admin_id),
                utc_iso(),
                expires_at,
            ),
        )

        connection.execute(
            """
            UPDATE users
            SET is_banned = 1
            WHERE id = ?
            """,
            (int(user_id),),
        )

    log_action(
        admin_id,
        "ban",
        reason,
        target_user_id=user_id,
    )

    return True


def unban_user(
    user_id,
    admin_id,
):
    """
    Снимает бан.
    """

    if int(user_id) == OWNER_ID:
        return False

    with db_transaction() as connection:

        cursor = connection.execute(
            """
            DELETE FROM bans
            WHERE user_id = ?
            """,
            (int(user_id),),
        )

        connection.execute(
            """
            UPDATE users
            SET is_banned = 0
            WHERE id = ?
            """,
            (int(user_id),),
        )

    log_action(
        admin_id,
        "unban",
        target_user_id=user_id,
    )

    return cursor.rowcount > 0


# ============================================================
# 18. ПРОВЕРКА ВРЕМЕННОГО ОГРАНИЧЕНИЯ
# ============================================================

def get_active_restriction(user_id):
    """
    Возвращает активное ограничение отправки обращений.
    """

    row = db_fetchone(
        """
        SELECT *
        FROM restrictions
        WHERE user_id = ?
          AND active = 1
        """,
        (int(user_id),),
    )

    if row is None:
        return None

    restricted_until = parse_datetime(
        row["restricted_until"]
    )

    if restricted_until is None:
        # Некорректную дату нельзя считать
        # бессрочным ограничением.
        db_execute(
            """
            UPDATE restrictions
            SET active = 0
            WHERE user_id = ?
            """,
            (int(user_id),),
        )

        log.warning(
            "Снято ограничение с некорректной датой: %s",
            user_id,
        )

        return None

    if restricted_until <= utc_now():

        db_execute(
            """
            UPDATE restrictions
            SET active = 0
            WHERE user_id = ?
            """,
            (int(user_id),),
        )

        return None

    return row


def restrict_user(
    user_id,
    admin_id,
    reason,
    hours=WARNING_RESTRICTION_HOURS,
):
    """
    Временно запрещает отправку обращений.
    """

    if int(user_id) == OWNER_ID:
        return False

    db_execute(
        """
        INSERT INTO restrictions(
            user_id,
            restricted_until,
            reason,
            created,
            admin_id,
            active
        )
        VALUES(?, ?, ?, ?, ?, 1)

        ON CONFLICT(user_id)
        DO UPDATE SET
            restricted_until = excluded.restricted_until,
            reason = excluded.reason,
            created = excluded.created,
            admin_id = excluded.admin_id,
            active = 1
        """,
        (
            int(user_id),
            date_after_hours(hours),
            str(reason),
            utc_iso(),
            int(admin_id),
        ),
    )

    log_action(
        admin_id,
        "restriction",
        reason,
        target_user_id=user_id,
    )

    return True


def remove_restriction(
    user_id,
    admin_id=None,
):
    """
    Снимает временное ограничение.
    """

    db_execute(
        """
        UPDATE restrictions
        SET active = 0
        WHERE user_id = ?
        """,
        (int(user_id),),
    )

    if admin_id is not None:

        log_action(
            admin_id,
            "restriction_removed",
            target_user_id=user_id,
        )


# ============================================================
# 19. ПРОВЕРКА ДОСТУПА
# ============================================================

def can_access_bot(user_id):
    """
    Общая проверка доступа.

    При технических работах:
    - владелец имеет доступ;
    - администраторы имеют доступ;
    - обычные пользователи не имеют доступа.

    Бан проверяется отдельно и действует даже для администраторов.
    """

    if not user_id:
        return False, "unknown"

    if is_banned(user_id):
        return False, "banned"

    if is_admin(user_id):
        return True, "admin"

    if maintenance_enabled():
        return False, "maintenance"

    return True, "ok"


def can_submit_requests(user_id):
    """
    Проверяет возможность отправлять обращения.
    """

    allowed, reason = can_access_bot(
        user_id
    )

    if not allowed:
        return False, reason

    if is_admin(user_id):
        return True, "ok"

    if get_setting(
        "requests_enabled",
        "1",
    ) != "1":

        return False, "requests_disabled"

    restriction = get_active_restriction(
        user_id
    )

    if restriction is not None:
        return False, "restricted"

    return True, "ok"


# ============================================================
# 20. ПОДСЧЁТ ПРЕДУПРЕЖДЕНИЙ
# ============================================================

def get_warning_count(user_id):
    """
    Возвращает число активных предупреждений.
    """

    row = db_fetchone(
        """
        SELECT COUNT(*) AS total
        FROM warnings
        WHERE user_id = ?
          AND active = 1
        """,
        (int(user_id),),
    )

    return int(
        row["total"]
        if row
        else 0
    )


def get_warning_history(user_id):
    """
    Возвращает историю предупреждений.
    """

    return db_fetchall(
        """
        SELECT *
        FROM warnings
        WHERE user_id = ?
        ORDER BY id DESC
        """,
        (int(user_id),),
    )


def add_warning(
    user_id,
    admin_id,
    reason,
):
    """
    Добавляет предупреждение.

    Третье активное предупреждение вызывает
    временное ограничение на отправку обращений.
    """

    if int(user_id) == OWNER_ID:
        return None

    if get_setting(
        "warnings_enabled",
        "1",
    ) != "1":

        return None

    current_count = get_warning_count(
        user_id
    )

    warning_number = current_count + 1

    db_execute(
        """
        INSERT INTO warnings(
            user_id,
            admin_id,
            reason,
            warning_number,
            created,
            active
        )
        VALUES(?, ?, ?, ?, ?, 1)
        """,
        (
            int(user_id),
            int(admin_id),
            str(reason),
            warning_number,
            utc_iso(),
        ),
    )

    log_action(
        admin_id,
        "warning",
        reason,
        target_user_id=user_id,
    )

    if warning_number >= WARNING_LIMIT:

        restrict_user(
            user_id,
            admin_id,
            "Получено три предупреждения.",
            WARNING_RESTRICTION_HOURS,
        )

    return warning_number


# ============================================================
# 21. БЕЗОПАСНАЯ ОБРАБОТКА ТЕКСТА
# ============================================================

def escape_html(value):
    """
    Экранирует HTML.
    """

    if value is None:
        return ""

    return html.escape(
        str(value),
        quote=True,
    )


def clean_text(
    value,
    limit=MAX_MESSAGE_LENGTH,
):
    """
    Очищает пользовательский текст.
    """

    if value is None:
        return ""

    text = str(value)

    text = text.replace(
        "\x00",
        "",
    )

    text = text.strip()

    if len(text) > limit:
        text = text[:limit]

    return text


def normalize_search_text(value):
    """
    Нормализует поисковую строку.
    """

    text = clean_text(
        value,
        limit=200,
    )

    text = re.sub(
        r"\s+",
        " ",
        text,
    )

    return text.casefold()


def validate_request_text(value):
    """
    Проверяет текст обращения.
    """

    text = clean_text(
        value,
        limit=MAX_MESSAGE_LENGTH,
    )

    if not text:
        return False, "Пустое сообщение отправить нельзя."

    if len(text) < 3:
        return False, "Сообщение слишком короткое."

    return True, text


# ============================================================
# 22. БАЗОВЫЕ КЛАВИАТУРЫ
# ============================================================

def button(
    text,
    callback_data,
):
    """
    Создаёт inline-кнопку.
    """

    return InlineKeyboardButton(
        text=text,
        callback_data=callback_data,
    )


def main_keyboard(user_id=None):
    if user_id is None:
        user_id = OWNER_ID
    rows = [
        [button(ui(user_id, "new"), "new_request")],
        [button(ui(user_id, "anonymous"), "menu:anonymous"),
         button(ui(user_id, "community"), "menu:community")],
        [button(ui(user_id, "time"), "menu:time"),
         button(ui(user_id, "favorites"), "favorites")],
        [button(ui(user_id, "profile"), "profile:me"),
         button(ui(user_id, "search"), "search:start")],
        [button(ui(user_id, "requests"), "my_requests:0")],
        [button(ui(user_id, "settings"), "settings")],
        [button(ui(user_id, "rules"), "rules")],
    ]
    if is_admin(user_id):
        rows.append([button(ui(user_id, "admin"), "admin:panel")])
    return InlineKeyboardMarkup(rows)

def back_keyboard(
    callback_data="home",
):
    """
    Универсальная кнопка назад.
    """

    return InlineKeyboardMarkup(
        [
            [
                button(
                    "⬅️ Назад",
                    callback_data,
                ),
            ],
        ]
    )


def cancel_keyboard():
    """
    Клавиатура отмены действия.
    """

    return InlineKeyboardMarkup(
        [
            [
                button(
                    "❌ Отмена",
                    "cancel_action",
                ),
            ],
        ]
    )


def categories_keyboard(user_id=None):
    if user_id is None:
        user_id = OWNER_ID
    categories = {
        "ru": [("💙 Признание","confession"),("👀 Ищу тебя","looking_for"),("❓ Вопрос","question"),
               ("😤 Накипело","rant"),("🤝 Знакомства","dating"),("📰 Новости","news"),
               ("⚠️ Жалоба","complaint"),("💡 Предложение","suggestion"),("📦 Другое","other")],
        "uk": [("💙 Зізнання","confession"),("👀 Шукаю тебе","looking_for"),("❓ Питання","question"),
               ("😤 Наболіло","rant"),("🤝 Знайомства","dating"),("📰 Новини","news"),
               ("⚠️ Скарга","complaint"),("💡 Пропозиція","suggestion"),("📦 Інше","other")],
        "pl": [("💙 Wyznanie","confession"),("👀 Szukam Cię","looking_for"),("❓ Pytanie","question"),
               ("😤 Żale","rant"),("🤝 Znajomości","dating"),("📰 Wiadomości","news"),
               ("⚠️ Zgłoszenie","complaint"),("💡 Sugestia","suggestion"),("📦 Inne","other")],
        "be": [("💙 Прызнанне","confession"),("👀 Шукаю цябе","looking_for"),("❓ Пытанне","question"),
               ("😤 Набалела","rant"),("🤝 Знаёмствы","dating"),("📰 Навіны","news"),
               ("⚠️ Скарга","complaint"),("💡 Прапанова","suggestion"),("📦 Іншае","other")],
        "en": [("💙 Confession","confession"),("👀 Looking for you","looking_for"),("❓ Question","question"),
               ("😤 Rant","rant"),("🤝 Dating","dating"),("📰 News","news"),
               ("⚠️ Report","complaint"),("💡 Suggestion","suggestion"),("📦 Other","other")],
    }
    items = categories.get(user_language(user_id), categories["ru"])
    rows=[]
    for i in range(0,len(items),2):
        row=[button(items[i][0],f"category:{items[i][1]}")]
        if i+1 < len(items):
            row.append(button(items[i+1][0],f"category:{items[i+1][1]}"))
        rows.append(row)
    rows.append([button(ui(user_id,"home"),"home")])
    return InlineKeyboardMarkup(rows)


# ============================================================
# 23. КЛАВИАТУРА НАСТРОЕК
# ============================================================

def settings_keyboard(user_id):
    user = get_user(user_id)
    notifications = int(user["notifications"] or 0) if user else 1
    lang = user_language(user_id)
    return InlineKeyboardMarkup([
        [button(ui(user_id, "notifications_on" if notifications else "notifications_off"),
                "notifications:toggle")],
        [button(f"{ui(user_id,'language')}: {LANGUAGE_LABELS.get(lang, LANGUAGE_LABELS['ru'])}",
                "settings:language")],
        [button(ui(user_id, "search"), "search:start")],
        [button(ui(user_id, "profile"), "profile:me")],
        [button("👁 Приватность профиля", "profile_visibility")],
        [button(ui(user_id, "favorites"), "favorites")],
        [button(ui(user_id, "help"), "help")],
        [button(ui(user_id, "home"), "home")],
    ])


# ============================================================
# 24. ПОЛУЧЕНИЕ ЗАЯВКИ
# ============================================================

def get_request(request_id):
    """
    Возвращает обращение по ID.
    """

    return db_fetchone(
        """
        SELECT *
        FROM requests
        WHERE id = ?
        """,
        (int(request_id),),
    )


def get_user_requests(
    user_id,
    limit=REQUESTS_PER_PAGE,
    offset=0,
):
    """
    Возвращает обращения пользователя.
    """

    return db_fetchall(
        """
        SELECT *
        FROM requests
        WHERE user_id = ?
        ORDER BY id DESC
        LIMIT ?
        OFFSET ?
        """,
        (
            int(user_id),
            int(limit),
            int(offset),
        ),
    )


def get_pending_requests(
    limit=ADMIN_REQUESTS_PER_PAGE,
    offset=0,
):
    """
    Возвращает очередь модерации.
    """

    return db_fetchall(
        """
        SELECT *
        FROM requests
        WHERE status = 'pending'
        ORDER BY priority DESC, id ASC
        LIMIT ?
        OFFSET ?
        """,
        (
            int(limit),
            int(offset),
        ),
    )


def count_pending_requests():
    """
    Считает обращения на модерации.
    """

    row = db_fetchone(
        """
        SELECT COUNT(*) AS total
        FROM requests
        WHERE status = 'pending'
        """
    )

    return int(
        row["total"]
        if row
        else 0
    )


# ============================================================
# 25. СТАТИСТИКА
# ============================================================

def get_global_statistics():
    """
    Возвращает общую статистику бота.
    """

    result = {}

    queries = {

        "users": (
            "SELECT COUNT(*) AS total FROM users"
        ),

        "requests": (
            "SELECT COUNT(*) AS total FROM requests"
        ),

        "pending": (
            """
            SELECT COUNT(*) AS total
            FROM requests
            WHERE status = 'pending'
            """
        ),

        "published": (
            """
            SELECT COUNT(*) AS total
            FROM requests
            WHERE status = 'published'
            """
        ),

        "rejected": (
            """
            SELECT COUNT(*) AS total
            FROM requests
            WHERE status = 'rejected'
            """
        ),

        "admins": (
            """
            SELECT COUNT(*) AS total
            FROM admins
            WHERE active = 1
            """
        ),

        "warnings": (
            """
            SELECT COUNT(*) AS total
            FROM warnings
            WHERE active = 1
            """
        ),

        "bans": (
            "SELECT COUNT(*) AS total FROM bans"
        ),

    }

    with db_connection() as connection:

        for name, query in queries.items():

            row = connection.execute(
                query
            ).fetchone()

            result[name] = int(
                row["total"]
            )

    return result


# ============================================================
# 26. ОБНОВЛЕНИЕ ПОЛЬЗОВАТЕЛЬСКОЙ СТАТИСТИКИ
# ============================================================

def increment_user_stat(
    user_id,
    field,
    amount=1,
):
    """
    Изменяет счётчик статистики.

    Разрешены только заранее заданные поля.
    """

    allowed_fields = {
        "submitted",
        "published",
        "rejected",
        "comments",
        "votes",
    }

    if field not in allowed_fields:
        raise ValueError(
            "Недопустимое поле статистики."
        )

    with db_transaction() as connection:

        connection.execute(
            """
            INSERT OR IGNORE INTO user_statistics(
                user_id,
                last_updated
            )
            VALUES(?, ?)
            """,
            (
                int(user_id),
                utc_iso(),
            ),
        )

        connection.execute(
            f"""
            UPDATE user_statistics
            SET "{field}" = "{field}" + ?,
                last_updated = ?
            WHERE user_id = ?
            """,
            (
                int(amount),
                utc_iso(),
                int(user_id),
            ),
        )


def get_user_statistics(user_id):
    """
    Получает статистику пользователя.
    """

    return db_fetchone(
        """
        SELECT *
        FROM user_statistics
        WHERE user_id = ?
        """,
        (int(user_id),),
    )


# ============================================================
# 27. ПРОВЕРКА ЧАСТОТЫ ДЕЙСТВИЙ
# ============================================================

def check_rate_limit(
    user_id,
    action,
    cooldown,
):
    """
    Проверяет интервал между действиями.
    """

    row = db_fetchone(
        """
        SELECT last_action
        FROM rate_limits
        WHERE user_id = ?
          AND action = ?
        """,
        (
            int(user_id),
            str(action),
        ),
    )

    if row:

        last_action = parse_datetime(
            row["last_action"]
        )

        if last_action is not None:

            elapsed = (
                utc_now() - last_action
            ).total_seconds()

            if elapsed < cooldown:

                return False, max(
                    1,
                    int(cooldown - elapsed),
                )

    db_execute(
        """
        INSERT INTO rate_limits(
            user_id,
            action,
            last_action
        )
        VALUES(?, ?, ?)

        ON CONFLICT(user_id, action)
        DO UPDATE SET
            last_action = excluded.last_action
        """,
        (
            int(user_id),
            str(action),
            utc_iso(),
        ),
    )

    return True, 0


# ============================================================
# 28. ЗАЩИТА ОТ ПОВТОРНОЙ ОБРАБОТКИ
# ============================================================

def get_user_lock(user_id):
    """
    Возвращает asyncio.Lock конкретного пользователя.
    """

    user_id = int(user_id)

    if user_id not in USER_LOCKS:
        USER_LOCKS[user_id] = asyncio.Lock()

    return USER_LOCKS[user_id]


# ============================================================
# 29. ПОЛУЧЕНИЕ ИНФОРМАЦИИ О СООБЩЕНИИ
# ============================================================

def get_message_media(message):
    """
    Возвращает тип и file_id медиа.
    """

    if message is None:
        return None, None, None

    if message.photo:

        photo = message.photo[-1]

        return (
            "photo",
            photo.file_id,
            photo.file_unique_id,
        )

    if message.video:

        return (
            "video",
            message.video.file_id,
            message.video.file_unique_id,
        )

    if message.animation:

        return (
            "animation",
            message.animation.file_id,
            message.animation.file_unique_id,
        )

    if message.document:

        return (
            "document",
            message.document.file_id,
            message.document.file_unique_id,
        )

    return None, None, None


# ============================================================
# 30. ПРОВЕРКА РАЗМЕРА МЕДИА
# ============================================================

def media_size_allowed(message):
    """
    Проверяет размер файла, если Telegram его предоставил.
    """

    media = None

    if message.photo:
        media = message.photo[-1]

    elif message.video:
        media = message.video

    elif message.document:
        media = message.document

    elif message.animation:
        media = message.animation

    if media is None:
        return True

    file_size = getattr(
        media,
        "file_size",
        None,
    )

    if file_size is None:
        return True

    maximum = (
        MAX_MEDIA_SIZE_MB
        * 1024
        * 1024
    )

    return file_size <= maximum


# ============================================================
# 31. ПОДГОТОВКА ПУБЛИКАЦИИ
# ============================================================

def build_publication_footer():
    """
    Возвращает подпись публикации.
    """

    return get_setting(
        "publication_footer",
        "\n\n📨 Отправлено через @AnonymFastivbot",
    )


def build_publication_text(
    category,
    content,
):
    """
    Создаёт текст публикации без данных автора.
    """

    safe_category = escape_html(
        category
    )

    safe_content = escape_html(
        content
    )

    footer = escape_html(
        build_publication_footer()
    )

    return (
        f"<b>{safe_category}</b>\n\n"
        f"{safe_content}"
        f"{footer}"
    )


# ============================================================
# 32. ПОДГОТОВКА СООБЩЕНИЯ ОБ ОШИБКЕ
# ============================================================

def get_access_error(reason):
    """
    Возвращает текст причины отказа.
    """

    messages = {

        "unknown": (
            "Не удалось определить пользователя."
        ),

        "banned": (
            "🚫 Доступ к боту ограничен."
        ),

        "maintenance": (
            get_setting(
                "maintenance_message",
                "🛠 Бот временно на техническом обслуживании.",
            )
        ),

        "requests_disabled": (
            "📨 Приём новых обращений временно отключён."
        ),

        "restricted": (
            "⏳ У тебя временно ограничена отправка обращений."
        ),

    }

    return messages.get(
        reason,
        "Действие сейчас недоступно.",
    )


# ============================================================
# 33. ОБРАБОТКА ОШИБОК TELEGRAM
# ============================================================

def describe_telegram_error(error):
    """
    Возвращает безопасное описание ошибки Telegram.
    """

    if isinstance(error, Forbidden):
        return "Недостаточно прав или пользователь недоступен."

    if isinstance(error, BadRequest):
        return "Telegram отклонил запрос."

    if isinstance(error, RetryAfter):
        return "Превышен лимит запросов."

    if isinstance(error, TelegramError):
        return "Ошибка Telegram API."

    return "Неизвестная ошибка."


# ============================================================
# 34. ПРОВЕРКА ЦЕЛОСТНОСТИ БАЗЫ
# ============================================================

def check_database_integrity():
    """
    Выполняет PRAGMA integrity_check.
    """

    with db_connection() as connection:

        row = connection.execute(
            "PRAGMA integrity_check"
        ).fetchone()

    if not row:
        return False

    result = row[0]

    if result != "ok":

        log.error(
            "Проверка целостности БД: %s",
            result,
        )

        return False

    return True


# ============================================================
# 35. ИНФОРМАЦИЯ О БАЗЕ
# ============================================================

def get_database_info():
    """
    Возвращает размер и основные сведения о БД.
    """

    path = Path(
        DB_FILE
    )

    size = (
        path.stat().st_size
        if path.exists()
        else 0
    )

    return {

        "path": str(path.resolve()),

        "size_bytes": size,

        "size_mb": round(
            size / (1024 * 1024),
            2,
        ),

        "exists": path.exists(),

        "integrity": check_database_integrity(),

    }


# ============================================================
# 36. ПРОВЕРКА СТАТУСА ЗАЯВКИ
# ============================================================

REQUEST_STATUSES = {

    "pending": "🕓 На проверке",

    "accepted": "✅ Одобрено",

    "published": "📢 Опубликовано",

    "rejected": "❌ Отклонено",

    "scheduled": "⏰ Запланировано",

    "deleted": "🗑 Удалено",

}


def get_request_status_text(status):
    """
    Преобразует статус в читаемый вид.
    """

    return REQUEST_STATUSES.get(
        status,
        "❔ Неизвестный статус",
    )


# ============================================================
# 37. ПРОВЕРКА КАТЕГОРИИ
# ============================================================

REQUEST_CATEGORIES = {

    "confession": "💙 Признание",

    "looking_for": "👀 Ищу тебя",

    "question": "❓ Вопрос",

    "rant": "😤 Накипело",

    "dating": "🤝 Знакомства",

    "news": "📰 Новости",

    "complaint": "⚠️ Жалоба",

    "suggestion": "💡 Предложение",

    "other": "📦 Другое",

}


def get_category_title(category):
    """
    Возвращает название категории.
    """

    return REQUEST_CATEGORIES.get(
        category,
        "📦 Другое",
    )


def is_valid_category(category):
    """
    Проверяет существование категории.
    """

    return category in REQUEST_CATEGORIES


# ============================================================
# 38. ПОЛУЧЕНИЕ ПОДПИСИ ПОЛЬЗОВАТЕЛЯ
# ============================================================

def get_user_display_name(user_id):
    """
    Возвращает имя для внутренней админ-панели.
    Не используется в публичной публикации.
    """

    user = get_user(
        user_id
    )

    if user is None:
        return f"ID {user_id}"

    first_name = (
        user["first_name"]
        or "Без имени"
    )

    username = user["username"]

    if username:
        return (
            f"{first_name} "
            f"(@{username})"
        )

    return first_name


# ============================================================
# 39. СЛУЖЕБНЫЕ ПРОВЕРКИ
# ============================================================

def is_private_chat(update):
    """
    Проверяет, что действие выполняется в личном чате.
    """

    chat = update.effective_chat

    if chat is None:
        return False

    return chat.type == "private"


def is_admin_chat(update_or_chat):
    """
    Проверяет, что действие происходит в настроенном админском чате.

    Принимает как Update, так и Chat или числовой chat_id.
    Это важно, чтобы проверки не падали при вызове из разных
    обработчиков.
    """

    if update_or_chat is None:
        return False

    chat = getattr(
        update_or_chat,
        "effective_chat",
        None,
    )

    if chat is None and hasattr(
        update_or_chat,
        "id",
    ):
        chat = update_or_chat

    if chat is None:
        try:
            chat_id = int(update_or_chat)
        except (TypeError, ValueError):
            return False
    else:
        chat_id = getattr(
            chat,
            "id",
            None,
        )

    if chat_id is None:
        return False

    admin_chat_id = get_setting(
        "admin_chat",
        "",
    )

    if not admin_chat_id:
        return False

    return str(chat_id) == str(
        admin_chat_id
    )


def is_public_channel_chat(update):
    """
    Проверяет канал публикаций.
    """

    chat = update.effective_chat

    if chat is None:
        return False

    return str(chat.username or "") == (
        get_channel().lstrip("@")
    )


# ============================================================
# 40. ЗАВЕРШЕНИЕ ПЕРВОЙ ЧАСТИ
# ============================================================

def initialize_project():
    """
    Подготавливает проект перед запуском.
    """

    if not validate_config():
        raise RuntimeError(
            "Конфигурация бота заполнена неправильно."
        )

    init_db()

    if not check_database_integrity():
        raise RuntimeError(
            "Проверка целостности базы данных не пройдена."
        )

    log.info(
        "%s: основа проекта загружена.",
        BOT_NAME,
    )


# ============================================================
# КОНЕЦ ЧАСТИ 1
# ============================================================# ============================================================
# ТЕНЬ ФАСТОВА 3.0
# ЧАСТЬ 2 — ПОЛЬЗОВАТЕЛИ И ОБРАЩЕНИЯ
# ============================================================


# ============================================================
# 41. ТЕКСТЫ ИНТЕРФЕЙСА
# ============================================================

TEXTS = {

    "ru": {
        "welcome": (
            "🌑 <b>Добро пожаловать в Тень Фастова 3.0!</b>\n\n"
            "Здесь жители Фастова могут анонимно "
            "делиться историями, задавать вопросы, "
            "искать людей и обсуждать события города.\n\n"
            "Выбери нужный раздел:"
        ),

        "new_request": (
            "📨 <b>Новое обращение</b>\n\n"
            "Выбери категорию публикации:"
        ),

        "request_text": (
            "✍️ Теперь отправь текст обращения.\n\n"
            "Можно также прикрепить фотографию или видео.\n"
            "Не указывай личные данные, если не хочешь "
            "раскрывать свою личность."
        ),

        "request_sent": (
            "✅ Твоё обращение отправлено администрации.\n\n"
            "Номер обращения: <b>#{request_id}</b>\n"
            "Статус: 🕓 На проверке."
        ),

        "cancelled": (
            "❌ Действие отменено."
        ),

        "maintenance": (
            "🛠 Бот временно находится на техническом "
            "обслуживании. Попробуй зайти позже."
        ),

        "banned": (
            "🚫 Твой доступ к боту ограничен."
        ),

        "restricted": (
            "⏳ Отправка обращений временно ограничена "
            "из-за полученных предупреждений."
        ),

        "unknown_error": (
            "⚠️ Произошла ошибка. Попробуй ещё раз."
        ),
    },

    "uk": {
        "welcome": (
            "🌑 <b>Вітаємо у Тіні Фастова 3.0!</b>\n\n"
            "Тут жителі Фастова можуть анонімно "
            "ділитися історіями, ставити запитання, "
            "шукати людей та обговорювати події міста.\n\n"
            "Обери потрібний розділ:"
        ),

        "new_request": (
            "📨 <b>Нове звернення</b>\n\n"
            "Обери категорію публікації:"
        ),

        "request_text": (
            "✍️ Тепер надішли текст звернення.\n\n"
            "Можна також прикріпити фотографію або відео."
        ),

        "request_sent": (
            "✅ Твоє звернення надіслано адміністрації.\n\n"
            "Номер звернення: <b>#{request_id}</b>\n"
            "Статус: 🕓 На перевірці."
        ),

        "cancelled": (
            "❌ Дію скасовано."
        ),

        "maintenance": (
            "🛠 Бот тимчасово на технічному обслуговуванні."
        ),

        "banned": (
            "🚫 Твій доступ до бота обмежено."
        ),

        "restricted": (
            "⏳ Надсилання звернень тимчасово обмежено."
        ),

        "unknown_error": (
            "⚠️ Сталася помилка. Спробуй ще раз."
        ),
    },

}

# Полные базовые системные тексты для новых языков.
TEXTS["pl"] = {
    "welcome": "🌑 <b>Witamy w Cieniu Fastowa 3.0!</b>\n\nTutaj mieszkańcy Fastowa mogą anonimowo dzielić się historiami, zadawać pytania, szukać ludzi i dyskutować o wydarzeniach miasta.\n\nWybierz sekcję:",
    "new_request": "📨 <b>Nowe zgłoszenie</b>\n\nWybierz kategorię publikacji:",
    "request_text": "✍️ Teraz wyślij tekst zgłoszenia.\n\nMożesz również dołączyć zdjęcie lub film.",
    "request_sent": "✅ Twoje zgłoszenie zostało wysłane do administracji.\n\nNumer zgłoszenia: <b>#{request_id}</b>\nStatus: 🕓 Do sprawdzenia.",
    "cancelled": "❌ Anulowano.",
    "maintenance": "🛠 Bot jest tymczasowo niedostępny z powodu prac technicznych.",
    "banned": "🚫 Dostęp do bota jest ograniczony.",
    "restricted": "⏳ Wysyłanie zgłoszeń jest tymczasowo ograniczone.",
    "unknown_error": "⚠️ Wystąpił błąd. Spróbuj ponownie.",
}
TEXTS["be"] = {
    "welcome": "🌑 <b>Вітаем у Цені Фастава 3.0!</b>\n\nТут жыхары Фастава могуць ананімна дзяліцца гісторыямі, задаваць пытанні, шукаць людзей і абмяркоўваць падзеі горада.\n\nВыберы раздзел:",
    "new_request": "📨 <b>Новы зварот</b>\n\nВыберы катэгорыю публікацыі:",
    "request_text": "✍️ Цяпер адпраў тэкст звароту.\n\nМожна таксама далучыць фота або відэа.",
    "request_sent": "✅ Твой зварот адпраўлены адміністрацыі.\n\nНумар: <b>#{request_id}</b>\nСтатус: 🕓 На праверцы.",
    "cancelled": "❌ Дзеянне адменена.",
    "maintenance": "🛠 Бот часова недаступны з-за тэхнічных работ.",
    "banned": "🚫 Доступ да бота абмежаваны.",
    "restricted": "⏳ Адпраўка зваротаў часова абмежавана.",
    "unknown_error": "⚠️ Адбылася памылка. Паспрабуй яшчэ раз.",
}
TEXTS["en"] = {
    "welcome": "🌑 <b>Welcome to Shadow of Fastiv 3.0!</b>\n\nHere Fastiv residents can anonymously share stories, ask questions, find people and discuss city events.\n\nChoose a section:",
    "new_request": "📨 <b>New submission</b>\n\nChoose a publication category:",
    "request_text": "✍️ Now send the submission text.\n\nYou may also attach a photo or video.",
    "request_sent": "✅ Your submission was sent to the administration.\n\nSubmission: <b>#{request_id}</b>\nStatus: 🕓 Under review.",
    "cancelled": "❌ Action cancelled.",
    "maintenance": "🛠 The bot is temporarily under maintenance.",
    "banned": "🚫 Your access to the bot is restricted.",
    "restricted": "⏳ Sending submissions is temporarily restricted.",
    "unknown_error": "⚠️ An error occurred. Please try again.",
}



def get_text(
    user_id,
    key,
    **kwargs,
):
    """
    Возвращает текст на языке пользователя.
    """

    user = get_user(
        user_id
    )

    language = (
        user["language"]
        if user and user["language"]
        else DEFAULT_LANGUAGE
    )

    language = language.lower()

    if language not in TEXTS:
        language = DEFAULT_LANGUAGE

    result = TEXTS[language].get(
        key,
        TEXTS[DEFAULT_LANGUAGE].get(
            key,
            "",
        ),
    )

    try:
        return result.format(
            **kwargs
        )

    except (KeyError, ValueError):
        log.exception(
            "Ошибка форматирования текста: %s",
            key,
        )

        return result


# ============================================================
# 42. ПОЛУЧЕНИЕ ДАННЫХ TELEGRAM-ПОЛЬЗОВАТЕЛЯ
# ============================================================


# ============================================================
# 41A. РАСШИРЕННАЯ ЛОКАЛИЗАЦИЯ ИНТЕРФЕЙСА
# ============================================================

LANGUAGE_LABELS = {
    "ru": "🇷🇺 Русский",
    "uk": "🇺🇦 Українська",
    "pl": "🇵🇱 Polski",
    "be": "🇧🇾 Беларуская",
    "en": "🇬🇧 English",
}

UI_TEXTS = {
    "ru": {
        "welcome": "🌑 <b>Добро пожаловать в Тень Фастова 3.0!</b>\n\nЗдесь жители Фастова могут анонимно делиться историями, задавать вопросы, искать людей и обсуждать события города.\n\nВыбери нужный раздел:",
        "new": "📨 Новое обращение",
        "anonymous": "🌑 Анонимные разделы",
        "community": "👥 Сообщество",
        "time": "🕰 Время",
        "requests": "📂 Мои обращения",
        "settings": "⚙️ Настройки",
        "rules": "📜 Правила",
        "admin": "🛡 Панель администратора",
        "language": "🌐 Язык",
        "notifications_on": "🔔 Уведомления: включены",
        "notifications_off": "🔕 Уведомления: выключены",
        "search": "🔎 Поиск публикаций",
        "favorites": "⭐ Сохранённые публикации",
        "profile": "👤 Профиль",
        "comments": "💬 Комментарии",
        "polls": "🗳 Опросы",
        "report": "🚩 Пожаловаться",
        "create_poll": "🗳 Создать опрос",
        "help": "ℹ️ Помощь",
        "back": "⬅️ Назад",
        "home": "⬅️ Главное меню",
        "cancel": "❌ Отмена",
        "choose_language": "🌐 <b>Выбери язык интерфейса:</b>",
        "language_changed": "Язык изменён.",
        "unknown_language": "Неизвестный язык.",
        "anonymous_title": "🌑 <b>АНОНИМНЫЕ РАЗДЕЛЫ</b>",
        "community_title": "👥 <b>СООБЩЕСТВО</b>",
        "time_title": "🕰 <b>ВРЕМЯ</b>",
        "community_suggest": "💡 Предложение",
        "secret_room": "🔐 Секретная комната",
        "secret_box": "📦 Секретный ящик",
        "capsule": "🕰 Капсула времени",
        "rating": "⭐ Рейтинг",
        "tasks": "🎯 Задания",
        "support": "💬 Поддержка",
        "save": "⭐ Сохранить",
        "saved": "⭐ Сохранено",
        "open": "Открыть публикацию",
        "add_comment": "💬 Комментировать",
        "no_comments": "Комментариев пока нет.",
        "comment_prompt": "💬 Напиши анонимный комментарий.",
        "comment_added": "✅ Комментарий добавлен.",
        "report_prompt": "🚩 Выбери причину жалобы.",
        "report_added": "✅ Жалоба отправлена модераторам.",
        "already_reported": "Эта публикация уже пожалована тобой.",
        "poll_question": "Напиши вопрос для опроса.",
        "poll_options": "Теперь отправь варианты через точку с запятой (;).",
        "poll_created": "✅ Опрос создан.",
        "poll_voted": "✅ Голос принят.",
        "poll_exists": "Ты уже голосовал в этом опросе.",
        "edit_prompt": "✏️ Отправь новый текст публикации.",
        "category_prompt": "📁 Выбери новую категорию.",
        "preview": "👁 Предварительный просмотр",
        "schedule_prompt": "🕒 Через сколько минут опубликовать? Введи число.",
        "scheduled": "🕒 Публикация поставлена в очередь.",
        "deleted": "🗑 Публикация удалена.",
        "admin_reply_prompt": "💬 Напиши анонимный ответ пользователю.",
        "admin_reply_sent": "✅ Анонимный ответ отправлен.",
    },
    "uk": {
        "welcome": "🌑 <b>Вітаємо у Тіні Фастова 3.0!</b>\n\nТут жителі Фастова можуть анонімно ділитися історіями, ставити запитання, шукати людей та обговорювати події міста.\n\nОбери потрібний розділ:",
        "new": "📨 Нове звернення", "anonymous": "🌑 Анонімні розділи", "community": "👥 Спільнота",
        "time": "🕰 Час", "requests": "📂 Мої звернення", "settings": "⚙️ Налаштування", "rules": "📜 Правила",
        "admin": "🛡 Панель адміністратора", "language": "🌐 Мова", "notifications_on": "🔔 Сповіщення: увімкнені",
        "notifications_off": "🔕 Сповіщення: вимкнені", "search": "🔎 Пошук публікацій", "favorites": "⭐ Збережені публікації",
        "profile": "👤 Профіль", "comments": "💬 Коментарі", "polls": "🗳 Опитування", "report": "🚩 Поскаржитися",
        "create_poll": "🗳 Створити опитування", "help": "ℹ️ Допомога", "back": "⬅️ Назад", "home": "⬅️ Головне меню",
        "cancel": "❌ Скасувати", "choose_language": "🌐 <b>Обери мову інтерфейсу:</b>", "language_changed": "Мову змінено.",
        "unknown_language": "Невідома мова.", "anonymous_title": "🌑 <b>АНОНІМНІ РОЗДІЛИ</b>",
        "community_title": "👥 <b>СПІЛЬНОТА</b>", "time_title": "🕰 <b>ЧАС</b>", "community_suggest": "💡 Пропозиція",
        "secret_room": "🔐 Таємна кімната", "secret_box": "📦 Таємна скринька", "capsule": "🕰 Капсула часу",
        "rating": "⭐ Рейтинг", "tasks": "🎯 Завдання", "support": "💬 Підтримка", "save": "⭐ Зберегти",
        "saved": "⭐ Збережено", "open": "Відкрити публікацію", "add_comment": "💬 Коментувати",
        "no_comments": "Коментарів поки немає.", "comment_prompt": "💬 Напиши анонімний коментар.",
        "comment_added": "✅ Коментар додано.", "report_prompt": "🚩 Обери причину скарги.",
        "report_added": "✅ Скаргу надіслано модераторам.", "already_reported": "Ти вже скаржився на цю публікацію.",
        "poll_question": "Напиши питання для опитування.", "poll_options": "Тепер надішли варіанти через крапку з комою (;).",
        "poll_created": "✅ Опитування створено.", "poll_voted": "✅ Голос прийнято.", "poll_exists": "Ти вже голосував у цьому опитуванні.",
        "edit_prompt": "✏️ Надішли новий текст публікації.", "category_prompt": "📁 Обери нову категорію.",
        "preview": "👁 Попередній перегляд", "schedule_prompt": "🕒 Через скільки хвилин опублікувати? Введи число.",
        "scheduled": "🕒 Публікацію поставлено в чергу.", "deleted": "🗑 Публікацію видалено.",
        "admin_reply_prompt": "💬 Напиши анонімну відповідь користувачу.", "admin_reply_sent": "✅ Анонімну відповідь надіслано.",
    },
    "pl": {
        "welcome": "🌑 <b>Witamy w Cieniu Fastowa 3.0!</b>\n\nMieszkańcy Fastowa mogą tutaj anonimowo dzielić się historiami, zadawać pytania, szukać osób i rozmawiać o wydarzeniach miasta.\n\nWybierz sekcję:",
        "new": "📨 Nowe zgłoszenie", "anonymous": "🌑 Sekcje anonimowe", "community": "👥 Społeczność",
        "time": "🕰 Czas", "requests": "📂 Moje zgłoszenia", "settings": "⚙️ Ustawienia", "rules": "📜 Zasady",
        "admin": "🛡 Panel administratora", "language": "🌐 Język", "notifications_on": "🔔 Powiadomienia: włączone",
        "notifications_off": "🔕 Powiadomienia: wyłączone", "search": "🔎 Szukaj publikacji", "favorites": "⭐ Zapisane publikacje",
        "profile": "👤 Profil", "comments": "💬 Komentarze", "polls": "🗳 Ankiety", "report": "🚩 Zgłoś",
        "create_poll": "🗳 Utwórz ankietę", "help": "ℹ️ Pomoc", "back": "⬅️ Wstecz", "home": "⬅️ Menu główne",
        "cancel": "❌ Anuluj", "choose_language": "🌐 <b>Wybierz język interfejsu:</b>", "language_changed": "Język zmieniony.",
        "unknown_language": "Nieznany język.", "anonymous_title": "🌑 <b>SEKCJE ANONIMOWE</b>",
        "community_title": "👥 <b>SPOŁECZNOŚĆ</b>", "time_title": "🕰 <b>CZAS</b>", "community_suggest": "💡 Sugestia",
        "secret_room": "🔐 Tajny pokój", "secret_box": "📦 Tajna skrzynka", "capsule": "🕰 Kapsuła czasu",
        "rating": "⭐ Ranking", "tasks": "🎯 Zadania", "support": "💬 Wsparcie", "save": "⭐ Zapisz",
        "saved": "⭐ Zapisano", "open": "Otwórz publikację", "add_comment": "💬 Skomentuj",
        "no_comments": "Brak komentarzy.", "comment_prompt": "💬 Napisz anonimowy komentarz.", "comment_added": "✅ Komentarz dodany.",
        "report_prompt": "🚩 Wybierz powód zgłoszenia.", "report_added": "✅ Zgłoszenie wysłane do moderatorów.",
        "already_reported": "Ta publikacja została już przez Ciebie zgłoszona.", "poll_question": "Napisz pytanie ankiety.",
        "poll_options": "Wyślij teraz opcje oddzielone średnikiem (;).", "poll_created": "✅ Ankieta utworzona.",
        "poll_voted": "✅ Głos zapisany.", "poll_exists": "Już głosowałeś w tej ankiecie.", "edit_prompt": "✏️ Wyślij nowy tekst publikacji.",
        "category_prompt": "📁 Wybierz nową kategorię.", "preview": "👁 Podgląd", "schedule_prompt": "🕒 Za ile minut opublikować? Wpisz liczbę.",
        "scheduled": "🕒 Publikacja dodana do kolejki.", "deleted": "🗑 Publikacja usunięta.",
        "admin_reply_prompt": "💬 Napisz anonimową odpowiedź użytkownikowi.", "admin_reply_sent": "✅ Anonimowa odpowiedź wysłana.",
    },
    "be": {
        "welcome": "🌑 <b>Вітаем у Цені Фастова 3.0!</b>\n\nТут жыхары Фастова могуць ананімна дзяліцца гісторыямі, задаваць пытанні, шукаць людзей і абмяркоўваць падзеі горада.\n\nВыберы раздзел:",
        "new": "📨 Новае зварот", "anonymous": "🌑 Ананімныя раздзелы", "community": "👥 Супольнасць",
        "time": "🕰 Час", "requests": "📂 Мае звароты", "settings": "⚙️ Налады", "rules": "📜 Правілы",
        "admin": "🛡 Панэль адміністратара", "language": "🌐 Мова", "notifications_on": "🔔 Апавяшчэнні: уключаны",
        "notifications_off": "🔕 Апавяшчэнні: выключаны", "search": "🔎 Пошук публікацый", "favorites": "⭐ Захаваныя публікацыі",
        "profile": "👤 Профіль", "comments": "💬 Каментары", "polls": "🗳 Апытанні", "report": "🚩 Паскардзіцца",
        "create_poll": "🗳 Стварыць апытанне", "help": "ℹ️ Дапамога", "back": "⬅️ Назад", "home": "⬅️ Галоўнае меню",
        "cancel": "❌ Адмена", "choose_language": "🌐 <b>Выберы мову інтэрфейсу:</b>", "language_changed": "Мова зменена.",
        "unknown_language": "Невядомая мова.", "anonymous_title": "🌑 <b>АНАНІМНЫЯ РАЗДЗЕЛЫ</b>",
        "community_title": "👥 <b>СУПОЛЬНАСЦЬ</b>", "time_title": "🕰 <b>ЧАС</b>", "community_suggest": "💡 Прапанова",
        "secret_room": "🔐 Сакрэтны пакой", "secret_box": "📦 Сакрэтная скрыня", "capsule": "🕰 Капсула часу",
        "rating": "⭐ Рэйтынг", "tasks": "🎯 Заданні", "support": "💬 Падтрымка", "save": "⭐ Захаваць",
        "saved": "⭐ Захавана", "open": "Адкрыць публікацыю", "add_comment": "💬 Каментаваць",
        "no_comments": "Каментароў пакуль няма.", "comment_prompt": "💬 Напішы ананімны каментар.", "comment_added": "✅ Каментар дададзены.",
        "report_prompt": "🚩 Выберы прычыну скаргі.", "report_added": "✅ Скарга адпраўлена мадэратарам.",
        "already_reported": "На гэтую публікацыю ты ўжо скардзіўся.", "poll_question": "Напішы пытанне для апытання.",
        "poll_options": "Адпраў варыянты праз кропку з коскай (;).", "poll_created": "✅ Апытанне створана.",
        "poll_voted": "✅ Голас прыняты.", "poll_exists": "Ты ўжо галасаваў у гэтым апытанні.", "edit_prompt": "✏️ Адпраў новы тэкст публікацыі.",
        "category_prompt": "📁 Выберы новую катэгорыю.", "preview": "👁 Папярэдні прагляд", "schedule_prompt": "🕒 Праз колькі хвілін апублікаваць? Увядзі лік.",
        "scheduled": "🕒 Публікацыя пастаўлена ў чаргу.", "deleted": "🗑 Публікацыя выдалена.",
        "admin_reply_prompt": "💬 Напішы ананімны адказ карыстальніку.", "admin_reply_sent": "✅ Ананімны адказ адпраўлены.",
    },
    "en": {
        "welcome": "🌑 <b>Welcome to Shadow of Fastiv 3.0!</b>\n\nFastiv residents can anonymously share stories, ask questions, look for people and discuss city events here.\n\nChoose a section:",
        "new": "📨 New submission", "anonymous": "🌑 Anonymous sections", "community": "👥 Community",
        "time": "🕰 Time", "requests": "📂 My submissions", "settings": "⚙️ Settings", "rules": "📜 Rules",
        "admin": "🛡 Admin panel", "language": "🌐 Language", "notifications_on": "🔔 Notifications: on",
        "notifications_off": "🔕 Notifications: off", "search": "🔎 Search publications", "favorites": "⭐ Saved publications",
        "profile": "👤 Profile", "comments": "💬 Comments", "polls": "🗳 Polls", "report": "🚩 Report",
        "create_poll": "🗳 Create poll", "help": "ℹ️ Help", "back": "⬅️ Back", "home": "⬅️ Main menu",
        "cancel": "❌ Cancel", "choose_language": "🌐 <b>Choose interface language:</b>", "language_changed": "Language changed.",
        "unknown_language": "Unknown language.", "anonymous_title": "🌑 <b>ANONYMOUS SECTIONS</b>",
        "community_title": "👥 <b>COMMUNITY</b>", "time_title": "🕰 <b>TIME</b>", "community_suggest": "💡 Suggestion",
        "secret_room": "🔐 Secret room", "secret_box": "📦 Secret box", "capsule": "🕰 Time capsule",
        "rating": "⭐ Rating", "tasks": "🎯 Tasks", "support": "💬 Support", "save": "⭐ Save",
        "saved": "⭐ Saved", "open": "Open publication", "add_comment": "💬 Comment",
        "no_comments": "No comments yet.", "comment_prompt": "💬 Write an anonymous comment.", "comment_added": "✅ Comment added.",
        "report_prompt": "🚩 Choose a report reason.", "report_added": "✅ Report sent to moderators.",
        "already_reported": "You have already reported this publication.", "poll_question": "Write the poll question.",
        "poll_options": "Now send options separated by semicolons (;).", "poll_created": "✅ Poll created.",
        "poll_voted": "✅ Vote recorded.", "poll_exists": "You have already voted in this poll.", "edit_prompt": "✏️ Send the new publication text.",
        "category_prompt": "📁 Choose a new category.", "preview": "👁 Preview", "schedule_prompt": "🕒 Publish after how many minutes? Enter a number.",
        "scheduled": "🕒 Publication added to the queue.", "deleted": "🗑 Publication deleted.",
        "admin_reply_prompt": "💬 Write an anonymous reply to the user.", "admin_reply_sent": "✅ Anonymous reply sent.",
    },
}

def user_language(user_id):
    user = get_user(user_id)
    lang = (user["language"] if user and user["language"] else DEFAULT_LANGUAGE).lower()
    return lang if lang in SUPPORTED_LANGUAGES else DEFAULT_LANGUAGE

def ui(user_id, key, **kwargs):
    lang = user_language(user_id)
    text = UI_TEXTS.get(lang, UI_TEXTS["ru"]).get(key, UI_TEXTS["ru"].get(key, key))
    try:
        return text.format(**kwargs)
    except (KeyError, ValueError):
        return text

def get_effective_user(update):
    """
    Безопасно получает пользователя из Update.
    """

    if update is None:
        return None

    return update.effective_user


def get_effective_chat(update):
    """
    Безопасно получает чат.
    """

    if update is None:
        return None

    return update.effective_chat


def get_effective_message(update):
    """
    Возвращает сообщение или None.
    """

    if update is None:
        return None

    return update.effective_message


# ============================================================
# 43. ОБНОВЛЕНИЕ ПОСЛЕДНЕЙ АКТИВНОСТИ
# ============================================================

def update_last_seen(user_id):
    """
    Обновляет время последней активности.
    """

    db_execute(
        """
        UPDATE users
        SET last_seen = ?
        WHERE id = ?
        """,
        (
            utc_iso(),
            int(user_id),
        ),
    )


# ============================================================
# 44. РЕГИСТРАЦИЯ И ПРОВЕРКА ДОСТУПА
# ============================================================

async def register_and_check(
    update,
    context,
):
    """
    Регистрирует пользователя и проверяет доступ.

    Возвращает True, если обработку можно продолжать.
    """

    user = get_effective_user(
        update
    )

    message = get_effective_message(
        update
    )

    if user is None or message is None:
        return False

    register_user(
        user
    )

    update_last_seen(
        user.id
    )

    allowed, reason = can_access_bot(
        user.id
    )

    if allowed:
        return True

    await message.reply_text(
        get_access_error(reason)
    )

    return False


# ============================================================
# 45. СОХРАНЕНИЕ РЕЖИМА ПОЛЬЗОВАТЕЛЯ
# ============================================================

def set_user_mode(
    user_id,
    mode,
    data=None,
):
    """
    Сохраняет текущий режим пользователя.
    """

    serialized_data = json.dumps(
        data or {},
        ensure_ascii=False,
    )

    db_execute(
        """
        INSERT INTO user_sessions(
            user_id,
            mode,
            data,
            updated
        )
        VALUES(?, ?, ?, ?)

        ON CONFLICT(user_id)
        DO UPDATE SET
            mode = excluded.mode,
            data = excluded.data,
            updated = excluded.updated
        """,
        (
            int(user_id),
            str(mode),
            serialized_data,
            utc_iso(),
        ),
    )


def get_user_session(user_id):
    """
    Получает сохранённый режим пользователя.
    """

    row = db_fetchone(
        """
        SELECT *
        FROM user_sessions
        WHERE user_id = ?
        """,
        (int(user_id),),
    )

    if row is None:
        return {
            "mode": None,
            "data": {},
        }

    try:
        data = json.loads(
            row["data"] or "{}"
        )

    except (
        ValueError,
        TypeError,
    ):
        data = {}

    if not isinstance(data, dict):
        data = {}

    return {
        "mode": row["mode"],
        "data": data,
    }


def clear_user_mode(user_id):
    """
    Удаляет текущий режим пользователя.
    """

    db_execute(
        """
        DELETE FROM user_sessions
        WHERE user_id = ?
        """,
        (int(user_id),),
    )


def update_user_session_data(
    user_id,
    **kwargs,
):
    """
    Обновляет отдельные поля режима.
    """

    session = get_user_session(
        user_id
    )

    data = session["data"]

    data.update(
        kwargs
    )

    set_user_mode(
        user_id,
        session["mode"],
        data,
    )


# ============================================================
# 46. УНИВЕРСАЛЬНОЕ ОТВЕТНОЕ СООБЩЕНИЕ
# ============================================================

async def safe_reply(
    update,
    text,
    reply_markup=None,
    parse_mode=ParseMode.HTML,
):
    """
    Отправляет ответ с обработкой ошибок.
    """

    message = get_effective_message(
        update
    )

    if message is None:
        return None

    try:

        return await message.reply_text(
            text,
            reply_markup=reply_markup,
            parse_mode=parse_mode,
            disable_web_page_preview=True,
        )

    except TelegramError:

        log.exception(
            "Не удалось отправить ответ пользователю."
        )

        return None


async def safe_send(
    context,
    chat_id,
    text,
    reply_markup=None,
    parse_mode=ParseMode.HTML,
):
    """
    Отправляет сообщение в указанный чат.
    """

    try:

        return await context.bot.send_message(
            chat_id=chat_id,
            text=text,
            reply_markup=reply_markup,
            parse_mode=parse_mode,
            disable_web_page_preview=True,
        )

    except TelegramError:

        log.exception(
            "Не удалось отправить сообщение в чат %s.",
            chat_id,
        )

        return None


# ============================================================
# 47. ГЛАВНОЕ МЕНЮ
# ============================================================

async def show_main_menu(
    update,
    context,
    edit=False,
):
    """
    Показывает главное меню.
    """

    user = get_effective_user(
        update
    )

    if user is None:
        return

    text = get_text(
        user.id,
        "welcome",
    )

    keyboard = main_keyboard(
        user.id
    )

    query = update.callback_query

    if edit and query:

        try:

            await query.edit_message_text(
                text,
                reply_markup=keyboard,
                parse_mode=ParseMode.HTML,
            )

            return

        except BadRequest as error:

            if "Message is not modified" in str(error):
                return

            log.warning(
                "Не удалось обновить меню: %s",
                error,
            )

    await safe_reply(
        update,
        text,
        reply_markup=keyboard,
    )


# ============================================================
# 48. КОМАНДА START
# ============================================================

async def start_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    """
    /start
    """

    if not await register_and_check(
        update,
        context,
    ):
        return

    user = update.effective_user

    await show_main_menu(
        update,
        context,
    )

    log.info(
        "Пользователь %s открыл бота.",
        user.id,
    )


# ============================================================
# 49. КОМАНДА HELP
# ============================================================

async def help_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    """
    /help
    """

    if not await register_and_check(
        update,
        context,
    ):
        return

    text = (
        "ℹ️ <b>Помощь по боту</b>\n\n"
        "📨 <b>Новое обращение</b> — отправить "
        "анонимную публикацию.\n\n"
        "📂 <b>Мои обращения</b> — посмотреть "
        "статусы своих сообщений.\n\n"
        "👥 <b>Сообщество</b> — обсуждения, "
        "предложения и голосования.\n\n"
        "🎮 <b>Игры</b> — загадки и другие "
        "развлекательные функции.\n\n"
        "⚙️ <b>Настройки</b> — язык и уведомления.\n\n"
        "Если возникла проблема, напиши администрации "
        "через соответствующий раздел."
    )

    await safe_reply(
        update,
        text,
        reply_markup=back_keyboard(),
    )


# ============================================================
# 50. КОМАНДА ID
# ============================================================

async def id_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    """
    /id
    """

    user = get_effective_user(
        update
    )

    if user is None:
        return

    await safe_reply(
        update,
        f"Твой Telegram ID: <code>{user.id}</code>",
    )


# ============================================================
# 51. ПРАВИЛА СООБЩЕСТВА
# ============================================================

RULES_TEXT = (
    "📜 <b>ПРАВИЛА «ТЕНЬ ФАСТОВА»</b>\n\n"

    "<b>1. Личные границы.</b>\n"
    "Не публикуй фотографии и видео конкретных людей "
    "без их согласия. Не раскрывай чужие личные данные.\n\n"

    "<b>2. Незаконная реклама.</b>\n"
    "Запрещена незаконная реклама, включая казино "
    "и магазины товаров с возрастными ограничениями.\n\n"

    "<b>3. Недопустимый контент.</b>\n"
    "Запрещены материалы откровенного характера "
    "и видео с тяжёлыми телесными травмами.\n\n"

    "<b>4. Спам.</b>\n"
    "Не отправляй одинаковые сообщения, бессмысленные "
    "повторения и массовую рекламу.\n\n"

    "<b>5. Угрозы и шантаж.</b>\n"
    "Запрещены угрозы, шантаж и преследование "
    "пользователей и администрации.\n\n"

    "<b>6. Работа администрации.</b>\n"
    "Соблюдай правила и инструкции модераторов.\n\n"

    "<b>7. Модерация.</b>\n"
    "Администрация и владелец имеют право принять, "
    "отклонить или удалить публикацию.\n\n"

    "⚠️ <b>Важно:</b> ответственность за отправленный "
    "контент несёт пользователь. Отправка обращения "
    "не гарантирует его публикацию."
)


async def rules_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    """
    /rules
    """

    if not await register_and_check(
        update,
        context,
    ):
        return

    await safe_reply(
        update,
        RULES_TEXT,
        reply_markup=back_keyboard(),
    )


# ============================================================
# 52. НАЧАЛО СОЗДАНИЯ ОБРАЩЕНИЯ
# ============================================================

async def begin_new_request(
    update,
    context,
    edit=False,
):
    """
    Начинает создание нового обращения.
    """

    user = get_effective_user(
        update
    )

    if user is None:
        return

    allowed, reason = can_submit_requests(
        user.id
    )

    if not allowed:

        text = get_access_error(
            reason
        )

        if update.callback_query:

            await update.callback_query.answer(
                text,
                show_alert=True,
            )

        else:

            await safe_reply(
                update,
                text,
            )

        return

    set_user_mode(
        user.id,
        "select_category",
        {},
    )

    text = get_text(
        user.id,
        "new_request",
    )

    query = update.callback_query

    if edit and query:

        try:

            await query.edit_message_text(
                text,
                reply_markup=categories_keyboard(user.id),
                parse_mode=ParseMode.HTML,
            )

            return

        except TelegramError:
            pass

    await safe_reply(
        update,
        text,
        reply_markup=categories_keyboard(user.id),
    )


# ============================================================
# 53. ВЫБОР КАТЕГОРИИ
# ============================================================

async def choose_request_category(
    update,
    context,
    category,
):
    """
    Сохраняет выбранную категорию.
    """

    query = update.callback_query

    user = update.effective_user

    if query is None or user is None:
        return

    if not is_valid_category(category):

        await query.answer(
            "Неизвестная категория.",
            show_alert=True,
        )

        return

    allowed, reason = can_submit_requests(
        user.id
    )

    if not allowed:

        await query.answer(
            get_access_error(reason),
            show_alert=True,
        )

        return

    set_user_mode(
        user.id,
        "new_request",
        {
            "category": category,
        },
    )

    await query.answer()

    try:

        await query.edit_message_text(
            get_text(
                user.id,
                "request_text",
            ),
            reply_markup=cancel_keyboard(),
            parse_mode=ParseMode.HTML,
        )

    except TelegramError:

        await safe_send(
            context,
            user.id,
            get_text(
                user.id,
                "request_text",
            ),
            reply_markup=cancel_keyboard(),
        )


# ============================================================
# 54. СОЗДАНИЕ ОБРАЩЕНИЯ В БАЗЕ
# ============================================================

def create_request(
    user_id,
    category,
    content=None,
    media_type=None,
    file_id=None,
    file_unique_id=None,
):
    """
    Создаёт обращение в базе данных.
    """

    if not is_valid_category(
        category
    ):
        raise ValueError(
            "Неправильная категория обращения."
        )

    content = clean_text(
        content,
        MAX_MESSAGE_LENGTH,
    )

    if not content and not file_id:
        raise ValueError(
            "Обращение не может быть пустым."
        )

    created = utc_iso()

    with db_transaction() as connection:

        cursor = connection.execute(
            """
            INSERT INTO requests(
                user_id,
                category,
                content,
                media_type,
                file_id,
                file_unique_id,
                status,
                created,
                updated,
                is_anonymous
            )
            VALUES(
                ?, ?, ?, ?, ?, ?, 'pending', ?, ?, 1
            )
            """,
            (
                int(user_id),
                category,
                content,
                media_type,
                file_id,
                file_unique_id,
                created,
                created,
            ),
        )

        request_id = cursor.lastrowid

        connection.execute(
            """
            UPDATE users
            SET total_requests = total_requests + 1,
                last_request_at = ?
            WHERE id = ?
            """,
            (
                created,
                int(user_id),
            ),
        )

        connection.execute(
            """
            INSERT OR IGNORE INTO user_statistics(
                user_id,
                last_updated
            )
            VALUES(?, ?)
            """,
            (
                int(user_id),
                created,
            ),
        )

        connection.execute(
            """
            UPDATE user_statistics
            SET submitted = submitted + 1,
                last_updated = ?
            WHERE user_id = ?
            """,
            (
                created,
                int(user_id),
            ),
        )

    return int(request_id)


# ============================================================
# 55. ПОЛУЧЕНИЕ ЧАТА АДМИНИСТРАТОРОВ
# ============================================================

def get_admin_chat_id():
    """
    Получает ID отдельного чата администрации.
    """

    value = get_setting(
        "admin_chat",
        "",
    )

    # Совместимость со старыми версиями, где ключ назывался
    # admin_chat_id. Основным ключом остаётся admin_chat.
    if not value:
        value = get_setting(
            "admin_chat_id",
            "",
        )

    if not value:
        return None

    try:
        return int(value)

    except (
        ValueError,
        TypeError,
    ):
        return None


# ============================================================
# 56. КЛАВИАТУРА МОДЕРАЦИИ
# ============================================================

def moderation_keyboard(request_id):
    """
    Кнопки модерации обращения.
    """

    request_id = int(
        request_id
    )

    return InlineKeyboardMarkup(
        [

            [
                button(
                    "✅ Принять",
                    f"moderate:accept:{request_id}",
                ),

                button(
                    "❌ Отклонить",
                    f"moderate:reject:{request_id}",
                ),
            ],

            [
                button(
                    "⚠️ Предупреждение",
                    f"moderate:warn:{request_id}",
                ),

                button(
                    "⭐ Приоритет",
                    f"moderate:priority:{request_id}",
                ),
            ],


        ]
    )


# ============================================================
# 57. ПРЕДСТАВЛЕНИЕ ОБРАЩЕНИЯ АДМИНИСТРАТОРАМ
# ============================================================

def build_admin_request_text(request_id):
    """
    Формирует текст обращения для модерации.
    """

    request = get_request(
        request_id
    )

    if request is None:
        return None

    user = get_user(
        request["user_id"]
    )

    username = (
        user["username"]
        if user and user["username"]
        else "не указан"
    )

    first_name = (
        user["first_name"]
        if user and user["first_name"]
        else "неизвестно"
    )

    content = escape_html(
        request["content"] or "Медиа без текста"
    )

    return (
        "📨 <b>НОВОЕ ОБРАЩЕНИЕ</b>\n\n"

        f"🆔 Номер: <code>#{request['id']}</code>\n"

        f"📁 Категория: "
        f"{escape_html(get_category_title(request['category']))}\n\n"

        f"👤 Имя отправителя: "
        f"{escape_html(first_name)}\n"

        f"🔗 Username: "
        f"{escape_html('@' + username if username != 'не указан' else username)}\n"

        f"🆔 Telegram ID: "
        f"<code>{request['user_id']}</code>\n\n"

        f"📝 <b>Содержание:</b>\n{content}\n\n"

        f"📅 Создано: "
        f"{escape_html(format_datetime(request['created']))}\n"

        "🔒 В публичную публикацию сведения об авторе "
        "не включаются."
    )


# ============================================================
# 58. ОТПРАВКА ОБРАЩЕНИЯ АДМИНИСТРАТОРАМ
# ============================================================

async def send_request_to_admins(
    context,
    request_id,
):
    """
    Отправляет очередь модерации только в настроенный административный чат.
    Личные сообщения владельцу и администраторам здесь не используются.
    """

    request = get_request(
        request_id
    )

    if request is None:
        return False

    text = build_admin_request_text(
        request_id
    )

    if not text:
        return False

    keyboard = moderation_keyboard(
        request_id
    )

    delivered = False

    admin_chat_id = get_admin_chat_id()

    if admin_chat_id:

        try:

            if request["media_type"] == "photo" and request["file_id"]:

                await context.bot.send_photo(
                    chat_id=admin_chat_id,
                    photo=request["file_id"],
                    caption=text,
                    reply_markup=keyboard,
                    parse_mode=ParseMode.HTML,
                )

            elif request["media_type"] == "video" and request["file_id"]:

                await context.bot.send_video(
                    chat_id=admin_chat_id,
                    video=request["file_id"],
                    caption=text,
                    reply_markup=keyboard,
                    parse_mode=ParseMode.HTML,
                )

            else:

                await context.bot.send_message(
                    chat_id=admin_chat_id,
                    text=text,
                    reply_markup=keyboard,
                    parse_mode=ParseMode.HTML,
                )

            delivered = True

        except TelegramError:

            log.exception(
                "Не удалось отправить обращение в админский чат."
            )

    # ВАЖНО: обращения на модерацию отправляются ТОЛЬКО
    # в настроенный административный чат. Личные сообщения
    # владельцу и администраторам здесь намеренно не используются.

    if not delivered:

        log.error(
            "Обращение #%s не удалось отправить ни одному админу.",
            request_id,
        )

    return delivered


# ============================================================
# 59. ПОДТВЕРЖДЕНИЕ ОТПРАВКИ ОБРАЩЕНИЯ
# ============================================================

async def finish_request_submission(
    update,
    context,
    content,
    media_type=None,
    file_id=None,
    file_unique_id=None,
):
    """
    Проверяет данные и создаёт заявку.
    """

    user = update.effective_user

    if user is None:
        return

    allowed, reason = can_submit_requests(
        user.id
    )

    if not allowed:

        await safe_reply(
            update,
            get_access_error(reason),
        )

        clear_user_mode(
            user.id
        )

        return

    session = get_user_session(
        user.id
    )

    if session["mode"] != "new_request":

        await safe_reply(
            update,
            "Сначала выбери категорию обращения.",
            reply_markup=main_keyboard(user.id),
        )

        return

    category = session["data"].get(
        "category"
    )

    if not is_valid_category(category):

        clear_user_mode(
            user.id
        )

        await safe_reply(
            update,
            "Категория не определена. Начни заново.",
            reply_markup=main_keyboard(user.id),
        )

        return

    valid, result = validate_request_text(
        content
    ) if content else (
        bool(file_id),
        content or "",
    )

    if not valid:

        await safe_reply(
            update,
            result,
        )

        return

    if content:
        content = result

    try:

        request_id = create_request(
            user_id=user.id,
            category=category,
            content=content,
            media_type=media_type,
            file_id=file_id,
            file_unique_id=file_unique_id,
        )

    except Exception:

        log.exception(
            "Не удалось создать обращение пользователя %s.",
            user.id,
        )

        await safe_reply(
            update,
            "⚠️ Не удалось сохранить обращение. "
            "Попробуй ещё раз.",
        )

        return

    clear_user_mode(
        user.id
    )

    await safe_reply(
        update,
        get_text(
            user.id,
            "request_sent",
            request_id=request_id,
        ),
        reply_markup=main_keyboard(
            user.id
        ),
    )

    delivered = await send_request_to_admins(
        context,
        request_id,
    )

    if not delivered:

        log.error(
            "Заявка #%s сохранена, но администраторам "
            "не удалось доставить уведомление.",
            request_id,
        )

        await safe_send(
            context,
            user.id,
            "⚠️ Обращение сохранено, но уведомление "
            "администрации не доставлено. "
            "Оно останется в очереди модерации.",
        )

    log_action(
        user.id,
        "request_created",
        f"Категория: {category}",
        request_id=request_id,
    )


# ============================================================
# 60. ОБРАБОТКА ТЕКСТОВОГО ОБРАЩЕНИЯ
# ============================================================

async def handle_new_request_text(
    update,
    context,
):
    """
    Обрабатывает текст, если пользователь находится
    в режиме создания обращения.
    """

    user = update.effective_user

    message = update.effective_message

    if user is None or message is None:
        return

    text = clean_text(
        message.text or "",
        MAX_MESSAGE_LENGTH,
    )

    if not text:
        await safe_reply(
            update,
            "Отправь текст обращения.",
        )

        return

    await finish_request_submission(
        update,
        context,
        content=text,
    )


# ============================================================
# 61. ОБРАБОТКА МЕДИА ОБРАЩЕНИЯ
# ============================================================

async def handle_new_request_media(
    update,
    context,
):
    """
    Обрабатывает фотографию или видео обращения.
    """

    user = update.effective_user

    message = update.effective_message

    if user is None or message is None:
        return

    if not media_size_allowed(message):

        await safe_reply(
            update,
            f"Размер файла превышает "
            f"{MAX_MEDIA_SIZE_MB} МБ.",
        )

        return

    media_type, file_id, unique_id = (
        get_message_media(message)
    )

    if media_type not in (
        "photo",
        "video",
    ):

        await safe_reply(
            update,
            "В этой версии обращений поддерживаются "
            "фотографии и видео.",
        )

        return

    caption = clean_text(
        message.caption or "",
        MAX_MESSAGE_LENGTH,
    )

    await finish_request_submission(
        update,
        context,
        content=caption,
        media_type=media_type,
        file_id=file_id,
        file_unique_id=unique_id,
    )


# ============================================================
# 62. ОТМЕНА ТЕКУЩЕГО ДЕЙСТВИЯ
# ============================================================

async def cancel_action(
    update,
    context,
):
    """
    Отменяет текущий пользовательский режим.
    """

    user = update.effective_user

    if user is None:
        return

    clear_user_mode(
        user.id
    )

    query = update.callback_query

    if query:

        await query.answer(
            "Действие отменено."
        )

        try:

            await query.edit_message_text(
                get_text(
                    user.id,
                    "cancelled",
                ),
                reply_markup=back_keyboard(),
            )

        except TelegramError:
            pass

        return

    await safe_reply(
        update,
        get_text(
            user.id,
            "cancelled",
        ),
        reply_markup=main_keyboard(
            user.id
        ),
    )


# ============================================================
# 63. МОИ ОБРАЩЕНИЯ
# ============================================================

async def show_my_requests(
    update,
    context,
    page=0,
):
    """
    Показывает обращения пользователя.
    """

    user = update.effective_user

    if user is None:
        return

    page = max(
        0,
        int(page),
    )

    offset = (
        page * REQUESTS_PER_PAGE
    )

    requests = get_user_requests(
        user.id,
        REQUESTS_PER_PAGE + 1,
        offset,
    )

    total_row = db_fetchone(
        """
        SELECT COUNT(*) AS total
        FROM requests
        WHERE user_id = ?
        """,
        (user.id,),
    )

    total = int(
        total_row["total"]
        if total_row
        else 0
    )

    if total == 0:

        text = (
            "📂 <b>Мои обращения</b>\n\n"
            "Ты пока не отправлял обращения."
        )

        keyboard = InlineKeyboardMarkup(
            [
                [
                    button(
                        "📨 Создать обращение",
                        "new_request",
                    ),
                ],
                [
                    button(
                        "⬅️ В главное меню",
                        "home",
                    ),
                ],
            ]
        )

        if update.callback_query:

            await update.callback_query.edit_message_text(
                text,
                reply_markup=keyboard,
                parse_mode=ParseMode.HTML,
            )

        else:

            await safe_reply(
                update,
                text,
                reply_markup=keyboard,
            )

        return

    visible = requests[
        :REQUESTS_PER_PAGE
    ]

    lines = [
        "📂 <b>Мои обращения</b>",
        "",
        f"Всего: {total}",
        "",
    ]

    rows = []

    for request in visible:

        request_id = request["id"]

        category = get_category_title(
            request["category"]
        )

        status = get_request_status_text(
            request["status"]
        )

        lines.append(
            f"#{request_id} — "
            f"{escape_html(category)}\n"
            f"{escape_html(status)}"
        )

        rows.append(
            [
                button(
                    f"Открыть #{request_id}",
                    f"request:view:{request_id}",
                ),
            ]
        )

    navigation = []

    if page > 0:

        navigation.append(
            button(
                "⬅️ Назад",
                f"my_requests:{page - 1}",
            )
        )

    if len(requests) > REQUESTS_PER_PAGE:

        navigation.append(
            button(
                "Вперёд ➡️",
                f"my_requests:{page + 1}",
            )
        )

    if navigation:
        rows.append(
            navigation
        )

    rows.append(
        [
            button(
                "⬅️ В главное меню",
                "home",
            ),
        ]
    )

    keyboard = InlineKeyboardMarkup(
        rows
    )

    text = "\n".join(
        lines
    )

    query = update.callback_query

    if query:

        try:

            await query.edit_message_text(
                text,
                reply_markup=keyboard,
                parse_mode=ParseMode.HTML,
            )

        except BadRequest as error:

            if "Message is not modified" not in str(error):
                raise

    else:

        await safe_reply(
            update,
            text,
            reply_markup=keyboard,
        )


# ============================================================
# 64. ПРОСМОТР ОДНОГО ОБРАЩЕНИЯ
# ============================================================

async def show_my_request(
    update,
    context,
    request_id,
):
    """
    Показывает подробности собственного обращения.
    """

    user = update.effective_user

    query = update.callback_query

    if user is None or query is None:
        return

    request = get_request(
        request_id
    )

    if request is None:

        await query.answer(
            "Обращение не найдено.",
            show_alert=True,
        )

        return

    if (
        request["user_id"] != user.id
        and not is_admin(user.id)
    ):

        await query.answer(
            "Это не твоё обращение.",
            show_alert=True,
        )

        return

    content = escape_html(
        request["content"] or "Медиа без текста"
    )

    text = (
        f"📨 <b>Обращение #{request['id']}</b>\n\n"

        f"📁 Категория: "
        f"{escape_html(get_category_title(request['category']))}\n\n"

        f"📊 Статус: "
        f"{escape_html(get_request_status_text(request['status']))}\n\n"

        f"📅 Создано: "
        f"{escape_html(format_datetime(request['created']))}\n\n"

        f"📝 <b>Текст:</b>\n"
        f"{content}"
    )

    if request["status"] == "rejected":

        reason = escape_html(
            request["rejection_reason"]
            or "Причина не указана."
        )

        text += (
            "\n\n❌ <b>Причина отклонения:</b>\n"
            f"{reason}"
        )

    rows = []

    if request["status"] == "pending":

        rows.append(
            [
                button(
                    "❌ Отменить обращение",
                    f"request:cancel:{request_id}",
                ),
            ]
        )

    rows.append(
        [
            button(
                "⬅️ К моим обращениям",
                "my_requests:0",
            ),
        ]
    )

    await query.answer()

    try:

        await query.edit_message_text(
            text,
            reply_markup=InlineKeyboardMarkup(rows),
            parse_mode=ParseMode.HTML,
        )

    except BadRequest as error:

        if "Message is not modified" not in str(error):
            raise


# ============================================================
# 65. ОТМЕНА НЕОПУБЛИКОВАННОГО ОБРАЩЕНИЯ
# ============================================================

async def cancel_pending_request(
    update,
    context,
    request_id,
):
    """
    Позволяет пользователю отменить свою заявку,
    пока она находится на проверке.
    """

    user = update.effective_user

    query = update.callback_query

    if user is None or query is None:
        return

    with db_transaction() as connection:

        request = connection.execute(
            """
            SELECT *
            FROM requests
            WHERE id = ?
            """,
            (int(request_id),),
        ).fetchone()

        if request is None:

            await query.answer(
                "Обращение не найдено.",
                show_alert=True,
            )

            return

        if request["user_id"] != user.id:

            await query.answer(
                "Это не твоё обращение.",
                show_alert=True,
            )

            return

        if request["status"] != "pending":

            await query.answer(
                "Можно отменить только обращение на проверке.",
                show_alert=True,
            )

            return

        connection.execute(
            """
            UPDATE requests
            SET status = 'cancelled',
                updated = ?
            WHERE id = ?
              AND status = 'pending'
            """,
            (
                utc_iso(),
                int(request_id),
            ),
        )

    log_action(
        user.id,
        "request_cancelled",
        request_id=request_id,
    )

    await query.answer(
        "Обращение отменено."
    )

    await show_my_requests(
        update,
        context,
        0,
    )


# ============================================================
# 66. НАСТРОЙКИ УВЕДОМЛЕНИЙ
# ============================================================

async def toggle_notifications(
    update,
    context,
):
    """
    Включает или выключает уведомления.
    """

    query = update.callback_query

    user = update.effective_user

    if query is None or user is None:
        return

    row = get_user(
        user.id
    )

    current = (
        int(row["notifications"])
        if row
        else 1
    )

    new_value = (
        0
        if current
        else 1
    )

    db_execute(
        """
        UPDATE users
        SET notifications = ?
        WHERE id = ?
        """,
        (
            new_value,
            user.id,
        ),
    )

    await query.answer(
        "Настройки уведомлений обновлены."
    )

    await show_settings(
        update,
        context,
        edit=True,
    )


# ============================================================
# 67. ОТКРЫТИЕ НАСТРОЕК
# ============================================================

async def show_settings(
    update,
    context,
    edit=False,
):
    """
    Показывает настройки пользователя.
    """

    user = update.effective_user

    if user is None:
        return

    text = (
        f"{ui(user.id, 'settings')}\n\n"
        f"{ui(user.id, 'language')} · {LANGUAGE_LABELS.get(user_language(user.id), LANGUAGE_LABELS['ru'])}\n"
        "Измени язык, уведомления и настройки приватности."
    )

    keyboard = settings_keyboard(
        user.id
    )

    query = update.callback_query

    if edit and query:

        try:

            await query.edit_message_text(
                text,
                reply_markup=keyboard,
                parse_mode=ParseMode.HTML,
            )

            return

        except TelegramError:
            pass

    await safe_reply(
        update,
        text,
        reply_markup=keyboard,
    )


# ============================================================
# 68. ВЫБОР ЯЗЫКА
# ============================================================

def language_keyboard(user_id=None):
    if user_id is None:
        user_id = OWNER_ID
    return InlineKeyboardMarkup([
        [button(LANGUAGE_LABELS["ru"], "language:ru"),
         button(LANGUAGE_LABELS["uk"], "language:uk")],
        [button(LANGUAGE_LABELS["pl"], "language:pl"),
         button(LANGUAGE_LABELS["be"], "language:be")],
        [button(LANGUAGE_LABELS["en"], "language:en")],
        [button(ui(user_id, "back"), "settings")],
    ])


async def show_language_settings(
    update,
    context,
):
    """
    Показывает выбор языка.
    """

    query = update.callback_query

    if query is None:
        return

    await query.answer()

    await query.edit_message_text(
        ui(query.from_user.id, "choose_language"),
        reply_markup=language_keyboard(query.from_user.id),
        parse_mode=ParseMode.HTML,
    )


async def set_language_callback(
    update,
    context,
    language,
):
    """
    Устанавливает выбранный язык.
    """

    query = update.callback_query

    user = update.effective_user

    if query is None or user is None:
        return

    if not update_user_language(
        user.id,
        language,
    ):

        await query.answer(
            ui(user.id, "unknown_language"),
            show_alert=True,
        )

        return

    await query.answer(
        ui(user.id, "language_changed")
    )

    await show_settings(
        update,
        context,
        edit=True,
    )


# ============================================================
# 69. ПОИСК ПУБЛИКАЦИЙ
# ============================================================

async def begin_public_search(
    update,
    context,
):
    """
    Включает режим поиска публикаций.
    """

    user = update.effective_user

    if user is None:
        return

    set_user_mode(
        user.id,
        "public_search",
        {},
    )

    await safe_reply(
        update,
        "🔎 <b>Поиск публикаций</b>\n\n"
        "Отправь слово или фразу для поиска.",
        reply_markup=cancel_keyboard(),
    )


async def search_publications(
    update,
    context,
    search_text,
):
    """
    Ищет опубликованные обращения.
    """

    user = update.effective_user

    if user is None:
        return

    search_text = normalize_search_text(
        search_text
    )

    if len(search_text) < 2:

        await safe_reply(
            update,
            "Введи минимум два символа.",
        )

        return

    pattern = (
        "%"
        + search_text
        + "%"
    )

    rows = db_fetchall(
        """
        SELECT id, category, content, created
        FROM requests
        WHERE status = 'published'
          AND LOWER(COALESCE(content, '')) LIKE ?
        ORDER BY published_at DESC
        LIMIT ?
        """,
        (
            pattern,
            MAX_SEARCH_RESULTS,
        ),
    )

    clear_user_mode(
        user.id
    )

    if not rows:

        await safe_reply(
            update,
            "🔎 По твоему запросу ничего не найдено.",
            reply_markup=main_keyboard(user.id),
        )

        return

    lines = [
        "🔎 <b>Результаты поиска</b>",
        "",
    ]

    buttons = []

    for row in rows:

        content = (
            row["content"]
            or "Медиа без текста"
        )

        preview = content[:120]

        if len(content) > 120:
            preview += "…"

        lines.append(
            f"📌 <b>#{row['id']}</b> "
            f"{escape_html(get_category_title(row['category']))}\n"
            f"{escape_html(preview)}\n"
        )

        buttons.append(
            [
                button(
                    f"Открыть #{row['id']}",
                    f"public:view:{row['id']}",
                ),
            ]
        )

    buttons.append(
        [
            button(
                "⬅️ В главное меню",
                "home",
            ),
        ]
    )

    await safe_reply(
        update,
        "\n".join(lines),
        reply_markup=InlineKeyboardMarkup(buttons),
    )


# ============================================================
# 70. ПРОСМОТР ПУБЛИКАЦИИ
# ============================================================

async def show_publication(
    update,
    context,
    request_id,
):
    """
    Показывает публичную публикацию.
    """

    query = update.callback_query

    user = update.effective_user

    if query is None or user is None:
        return

    request = get_request(
        request_id
    )

    if request is None:

        await query.answer(
            "Публикация не найдена.",
            show_alert=True,
        )

        return

    if request["status"] != "published":

        await query.answer(
            "Эта публикация недоступна.",
            show_alert=True,
        )

        return

    content = escape_html(
        request["content"] or "Медиа без текста"
    )

    text = (
        f"{escape_html(get_category_title(request['category']))}\n\n"
        f"{content}\n\n"
        "📨 Отправлено через @AnonymFastivbot"
    )

    await query.answer()

    try:

        await query.edit_message_text(
            text,
            reply_markup=InlineKeyboardMarkup(
                [
                    [
                        button(
                            ui(user.id, "save"),
                            f"favorite:add:request:{request_id}",
                        ),
                        button(
                            ui(user.id, "comments"),
                            f"comments:view:{request_id}",
                        ),
                    ],
                    [
                        button(
                            ui(user.id, "report"),
                            f"report:publication:{request_id}",
                        ),
                    ],
                    [
                        button(
                            ui(user.id, "back"),
                            "home",
                        ),
                    ],
                ]
            ),
            parse_mode=ParseMode.HTML,
        )

    except TelegramError:

        log.exception(
            "Не удалось показать публикацию #%s.",
            request_id,
        )


# ============================================================
# 71. ИЗБРАННЫЕ ПУБЛИКАЦИИ
# ============================================================

def save_favorite(
    user_id,
    item_type,
    item_id,
):
    """
    Сохраняет публикацию в избранное.
    """

    if item_type != "request":
        return False

    request = get_request(
        item_id
    )

    if (
        request is None
        or request["status"] != "published"
    ):
        return False

    try:

        db_execute(
            """
            INSERT OR IGNORE INTO user_favorites(
                user_id,
                item_type,
                item_id,
                created
            )
            VALUES(?, ?, ?, ?)
            """,
            (
                int(user_id),
                item_type,
                int(item_id),
                utc_iso(),
            ),
        )

        return True

    except sqlite3.Error:

        log.exception(
            "Не удалось сохранить избранное."
        )

        return False


async def add_favorite_callback(
    update,
    context,
    item_type,
    item_id,
):
    """
    Обработчик сохранения публикации.
    """

    query = update.callback_query

    user = update.effective_user

    if query is None or user is None:
        return

    success = save_favorite(
        user.id,
        item_type,
        item_id,
    )

    await query.answer(
        (
            "Добавлено в избранное."
            if success
            else "Не удалось сохранить публикацию."
        ),
        show_alert=not success,
    )


async def show_favorites(
    update,
    context,
):
    """
    Показывает сохранённые публикации.
    """

    user = update.effective_user

    if user is None:
        return

    rows = db_fetchall(
        """
        SELECT
            f.item_id,
            r.category,
            r.content,
            r.status
        FROM user_favorites f
        JOIN requests r
          ON r.id = f.item_id
        WHERE f.user_id = ?
          AND f.item_type = 'request'
        ORDER BY f.id DESC
        LIMIT 50
        """,
        (user.id,),
    )

    if not rows:

        await safe_reply(
            update,
            "⭐ У тебя пока нет избранных публикаций.",
            reply_markup=back_keyboard(),
        )

        return

    lines = [
        "⭐ <b>Избранные публикации</b>",
        "",
    ]

    buttons = []

    for row in rows:

        if row["status"] != "published":
            continue

        preview = (
            row["content"]
            or "Медиа без текста"
        )[:100]

        lines.append(
            f"📌 {escape_html(get_category_title(row['category']))}\n"
            f"{escape_html(preview)}\n"
        )

        buttons.append(
            [
                button(
                    "Открыть публикацию",
                    f"public:view:{row['item_id']}",
                ),
            ]
        )

    buttons.append(
        [
            button(
                "⬅️ В главное меню",
                "home",
            ),
        ]
    )

    await safe_reply(
        update,
        "\n".join(lines),
        reply_markup=InlineKeyboardMarkup(buttons),
    )


# ============================================================
# 72. СТАТИСТИКА СОБСТВЕННЫХ ОБРАЩЕНИЙ
# ============================================================

async def my_statistics_command(
    update,
    context,
):
    """
    /mystats
    """

    user = update.effective_user

    if user is None:
        return

    stats = get_user_statistics(
        user.id
    )

    if stats is None:

        await safe_reply(
            update,
            "Статистика пока недоступна.",
        )

        return

    text = (
        "📊 <b>Твоя статистика</b>\n\n"

        f"📨 Отправлено обращений: "
        f"{stats['submitted']}\n"

        f"📢 Опубликовано: "
        f"{stats['published']}\n"

        f"❌ Отклонено: "
        f"{stats['rejected']}\n"

        f"💬 Комментариев: "
        f"{stats['comments']}\n"

        f"🗳 Голосов: "
        f"{stats['votes']}\n"
    )

    await safe_reply(
        update,
        text,
        reply_markup=back_keyboard(),
    )


# ============================================================
# 73. ИСТОРИЯ СОБСТВЕННЫХ ПРЕДУПРЕЖДЕНИЙ
# ============================================================

async def my_warnings_command(
    update,
    context,
):
    """
    /mywarnings
    """

    user = update.effective_user

    if user is None:
        return

    warnings = get_warning_history(
        user.id
    )

    if not warnings:

        await safe_reply(
            update,
            "✅ У тебя нет предупреждений.",
        )

        return

    lines = [
        "⚠️ <b>Твои предупреждения</b>",
        "",
    ]

    for warning in warnings:

        active = (
            "Активно"
            if warning["active"]
            else "Неактивно"
        )

        lines.append(
            f"#{warning['id']} — "
            f"{escape_html(active)}\n"
            f"Причина: {escape_html(warning['reason'])}\n"
            f"Дата: {escape_html(format_datetime(warning['created']))}\n"
        )

    await safe_reply(
        update,
        "\n".join(lines),
        reply_markup=back_keyboard(),
    )


# ============================================================
# 74. ОБРАБОТКА РЕЖИМОВ ПОЛЬЗОВАТЕЛЯ
# ============================================================

async def dispatch_user_text(
    update,
    context,
):
    """
    Единый маршрутизатор пользовательского текста.

    Новые режимы будут подключаться сюда
    в следующих частях.
    """

    user = update.effective_user

    message = update.effective_message

    if user is None or message is None:
        return

    if not message.text:
        return

    if not await register_and_check(
        update,
        context,
    ):
        return

    session = get_user_session(
        user.id
    )

    mode = session["mode"]

    if mode == "new_request":

        await handle_new_request_text(
            update,
            context,
        )

        return

    if mode == "public_search":

        await search_publications(
            update,
            context,
            message.text,
        )

        return

    if mode == "select_category":

        await safe_reply(
            update,
            "Сначала выбери категорию обращения.",
            reply_markup=categories_keyboard(),
        )

        return

    await safe_reply(
        update,
        "Используй кнопки меню или команду /start.",
        reply_markup=main_keyboard(
            user.id
        ),
    )


# ============================================================
# 75. ОБРАБОТКА МЕДИА-СООБЩЕНИЙ
# ============================================================

async def dispatch_user_media(
    update,
    context,
):
    """
    Единый маршрутизатор фотографий и видео.
    """

    user = update.effective_user

    message = update.effective_message

    if user is None or message is None:
        return

    if not await register_and_check(
        update,
        context,
    ):
        return

    session = get_user_session(
        user.id
    )

    if session["mode"] == "new_request":

        await handle_new_request_media(
            update,
            context,
        )

        return

    await safe_reply(
        update,
        "Сейчас не ожидается фотография или видео.",
        reply_markup=main_keyboard(
            user.id
        ),
    )


# ============================================================
# 76. ОБРАБОТКА НЕИЗВЕСТНЫХ СООБЩЕНИЙ
# ============================================================

async def unknown_message_handler(
    update,
    context,
):
    """
    Обрабатывает сообщения неподдерживаемого типа.
    """

    user = update.effective_user

    if user is None:
        return

    if not await register_and_check(
        update,
        context,
    ):
        return

    await safe_reply(
        update,
        "⚠️ Я пока не умею обрабатывать этот тип сообщения.\n\n"
        "Используй текст, фотографию или видео.",
        reply_markup=main_keyboard(
            user.id
        ),
    )


# ============================================================
# 77. ПРОВЕРКА ДВОЙНОЙ ОТПРАВКИ
# ============================================================

async def guarded_request_submission(
    update,
    context,
    content,
    media_type=None,
    file_id=None,
    file_unique_id=None,
):
    """
    Защищает создание обращения от параллельных
    повторных обработок одного пользователя.
    """

    user = update.effective_user

    if user is None:
        return

    lock = get_user_lock(
        user.id
    )

    async with lock:

        session = get_user_session(
            user.id
        )

        if session["mode"] != "new_request":

            await safe_reply(
                update,
                "Нет активного процесса отправки обращения.",
            )

            return

        await finish_request_submission(
            update,
            context,
            content,
            media_type,
            file_id,
            file_unique_id,
        )


# ============================================================
# 78. ОБРАБОТКА КОМАНДЫ CANCEL
# ============================================================

async def cancel_command(
    update,
    context,
):
    """
    /cancel
    """

    user = update.effective_user

    if user is None:
        return

    clear_user_mode(
        user.id
    )

    await safe_reply(
        update,
        "❌ Текущее действие отменено.",
        reply_markup=main_keyboard(
            user.id
        ),
    )


# ============================================================
# 79. КОМАНДА PROFILE
# ============================================================

async def profile_command(
    update,
    context,
):
    """
    /profile
    """

    user = update.effective_user

    if user is None:
        return

    profile = get_user(
        user.id
    )

    stats = get_user_statistics(
        user.id
    )

    if profile is None:
        await safe_reply(
            update,
            "Профиль не найден.",
        )

        return

    first_seen = format_datetime(
        profile["joined"]
    )

    text = (
        "👤 <b>Твой профиль</b>\n\n"

        f"🆔 ID: <code>{user.id}</code>\n"

        f"📅 В боте с: {escape_html(first_seen)}\n"

        f"🌐 Язык: "
        f"{escape_html(profile['language'] or 'ru')}\n\n"

        f"📨 Обращений: "
        f"{stats['submitted'] if stats else 0}\n"

        f"📢 Публикаций: "
        f"{stats['published'] if stats else 0}\n"

        f"⚠️ Предупреждений: "
        f"{get_warning_count(user.id)}"
    )

    await safe_reply(
        update,
        text,
        reply_markup=back_keyboard(),
    )


# ============================================================
# 80. КОМАНДА STATUS
# ============================================================

async def status_command(
    update,
    context,
):
    """
    /status
    """

    user = update.effective_user

    if user is None:
        return

    allowed, reason = can_access_bot(
        user.id
    )

    if is_admin(user.id):

        text = (
            "🛡 <b>Административный доступ активен.</b>\n\n"
            "Технический режим: "
            f"{'Включён' if maintenance_enabled() else 'Выключен'}"
        )

    elif allowed:

        text = (
            "✅ Бот работает.\n"
            "Твой доступ активен."
        )

    else:

        text = get_access_error(
            reason
        )

    await safe_reply(
        update,
        text,
    )


# ============================================================
# 81. КОМАНДА RULES
# ============================================================

async def rules_alias_command(
    update,
    context,
):
    """
    Альтернативный обработчик /help_rules.
    """

    await rules_command(
        update,
        context,
    )


# ============================================================
# 82. КОМАНДА LANGUAGE
# ============================================================

async def language_command(
    update,
    context,
):
    """
    /language
    """

    user = update.effective_user

    if user is None:
        return

    await safe_reply(
        update,
        "🌐 Выбери язык интерфейса:",
        reply_markup=language_keyboard(),
    )


# ============================================================
# 83. КОМАНДА FAVORITES
# ============================================================

async def favorites_command(
    update,
    context,
):
    """
    /favorites
    """

    user = update.effective_user

    if user is None:
        return

    await show_favorites(
        update,
        context,
    )


# ============================================================
# 84. КОМАНДА REQUESTS
# ============================================================

async def requests_command(
    update,
    context,
):
    """
    /requests
    """

    user = update.effective_user

    if user is None:
        return

    await show_my_requests(
        update,
        context,
        0,
    )


# ============================================================
# 85. КОМАНДА NEW
# ============================================================

async def new_command(
    update,
    context,
):
    """
    /new
    """

    if not await register_and_check(
        update,
        context,
    ):
        return

    await begin_new_request(
        update,
        context,
    )


# ============================================================
# 86. ЗАЩИТА ОТ НЕПУСТОГО АДМИНСКОГО ЧАТА
# ============================================================

async def should_ignore_admin_chat(update):
    """
    Не показывает обычное меню в админском чате.

    Сообщения администраторов в группе не должны
    запускать пользовательский интерфейс.
    """

    if is_admin_chat(update):
        return True

    chat = update.effective_chat

    if chat is None:
        return False

    if chat.type == "channel":
        return True

    return False


# ============================================================
# 87. УВЕДОМЛЕНИЯ О СТАТУСЕ ОБРАЩЕНИЯ
# ============================================================

async def notify_request_status(
    context,
    user_id,
    request_id,
    status,
    reason=None,
):
    """
    Уведомляет пользователя об изменении статуса.
    """

    user = get_user(
        user_id
    )

    if user is None:
        return False

    if not user["notifications"]:
        return False

    status_text = get_request_status_text(
        status
    )

    text = (
        f"📨 <b>Обновление обращения #{request_id}</b>\n\n"
        f"Новый статус: {escape_html(status_text)}"
    )

    if reason:
        text += (
            "\n\nПричина: "
            f"{escape_html(reason)}"
        )

    result = await safe_send(
        context,
        user_id,
        text,
    )

    return result is not None


# ============================================================
# 88. ПОЛУЧЕНИЕ ПОСЛЕДНИХ ОБРАЩЕНИЙ
# ============================================================

def get_recent_requests(
    limit=10,
):
    """
    Возвращает последние обращения.
    """

    return db_fetchall(
        """
        SELECT *
        FROM requests
        ORDER BY id DESC
        LIMIT ?
        """,
        (
            int(limit),
        ),
    )


# ============================================================
# 89. ПРОВЕРКА ДОСТУПНОСТИ ПУБЛИКАЦИИ
# ============================================================

def is_request_publishable(request_id):
    """
    Проверяет, можно ли публиковать обращение.
    """

    request = get_request(
        request_id
    )

    if request is None:
        return False

    if request["status"] != "pending":
        return False

    if not is_valid_category(
        request["category"]
    ):
        return False

    if not request["content"] and not request["file_id"]:
        return False

    return True


# ============================================================
# 90. КОНЕЦ ЧАСТИ 2
# ============================================================# ============================================================
# ТЕНЬ ФАСТОВА 3.0
# ЧАСТЬ 3 — МОДЕРАЦИЯ И АДМИНИСТРАТИВНАЯ СИСТЕМА
# ============================================================


# ============================================================
# 91. МИГРАЦИЯ ПОЛЕЙ МОДЕРАЦИИ
# ============================================================

def ensure_column(*args):
    """Добавляет колонку; поддерживает старый и новый вызовы.

    Форматы:
      ensure_column(connection, table, column, definition)
      ensure_column(table, column, definition)
    """
    if len(args) == 4:
        connection, table, column, definition = args
        owns_connection = False
    elif len(args) == 3:
        table, column, definition = args
        connection = get_db_connection()
        owns_connection = True
    else:
        raise TypeError("ensure_column ожидает 3 или 4 аргумента")

    allowed_tables = {
        "users", "admins", "requests", "logs", "bans",
        "warnings", "restrictions", "scheduled", "admin_replies",
        "discussions", "diary", "stories", "announcements",
        "time_capsules", "photo_battles", "places", "notices",
        "moderation_logs", "user_profiles", "support_messages",
        "notifications", "broadcasts", "user_statistics",
    }
    if table not in allowed_tables:
        if owns_connection:
            connection.close()
        raise ValueError(f"Недопустимая таблица миграции: {table}")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", str(column)):
        if owns_connection:
            connection.close()
        raise ValueError("Недопустимое имя колонки")

    try:
        columns = {
            row["name"]
            for row in connection.execute(f'PRAGMA table_info("{table}")').fetchall()
        }
        if column in columns:
            return False
        connection.execute(
            f'ALTER TABLE "{table}" ADD COLUMN "{column}" {definition}'
        )
        if owns_connection:
            connection.commit()
        return True
    finally:
        if owns_connection:
            connection.close()


def migrate_moderation_schema():
    """
    Подготавливает структуру базы для модерации.
    Вызывается при запуске приложения.
    """

    ensure_column(
        "requests",
        "moderator_id",
        "INTEGER",
    )

    ensure_column(
        "requests",
        "moderated_at",
        "TEXT",
    )

    ensure_column(
        "requests",
        "published_at",
        "TEXT",
    )

    ensure_column(
        "requests",
        "channel_message_id",
        "INTEGER",
    )

    ensure_column(
        "requests",
        "rejection_reason",
        "TEXT",
    )

    ensure_column(
        "requests",
        "priority",
        "INTEGER NOT NULL DEFAULT 0",
    )

    ensure_column(
        "requests",
        "deleted_at",
        "TEXT",
    )

    ensure_column(
        "requests",
        "deleted_by",
        "INTEGER",
    )

    ensure_column(
        "requests",
        "moderation_message_id",
        "INTEGER",
    )

    ensure_column(
        "requests",
        "moderation_chat_id",
        "INTEGER",
    )

    ensure_column(
        "users",
        "warnings_count",
        "INTEGER NOT NULL DEFAULT 0",
    )

    ensure_column(
        "users",
        "restricted_until",
        "TEXT",
    )

    ensure_column(
        "users",
        "last_seen",
        "TEXT",
    )

    ensure_column(
        "users",
        "is_banned",
        "INTEGER NOT NULL DEFAULT 0",
    )

    ensure_column(
        "users",
        "ban_reason",
        "TEXT",
    )

    ensure_column(
        "users",
        "ban_until",
        "TEXT",
    )

    with db_transaction() as connection:

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS warnings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                admin_id INTEGER NOT NULL,
                reason TEXT NOT NULL,
                warning_number INTEGER NOT NULL,
                active INTEGER NOT NULL DEFAULT 1,
                created TEXT NOT NULL,
                expires_at TEXT,
                removed_at TEXT,
                removed_by INTEGER,
                removal_reason TEXT
            )
            """
        )

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS restrictions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                restricted_until TEXT NOT NULL,
                reason TEXT NOT NULL,
                created TEXT NOT NULL,
                admin_id INTEGER,
                active INTEGER NOT NULL DEFAULT 1,
                removed_at TEXT,
                removed_by INTEGER
            )
            """
        )

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS moderation_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                admin_id INTEGER NOT NULL,
                action TEXT NOT NULL,
                target_user_id INTEGER,
                request_id INTEGER,
                details TEXT,
                created TEXT NOT NULL
            )
            """
        )

        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_requests_status
            ON requests(status)
            """
        )

        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_requests_user
            ON requests(user_id)
            """
        )

        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_warnings_user
            ON warnings(user_id, active)
            """
        )

        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_mod_logs_created
            ON moderation_logs(created)
            """
        )


# ============================================================
# 92. ПРОВЕРКА АДМИНИСТРАТИВНОГО ДОСТУПА
# ============================================================

def require_admin(user_id):
    """
    Проверяет права администратора.
    Владелец автоматически считается администратором.
    """

    if user_id is None:
        return False

    return (
        int(user_id) == int(OWNER_ID)
        or is_admin(int(user_id))
    )


def require_owner(user_id):
    """
    Проверяет права владельца.
    """

    if user_id is None:
        return False

    return int(user_id) == int(OWNER_ID)


async def deny_admin_access(update):
    """
    Универсальный отказ в административном доступе.
    """

    query = getattr(
        update,
        "callback_query",
        None,
    )

    if query:

        await query.answer(
            "Недостаточно прав.",
            show_alert=True,
        )

        return

    await safe_reply(
        update,
        "🚫 Эта команда доступна только администрации.",
    )


async def admin_access_or_return(update):
    """
    Возвращает True, если пользователь администратор.
    """

    user = update.effective_user

    if user is None:
        return False

    if require_admin(user.id):
        return True

    await deny_admin_access(
        update
    )

    return False


async def owner_access_or_return(update):
    """
    Возвращает True, если пользователь владелец.
    """

    user = update.effective_user

    if user is None:
        return False

    if require_owner(user.id):
        return True

    await deny_admin_access(
        update
    )

    return False


# ============================================================
# 93. ЖУРНАЛ МОДЕРАЦИИ
# ============================================================

def write_moderation_log(
    admin_id,
    action,
    target_user_id=None,
    request_id=None,
    details=None,
):
    """
    Записывает административное действие.
    """

    db_execute(
        """
        INSERT INTO moderation_logs(
            admin_id,
            action,
            target_user_id,
            request_id,
            details,
            created
        )
        VALUES(?, ?, ?, ?, ?, ?)
        """,
        (
            int(admin_id),
            str(action),
            (
                int(target_user_id)
                if target_user_id is not None
                else None
            ),
            (
                int(request_id)
                if request_id is not None
                else None
            ),
            clean_text(
                details or "",
                2000,
            ),
            utc_iso(),
        ),
    )

    log_action(
        admin_id,
        action,
        details or "",
        request_id=request_id,
    )


def get_moderation_logs(
    limit=30,
    offset=0,
    admin_id=None,
):
    """
    Получает записи журнала модерации.
    """

    limit = max(
        1,
        min(int(limit), 100),
    )

    offset = max(
        0,
        int(offset),
    )

    if admin_id is None:

        return db_fetchall(
            """
            SELECT *
            FROM moderation_logs
            ORDER BY id DESC
            LIMIT ? OFFSET ?
            """,
            (
                limit,
                offset,
            ),
        )

    return db_fetchall(
        """
        SELECT *
        FROM moderation_logs
        WHERE admin_id = ?
        ORDER BY id DESC
        LIMIT ? OFFSET ?
        """,
        (
            int(admin_id),
            limit,
            offset,
        ),
    )


# ============================================================
# 94. ПОЛУЧЕНИЕ ОЖИДАЮЩЕГО ОБРАЩЕНИЯ
# ============================================================

def get_pending_request(request_id):
    """
    Возвращает обращение только в статусе pending.
    """

    return db_fetchone(
        """
        SELECT *
        FROM requests
        WHERE id = ?
          AND status = 'pending'
        """,
        (
            int(request_id),
        ),
    )


def get_request_for_admin(request_id):
    """
    Получает обращение для административного просмотра.
    """

    return db_fetchone(
        """
        SELECT *
        FROM requests
        WHERE id = ?
        """,
        (
            int(request_id),
        ),
    )


def request_is_pending(request_id):
    """
    Проверяет, находится ли обращение на модерации.
    """

    row = get_pending_request(
        request_id
    )

    return row is not None


# ============================================================
# 95. ПОЛУЧЕНИЕ ОЧЕРЕДИ МОДЕРАЦИИ
# ============================================================

def get_pending_requests(
    limit=20,
    offset=0,
):
    """
    Возвращает ожидающие обращения.
    Сначала показываются приоритетные.
    """

    limit = max(
        1,
        min(int(limit), 100),
    )

    offset = max(
        0,
        int(offset),
    )

    return db_fetchall(
        """
        SELECT *
        FROM requests
        WHERE status = 'pending'
        ORDER BY
            priority DESC,
            id ASC
        LIMIT ? OFFSET ?
        """,
        (
            limit,
            offset,
        ),
    )


def count_pending_requests():
    """
    Количество заявок на проверке.
    """

    row = db_fetchone(
        """
        SELECT COUNT(*) AS total
        FROM requests
        WHERE status = 'pending'
        """
    )

    return int(
        row["total"]
        if row
        else 0
    )


# ============================================================
# 96. КЛАВИАТУРА АДМИН-ПАНЕЛИ
# ============================================================

def admin_panel_keyboard():
    """
    Основная клавиатура администрации.
    """

    return InlineKeyboardMarkup(
        [

            [
                button(
                    "📥 Очередь",
                    "admin:pending:0",
                ),

                button(
                    "📊 Статистика",
                    "admin:stats",
                ),
            ],

            [
                button(
                    "👥 Пользователи",
                    "admin:users",
                ),

                button(
                    "⚠️ Предупреждения",
                    "admin:warnings",
                ),
            ],

            [
                button(
                    "📜 Журнал действий",
                    "admin:logs:0",
                ),
            ],

            [
                button(
                    "⬅️ Главное меню",
                    "home",
                ),
            ],

        ]
    )


async def admin_panel_command(
    update,
    context,
):
    """
    /admin
    """

    if not await admin_access_or_return(
        update
    ):
        return

    text = (
        "🛡 <b>АДМИН-ПАНЕЛЬ</b>\n\n"

        f"📥 На проверке: "
        f"{count_pending_requests()}\n\n"

        "Выбери нужный инструмент."
    )

    await safe_reply(
        update,
        text,
        reply_markup=admin_panel_keyboard(),
    )


# ============================================================
# 97. ПРОСМОТР ОЧЕРЕДИ МОДЕРАЦИИ
# ============================================================

async def show_pending_requests(
    update,
    context,
    page=0,
):
    """
    Показывает очередь обращений.
    """

    user = update.effective_user

    query = update.callback_query

    if user is None or not require_admin(user.id):

        await deny_admin_access(
            update
        )

        return

    page = max(
        0,
        int(page),
    )

    offset = (
        page * ADMIN_PAGE_SIZE
    )

    requests = get_pending_requests(
        ADMIN_PAGE_SIZE + 1,
        offset,
    )

    total = count_pending_requests()

    lines = [
        "📥 <b>ОЧЕРЕДЬ МОДЕРАЦИИ</b>",
        "",
        f"Всего ожидают: {total}",
        "",
    ]

    rows = []

    visible = requests[
        :ADMIN_PAGE_SIZE
    ]

    if not visible:
        lines.append(
            "Очередь пуста."
        )

    for request in visible:

        request_id = request["id"]

        category = get_category_title(
            request["category"]
        )

        preview = (
            request["content"]
            or "Медиа без текста"
        )

        preview = preview[:90]

        priority = (
            "⭐ "
            if request["priority"]
            else ""
        )

        lines.append(
            f"{priority}<b>#{request_id}</b> — "
            f"{escape_html(category)}\n"
            f"{escape_html(preview)}\n"
        )

        rows.append(
            [
                button(
                    f"Открыть #{request_id}",
                    f"admin:request:{request_id}",
                ),
            ]
        )

    navigation = []

    if page > 0:

        navigation.append(
            button(
                "⬅️",
                f"admin:pending:{page - 1}",
            )
        )

    if len(requests) > ADMIN_PAGE_SIZE:

        navigation.append(
            button(
                "➡️",
                f"admin:pending:{page + 1}",
            )
        )

    if navigation:
        rows.append(
            navigation
        )

    rows.append(
        [
            button(
                "⬅️ В админ-панель",
                "admin:panel",
            ),
        ]
    )

    keyboard = InlineKeyboardMarkup(
        rows
    )

    text = "\n".join(
        lines
    )

    if query:

        await query.answer()

        try:

            await query.edit_message_text(
                text,
                reply_markup=keyboard,
                parse_mode=ParseMode.HTML,
            )

        except BadRequest as error:

            if "Message is not modified" not in str(error):
                raise

    else:

        await safe_reply(
            update,
            text,
            reply_markup=keyboard,
        )


# ============================================================
# 98. ПОДРОБНЫЙ ПРОСМОТР ОБРАЩЕНИЯ АДМИНОМ
# ============================================================

async def show_admin_request(
    update,
    context,
    request_id,
):
    """
    Открывает обращение для модератора.
    """

    query = update.callback_query

    user = update.effective_user

    if query is None or user is None:
        return

    if not require_admin(user.id):

        await deny_admin_access(
            update
        )

        return

    request = get_request_for_admin(
        request_id
    )

    if request is None:

        await query.answer(
            "Обращение не найдено.",
            show_alert=True,
        )

        return

    author = get_user(
        request["user_id"]
    )

    author_name = (
        author["first_name"]
        if author and author["first_name"]
        else "Неизвестно"
    )

    username = (
        author["username"]
        if author and author["username"]
        else "не указан"
    )

    text = (
        f"📨 <b>ОБРАЩЕНИЕ #{request['id']}</b>\n\n"

        f"📁 Категория: "
        f"{escape_html(get_category_title(request['category']))}\n"

        f"📊 Статус: "
        f"{escape_html(get_request_status_text(request['status']))}\n"

        f"⭐ Приоритет: "
        f"{'Да' if request['priority'] else 'Нет'}\n\n"

        f"👤 Автор: "
        f"{escape_html(author_name)}\n"

        f"Username: "
        f"{escape_html('@' + username if username != 'не указан' else username)}\n"

        f"ID: <code>{request['user_id']}</code>\n\n"

        f"📝 <b>Текст:</b>\n"
        f"{escape_html(request['content'] or 'Медиа без текста')}\n\n"

        f"📅 Создано: "
        f"{escape_html(format_datetime(request['created']))}"
    )

    if request["rejection_reason"]:

        text += (
            "\n\nПричина отклонения: "
            f"{escape_html(request['rejection_reason'])}"
        )

    rows = []

    if request["status"] == "pending":

        rows.extend(
            moderation_keyboard(
                request_id
            ).inline_keyboard
        )

    rows.append(
        [
            button(
                "⬅️ К очереди",
                "admin:pending:0",
            ),
        ]
    )

    await query.answer()

    try:

        await query.edit_message_text(
            text,
            reply_markup=InlineKeyboardMarkup(rows),
            parse_mode=ParseMode.HTML,
        )

    except BadRequest as error:

        if "Message is not modified" not in str(error):
            raise


# ============================================================
# 99. ФОРМИРОВАНИЕ ПУБЛИЧНОЙ ПУБЛИКАЦИИ
# ============================================================

def build_publication_caption(request):
    """
    Формирует анонимную подпись публикации.

    Данные автора сюда намеренно не добавляются.
    """

    category = escape_html(
        get_category_title(
            request["category"]
        )
    )

    content = escape_html(
        request["content"] or ""
    )

    footer = (
        "\n\n📨 <i>Отправлено через @AnonymFastivbot</i>"
    )

    result = (
        f"{category}\n\n"
        f"{content}"
        f"{footer}"
    )

    if len(result) > 1024:
        result = result[:1000] + "…"

    return result


def build_publication_text(request):
    """
    Формирует текстовую публикацию.
    """

    category = escape_html(
        get_category_title(
            request["category"]
        )
    )

    content = escape_html(
        request["content"] or ""
    )

    return (
        f"{category}\n\n"
        f"{content}\n\n"
        "📨 <i>Отправлено через @AnonymFastivbot</i>"
    )


# ============================================================
# 100. ПУБЛИКАЦИЯ В КАНАЛ
# ============================================================

async def publish_request_to_channel(
    context,
    request,
):
    """
    Отправляет одобренное обращение в канал.

    Возвращает Telegram Message либо None.
    """

    target_channel = get_setting(
        "channel",
        DEFAULT_CHANNEL,
    )

    if not target_channel:
        target_channel = DEFAULT_CHANNEL

    caption = build_publication_caption(
        request
    )

    try:

        if (
            request["media_type"] == "photo"
            and request["file_id"]
        ):

            return await context.bot.send_photo(
                chat_id=target_channel,
                photo=request["file_id"],
                caption=caption,
                parse_mode=ParseMode.HTML,
            )

        if (
            request["media_type"] == "video"
            and request["file_id"]
        ):

            return await context.bot.send_video(
                chat_id=target_channel,
                video=request["file_id"],
                caption=caption,
                parse_mode=ParseMode.HTML,
            )

        return await context.bot.send_message(
            chat_id=target_channel,
            text=build_publication_text(
                request
            ),
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )

    except TelegramError:

        log.exception(
            "Не удалось опубликовать обращение #%s.",
            request["id"],
        )

        return None


# ============================================================
# 101. АТОМАРНОЕ ОБНОВЛЕНИЕ СТАТУСА
# ============================================================

def mark_request_published(
    request_id,
    admin_id,
    message_id,
):
    """
    Переводит обращение из pending в published.

    Условие status='pending' защищает от повторной
    обработки несколькими администраторами.
    """

    now = utc_iso()

    with db_transaction() as connection:

        cursor = connection.execute(
            """
            UPDATE requests
            SET status = 'published',
                moderator_id = ?,
                moderated_at = ?,
                published_at = ?,
                channel_message_id = ?,
                updated = ?
            WHERE id = ?
              AND status = 'pending'
            """,
            (
                int(admin_id),
                now,
                now,
                int(message_id),
                now,
                int(request_id),
            ),
        )

        return cursor.rowcount == 1


# ============================================================
# 102. ПРИНЯТИЕ ОБРАЩЕНИЯ
# ============================================================

async def accept_request(
    update,
    context,
    request_id,
):
    """
    Принимает обращение и публикует его в канале.
    """

    query = update.callback_query

    admin = update.effective_user

    if query is None or admin is None:
        return

    if not require_admin(admin.id):

        await deny_admin_access(
            update
        )

        return

    request = get_pending_request(
        request_id
    )

    if request is None:

        await query.answer(
            "Это обращение уже обработано или не существует.",
            show_alert=True,
        )

        return

    await query.answer(
        "Проверяю возможность публикации..."
    )

    published_message = await publish_request_to_channel(
        context,
        request,
    )

    if published_message is None:

        await safe_send(
            context,
            admin.id,
            "❌ Не удалось опубликовать обращение. "
            "Проверь права бота в канале и настройки канала.",
        )

        return

    success = mark_request_published(
        request_id,
        admin.id,
        published_message.message_id,
    )

    if not success:

        # Если другой администратор успел обработать
        # заявку, пытаемся удалить дублирующую публикацию.

        try:

            await context.bot.delete_message(
                chat_id=published_message.chat_id,
                message_id=published_message.message_id,
            )

        except TelegramError:

            log.exception(
                "Не удалось удалить возможную дублирующую публикацию #%s.",
                request_id,
            )

        await safe_send(
            context,
            admin.id,
            "⚠️ Обращение уже было обработано другим администратором.",
        )

        return

    write_moderation_log(
        admin.id,
        "request_accepted",
        target_user_id=request["user_id"],
        request_id=request_id,
        details="Обращение опубликовано.",
    )

    await notify_request_status(
        context,
        request["user_id"],
        request_id,
        "published",
    )

    await safe_send(
        context,
        admin.id,
        f"✅ Обращение #{request_id} опубликовано.",
    )

    try:

        await query.edit_message_reply_markup(
            reply_markup=None
        )

    except TelegramError:
        pass


# ============================================================
# 103. НАЧАЛО ОТКЛОНЕНИЯ ОБРАЩЕНИЯ
# ============================================================

async def begin_reject_request(
    update,
    context,
    request_id,
):
    """
    Запрашивает причину отклонения.
    """

    query = update.callback_query

    admin = update.effective_user

    if query is None or admin is None:
        return

    if not require_admin(admin.id):

        await deny_admin_access(
            update
        )

        return

    request = get_pending_request(
        request_id
    )

    if request is None:

        await query.answer(
            "Обращение уже обработано.",
            show_alert=True,
        )

        return

    set_user_mode(
        admin.id,
        "reject_reason",
        {
            "request_id": int(request_id),
        },
    )

    await query.answer()

    await safe_send(
        context,
        admin.id,
        (
            f"❌ <b>Отклонение обращения #{request_id}</b>\n\n"
            "Напиши причину отклонения.\n"
            "Она будет отправлена автору."
        ),
        reply_markup=cancel_keyboard(),
    )


# ============================================================
# 104. СОХРАНЕНИЕ ОТКЛОНЕНИЯ
# ============================================================

def reject_request_in_database(
    request_id,
    admin_id,
    reason,
):
    """
    Атомарно отклоняет ожидающее обращение.
    """

    now = utc_iso()

    with db_transaction() as connection:

        cursor = connection.execute(
            """
            UPDATE requests
            SET status = 'rejected',
                moderator_id = ?,
                moderated_at = ?,
                rejection_reason = ?,
                updated = ?
            WHERE id = ?
              AND status = 'pending'
            """,
            (
                int(admin_id),
                now,
                clean_text(reason, 1000),
                now,
                int(request_id),
            ),
        )

        return cursor.rowcount == 1


async def finish_reject_request(
    update,
    context,
    reason,
):
    """
    Завершает отклонение обращения.
    """

    admin = update.effective_user

    if admin is None or not require_admin(admin.id):
        return

    session = get_user_session(
        admin.id
    )

    if session["mode"] != "reject_reason":
        return

    request_id = session["data"].get(
        "request_id"
    )

    if not request_id:
        clear_user_mode(admin.id)
        return

    reason = clean_text(
        reason,
        1000,
    )

    if len(reason) < 3:

        await safe_reply(
            update,
            "Укажи более понятную причину отклонения.",
        )

        return

    request = get_pending_request(
        request_id
    )

    if request is None:

        clear_user_mode(
            admin.id
        )

        await safe_reply(
            update,
            "Обращение уже обработано.",
        )

        return

    success = reject_request_in_database(
        request_id,
        admin.id,
        reason,
    )

    clear_user_mode(
        admin.id
    )

    if not success:

        await safe_reply(
            update,
            "Обращение уже обработано другим администратором.",
        )

        return

    write_moderation_log(
        admin.id,
        "request_rejected",
        target_user_id=request["user_id"],
        request_id=request_id,
        details=reason,
    )

    await notify_request_status(
        context,
        request["user_id"],
        request_id,
        "rejected",
        reason,
    )

    await safe_reply(
        update,
        f"❌ Обращение #{request_id} отклонено.",
        reply_markup=admin_panel_keyboard(),
    )


# ============================================================
# 105. БЫСТРОЕ ОТКЛОНЕНИЕ С ПРИЧИНОЙ
# ============================================================

async def reject_request_with_reason(
    update,
    context,
    request_id,
    reason,
):
    """
    Используется для административных команд
    и автоматизированных сценариев.
    """

    admin = update.effective_user

    if admin is None or not require_admin(admin.id):
        return False

    request = get_pending_request(
        request_id
    )

    if request is None:
        return False

    success = reject_request_in_database(
        request_id,
        admin.id,
        reason,
    )

    if not success:
        return False

    write_moderation_log(
        admin.id,
        "request_rejected",
        target_user_id=request["user_id"],
        request_id=request_id,
        details=reason,
    )

    await notify_request_status(
        context,
        request["user_id"],
        request_id,
        "rejected",
        reason,
    )

    return True


# ============================================================
# 106. ИЗМЕНЕНИЕ ПРИОРИТЕТА ОБРАЩЕНИЯ
# ============================================================

async def toggle_request_priority(
    update,
    context,
    request_id,
):
    """
    Переключает приоритет обращения.
    """

    query = update.callback_query

    admin = update.effective_user

    if query is None or admin is None:
        return

    if not require_admin(admin.id):

        await deny_admin_access(
            update
        )

        return

    request = get_pending_request(
        request_id
    )

    if request is None:

        await query.answer(
            "Обращение уже обработано.",
            show_alert=True,
        )

        return

    new_priority = (
        0
        if request["priority"]
        else 1
    )

    db_execute(
        """
        UPDATE requests
        SET priority = ?,
            updated = ?
        WHERE id = ?
          AND status = 'pending'
        """,
        (
            new_priority,
            utc_iso(),
            int(request_id),
        ),
    )

    write_moderation_log(
        admin.id,
        "request_priority_changed",
        target_user_id=request["user_id"],
        request_id=request_id,
        details=f"priority={new_priority}",
    )

    await query.answer(
        (
            "Приоритет включён."
            if new_priority
            else "Приоритет снят."
        )
    )

    await show_admin_request(
        update,
        context,
        request_id,
    )


# ============================================================
# 107. ПОЛУЧЕНИЕ ИСТОРИИ ПРЕДУПРЕЖДЕНИЙ
# ============================================================

def get_warning_history(
    user_id,
    limit=50,
):
    """
    Возвращает историю предупреждений.
    """

    return db_fetchall(
        """
        SELECT *
        FROM warnings
        WHERE user_id = ?
        ORDER BY id DESC
        LIMIT ?
        """,
        (
            int(user_id),
            max(1, min(int(limit), 100)),
        ),
    )


def get_active_warning_count(user_id):
    """
    Считает активные предупреждения.
    """

    row = db_fetchone(
        """
        SELECT COUNT(*) AS total
        FROM warnings
        WHERE user_id = ?
          AND active = 1
        """,
        (int(user_id),),
    )

    return int(
        row["total"]
        if row
        else 0
    )


# ============================================================
# 108. ПРОВЕРКА ВРЕМЕННОГО ОГРАНИЧЕНИЯ
# ============================================================

def get_active_restriction(user_id):
    """
    Возвращает актуальное ограничение пользователя.
    """

    rows = db_fetchall(
        """
        SELECT *
        FROM restrictions
        WHERE user_id = ?
          AND active = 1
        ORDER BY id DESC
        """,
        (int(user_id),),
    )

    now = datetime.now(
        timezone.utc
    )

    for row in rows:

        try:

            expires = parse_datetime(
                row["restricted_until"]
            )

            if expires > now:
                return row

            db_execute(
                """
                UPDATE restrictions
                SET active = 0
                WHERE id = ?
                """,
                (row["id"],),
            )

        except (
            ValueError,
            TypeError,
            OverflowError,
        ):

            log.warning(
                "Некорректная дата ограничения #%s.",
                row["id"],
            )

            db_execute(
                """
                UPDATE restrictions
                SET active = 0
                WHERE id = ?
                """,
                (row["id"],),
            )

    return None


def is_user_restricted(user_id):
    """
    Проверяет действующее ограничение отправки заявок.
    """

    return (
        get_active_restriction(user_id)
        is not None
    )


# ============================================================
# 109. СОЗДАНИЕ ПРЕДУПРЕЖДЕНИЯ
# ============================================================

def create_warning(
    user_id,
    admin_id,
    reason,
):
    """
    Создаёт предупреждение.

    На третьем активном предупреждении создаётся
    ограничение отправки обращений на 24 часа.
    """

    user_id = int(user_id)
    admin_id = int(admin_id)

    reason = clean_text(
        reason,
        1000,
    )

    if len(reason) < 3:
        raise ValueError(
            "Причина предупреждения слишком короткая."
        )

    now = datetime.now(
        timezone.utc
    )

    created = now.isoformat()

    current_count = get_active_warning_count(
        user_id
    )

    warning_number = current_count + 1

    with db_transaction() as connection:

        cursor = connection.execute(
            """
            INSERT INTO warnings(
                user_id,
                admin_id,
                reason,
                warning_number,
                active,
                created
            )
            VALUES(?, ?, ?, ?, 1, ?)
            """,
            (
                user_id,
                admin_id,
                reason,
                warning_number,
                created,
            ),
        )

        warning_id = cursor.lastrowid

        connection.execute(
            """
            UPDATE users
            SET warnings_count = ?
            WHERE id = ?
            """,
            (
                warning_number,
                user_id,
            ),
        )

        restriction_until = None

        if warning_number >= 3:

            restriction_until = (
                now + timedelta(hours=24)
            ).isoformat()

            connection.execute(
                """
                UPDATE restrictions
                SET active = 0
                WHERE user_id = ?
                  AND active = 1
                """,
                (user_id,),
            )

            connection.execute(
                """
                INSERT INTO restrictions(
                    user_id,
                    restricted_until,
                    reason,
                    created,
                    admin_id,
                    active
                )
                VALUES(?, ?, ?, ?, ?, 1)
                """,
                (
                    user_id,
                    restriction_until,
                    "Три активных предупреждения",
                    created,
                    admin_id,
                ),
            )

    return {
        "warning_id": int(warning_id),
        "warning_number": warning_number,
        "restriction_until": restriction_until,
    }


# ============================================================
# 110. УВЕДОМЛЕНИЕ О ПРЕДУПРЕЖДЕНИИ
# ============================================================

async def notify_user_about_warning(
    context,
    user_id,
    warning_result,
    reason,
):
    """
    Отправляет пользователю уведомление.
    """

    number = warning_result[
        "warning_number"
    ]

    text = (
        "⚠️ <b>Тебе выдано предупреждение.</b>\n\n"

        f"Номер предупреждения: "
        f"{number}/3\n\n"

        f"Причина: {escape_html(reason)}\n\n"
    )

    if number == 1:

        text += (
            "Это первое предупреждение. "
            "Пожалуйста, соблюдай правила сообщества."
        )

    elif number == 2:

        text += (
            "Это второе предупреждение. "
            "Следующее предупреждение приведёт "
            "к временному ограничению отправки обращений."
        )

    else:

        until = warning_result[
            "restriction_until"
        ]

        text += (
            "Получено третье предупреждение. "
            "Отправка новых обращений ограничена на 24 часа.\n\n"
            f"Ограничение действует до: "
            f"{escape_html(format_datetime(until))}"
        )

    await safe_send(
        context,
        user_id,
        text,
    )


# ============================================================
# 111. КОМАНДА WARN
# ============================================================

async def warn_command(
    update,
    context,
):
    """
    /warn USER_ID причина
    """

    if not await admin_access_or_return(
        update
    ):
        return

    admin = update.effective_user

    if len(context.args) < 2:

        await safe_reply(
            update,
            "Использование:\n"
            "<code>/warn USER_ID причина</code>",
        )

        return

    try:

        target_id = int(
            context.args[0]
        )

    except ValueError:

        await safe_reply(
            update,
            "ID пользователя должен быть числом.",
        )

        return

    reason = " ".join(
        context.args[1:]
    )

    target = get_user(
        target_id
    )

    if target is None:

        await safe_reply(
            update,
            "Пользователь не найден в базе бота.",
        )

        return

    if target_id == OWNER_ID:

        await safe_reply(
            update,
            "Нельзя выдать предупреждение владельцу.",
        )

        return

    if is_admin(target_id):

        await safe_reply(
            update,
            "Нельзя выдать предупреждение администратору.",
        )

        return

    try:

        result = create_warning(
            target_id,
            admin.id,
            reason,
        )

    except ValueError as error:

        await safe_reply(
            update,
            escape_html(str(error)),
        )

        return

    write_moderation_log(
        admin.id,
        "warning_issued",
        target_user_id=target_id,
        details=reason,
    )

    await notify_user_about_warning(
        context,
        target_id,
        result,
        reason,
    )

    await safe_reply(
        update,
        (
            f"⚠️ Предупреждение выдано пользователю "
            f"<code>{target_id}</code>.\n"
            f"Номер: {result['warning_number']}/3"
        ),
    )


# ============================================================
# 112. СНЯТИЕ ОГРАНИЧЕНИЯ
# ============================================================

def remove_user_restriction(
    user_id,
    admin_id,
    reason="Ограничение снято администрацией",
):
    """
    Снимает активные ограничения пользователя.
    """

    now = utc_iso()

    with db_transaction() as connection:

        cursor = connection.execute(
            """
            UPDATE restrictions
            SET active = 0,
                removed_at = ?,
                removed_by = ?
            WHERE user_id = ?
              AND active = 1
            """,
            (
                now,
                int(admin_id),
                int(user_id),
            ),
        )

        connection.execute(
            """
            UPDATE users
            SET restricted_until = NULL
            WHERE id = ?
            """,
            (int(user_id),),
        )

    return cursor.rowcount


async def unmute_command(
    update,
    context,
):
    """
    /unmute USER_ID
    """

    if not await admin_access_or_return(
        update
    ):
        return

    admin = update.effective_user

    if not context.args:

        await safe_reply(
            update,
            "Использование: <code>/unmute USER_ID</code>",
        )

        return

    try:

        target_id = int(
            context.args[0]
        )

    except ValueError:

        await safe_reply(
            update,
            "Неверный ID.",
        )

        return

    if get_user(target_id) is None:

        await safe_reply(
            update,
            "Пользователь не найден.",
        )

        return

    removed = remove_user_restriction(
        target_id,
        admin.id,
    )

    if not removed:

        await safe_reply(
            update,
            "У пользователя нет активного ограничения.",
        )

        return

    write_moderation_log(
        admin.id,
        "restriction_removed",
        target_user_id=target_id,
    )

    await safe_send(
        context,
        target_id,
        "✅ Администрация сняла временное ограничение. "
        "Отправка обращений снова доступна.",
    )

    await safe_reply(
        update,
        f"✅ Ограничение пользователя {target_id} снято.",
    )


# ============================================================
# 113. ПРОСМОТР ПРЕДУПРЕЖДЕНИЙ ПОЛЬЗОВАТЕЛЯ
# ============================================================

async def warnings_command(
    update,
    context,
):
    """
    /warnings USER_ID
    """

    if not await admin_access_or_return(
        update
    ):
        return

    if not context.args:

        await safe_reply(
            update,
            "Использование: <code>/warnings USER_ID</code>",
        )

        return

    try:

        target_id = int(
            context.args[0]
        )

    except ValueError:

        await safe_reply(
            update,
            "ID должен быть числом.",
        )

        return

    if get_user(target_id) is None:

        await safe_reply(
            update,
            "Пользователь не найден.",
        )

        return

    warnings = get_warning_history(
        target_id,
        50,
    )

    active_count = get_active_warning_count(
        target_id
    )

    lines = [
        f"⚠️ <b>Предупреждения пользователя {target_id}</b>",
        "",
        f"Активных: {active_count}/3",
        "",
    ]

    if not warnings:

        lines.append(
            "Предупреждений пока нет."
        )

    for warning in warnings:

        status = (
            "Активно"
            if warning["active"]
            else "Снято"
        )

        lines.append(
            f"#{warning['id']} — {status}\n"
            f"Причина: {escape_html(warning['reason'])}\n"
            f"Администратор: <code>{warning['admin_id']}</code>\n"
            f"Дата: {escape_html(format_datetime(warning['created']))}\n"
        )

    await safe_reply(
        update,
        "\n".join(lines),
    )


# ============================================================
# 114. ПРОСМОТР ОГРАНИЧЕНИЯ ПОЛЬЗОВАТЕЛЯ
# ============================================================

async def restriction_command(
    update,
    context,
):
    """
    /restriction USER_ID
    """

    if not await admin_access_or_return(
        update
    ):
        return

    if not context.args:

        await safe_reply(
            update,
            "Использование: <code>/restriction USER_ID</code>",
        )

        return

    try:

        target_id = int(
            context.args[0]
        )

    except ValueError:

        await safe_reply(
            update,
            "Неверный ID.",
        )

        return

    restriction = get_active_restriction(
        target_id
    )

    if restriction is None:

        await safe_reply(
            update,
            "У пользователя нет активного ограничения.",
        )

        return

    await safe_reply(
        update,
        (
            f"⏳ <b>Ограничение пользователя {target_id}</b>\n\n"
            f"Причина: {escape_html(restriction['reason'])}\n"
            f"До: {escape_html(format_datetime(restriction['restricted_until']))}"
        ),
    )


# ============================================================
# 115. ПРЕДУПРЕЖДЕНИЕ ИЗ КАРТОЧКИ ОБРАЩЕНИЯ
# ============================================================

async def begin_warning_from_request(
    update,
    context,
    request_id,
):
    """
    Начинает выдачу предупреждения автору обращения.
    """

    query = update.callback_query

    admin = update.effective_user

    if query is None or admin is None:
        return

    if not require_admin(admin.id):

        await deny_admin_access(
            update
        )

        return

    request = get_request_for_admin(
        request_id
    )

    if request is None:

        await query.answer(
            "Обращение не найдено.",
            show_alert=True,
        )

        return

    if request["status"] not in (
        "pending",
        "published",
        "rejected",
    ):

        await query.answer(
            "Нельзя выдать предупреждение по этой заявке.",
            show_alert=True,
        )

        return

    set_user_mode(
        admin.id,
        "warning_reason",
        {
            "target_user_id": request["user_id"],
            "request_id": int(request_id),
        },
    )

    await query.answer()

    await safe_send(
        context,
        admin.id,
        (
            f"⚠️ <b>Предупреждение по обращению #{request_id}</b>\n\n"
            "Напиши причину предупреждения."
        ),
        reply_markup=cancel_keyboard(),
    )


# ============================================================
# 116. ЗАВЕРШЕНИЕ ВЫДАЧИ ПРЕДУПРЕЖДЕНИЯ
# ============================================================

async def finish_warning_from_request(
    update,
    context,
    reason,
):
    """
    Сохраняет предупреждение, начатое из карточки заявки.
    """

    admin = update.effective_user

    if admin is None or not require_admin(admin.id):
        return

    session = get_user_session(
        admin.id
    )

    if session["mode"] != "warning_reason":
        return

    target_id = session["data"].get(
        "target_user_id"
    )

    request_id = session["data"].get(
        "request_id"
    )

    if not target_id:

        clear_user_mode(
            admin.id
        )

        return

    if int(target_id) == OWNER_ID or is_admin(target_id):

        clear_user_mode(
            admin.id
        )

        await safe_reply(
            update,
            "Нельзя выдать предупреждение владельцу или администратору.",
        )

        return

    reason = clean_text(
        reason,
        1000,
    )

    if len(reason) < 3:

        await safe_reply(
            update,
            "Причина должна содержать минимум 3 символа.",
        )

        return

    result = create_warning(
        target_id,
        admin.id,
        reason,
    )

    clear_user_mode(
        admin.id
    )

    write_moderation_log(
        admin.id,
        "warning_issued_from_request",
        target_user_id=target_id,
        request_id=request_id,
        details=reason,
    )

    await notify_user_about_warning(
        context,
        target_id,
        result,
        reason,
    )

    await safe_reply(
        update,
        (
            f"⚠️ Предупреждение выдано.\n"
            f"Пользователь: <code>{target_id}</code>\n"
            f"Номер: {result['warning_number']}/3"
        ),
        reply_markup=admin_panel_keyboard(),
    )


# ============================================================
# 117. ИСТОРИЯ МОДЕРАЦИИ
# ============================================================

async def moderation_history_command(
    update,
    context,
):
    """
    /adminlog
    """

    if not await admin_access_or_return(
        update
    ):
        return

    rows = get_moderation_logs(
        limit=30,
    )

    lines = [
        "📜 <b>ПОСЛЕДНИЕ ДЕЙСТВИЯ АДМИНИСТРАЦИИ</b>",
        "",
    ]

    if not rows:

        lines.append(
            "Записей пока нет."
        )

    for row in rows:

        details = (
            row["details"]
            or "Без подробностей"
        )

        lines.append(
            f"#{row['id']} — "
            f"<b>{escape_html(row['action'])}</b>\n"
            f"Администратор: <code>{row['admin_id']}</code>\n"
            f"Пользователь: "
            f"<code>{row['target_user_id'] or '—'}</code>\n"
            f"Обращение: "
            f"<code>{row['request_id'] or '—'}</code>\n"
            f"Детали: {escape_html(details[:200])}\n"
            f"Дата: {escape_html(format_datetime(row['created']))}\n"
        )

    await safe_reply(
        update,
        "\n".join(lines),
        reply_markup=admin_panel_keyboard(),
    )


# ============================================================
# 118. СТАТИСТИКА МОДЕРАЦИИ
# ============================================================

def get_moderation_statistics():
    """
    Возвращает основные показатели.
    """

    total = db_fetchone(
        """
        SELECT COUNT(*) AS total
        FROM requests
        """
    )

    pending = db_fetchone(
        """
        SELECT COUNT(*) AS total
        FROM requests
        WHERE status = 'pending'
        """
    )

    published = db_fetchone(
        """
        SELECT COUNT(*) AS total
        FROM requests
        WHERE status = 'published'
        """
    )

    rejected = db_fetchone(
        """
        SELECT COUNT(*) AS total
        FROM requests
        WHERE status = 'rejected'
        """
    )

    users = db_fetchone(
        """
        SELECT COUNT(*) AS total
        FROM users
        """
    )

    active_restrictions = db_fetchone(
        """
        SELECT COUNT(*) AS total
        FROM restrictions
        WHERE active = 1
        """
    )

    return {
        "total": int(total["total"] or 0),
        "pending": int(pending["total"] or 0),
        "published": int(published["total"] or 0),
        "rejected": int(rejected["total"] or 0),
        "users": int(users["total"] or 0),
        "restrictions": int(
            active_restrictions["total"] or 0
        ),
    }


async def stats_command(
    update,
    context,
):
    """
    /stats
    """

    if not await admin_access_or_return(
        update
    ):
        return

    stats = get_moderation_statistics()

    text = (
        "📊 <b>СТАТИСТИКА БОТА</b>\n\n"

        f"👥 Пользователей: {stats['users']}\n"

        f"📨 Всего обращений: {stats['total']}\n"

        f"📥 На проверке: {stats['pending']}\n"

        f"📢 Опубликовано: {stats['published']}\n"

        f"❌ Отклонено: {stats['rejected']}\n"

        f"⏳ Активных ограничений: "
        f"{stats['restrictions']}\n"
    )

    await safe_reply(
        update,
        text,
        reply_markup=admin_panel_keyboard(),
    )


# ============================================================
# 119. СТАТИСТИКА ОТДЕЛЬНОГО АДМИНИСТРАТОРА
# ============================================================

def get_admin_statistics(admin_id):
    """
    Считает действия конкретного администратора.
    """

    rows = db_fetchall(
        """
        SELECT action, COUNT(*) AS total
        FROM moderation_logs
        WHERE admin_id = ?
        GROUP BY action
        """,
        (int(admin_id),),
    )

    result = {}

    for row in rows:

        result[row["action"]] = int(
            row["total"]
        )

    return result


async def admin_status_command(
    update,
    context,
):
    """
    /admin_status
    """

    admin = update.effective_user

    if admin is None or not require_admin(admin.id):

        await deny_admin_access(
            update
        )

        return

    stats = get_admin_statistics(
        admin.id
    )

    accepted = stats.get(
        "request_accepted",
        0,
    )

    rejected = stats.get(
        "request_rejected",
        0,
    )

    warnings = stats.get(
        "warning_issued",
        0,
    )

    text = (
        "🛡 <b>ТВОЯ АДМИНИСТРАТИВНАЯ СТАТИСТИКА</b>\n\n"

        f"✅ Принято обращений: {accepted}\n"

        f"❌ Отклонено обращений: {rejected}\n"

        f"⚠️ Выдано предупреждений: {warnings}\n"
    )

    await safe_reply(
        update,
        text,
    )


# ============================================================
# 120. ПРОСМОТР ПРОФИЛЯ ПОЛЬЗОВАТЕЛЯ АДМИНОМ
# ============================================================

async def userinfo_command(
    update,
    context,
):
    """
    /userinfo USER_ID
    """

    if not await admin_access_or_return(
        update
    ):
        return

    if not context.args:

        await safe_reply(
            update,
            "Использование: <code>/userinfo USER_ID</code>",
        )

        return

    try:

        target_id = int(
            context.args[0]
        )

    except ValueError:

        await safe_reply(
            update,
            "ID должен быть числом.",
        )

        return

    user = get_user(
        target_id
    )

    if user is None:

        await safe_reply(
            update,
            "Пользователь не найден.",
        )

        return

    stats = get_user_statistics(
        target_id
    )

    restriction = get_active_restriction(
        target_id
    )

    name = (
        user["first_name"]
        or "Неизвестно"
    )

    username = (
        user["username"]
        or "не указан"
    )

    text = (
        "👤 <b>ИНФОРМАЦИЯ О ПОЛЬЗОВАТЕЛЕ</b>\n\n"

        f"Имя: {escape_html(name)}\n"

        f"Username: {escape_html(username)}\n"

        f"ID: <code>{target_id}</code>\n"

        f"Регистрация: "
        f"{escape_html(format_datetime(user['joined']))}\n"

        f"Последняя активность: "
        f"{escape_html(format_datetime(user['last_seen']))}\n\n"

        f"Обращений: "
        f"{stats['submitted'] if stats else 0}\n"

        f"Опубликовано: "
        f"{stats['published'] if stats else 0}\n"

        f"Отклонено: "
        f"{stats['rejected'] if stats else 0}\n\n"

        f"Предупреждений: "
        f"{get_active_warning_count(target_id)}/3\n"

        f"Ограничение: "
        f"{'Активно' if restriction else 'Нет'}"
    )

    await safe_reply(
        update,
        text,
        reply_markup=InlineKeyboardMarkup(
            [
                [
                    button(
                        "⚠️ Предупредить",
                        f"admin:warn_user:{target_id}",
                    ),
                ],
                [
                    button(
                        "📜 История предупреждений",
                        f"admin:warnings:{target_id}",
                    ),
                ],
                [
                    button(
                        "⬅️ Админ-панель",
                        "admin:panel",
                    ),
                ],
            ]
        ),
    )


# ============================================================
# 121. БАН ПОЛЬЗОВАТЕЛЯ
# ============================================================

async def ban_command(
    update,
    context,
):
    """
    /ban USER_ID причина

    Владелец и другие администраторы защищены
    от блокировки обычными администраторами.
    """

    if not await admin_access_or_return(
        update
    ):
        return

    admin = update.effective_user

    if len(context.args) < 2:

        await safe_reply(
            update,
            "Использование:\n"
            "<code>/ban USER_ID причина</code>",
        )

        return

    try:

        target_id = int(
            context.args[0]
        )

    except ValueError:

        await safe_reply(
            update,
            "Неверный ID.",
        )

        return

    reason = " ".join(
        context.args[1:]
    )

    if target_id == OWNER_ID:

        await safe_reply(
            update,
            "Нельзя заблокировать владельца.",
        )

        return

    if is_admin(target_id):

        await safe_reply(
            update,
            "Нельзя заблокировать другого администратора.",
        )

        return

    if get_user(target_id) is None:

        await safe_reply(
            update,
            "Пользователь не найден.",
        )

        return

    db_execute(
        """
        UPDATE users
        SET is_banned = 1,
            ban_reason = ?,
            ban_until = NULL
        WHERE id = ?
        """,
        (
            clean_text(reason, 1000),
            target_id,
        ),
    )

    write_moderation_log(
        admin.id,
        "user_banned",
        target_user_id=target_id,
        details=reason,
    )

    await safe_send(
        context,
        target_id,
        (
            "🚫 <b>Твой доступ к боту заблокирован.</b>\n\n"
            f"Причина: {escape_html(reason)}"
        ),
    )

    await safe_reply(
        update,
        f"🚫 Пользователь {target_id} заблокирован.",
    )


# ============================================================
# 122. СНЯТИЕ БАНА
# ============================================================

async def unban_command(
    update,
    context,
):
    """
    /unban USER_ID
    """

    if not await admin_access_or_return(
        update
    ):
        return

    admin = update.effective_user

    if not context.args:

        await safe_reply(
            update,
            "Использование: <code>/unban USER_ID</code>",
        )

        return

    try:

        target_id = int(
            context.args[0]
        )

    except ValueError:

        await safe_reply(
            update,
            "Неверный ID.",
        )

        return

    user = get_user(
        target_id
    )

    if user is None:

        await safe_reply(
            update,
            "Пользователь не найден.",
        )

        return

    db_execute(
        """
        UPDATE users
        SET is_banned = 0,
            ban_reason = NULL,
            ban_until = NULL
        WHERE id = ?
        """,
        (target_id,),
    )

    write_moderation_log(
        admin.id,
        "user_unbanned",
        target_user_id=target_id,
    )

    await safe_send(
        context,
        target_id,
        "✅ Блокировка снята. Ты снова можешь пользоваться ботом.",
    )

    await safe_reply(
        update,
        f"✅ Пользователь {target_id} разблокирован.",
    )


# ============================================================
# 123. СПИСОК АДМИНИСТРАТОРОВ
# ============================================================

async def admin_list_command(
    update,
    context,
):
    """
    /adminlist
    """

    if not await admin_access_or_return(
        update
    ):
        return

    admin_ids = sorted(
        set(get_admin_ids()) | {OWNER_ID}
    )

    lines = [
        "🛡 <b>АДМИНИСТРАТОРЫ</b>",
        "",
    ]

    for admin_id in admin_ids:

        role = (
            "👑 Владелец"
            if admin_id == OWNER_ID
            else "🛡 Администратор"
        )

        user = get_user(
            admin_id
        )

        if user:

            name = (
                user["first_name"]
                or "Без имени"
            )

        else:

            name = "Не зарегистрирован"

        lines.append(
            f"{role}\n"
            f"{escape_html(name)} — "
            f"<code>{admin_id}</code>\n"
        )

    await safe_reply(
        update,
        "\n".join(lines),
    )


# ============================================================
# 124. ЭКСПОРТ ОЧЕРЕДИ
# ============================================================

async def export_pending_command(
    update,
    context,
):
    """
    /export_pending

    Создаёт CSV-файл с очередью обращений.
    """

    if not await admin_access_or_return(
        update
    ):
        return

    rows = get_pending_requests(
        limit=1000,
        offset=0,
    )

    output = io.StringIO()

    writer = csv.writer(
        output,
    )

    writer.writerow(
        [
            "id",
            "user_id",
            "category",
            "content",
            "created",
            "priority",
        ]
    )

    for row in rows:

        writer.writerow(
            [
                row["id"],
                row["user_id"],
                row["category"],
                row["content"],
                row["created"],
                row["priority"],
            ]
        )

    data = output.getvalue().encode(
        "utf-8-sig"
    )

    file = io.BytesIO(
        data
    )

    file.name = "pending_requests.csv"

    await update.effective_message.reply_document(
        document=file,
        filename=file.name,
        caption="📥 Очередь ожидающих обращений.",
    )


# ============================================================
# 125. КОМАНДА OWNERSTATS
# ============================================================

async def ownerstats_command(
    update,
    context,
):
    """
    /ownerstats
    """

    if not await owner_access_or_return(
        update
    ):
        return

    stats = get_moderation_statistics()

    admins = len(
        set(get_admin_ids()) | {OWNER_ID}
    )

    active_warnings = db_fetchone(
        """
        SELECT COUNT(*) AS total
        FROM warnings
        WHERE active = 1
        """
    )

    logs = db_fetchone(
        """
        SELECT COUNT(*) AS total
        FROM moderation_logs
        """
    )

    text = (
        "👑 <b>СТАТИСТИКА ВЛАДЕЛЬЦА</b>\n\n"

        f"👥 Пользователей: {stats['users']}\n"

        f"🛡 Администраторов: {admins}\n"

        f"📨 Всего обращений: {stats['total']}\n"

        f"📥 Ожидают проверки: {stats['pending']}\n"

        f"📢 Опубликовано: {stats['published']}\n"

        f"❌ Отклонено: {stats['rejected']}\n"

        f"⚠️ Активных предупреждений: "
        f"{active_warnings['total'] if active_warnings else 0}\n"

        f"📜 Записей журнала: "
        f"{logs['total'] if logs else 0}\n"
    )

    await safe_reply(
        update,
        text,
    )


# ============================================================
# 126. КОНЕЦ ОСНОВНОЙ ЧАСТИ МОДЕРАЦИИ
# ============================================================# ============================================================
# ТЕНЬ ФАСТОВА 3.0
# ЧАСТЬ 4 — ВЛАДЕЛЕЦ, АДМИНИСТРАТОРЫ И НАСТРОЙКИ
# ============================================================


# ============================================================
# 127. ИСПРАВЛЕННАЯ МИГРАЦИЯ МОДЕРАЦИИ
# ============================================================

def migrate_moderation_schema():
    """
    Сначала создаёт необходимые таблицы,
    затем добавляет дополнительные столбцы.
    """

    with db_transaction() as connection:

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS warnings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                admin_id INTEGER NOT NULL,
                reason TEXT NOT NULL,
                warning_number INTEGER NOT NULL,
                active INTEGER NOT NULL DEFAULT 1,
                created TEXT NOT NULL,
                expires_at TEXT,
                removed_at TEXT,
                removed_by INTEGER,
                removal_reason TEXT
            )
            """
        )

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS restrictions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                restricted_until TEXT NOT NULL,
                reason TEXT NOT NULL,
                created TEXT NOT NULL,
                admin_id INTEGER,
                active INTEGER NOT NULL DEFAULT 1,
                removed_at TEXT,
                removed_by INTEGER
            )
            """
        )

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS moderation_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                admin_id INTEGER NOT NULL,
                action TEXT NOT NULL,
                target_user_id INTEGER,
                request_id INTEGER,
                details TEXT,
                created TEXT NOT NULL
            )
            """
        )

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS admins (
                user_id INTEGER PRIMARY KEY,
                added_by INTEGER,
                created TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'admin'
            )
            """
        )

        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_requests_status
            ON requests(status)
            """
        )

        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_requests_user
            ON requests(user_id)
            """
        )

        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_warnings_user
            ON warnings(user_id, active)
            """
        )

        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_mod_logs_created
            ON moderation_logs(created)
            """
        )

    # Таблицы уже существуют, поэтому ALTER TABLE безопасен.
    ensure_column(
        "requests",
        "moderator_id",
        "INTEGER",
    )

    ensure_column(
        "requests",
        "moderated_at",
        "TEXT",
    )

    ensure_column(
        "requests",
        "published_at",
        "TEXT",
    )

    ensure_column(
        "requests",
        "channel_message_id",
        "INTEGER",
    )

    ensure_column(
        "requests",
        "rejection_reason",
        "TEXT",
    )

    ensure_column(
        "requests",
        "priority",
        "INTEGER NOT NULL DEFAULT 0",
    )

    ensure_column(
        "requests",
        "deleted_at",
        "TEXT",
    )

    ensure_column(
        "requests",
        "deleted_by",
        "INTEGER",
    )

    ensure_column(
        "requests",
        "moderation_message_id",
        "INTEGER",
    )

    ensure_column(
        "requests",
        "moderation_chat_id",
        "INTEGER",
    )

    ensure_column(
        "users",
        "warnings_count",
        "INTEGER NOT NULL DEFAULT 0",
    )

    ensure_column(
        "users",
        "restricted_until",
        "TEXT",
    )

    ensure_column(
        "users",
        "last_seen",
        "TEXT",
    )

    ensure_column(
        "users",
        "is_banned",
        "INTEGER NOT NULL DEFAULT 0",
    )

    ensure_column(
        "users",
        "ban_reason",
        "TEXT",
    )

    ensure_column(
        "users",
        "ban_until",
        "TEXT",
    )


# ============================================================
# 128. ПОЛУЧЕНИЕ СПИСКА АДМИНИСТРАТОРОВ
# ============================================================

def get_admin_ids():
    """
    Возвращает ID всех администраторов.
    Владелец включается автоматически.
    """

    rows = db_fetchall(
        """
        SELECT user_id
        FROM admins
        ORDER BY created ASC
        """
    )

    result = {
        int(row["user_id"])
        for row in rows
    }

    result.add(
        int(OWNER_ID)
    )

    return sorted(result)


def is_admin(user_id):
    """
    Проверяет административные права.
    """

    if user_id is None:
        return False

    user_id = int(user_id)

    if user_id == int(OWNER_ID):
        return True

    row = db_fetchone(
        """
        SELECT user_id
        FROM admins
        WHERE user_id = ?
        LIMIT 1
        """,
        (user_id,),
    )

    return row is not None


def add_admin_to_database(
    user_id,
    added_by,
):
    """
    Добавляет администратора.
    """

    user_id = int(user_id)
    added_by = int(added_by)

    if user_id == int(OWNER_ID):
        return False, "Владелец уже имеет права."

    if is_admin(user_id):
        return False, "Этот пользователь уже администратор."

    db_execute(
        """
        INSERT INTO admins(
            user_id,
            added_by,
            added_at,
            created,
            role
        )
        VALUES(?, ?, ?, ?, 'admin')
        """,
        (
            user_id,
            added_by,
            utc_iso(),
            utc_iso(),
        ),
    )

    return True, "Администратор добавлен."


def remove_admin_from_database(
    user_id,
):
    """
    Удаляет администратора.
    """

    user_id = int(user_id)

    if user_id == int(OWNER_ID):
        return False

    affected = db_execute(
        """
        DELETE FROM admins
        WHERE user_id = ?
        """,
        (user_id,),
    )

    return affected > 0


# ============================================================
# 129. КОМАНДА ДОБАВЛЕНИЯ АДМИНИСТРАТОРА
# ============================================================

async def addadmin_command(
    update,
    context,
):
    """
    /addadmin USER_ID
    Доступно только владельцу.
    """

    if not await owner_access_or_return(
        update
    ):
        return

    owner = update.effective_user

    if not context.args:

        await safe_reply(
            update,
            "Использование:\n"
            "<code>/addadmin USER_ID</code>",
        )

        return

    try:

        target_id = int(
            context.args[0]
        )

    except ValueError:

        await safe_reply(
            update,
            "ID должен быть числом.",
        )

        return

    if target_id <= 0:

        await safe_reply(
            update,
            "Некорректный ID пользователя.",
        )

        return

    success, message = add_admin_to_database(
        target_id,
        owner.id,
    )

    if not success:

        await safe_reply(
            update,
            escape_html(message),
        )

        return

    write_moderation_log(
        owner.id,
        "admin_added",
        target_user_id=target_id,
        details="Добавлен новый администратор.",
    )

    await safe_reply(
        update,
        (
            f"✅ Пользователь <code>{target_id}</code> "
            "добавлен в администраторы."
        ),
    )

    await safe_send(
        context,
        target_id,
        (
            "🛡 <b>Тебе выданы права администратора "
            "«Тени Фастова».</b>\n\n"
            "Теперь тебе доступна административная панель."
        ),
    )


# ============================================================
# 130. КОМАНДА УДАЛЕНИЯ АДМИНИСТРАТОРА
# ============================================================

async def deladmin_command(
    update,
    context,
):
    """
    /deladmin USER_ID
    Доступно только владельцу.
    """

    if not await owner_access_or_return(
        update
    ):
        return

    owner = update.effective_user

    if not context.args:

        await safe_reply(
            update,
            "Использование:\n"
            "<code>/deladmin USER_ID</code>",
        )

        return

    try:

        target_id = int(
            context.args[0]
        )

    except ValueError:

        await safe_reply(
            update,
            "ID должен быть числом.",
        )

        return

    if target_id == OWNER_ID:

        await safe_reply(
            update,
            "Нельзя удалить владельца из администраторов.",
        )

        return

    removed = remove_admin_from_database(
        target_id
    )

    if not removed:

        await safe_reply(
            update,
            "Этот пользователь не найден среди администраторов.",
        )

        return

    write_moderation_log(
        owner.id,
        "admin_removed",
        target_user_id=target_id,
        details="Администратор удалён владельцем.",
    )

    await safe_reply(
        update,
        (
            f"✅ У пользователя <code>{target_id}</code> "
            "отозваны права администратора."
        ),
    )

    await safe_send(
        context,
        target_id,
        "ℹ️ Владелец отозвал твои права администратора.",
    )


# ============================================================
# 131. ПРОВЕРКА ПРАВ АДМИНИСТРАТОРА
# ============================================================

async def admin_check_command(
    update,
    context,
):
    """
    /admincheck USER_ID
    """

    if not await owner_access_or_return(
        update
    ):
        return

    if not context.args:

        await safe_reply(
            update,
            "Использование: <code>/admincheck USER_ID</code>",
        )

        return

    try:

        target_id = int(
            context.args[0]
        )

    except ValueError:

        await safe_reply(
            update,
            "ID должен быть числом.",
        )

        return

    status = (
        "🛡 Администратор"
        if is_admin(target_id)
        else "👤 Обычный пользователь"
    )

    await safe_reply(
        update,
        (
            f"Пользователь: <code>{target_id}</code>\n"
            f"Статус: {status}"
        ),
    )


# ============================================================
# 132. ПОЛУЧЕНИЕ ТЕКУЩЕГО ТЕХНИЧЕСКОГО РЕЖИМА
# ============================================================

def maintenance_enabled():
    """
    Проверяет состояние технического режима.
    """

    value = get_setting("maintenance_mode", None)
    if value is None:
        value = get_setting("maintenance", "0")

    return str(value).lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def set_maintenance_enabled(enabled):
    """
    Включает или выключает технический режим.
    """

    value = "1" if enabled else "0"
    set_setting("maintenance", value)
    set_setting("maintenance_mode", value)


# ============================================================
# 133. ВКЛЮЧЕНИЕ ТЕХНИЧЕСКОГО РЕЖИМА
# ============================================================

async def maintenance_on_command(
    update,
    context,
):
    """
    /maintenance on
    """

    if not await owner_access_or_return(
        update
    ):
        return

    set_maintenance_enabled(
        True
    )

    owner = update.effective_user

    write_moderation_log(
        owner.id,
        "maintenance_enabled",
        details="Владелец включил технический режим.",
    )

    await safe_reply(
        update,
        (
            "🔧 <b>ТЕХНИЧЕСКИЙ РЕЖИМ ВКЛЮЧЁН</b>\n\n"
            "Обычные пользователи больше не смогут "
            "пользоваться ботом до завершения работ.\n\n"
            "Владелец и администраторы сохраняют доступ."
        ),
    )


# ============================================================
# 134. ВЫКЛЮЧЕНИЕ ТЕХНИЧЕСКОГО РЕЖИМА
# ============================================================

async def maintenance_off_command(
    update,
    context,
):
    """
    /maintenance off
    """

    if not await owner_access_or_return(
        update
    ):
        return

    set_maintenance_enabled(
        False
    )

    owner = update.effective_user

    write_moderation_log(
        owner.id,
        "maintenance_disabled",
        details="Владелец выключил технический режим.",
    )

    await safe_reply(
        update,
        (
            "✅ <b>ТЕХНИЧЕСКИЙ РЕЖИМ ВЫКЛЮЧЕН</b>\n\n"
            "Бот снова доступен обычным пользователям."
        ),
    )


# ============================================================
# 135. УНИВЕРСАЛЬНАЯ КОМАНДА ТЕХНИЧЕСКОГО РЕЖИМА
# ============================================================

async def maintenance_command(
    update,
    context,
):
    """
    /maintenance on
    /maintenance off
    """

    if not await owner_access_or_return(
        update
    ):
        return

    if not context.args:

        current = (
            "включён"
            if maintenance_enabled()
            else "выключен"
        )

        await safe_reply(
            update,
            (
                f"Технический режим сейчас: <b>{current}</b>.\n\n"
                "Использование:\n"
                "<code>/maintenance on</code>\n"
                "<code>/maintenance off</code>"
            ),
        )

        return

    action = context.args[0].lower()

    if action in (
        "on",
        "вкл",
        "включить",
    ):

        await maintenance_on_command(
            update,
            context,
        )

        return

    if action in (
        "off",
        "выкл",
        "выключить",
    ):

        await maintenance_off_command(
            update,
            context,
        )

        return

    await safe_reply(
        update,
        "Используй <code>/maintenance on</code> или <code>/maintenance off</code>.",
    )


# ============================================================
# 136. ПРОВЕРКА ТЕХНИЧЕСКОГО РЕЖИМА
# ============================================================

async def maintenance_guard(
    update,
    context,
):
    """
    Проверяет, можно ли пользователю продолжать работу.
    """

    user = update.effective_user

    if user is None:
        return False

    if not maintenance_enabled():
        return True

    if require_admin(user.id):
        return True

    await safe_reply(
        update,
        (
            "🔧 <b>В боте проводятся технические работы.</b>\n\n"
            "Попробуй воспользоваться ботом немного позже."
        ),
    )

    return False


# ============================================================
# 137. НАСТРОЙКА ПУБЛИЧНОГО КАНАЛА
# ============================================================

def normalize_channel_value(value):
    """
    Проверяет и нормализует адрес канала.
    """

    value = clean_text(
        value,
        100,
    ).strip()

    if not value:
        raise ValueError(
            "Адрес канала не указан."
        )

    if value.startswith("https://t.me/"):

        value = value.replace(
            "https://t.me/",
            "@",
            1,
        )

    if value.startswith("t.me/"):

        value = value.replace(
            "t.me/",
            "@",
            1,
        )

    if value.startswith("@"):

        username = value[1:]

        if not username.replace("_", "").isalnum():
            raise ValueError(
                "Некорректный username канала."
            )

        if len(username) < 5 or len(username) > 32:
            raise ValueError(
                "Некорректная длина username канала."
            )

        return value

    if value.startswith("-100"):

        try:
            int(value)
        except ValueError:
            raise ValueError(
                "Некорректный числовой ID канала."
            )

        return value

    raise ValueError(
        "Укажи @username канала или числовой ID."
    )


async def setchannel_command(
    update,
    context,
):
    """
    /setchannel @channel
    """

    if not await owner_access_or_return(
        update
    ):
        return

    if not context.args:

        await safe_reply(
            update,
            (
                "Использование:\n"
                "<code>/setchannel @channel</code>\n\n"
                "Бот должен иметь право публиковать сообщения."
            ),
        )

        return

    try:

        channel = normalize_channel_value(
            context.args[0]
        )

    except ValueError as error:

        await safe_reply(
            update,
            escape_html(str(error)),
        )

        return

    try:

        chat = await context.bot.get_chat(
            channel
        )

        if chat.type != "channel":

            await safe_reply(
                update,
                "Указанный чат не является каналом.",
            )

            return

        bot_member = await context.bot.get_chat_member(
            chat.id,
            context.bot.id,
        )

        if bot_member.status not in (
            "administrator",
            "creator",
        ):

            await safe_reply(
                update,
                "Сначала добавь бота в канал администратором.",
            )

            return

        if (
            bot_member.status == "administrator"
            and not getattr(
                bot_member,
                "can_post_messages",
                False,
            )
        ):

            await safe_reply(
                update,
                "У бота нет права публиковать сообщения в этом канале.",
            )

            return

        set_setting(
            "channel",
            str(chat.id),
        )

        owner = update.effective_user

        write_moderation_log(
            owner.id,
            "channel_changed",
            details=f"Новый канал: {chat.id}",
        )

        await safe_reply(
            update,
            (
                "✅ <b>Канал обновлён.</b>\n\n"
                f"Название: {escape_html(chat.title or 'Без названия')}\n"
                f"ID: <code>{chat.id}</code>"
            ),
        )

    except TelegramError as error:

        log.warning(
            "Ошибка настройки канала: %s",
            error,
        )

        await safe_reply(
            update,
            (
                "❌ Не удалось проверить канал.\n"
                "Убедись, что бот добавлен в него."
            ),
        )


# ============================================================
# 138. НАСТРОЙКА АДМИНСКОГО ЧАТА
# ============================================================

async def setadminchat_command(
    update,
    context,
):
    """
    /setadminchat CHAT_ID
    """

    if not await owner_access_or_return(
        update
    ):
        return

    if not context.args:

        await safe_reply(
            update,
            "Использование: <code>/setadminchat CHAT_ID</code>",
        )

        return

    try:

        chat_id = int(
            context.args[0]
        )

    except ValueError:

        await safe_reply(
            update,
            "ID чата должен быть числом.",
        )

        return

    try:

        chat = await context.bot.get_chat(
            chat_id
        )

        set_setting(
            "admin_chat",
            str(chat.id),
        )

        # Обновляем старый ключ для совместимости со старыми
        # частями кода/установками базы. Новая логика использует admin_chat.
        set_setting(
            "admin_chat_id",
            str(chat.id),
        )

        owner = update.effective_user

        write_moderation_log(
            owner.id,
            "admin_chat_changed",
            details=f"Новый админский чат: {chat.id}",
        )

        await safe_reply(
            update,
            (
                "✅ Административный чат установлен.\n\n"
                f"Название: {escape_html(chat.title or 'Личный чат')}\n"
                f"ID: <code>{chat.id}</code>"
            ),
        )

    except TelegramError:

        await safe_reply(
            update,
            (
                "❌ Не удалось получить информацию о чате.\n"
                "Проверь ID и убедись, что бот добавлен в чат."
            ),
        )


# ============================================================
# 139. ИНФОРМАЦИЯ О ТЕКУЩИХ НАСТРОЙКАХ
# ============================================================

async def systeminfo_command(
    update,
    context,
):
    """
    /systeminfo
    """

    if not await owner_access_or_return(
        update
    ):
        return

    channel = get_setting(
        "channel",
        DEFAULT_CHANNEL,
    )

    admin_chat = get_admin_chat_id()

    maintenance = (
        "Включён"
        if maintenance_enabled()
        else "Выключен"
    )

    admin_count = len(
        get_admin_ids()
    )

    stats = get_moderation_statistics()

    text = (
        "⚙️ <b>СИСТЕМНАЯ ИНФОРМАЦИЯ</b>\n\n"

        f"Версия: <b>{BOT_NAME}</b>\n"

        f"Владелец: <code>{OWNER_ID}</code>\n"

        f"Администраторов: {admin_count}\n"

        f"Канал: <code>{escape_html(str(channel))}</code>\n"

        f"Админский чат: "
        f"<code>{escape_html(str(admin_chat or 'не задан'))}</code>\n"

        f"Технический режим: <b>{maintenance}</b>\n\n"

        f"Пользователей: {stats['users']}\n"

        f"Всего обращений: {stats['total']}\n"

        f"Ожидают: {stats['pending']}\n"
    )

    await safe_reply(
        update,
        text,
    )


# ============================================================
# 140. ПОЛУЧЕНИЕ ПУТИ К БАЗЕ ДАННЫХ
# ============================================================

def get_database_path():
    """
    Возвращает путь к основной SQLite-базе.

    Если в первой части проекта используется другое
    имя переменной, укажи его здесь.
    """

    configured = globals().get(
        "DB_PATH",
        None,
    )

    if configured:
        return os.path.abspath(
            configured
        )

    configured = globals().get(
        "DATABASE_PATH",
        None,
    )

    if configured:
        return os.path.abspath(
            configured
        )

    return os.path.abspath(
        "ten_fastova.db"
    )


# ============================================================
# 141. СОЗДАНИЕ РЕЗЕРВНОЙ КОПИИ БАЗЫ
# ============================================================

def create_database_backup():
    """
    Создаёт согласованную резервную копию SQLite.

    Используется SQLite backup API, а не обычное
    копирование файла во время активной записи.
    """

    source_path = get_database_path()

    if not os.path.exists(source_path):
        raise FileNotFoundError(
            "Файл базы данных не найден."
        )

    backup_dir = os.path.join(
        os.path.dirname(source_path),
        "backups",
    )

    os.makedirs(
        backup_dir,
        exist_ok=True,
    )

    timestamp = datetime.now(
        timezone.utc
    ).strftime(
        "%Y%m%d_%H%M%S"
    )

    backup_path = os.path.join(
        backup_dir,
        f"ten_fastova_backup_{timestamp}.db",
    )

    source = sqlite3.connect(
        source_path,
        timeout=30,
    )

    destination = sqlite3.connect(
        backup_path,
        timeout=30,
    )

    try:

        source.backup(
            destination
        )

        check = destination.execute(
            "PRAGMA integrity_check"
        ).fetchone()

        if not check or check[0] != "ok":

            raise RuntimeError(
                "Проверка целостности резервной копии не пройдена."
            )

    finally:

        destination.close()
        source.close()

    return backup_path


# ============================================================
# 142. КОМАНДА РЕЗЕРВНОГО КОПИРОВАНИЯ
# ============================================================

async def backup_command(
    update,
    context,
):
    """
    /backup
    """

    if not await owner_access_or_return(
        update
    ):
        return

    owner = update.effective_user

    await safe_reply(
        update,
        "⏳ Создаю резервную копию базы данных...",
    )

    try:

        backup_path = create_database_backup()

        with open(
            backup_path,
            "rb",
        ) as backup_file:

            await context.bot.send_document(
                chat_id=owner.id,
                document=backup_file,
                filename=os.path.basename(
                    backup_path
                ),
                caption=(
                    "🗄 <b>Резервная копия «Тени Фастова»</b>\n\n"
                    "Проверка целостности SQLite пройдена."
                ),
                parse_mode=ParseMode.HTML,
            )

        write_moderation_log(
            owner.id,
            "database_backup_created",
            details=os.path.basename(backup_path),
        )

    except Exception:

        log.exception(
            "Ошибка создания резервной копии."
        )

        await safe_send(
            context,
            owner.id,
            "❌ Не удалось создать резервную копию. Подробности записаны в журнал.",
        )


# ============================================================
# 143. ПРОВЕРКА SQLITE-ФАЙЛА
# ============================================================

def validate_database_file(path):
    """
    Проверяет, что файл является исправной SQLite-базой.
    """

    if not os.path.isfile(path):
        return False, "Файл не найден."

    if os.path.getsize(path) <= 0:
        return False, "Файл пустой."

    connection = None

    try:

        connection = sqlite3.connect(
            f"file:{path}?mode=ro",
            uri=True,
            timeout=10,
        )

        result = connection.execute(
            "PRAGMA integrity_check"
        ).fetchone()

        if not result or result[0] != "ok":

            return False, "Ошибка целостности базы."

        tables = connection.execute(
            """
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
            """
        ).fetchall()

        table_names = {
            row[0]
            for row in tables
        }

        if "users" not in table_names:
            return False, "В файле отсутствует таблица users."

        if "requests" not in table_names:
            return False, "В файле отсутствует таблица requests."

        return True, "База данных прошла проверку."

    except sqlite3.Error as error:

        return False, str(error)

    finally:

        if connection is not None:
            connection.close()


# ============================================================
# 144. НАЧАЛО ВОССТАНОВЛЕНИЯ БАЗЫ
# ============================================================

async def restore_command(
    update,
    context,
):
    """
    /restore

    Запрашивает подтверждение перед загрузкой
    резервной копии.
    """

    if not await owner_access_or_return(
        update
    ):
        return

    owner = update.effective_user

    set_user_mode(
        owner.id,
        "restore_waiting_file",
        {},
    )

    await safe_reply(
        update,
        (
            "⚠️ <b>ВОССТАНОВЛЕНИЕ БАЗЫ ДАННЫХ</b>\n\n"
            "Отправь документ с резервной копией SQLite.\n\n"
            "Перед заменой текущей базы будет создана "
            "дополнительная резервная копия.\n\n"
            "При восстановлении данные, созданные после "
            "выбранной копии, могут быть потеряны."
        ),
        reply_markup=cancel_keyboard(),
    )


# ============================================================
# 145. ПРИЁМ ФАЙЛА ДЛЯ ВОССТАНОВЛЕНИЯ
# ============================================================

async def handle_restore_document(
    update,
    context,
):
    """
    Обрабатывает загруженный владельцем файл базы.
    """

    owner = update.effective_user

    if owner is None or not require_owner(owner.id):
        return

    session = get_user_session(
        owner.id
    )

    if session["mode"] != "restore_waiting_file":
        return

    message = update.effective_message

    if message is None or message.document is None:

        await safe_reply(
            update,
            "Отправь резервную копию именно как документ.",
        )

        return

    document = message.document

    if document.file_size and document.file_size > 100 * 1024 * 1024:

        await safe_reply(
            update,
            "Файл слишком большой. Максимальный размер — 100 МБ.",
        )

        return

    filename = (
        document.file_name
        or ""
    ).lower()

    if not filename.endswith(
        (".db", ".sqlite", ".sqlite3")
    ):

        await safe_reply(
            update,
            "Нужен файл SQLite с расширением .db, .sqlite или .sqlite3.",
        )

        return

    restore_dir = os.path.abspath(
        "restore_temp"
    )

    os.makedirs(
        restore_dir,
        exist_ok=True,
    )

    temporary_path = os.path.join(
        restore_dir,
        f"restore_{owner.id}_{document.file_unique_id}.db",
    )

    try:

        telegram_file = await context.bot.get_file(
            document.file_id
        )

        await telegram_file.download_to_drive(
            custom_path=temporary_path
        )

        valid, validation_message = validate_database_file(
            temporary_path
        )

        if not valid:

            await safe_reply(
                update,
                (
                    "❌ Файл не прошёл проверку.\n\n"
                    f"{escape_html(validation_message)}"
                ),
            )

            return

        set_user_mode(
            owner.id,
            "restore_confirm",
            {
                "temporary_path": temporary_path,
                "filename": os.path.basename(filename),
            },
        )

        await safe_reply(
            update,
            (
                "✅ <b>Файл прошёл проверку.</b>\n\n"
                "Восстановление заменит текущую базу.\n"
                "Перед заменой будет создана резервная копия.\n\n"
                "Подтверди действие:"
            ),
            reply_markup=InlineKeyboardMarkup(
                [
                    [
                        button(
                            "⚠️ Подтвердить восстановление",
                            "owner:restore:confirm",
                        ),
                    ],
                    [
                        button(
                            "❌ Отмена",
                            "owner:restore:cancel",
                        ),
                    ],
                ]
            ),
        )

    except Exception:

        log.exception(
            "Ошибка загрузки файла восстановления."
        )

        await safe_reply(
            update,
            "❌ Не удалось обработать файл восстановления.",
        )


# ============================================================
# 146. ВОССТАНОВЛЕНИЕ БАЗЫ ПОСЛЕ ПОДТВЕРЖДЕНИЯ
# ============================================================

def replace_database_from_backup(
    backup_path,
):
    """
    Заменяет основную базу проверенной копией.

    Функцию следует вызывать только после подтверждения
    владельцем и при остановленных фоновых операциях
    записи в базу.
    """

    valid, message = validate_database_file(
        backup_path
    )

    if not valid:
        raise ValueError(message)

    current_path = get_database_path()

    # Сначала создаём резервную копию текущей базы.
    safety_backup = create_database_backup()

    # Проверяем, что временная копия находится
    # на том же файловом разделе.
    target_dir = os.path.dirname(
        current_path
    ) or "."

    os.makedirs(
        target_dir,
        exist_ok=True,
    )

    replacement_path = (
        current_path + ".restore_tmp"
    )

    source = sqlite3.connect(
        f"file:{os.path.abspath(backup_path)}?mode=ro",
        uri=True,
    )

    destination = sqlite3.connect(
        replacement_path,
    )

    try:

        source.backup(
            destination
        )

        check = destination.execute(
            "PRAGMA integrity_check"
        ).fetchone()

        if not check or check[0] != "ok":

            raise RuntimeError(
                "Восстановленная копия не прошла проверку."
            )

    finally:

        destination.close()
        source.close()

    os.replace(
        replacement_path,
        current_path,
    )

    return safety_backup


# ============================================================
# 147. ПОДТВЕРЖДЕНИЕ ВОССТАНОВЛЕНИЯ
# ============================================================

async def confirm_restore_callback(
    update,
    context,
):
    """
    Подтверждает восстановление базы.
    """

    query = update.callback_query

    owner = update.effective_user

    if query is None or owner is None:
        return

    if not require_owner(owner.id):

        await deny_admin_access(
            update
        )

        return

    session = get_user_session(
        owner.id
    )

    if session["mode"] != "restore_confirm":

        await query.answer(
            "Нет ожидающего восстановления.",
            show_alert=True,
        )

        return

    temporary_path = session["data"].get(
        "temporary_path"
    )

    if not temporary_path or not os.path.isfile(temporary_path):

        clear_user_mode(
            owner.id
        )

        await query.answer(
            "Файл восстановления не найден.",
            show_alert=True,
        )

        return

    await query.answer(
        "Начинаю восстановление..."
    )

    try:

        safety_backup = replace_database_from_backup(
            temporary_path
        )

        clear_user_mode(
            owner.id
        )

        write_moderation_log(
            owner.id,
            "database_restored",
            details=os.path.basename(temporary_path),
        )

        await safe_send(
            context,
            owner.id,
            (
                "✅ База данных восстановлена.\n\n"
                "Перед заменой была создана резервная копия:\n"
                f"<code>{escape_html(safety_backup)}</code>\n\n"
                "Для полной надёжности перезапусти процесс бота."
            ),
        )

    except Exception:

        log.exception(
            "Ошибка восстановления базы данных."
        )

        await safe_send(
            context,
            owner.id,
            "❌ Восстановление не завершилось. "
            "Текущая база не должна считаться заменённой.",
        )


# ============================================================
# 148. ОТМЕНА ВОССТАНОВЛЕНИЯ
# ============================================================

async def cancel_restore_callback(
    update,
    context,
):
    """
    Отменяет ожидающее восстановление.
    """

    query = update.callback_query

    owner = update.effective_user

    if query is None or owner is None:
        return

    if not require_owner(owner.id):

        await deny_admin_access(
            update
        )

        return

    session = get_user_session(
        owner.id
    )

    temporary_path = session["data"].get(
        "temporary_path"
    )

    if temporary_path and os.path.isfile(temporary_path):

        try:
            os.remove(
                temporary_path
            )
        except OSError:
            log.warning(
                "Не удалось удалить временный файл восстановления."
            )

    clear_user_mode(
        owner.id
    )

    await query.answer(
        "Восстановление отменено."
    )

    try:

        await query.edit_message_text(
            "❌ Восстановление базы отменено."
        )

    except TelegramError:
        pass


# ============================================================
# 149. КОМАНДА ДЛЯ ПОЛУЧЕНИЯ ID ЧАТА
# ============================================================

async def chatid_command(
    update,
    context,
):
    """
    /chatid
    """

    user = update.effective_user

    if user is None or not require_admin(user.id):

        await deny_admin_access(
            update
        )

        return

    chat = update.effective_chat

    if chat is None:
        return

    await safe_reply(
        update,
        (
            "🆔 <b>Информация о чате</b>\n\n"
            f"ID: <code>{chat.id}</code>\n"
            f"Тип: <code>{escape_html(chat.type)}</code>\n"
            f"Название: {escape_html(chat.title or 'Личный чат')}"
        ),
    )


# ============================================================
# 150. КОМАНДА ПРОВЕРКИ КАНАЛА
# ============================================================

async def checkchannel_command(
    update,
    context,
):
    """
    /checkchannel
    """

    if not await owner_access_or_return(
        update
    ):
        return

    channel = get_setting(
        "channel",
        DEFAULT_CHANNEL,
    )

    try:

        chat = await context.bot.get_chat(
            channel
        )

        member = await context.bot.get_chat_member(
            chat.id,
            context.bot.id,
        )

        can_post = (
            member.status == "creator"
            or (
                member.status == "administrator"
                and getattr(
                    member,
                    "can_post_messages",
                    False,
                )
            )
        )

        status = (
            "✅ Может публиковать"
            if can_post
            else "❌ Нет права публикации"
        )

        await safe_reply(
            update,
            (
                "📢 <b>ПРОВЕРКА КАНАЛА</b>\n\n"
                f"Название: {escape_html(chat.title or 'Без названия')}\n"
                f"ID: <code>{chat.id}</code>\n"
                f"Статус бота: <code>{escape_html(member.status)}</code>\n"
                f"Публикация: {status}"
            ),
        )

    except TelegramError:

        await safe_reply(
            update,
            "❌ Не удалось получить информацию о канале.",
        )


# ============================================================
# 151. КОМАНДА ПЕРЕЗАПУСКА НЕ ПРЕДОСТАВЛЯЕТСЯ
# ============================================================

async def restart_info_command(
    update,
    context,
):
    """
    /restart

    Самостоятельно завершать процесс из обработчика
    небезопасно: способ перезапуска зависит от хостинга.
    """

    if not await owner_access_or_return(
        update
    ):
        return

    await safe_reply(
        update,
        (
            "ℹ️ Бот не может универсально перезапустить "
            "сам себя через Telegram.\n\n"
            "Перезапусти процесс способом, который "
            "используешь для запуска бота."
        ),
    )


# ============================================================
# 152. КОМАНДА ОЧИСТКИ ВРЕМЕННЫХ ФАЙЛОВ
# ============================================================

async def cleanup_temp_command(
    update,
    context,
):
    """
    /cleanup_temp
    """

    if not await owner_access_or_return(
        update
    ):
        return

    directories = [
        "restore_temp",
    ]

    removed = 0

    for directory in directories:

        if not os.path.isdir(directory):
            continue

        for filename in os.listdir(directory):

            path = os.path.join(
                directory,
                filename,
            )

            if not os.path.isfile(path):
                continue

            try:

                os.remove(path)
                removed += 1

            except OSError:

                log.warning(
                    "Не удалось удалить временный файл: %s",
                    path,
                )

    write_moderation_log(
        update.effective_user.id,
        "temporary_files_cleaned",
        details=f"Удалено файлов: {removed}",
    )

    await safe_reply(
        update,
        f"🧹 Удалено временных файлов: {removed}.",
    )


# ============================================================
# 153. КЛАВИАТУРА ВЛАДЕЛЬЦА
# ============================================================

def owner_panel_keyboard():
    """
    Кнопки управления владельца.
    """

    return InlineKeyboardMarkup(
        [

            [
                button(
                    "📊 Статистика",
                    "owner:stats",
                ),

                button(
                    "🛡 Администраторы",
                    "owner:admins",
                ),
            ],

            [
                button(
                    "🔧 Технический режим",
                    "owner:maintenance",
                ),
            ],

            [
                button(
                    "📢 Настройки канала",
                    "owner:channel",
                ),
            ],

            [
                button(
                    "🗄 Резервная копия",
                    "owner:backup",
                ),
            ],

            [
                button(
                    "⚙️ Системная информация",
                    "owner:systeminfo",
                ),
            ],

            [
                button(
                    "⬅️ Главное меню",
                    "home",
                ),
            ],

        ]
    )


# ============================================================
# 154. КОМАНДА OWNER
# ============================================================

async def owner_command(
    update,
    context,
):
    """
    /owner
    """

    if not await owner_access_or_return(
        update
    ):
        return

    stats = get_moderation_statistics()

    text = (
        "👑 <b>ПАНЕЛЬ ВЛАДЕЛЬЦА</b>\n\n"

        f"Пользователей: {stats['users']}\n"

        f"Ожидают модерации: {stats['pending']}\n"

        f"Опубликовано: {stats['published']}\n"

        f"Отклонено: {stats['rejected']}\n\n"

        "Выбери раздел управления."
    )

    await safe_reply(
        update,
        text,
        reply_markup=owner_panel_keyboard(),
    )


# ============================================================
# 155. СПИСОК ОСНОВНЫХ КОМАНД ВЛАДЕЛЬЦА
# ============================================================

OWNER_COMMANDS_TEXT = """
👑 <b>КОМАНДЫ ВЛАДЕЛЬЦА</b>

<code>/owner</code> — панель владельца
<code>/ownerstats</code> — расширенная статистика
<code>/addadmin ID</code> — добавить администратора
<code>/deladmin ID</code> — удалить администратора
<code>/adminlist</code> — список администраторов
<code>/admincheck ID</code> — проверить права
<code>/maintenance on</code> — включить техработы
<code>/maintenance off</code> — выключить техработы
<code>/setchannel @channel</code> — изменить канал
<code>/setadminchat ID</code> — изменить админский чат
<code>/checkchannel</code> — проверить права бота
<code>/backup</code> — создать резервную копию
<code>/restore</code> — восстановить базу
<code>/systeminfo</code> — системная информация
<code>/adminlog</code> — журнал действий
<code>/cleanup_temp</code> — очистить временные файлы
"""


async def ownerhelp_command(
    update,
    context,
):
    """
    /ownerhelp
    """

    if not await owner_access_or_return(
        update
    ):
        return

    await safe_reply(
        update,
        OWNER_COMMANDS_TEXT,
    )


# ============================================================
# 156. СПИСОК КОМАНД АДМИНИСТРАТОРА
# ============================================================

ADMIN_COMMANDS_TEXT = """
🛡 <b>КОМАНДЫ АДМИНИСТРАТОРА</b>

<code>/admin</code> — админ-панель
<code>/pending</code> — очередь обращений
<code>/stats</code> — статистика
<code>/userinfo ID</code> — профиль пользователя
<code>/warn ID причина</code> — выдать предупреждение
<code>/warnings ID</code> — история предупреждений
<code>/restriction ID</code> — проверить ограничение
<code>/unmute ID</code> — снять ограничение
<code>/ban ID причина</code> — заблокировать пользователя
<code>/unban ID</code> — снять блокировку
<code>/admin_status</code> — личная статистика
<code>/adminlist</code> — список администраторов
<code>/adminlog</code> — журнал действий
<code>/chatid</code> — узнать ID чата
<code>/export_pending</code> — выгрузить очередь
"""


async def adminhelp_command(
    update,
    context,
):
    """
    /adminhelp
    """

    if not await admin_access_or_return(
        update
    ):
        return

    await safe_reply(
        update,
        ADMIN_COMMANDS_TEXT,
    )


# ============================================================
# 157. РЕГИСТРАЦИЯ КОМАНД АДМИНИСТРАТОРОВ
# ============================================================

def register_admin_commands(application):
    """
    Подключает команды администратора и владельца.

    Вызывается из основной функции запуска.
    """

    application.add_handler(
        CommandHandler(
            "admin",
            admin_panel_command,
        )
    )

    application.add_handler(
        CommandHandler(
            "pending",
            lambda update, context: show_pending_requests(
                update,
                context,
                0,
            ),
        )
    )

    application.add_handler(
        CommandHandler(
            "stats",
            stats_command,
        )
    )

    application.add_handler(
        CommandHandler(
            "userinfo",
            userinfo_command,
        )
    )

    application.add_handler(
        CommandHandler(
            "warn",
            warn_command,
        )
    )

    application.add_handler(
        CommandHandler(
            "warnings",
            warnings_command,
        )
    )

    application.add_handler(
        CommandHandler(
            "restriction",
            restriction_command,
        )
    )

    application.add_handler(
        CommandHandler(
            "unmute",
            unmute_command,
        )
    )

    application.add_handler(
        CommandHandler(
            "ban",
            ban_command,
        )
    )

    application.add_handler(
        CommandHandler(
            "unban",
            unban_command,
        )
    )

    application.add_handler(
        CommandHandler(
            "admin_status",
            admin_status_command,
        )
    )

    application.add_handler(
        CommandHandler(
            "adminlist",
            admin_list_command,
        )
    )

    application.add_handler(
        CommandHandler(
            "adminlog",
            moderation_history_command,
        )
    )

    application.add_handler(
        CommandHandler(
            "export_pending",
            export_pending_command,
        )
    )

    application.add_handler(
        CommandHandler(
            "chatid",
            chatid_command,
        )
    )

    application.add_handler(
        CommandHandler(
            "adminhelp",
            adminhelp_command,
        )
    )

    application.add_handler(
        CommandHandler(
            "owner",
            owner_command,
        )
    )

    application.add_handler(
        CommandHandler(
            "ownerstats",
            ownerstats_command,
        )
    )

    application.add_handler(
        CommandHandler(
            "addadmin",
            addadmin_command,
        )
    )

    application.add_handler(
        CommandHandler(
            "deladmin",
            deladmin_command,
        )
    )

    application.add_handler(
        CommandHandler(
            "admincheck",
            admin_check_command,
        )
    )

    application.add_handler(
        CommandHandler(
            "maintenance",
            maintenance_command,
        )
    )

    application.add_handler(
        CommandHandler(
            "setchannel",
            setchannel_command,
        )
    )

    application.add_handler(
        CommandHandler(
            "setadminchat",
            setadminchat_command,
        )
    )

    application.add_handler(
        CommandHandler(
            "systeminfo",
            systeminfo_command,
        )
    )

    application.add_handler(
        CommandHandler(
            "backup",
            backup_command,
        )
    )

    application.add_handler(
        CommandHandler(
            "restore",
            restore_command,
        )
    )

    application.add_handler(
        CommandHandler(
            "checkchannel",
            checkchannel_command,
        )
    )

    application.add_handler(
        CommandHandler(
            "restart",
            restart_info_command,
        )
    )

    application.add_handler(
        CommandHandler(
            "cleanup_temp",
            cleanup_temp_command,
        )
    )

    application.add_handler(
        CommandHandler(
            "ownerhelp",
            ownerhelp_command,
        )
    )


# ============================================================
# 158. КОНЕЦ ЧАСТИ 4
# ============================================================# ============================================================
# ТЕНЬ ФАСТОВА 3.0
# ЧАСТЬ 5 — АДМИНИСТРАТИВНАЯ ПАНЕЛЬ И МОДЕРАЦИЯ
# ============================================================


# ============================================================
# 159. ПРОВЕРКА ПРАВ АДМИНИСТРАТОРА
# ============================================================

def require_admin(user_id):
    """
    Владелец автоматически считается администратором.
    """

    if user_id is None:
        return False

    try:
        user_id = int(user_id)
    except (TypeError, ValueError):
        return False

    return (
        user_id == int(OWNER_ID)
        or is_admin(user_id)
    )


async def admin_access_or_return(update):
    """
    Проверяет права администратора и отправляет отказ.
    """

    user = update.effective_user

    if user is not None and require_admin(user.id):
        return True

    await deny_admin_access(update)
    return False


async def owner_access_or_return(update):
    """
    Проверяет, что команду вызывает именно владелец.
    """

    user = update.effective_user

    if user is not None and int(user.id) == int(OWNER_ID):
        return True

    await deny_admin_access(update)
    return False


async def deny_admin_access(update):
    """
    Универсальное сообщение об отсутствии прав.
    """

    message = update.effective_message

    if message is not None:
        try:
            await message.reply_text(
                "⛔ У тебя нет доступа к этому разделу."
            )
        except TelegramError:
            log.exception(
                "Не удалось отправить сообщение об отказе в доступе."
            )

    query = update.callback_query

    if query is not None:
        try:
            await query.answer(
                "Недостаточно прав.",
                show_alert=True,
            )
        except TelegramError:
            pass


# ============================================================
# 160. ЖУРНАЛ ДЕЙСТВИЙ МОДЕРАЦИИ
# ============================================================

def write_moderation_log(
    admin_id,
    action,
    target_user_id=None,
    request_id=None,
    details=None,
):
    """
    Записывает административное действие.
    """

    db_execute(
        """
        INSERT INTO moderation_logs(
            admin_id,
            action,
            target_user_id,
            request_id,
            details,
            created
        )
        VALUES(?, ?, ?, ?, ?, ?)
        """,
        (
            int(admin_id),
            str(action),
            (
                int(target_user_id)
                if target_user_id is not None
                else None
            ),
            (
                int(request_id)
                if request_id is not None
                else None
            ),
            clean_text(
                details or "",
                2000,
            ),
            utc_iso(),
        ),
    )


# ============================================================
# 161. ПОЛУЧЕНИЕ СТАТИСТИКИ МОДЕРАЦИИ
# ============================================================

def get_moderation_statistics():
    """
    Возвращает общую статистику для панелей.
    """

    users_row = db_fetchone(
        "SELECT COUNT(*) AS amount FROM users"
    )

    total_row = db_fetchone(
        "SELECT COUNT(*) AS amount FROM requests"
    )

    pending_row = db_fetchone(
        """
        SELECT COUNT(*) AS amount
        FROM requests
        WHERE status = 'pending'
        """
    )

    published_row = db_fetchone(
        """
        SELECT COUNT(*) AS amount
        FROM requests
        WHERE status = 'published'
        """
    )

    rejected_row = db_fetchone(
        """
        SELECT COUNT(*) AS amount
        FROM requests
        WHERE status = 'rejected'
        """
    )

    return {
        "users": int(users_row["amount"] or 0),
        "total": int(total_row["amount"] or 0),
        "pending": int(pending_row["amount"] or 0),
        "published": int(published_row["amount"] or 0),
        "rejected": int(rejected_row["amount"] or 0),
    }


# ============================================================
# 162. ПОЛУЧЕНИЕ ОБРАЩЕНИЯ ДЛЯ МОДЕРАЦИИ
# ============================================================

def get_request_for_moderation(request_id):
    """
    Получает обращение по ID.
    """

    return db_fetchone(
        """
        SELECT *
        FROM requests
        WHERE id = ?
        LIMIT 1
        """,
        (int(request_id),),
    )


# ============================================================
# 163. ПОЛУЧЕНИЕ ИМЕНИ ПОЛЬЗОВАТЕЛЯ
# ============================================================

def get_user_display_name(user_id):
    """
    Используется только внутри административных сообщений.
    Публичные публикации не должны использовать эту функцию.
    """

    row = db_fetchone(
        """
        SELECT first_name, username
        FROM users
        WHERE user_id = ?
        LIMIT 1
        """,
        (int(user_id),),
    )

    if row is None:
        return "Неизвестный пользователь"

    first_name = (
        row["first_name"]
        or ""
    ).strip()

    username = (
        row["username"]
        or ""
    ).strip()

    if username:
        return (
            f"{first_name} (@{username})"
            if first_name
            else f"@{username}"
        )

    return first_name or "Без имени"


# ============================================================
# 164. ПОЛУЧЕНИЕ ОЧЕРЕДИ ОБРАЩЕНИЙ
# ============================================================

def get_pending_requests(
    limit=10,
    offset=0,
):
    """
    Получает обращения, ожидающие модерации.
    Сначала показываются приоритетные.
    """

    limit = max(
        1,
        min(int(limit), 50),
    )

    offset = max(
        0,
        int(offset),
    )

    return db_fetchall(
        """
        SELECT *
        FROM requests
        WHERE status = 'pending'
        ORDER BY
            priority DESC,
            created ASC,
            id ASC
        LIMIT ?
        OFFSET ?
        """,
        (
            limit,
            offset,
        ),
    )


# ============================================================
# 165. КЛАВИАТУРА ОЧЕРЕДИ
# ============================================================

def pending_list_keyboard(
    requests,
    page=0,
):
    """
    Формирует кнопки списка обращений.
    """

    rows = []

    for request in requests:

        request_id = int(
            request["id"]
        )

        category = get_category_title(
            request["category"]
        )

        priority = (
            "⭐ "
            if int(request["priority"] or 0)
            else ""
        )

        rows.append(
            [
                button(
                    (
                        f"{priority}#{request_id} "
                        f"— {category}"
                    ),
                    f"admin:request:{request_id}",
                )
            ]
        )

    navigation = []

    if page > 0:

        navigation.append(
            button(
                "⬅️ Назад",
                f"admin:pending:{page - 1}",
            )
        )

    if len(requests) == 10:

        navigation.append(
            button(
                "➡️ Далее",
                f"admin:pending:{page + 1}",
            )
        )

    if navigation:
        rows.append(navigation)

    rows.append(
        [
            button(
                "🔄 Обновить",
                f"admin:pending:{page}",
            )
        ]
    )

    rows.append(
        [
            button(
                "⬅️ Админ-панель",
                "admin:panel",
            )
        ]
    )

    return InlineKeyboardMarkup(rows)


# ============================================================
# 166. ПОКАЗ ОЧЕРЕДИ МОДЕРАЦИИ
# ============================================================

async def show_pending_requests(
    update,
    context,
    page=0,
):
    """
    Показывает очередь ожидающих обращений.
    """

    user = update.effective_user

    if user is None or not require_admin(user.id):

        await deny_admin_access(
            update
        )

        return

    page = max(
        0,
        int(page),
    )

    requests = get_pending_requests(
        limit=10,
        offset=page * 10,
    )

    total = get_moderation_statistics()["pending"]

    if not requests:

        text = (
            "📭 <b>Очередь модерации пуста.</b>\n\n"
            f"Всего ожидают: {total}"
        )

        keyboard = InlineKeyboardMarkup(
            [
                [
                    button(
                        "🔄 Обновить",
                        f"admin:pending:{page}",
                    )
                ],
                [
                    button(
                        "⬅️ Админ-панель",
                        "admin:panel",
                    )
                ],
            ]
        )

    else:

        lines = [
            "📥 <b>ОЧЕРЕДЬ МОДЕРАЦИИ</b>",
            "",
            f"Ожидают проверки: {total}",
            f"Страница: {page + 1}",
            "",
        ]

        for item in requests:

            category = get_category_title(
                item["category"]
            )

            priority = (
                "⭐ Приоритетное"
                if int(item["priority"] or 0)
                else "Обычное"
            )

            lines.append(
                f"• <b>#{item['id']}</b> — "
                f"{escape_html(category)} "
                f"({priority})"
            )

        text = "\n".join(lines)

        keyboard = pending_list_keyboard(
            requests,
            page,
        )

    query = update.callback_query

    if query is not None:

        try:

            await query.edit_message_text(
                text,
                parse_mode=ParseMode.HTML,
                reply_markup=keyboard,
            )

        except TelegramError:

            await query.answer(
                "Не удалось обновить список.",
                show_alert=True,
            )

    else:

        await safe_reply(
            update,
            text,
            reply_markup=keyboard,
        )


# ============================================================
# 167. КОМАНДА АДМИНСКОЙ ПАНЕЛИ
# ============================================================

async def admin_panel_command(
    update,
    context,
):
    """
    /admin
    """

    if not await admin_access_or_return(update):
        return

    stats = get_moderation_statistics()

    text = (
        "🛡 <b>АДМИНИСТРАТИВНАЯ ПАНЕЛЬ</b>\n\n"

        f"👥 Пользователей: {stats['users']}\n"

        f"📥 Ожидают: {stats['pending']}\n"

        f"✅ Опубликовано: {stats['published']}\n"

        f"❌ Отклонено: {stats['rejected']}\n\n"

        "Выбери нужный раздел."
    )

    keyboard = InlineKeyboardMarkup(
        [

            [
                button(
                    "📥 Очередь модерации",
                    "admin:pending:0",
                )
            ],

            [
                button(
                    "📊 Статистика",
                    "admin:stats",
                ),

                button(
                    "📜 Журнал",
                    "admin:logs:0",
                ),
            ],

            [
                button(
                    "👥 Найти пользователя",
                    "admin:find_user",
                )
            ],

            [
                button(
                    "📋 Мои действия",
                    "admin:my_actions",
                )
            ],

            [
                button(
                    "⬅️ Главное меню",
                    "home",
                )
            ],

        ]
    )

    await safe_reply(
        update,
        text,
        reply_markup=keyboard,
    )


# ============================================================
# 168. ОТКРЫТИЕ ОТДЕЛЬНОГО ОБРАЩЕНИЯ
# ============================================================

async def show_admin_request(
    update,
    context,
    request_id,
):
    """
    Показывает обращение администратору.
    """

    query = update.callback_query
    user = update.effective_user

    if (
        query is None
        or user is None
        or not require_admin(user.id)
    ):

        await deny_admin_access(update)
        return

    request = get_request_for_moderation(
        request_id
    )

    if request is None:

        await query.answer(
            "Обращение не найдено.",
            show_alert=True,
        )

        return

    if request["status"] != "pending":

        await query.answer(
            "Это обращение уже обработано.",
            show_alert=True,
        )

        return

    author_id = int(
        request["user_id"]
    )

    author_name = get_user_display_name(
        author_id
    )

    text = build_admin_request_text(
        request
    )

    text += (
        "\n\n"
        "<b>ДОПОЛНИТЕЛЬНО</b>\n"
        f"Автор: {escape_html(author_name)}\n"
        f"ID автора: <code>{author_id}</code>\n"
        f"Статус: <b>Ожидает модерации</b>\n"
    )

    keyboard = moderation_keyboard(
        int(request["id"])
    )

    try:

        await query.edit_message_text(
            text,
            parse_mode=ParseMode.HTML,
            reply_markup=keyboard,
        )

    except TelegramError:

        await query.answer(
            "Не удалось открыть обращение.",
            show_alert=True,
        )


# ============================================================
# 169. ПРОВЕРКА ВОЗМОЖНОСТИ ОБРАБОТКИ
# ============================================================

def claim_request_for_moderation(
    request_id,
    admin_id,
    new_status,
):
    """
    Атомарно меняет статус обращения.

    Обрабатывается только обращение со статусом pending.
    Это защищает от двойного принятия двумя администраторами.
    """

    if new_status not in (
        "publishing",
        "rejected",
    ):
        raise ValueError(
            "Недопустимый статус модерации."
        )

    affected = db_execute(
        """
        UPDATE requests
        SET
            status = ?,
            moderator_id = ?,
            moderated_at = ?,
            updated = ?
        WHERE
            id = ?
            AND status = 'pending'
        """,
        (
            new_status,
            int(admin_id),
            utc_iso(),
            utc_iso(),
            int(request_id),
        ),
    )

    return affected == 1


# ============================================================
# 170. ВОЗВРАТ ОБРАЩЕНИЯ В ОЧЕРЕДЬ
# ============================================================

def release_request_to_pending(
    request_id,
):
    """
    Возвращает обращение в очередь,
    если публикация не состоялась.
    """

    db_execute(
        """
        UPDATE requests
        SET
            status = 'pending',
            moderator_id = NULL,
            moderated_at = NULL,
            updated = ?
        WHERE
            id = ?
            AND status = 'publishing'
        """,
        (
            utc_iso(),
            int(request_id),
        ),
    )


# ============================================================
# 171. ПОДГОТОВКА АНОНИМНОЙ ПУБЛИКАЦИИ
# ============================================================

def build_publication_caption(request):
    """
    Формирует подпись публикации.
    Не добавляет имя, username или ID автора.
    """

    category = get_category_title(
        request["category"]
    )

    content = clean_text(
        request["content"] or "",
        3500,
    )

    footer = (
        "\n\n"
        "━━━━━━━━━━━━━━\n"
        "📨 Отправлено через <b>@AnonymFastivbot</b>"
    )

    caption = (
        f"<b>{escape_html(category)}</b>\n\n"
        f"{escape_html(content)}"
        f"{footer}"
    )

    return caption


# ============================================================
# 172. ПУБЛИКАЦИЯ ТЕКСТОВОГО ОБРАЩЕНИЯ
# ============================================================

async def publish_text_request(
    context,
    channel_id,
    request,
):
    """
    Публикует текстовое обращение.
    """

    caption = build_publication_caption(
        request
    )

    return await context.bot.send_message(
        chat_id=channel_id,
        text=caption,
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )


# ============================================================
# 173. ПУБЛИКАЦИЯ ФОТО
# ============================================================

async def publish_photo_request(
    context,
    channel_id,
    request,
):
    """
    Публикует фотографию с подписью.
    """

    caption = build_publication_caption(
        request
    )

    if not request["file_id"]:
        raise ValueError(
            "У обращения отсутствует файл фотографии."
        )

    return await context.bot.send_photo(
        chat_id=channel_id,
        photo=request["file_id"],
        caption=caption,
        parse_mode=ParseMode.HTML,
    )


# ============================================================
# 174. ПУБЛИКАЦИЯ ВИДЕО
# ============================================================

async def publish_video_request(
    context,
    channel_id,
    request,
):
    """
    Публикует видео с подписью.
    """

    caption = build_publication_caption(
        request
    )

    if not request["file_id"]:
        raise ValueError(
            "У обращения отсутствует файл видео."
        )

    return await context.bot.send_video(
        chat_id=channel_id,
        video=request["file_id"],
        caption=caption,
        parse_mode=ParseMode.HTML,
    )


# ============================================================
# 175. УНИВЕРСАЛЬНАЯ ПУБЛИКАЦИЯ
# ============================================================

async def publish_request_to_channel(
    context,
    request,
):
    """
    Выбирает тип публикации.
    """

    channel_id = get_setting(
        "channel",
        DEFAULT_CHANNEL,
    )

    if not channel_id:
        raise RuntimeError(
            "Публичный канал не настроен."
        )

    media_type = (
        request["media_type"]
        or "text"
    ).lower()

    if media_type == "photo":

        return await publish_photo_request(
            context,
            channel_id,
            request,
        )

    if media_type == "video":

        return await publish_video_request(
            context,
            channel_id,
            request,
        )

    return await publish_text_request(
        context,
        channel_id,
        request,
    )


# ============================================================
# 176. ЗАВЕРШЕНИЕ ПУБЛИКАЦИИ В БАЗЕ
# ============================================================

def finalize_published_request(
    request_id,
    admin_id,
    channel_message_id,
):
    """
    Завершает публикацию в базе.
    """

    affected = db_execute(
        """
        UPDATE requests
        SET
            status = 'published',
            moderator_id = ?,
            moderated_at = ?,
            published_at = ?,
            channel_message_id = ?,
            updated = ?
        WHERE
            id = ?
            AND status = 'publishing'
        """,
        (
            int(admin_id),
            utc_iso(),
            utc_iso(),
            int(channel_message_id),
            utc_iso(),
            int(request_id),
        ),
    )

    if affected != 1:
        return False

    return True


# ============================================================
# 177. ОБРАБОТКА ПРИНЯТИЯ ОБРАЩЕНИЯ
# ============================================================

async def moderate_accept_callback(
    update,
    context,
):
    """
    Callback:
    moderate:accept:REQUEST_ID
    """

    query = update.callback_query
    admin = update.effective_user

    if (
        query is None
        or admin is None
        or not require_admin(admin.id)
    ):

        await deny_admin_access(update)
        return

    try:

        request_id = int(
            query.data.split(":")[2]
        )

    except (IndexError, ValueError):

        await query.answer(
            "Некорректный ID обращения.",
            show_alert=True,
        )

        return

    request = get_request_for_moderation(
        request_id
    )

    if request is None:

        await query.answer(
            "Обращение не найдено.",
            show_alert=True,
        )

        return

    if request["status"] != "pending":

        await query.answer(
            "Обращение уже обработано.",
            show_alert=True,
        )

        return

    claimed = claim_request_for_moderation(
        request_id,
        admin.id,
        "publishing",
    )

    if not claimed:

        await query.answer(
            "Другой администратор уже обрабатывает это обращение.",
            show_alert=True,
        )

        return

    await query.answer(
        "Публикую обращение..."
    )

    try:

        published_message = await publish_request_to_channel(
            context,
            request,
        )

        completed = finalize_published_request(
            request_id,
            admin.id,
            published_message.message_id,
        )

        if not completed:

            # Если статус не удалось зафиксировать,
            # удаляем сообщение, чтобы не оставить
            # публикацию без записи в базе.
            try:

                await context.bot.delete_message(
                    chat_id=published_message.chat_id,
                    message_id=published_message.message_id,
                )

            except TelegramError:

                log.exception(
                    "Не удалось удалить публикацию после ошибки БД."
                )

            release_request_to_pending(
                request_id
            )

            await safe_send(
                context,
                admin.id,
                "❌ Не удалось сохранить результат публикации. Обращение возвращено в очередь.",
            )

            return

        write_moderation_log(
            admin.id,
            "request_accepted",
            target_user_id=request["user_id"],
            request_id=request_id,
            details="Обращение опубликовано.",
        )

        await notify_request_status(
            context,
            int(request["user_id"]),
            request_id,
            "published",
        )

        try:

            await query.edit_message_text(
                (
                    f"✅ <b>Обращение #{request_id} опубликовано.</b>\n\n"
                    f"Модератор: <code>{admin.id}</code>"
                ),
                parse_mode=ParseMode.HTML,
            )

        except TelegramError:
            pass

    except Exception:

        log.exception(
            "Ошибка публикации обращения #%s",
            request_id,
        )

        release_request_to_pending(
            request_id
        )

        await safe_send(
            context,
            admin.id,
            (
                f"❌ Не удалось опубликовать обращение #{request_id}.\n"
                "Оно возвращено в очередь модерации."
            ),
        )


# ============================================================
# 178. НАЧАЛО ОТКЛОНЕНИЯ ОБРАЩЕНИЯ
# ============================================================

async def moderate_reject_callback(
    update,
    context,
):
    """
    Callback:
    moderate:reject:REQUEST_ID

    Сначала запрашивает причину отклонения.
    """

    query = update.callback_query
    admin = update.effective_user

    if (
        query is None
        or admin is None
        or not require_admin(admin.id)
    ):

        await deny_admin_access(update)
        return

    try:

        request_id = int(
            query.data.split(":")[2]
        )

    except (IndexError, ValueError):

        await query.answer(
            "Некорректный ID обращения.",
            show_alert=True,
        )

        return

    request = get_request_for_moderation(
        request_id
    )

    if request is None or request["status"] != "pending":

        await query.answer(
            "Обращение уже обработано или не найдено.",
            show_alert=True,
        )

        return

    set_user_mode(
        admin.id,
        "moderation_reject_reason",
        {
            "request_id": request_id,
        },
    )

    await query.answer()

    try:

        await query.message.reply_text(
            (
                f"✍️ Укажи причину отклонения обращения #{request_id}.\n\n"
                "Это сообщение увидит автор.\n"
                "Не указывай личные данные автора в причине."
            ),
            reply_markup=cancel_keyboard(),
        )

    except TelegramError:

        clear_user_mode(
            admin.id
        )

        log.exception(
            "Не удалось запросить причину отклонения."
        )


# ============================================================
# 179. СОХРАНЕНИЕ ОТКЛОНЕНИЯ
# ============================================================

async def process_rejection_reason(
    update,
    context,
    reason,
):
    """
    Сохраняет причину отклонения.
    """

    admin = update.effective_user

    if admin is None or not require_admin(admin.id):
        return

    session = get_user_session(
        admin.id
    )

    if session["mode"] != "moderation_reject_reason":
        return

    request_id = session["data"].get(
        "request_id"
    )

    if not request_id:
        clear_user_mode(admin.id)
        return

    reason = clean_text(
        reason,
        1000,
    ).strip()

    if len(reason) < 3:

        await safe_reply(
            update,
            "Причина слишком короткая. Напиши её подробнее.",
        )

        return

    request = get_request_for_moderation(
        request_id
    )

    if request is None or request["status"] != "pending":

        clear_user_mode(
            admin.id
        )

        await safe_reply(
            update,
            "Это обращение уже обработано или удалено.",
        )

        return

    claimed = claim_request_for_moderation(
        request_id,
        admin.id,
        "rejected",
    )

    if not claimed:

        clear_user_mode(
            admin.id
        )

        await safe_reply(
            update,
            "Другой администратор уже обработал это обращение.",
        )

        return

    db_execute(
        """
        UPDATE requests
        SET
            rejection_reason = ?,
            updated = ?
        WHERE
            id = ?
            AND status = 'rejected'
        """,
        (
            reason,
            utc_iso(),
            int(request_id),
        ),
    )

    clear_user_mode(
        admin.id
    )

    write_moderation_log(
        admin.id,
        "request_rejected",
        target_user_id=request["user_id"],
        request_id=request_id,
        details=reason,
    )

    await notify_request_status(
        context,
        int(request["user_id"]),
        request_id,
        "rejected",
        reason=reason,
    )

    await safe_reply(
        update,
        f"❌ Обращение #{request_id} отклонено.",
    )


# ============================================================
# 180. НАЧАЛО ВЫДАЧИ ПРЕДУПРЕЖДЕНИЯ
# ============================================================

async def moderate_warn_callback(
    update,
    context,
):
    """
    Callback:
    moderate:warn:REQUEST_ID
    """

    query = update.callback_query
    admin = update.effective_user

    if (
        query is None
        or admin is None
        or not require_admin(admin.id)
    ):

        await deny_admin_access(update)
        return

    try:

        request_id = int(
            query.data.split(":")[2]
        )

    except (IndexError, ValueError):

        await query.answer(
            "Некорректный ID.",
            show_alert=True,
        )

        return

    request = get_request_for_moderation(
        request_id
    )

    if request is None:

        await query.answer(
            "Обращение не найдено.",
            show_alert=True,
        )

        return

    set_user_mode(
        admin.id,
        "moderation_warning_reason",
        {
            "request_id": request_id,
            "target_user_id": int(request["user_id"]),
        },
    )

    await query.answer()

    await query.message.reply_text(
        (
            f"⚠️ Напиши причину предупреждения автору обращения #{request_id}.\n\n"
            "Предупреждение будет записано в историю пользователя."
        ),
        reply_markup=cancel_keyboard(),
    )


# ============================================================
# 181. ПОДСЧЁТ АКТИВНЫХ ПРЕДУПРЕЖДЕНИЙ
# ============================================================

def count_active_warnings(user_id):
    row = db_fetchone(
        """
        SELECT COUNT(*) AS amount
        FROM warnings
        WHERE user_id = ?
          AND active = 1
        """,
        (int(user_id),),
    )

    return int(
        row["amount"] or 0
    )


# ============================================================
# 182. ВЫДАЧА ПРЕДУПРЕЖДЕНИЯ
# ============================================================

def issue_warning(
    user_id,
    admin_id,
    reason,
):
    """
    Выдаёт предупреждение.

    После третьего активного предупреждения
    устанавливает временное ограничение на отправку
    новых обращений на 24 часа.
    """

    user_id = int(user_id)
    admin_id = int(admin_id)

    current_count = count_active_warnings(
        user_id
    )

    warning_number = current_count + 1

    now = datetime.now(
        timezone.utc
    )

    created = now.isoformat()

    expires_at = None

    if warning_number >= 3:

        expires_at = (
            now + timedelta(hours=24)
        ).isoformat()

    db_execute(
        """
        INSERT INTO warnings(
            user_id,
            admin_id,
            reason,
            warning_number,
            active,
            created,
            expires_at
        )
        VALUES(?, ?, ?, ?, 1, ?, ?)
        """,
        (
            user_id,
            admin_id,
            clean_text(reason, 1000),
            warning_number,
            created,
            expires_at,
        ),
    )

    db_execute(
        """
        UPDATE users
        SET warnings_count = ?
        WHERE user_id = ?
        """,
        (
            warning_number,
            user_id,
        ),
    )

    if warning_number >= 3:

        db_execute(
            """
            UPDATE users
            SET restricted_until = ?
            WHERE user_id = ?
            """,
            (
                expires_at,
                user_id,
            ),
        )

        db_execute(
            """
            INSERT INTO restrictions(
                user_id,
                restricted_until,
                reason,
                created,
                admin_id,
                active
            )
            VALUES(?, ?, ?, ?, ?, 1)
            """,
            (
                user_id,
                expires_at,
                "Три активных предупреждения: " + clean_text(reason, 900),
                created,
                admin_id,
            ),
        )

    return warning_number, expires_at


# ============================================================
# 183. ОБРАБОТКА ПРИЧИНЫ ПРЕДУПРЕЖДЕНИЯ
# ============================================================

async def process_warning_reason(
    update,
    context,
    reason,
):
    """
    Сохраняет предупреждение из пользовательского режима.
    """

    admin = update.effective_user

    if admin is None or not require_admin(admin.id):
        return

    session = get_user_session(
        admin.id
    )

    if session["mode"] != "moderation_warning_reason":
        return

    data = session["data"]

    target_user_id = data.get(
        "target_user_id"
    )

    request_id = data.get(
        "request_id"
    )

    reason = clean_text(
        reason,
        1000,
    ).strip()

    if len(reason) < 3:

        await safe_reply(
            update,
            "Напиши понятную причину предупреждения.",
        )

        return

    if not target_user_id:

        clear_user_mode(
            admin.id
        )

        await safe_reply(
            update,
            "Не удалось определить пользователя.",
        )

        return

    warning_number, expires_at = issue_warning(
        target_user_id,
        admin.id,
        reason,
    )

    clear_user_mode(
        admin.id
    )

    write_moderation_log(
        admin.id,
        "warning_issued",
        target_user_id=target_user_id,
        request_id=request_id,
        details=reason,
    )

    if warning_number >= 3:

        notification = (
            "⛔ <b>Выдано третье предупреждение.</b>\n\n"
            "Отправка новых обращений временно ограничена на 24 часа.\n\n"
            f"Причина: {escape_html(reason)}"
        )

    else:

        notification = (
            f"⚠️ <b>Тебе выдано предупреждение №{warning_number}.</b>\n\n"
            f"Причина: {escape_html(reason)}\n\n"
            f"Активных предупреждений: {warning_number} из 3."
        )

    await safe_send(
        context,
        int(target_user_id),
        notification,
    )

    await safe_reply(
        update,
        (
            f"✅ Предупреждение №{warning_number} "
            f"выдано пользователю <code>{target_user_id}</code>."
        ),
    )


# ============================================================
# 184. УСТАНОВКА ПРИОРИТЕТА ОБРАЩЕНИЯ
# ============================================================

async def moderate_priority_callback(
    update,
    context,
):
    """
    Callback:
    moderate:priority:REQUEST_ID
    """

    query = update.callback_query
    admin = update.effective_user

    if (
        query is None
        or admin is None
        or not require_admin(admin.id)
    ):

        await deny_admin_access(update)
        return

    try:

        request_id = int(
            query.data.split(":")[2]
        )

    except (IndexError, ValueError):

        await query.answer(
            "Некорректный ID.",
            show_alert=True,
        )

        return

    request = get_request_for_moderation(
        request_id
    )

    if request is None or request["status"] != "pending":

        await query.answer(
            "Обращение уже обработано.",
            show_alert=True,
        )

        return

    new_priority = (
        0
        if int(request["priority"] or 0)
        else 1
    )

    db_execute(
        """
        UPDATE requests
        SET priority = ?, updated = ?
        WHERE id = ? AND status = 'pending'
        """,
        (
            new_priority,
            utc_iso(),
            request_id,
        ),
    )

    write_moderation_log(
        admin.id,
        "request_priority_changed",
        target_user_id=request["user_id"],
        request_id=request_id,
        details=f"Приоритет: {new_priority}",
    )

    await query.answer(
        (
            "Приоритет включён."
            if new_priority
            else "Приоритет снят."
        )
    )

    await show_admin_request(
        update,
        context,
        request_id,
    )


# ============================================================
# 185. ПРОФИЛЬ АВТОРА ДЛЯ АДМИНИСТРАТОРА
# ============================================================

async def moderate_profile_callback(
    update,
    context,
):
    """
    Callback:
    moderate:profile:REQUEST_ID
    """

    query = update.callback_query
    admin = update.effective_user

    if (
        query is None
        or admin is None
        or not require_admin(admin.id)
    ):

        await deny_admin_access(update)
        return

    try:

        request_id = int(
            query.data.split(":")[2]
        )

    except (IndexError, ValueError):

        await query.answer(
            "Некорректный ID.",
            show_alert=True,
        )

        return

    request = get_request_for_moderation(
        request_id
    )

    if request is None:

        await query.answer(
            "Обращение не найдено.",
            show_alert=True,
        )

        return

    target_id = int(
        request["user_id"]
    )

    profile = db_fetchone(
        """
        SELECT *
        FROM users
        WHERE user_id = ?
        LIMIT 1
        """,
        (target_id,),
    )

    if profile is None:

        await query.answer(
            "Профиль пользователя не найден.",
            show_alert=True,
        )

        return

    warnings = count_active_warnings(
        target_id
    )

    total_requests_row = db_fetchone(
        """
        SELECT COUNT(*) AS amount
        FROM requests
        WHERE user_id = ?
        """,
        (target_id,),
    )

    published_row = db_fetchone(
        """
        SELECT COUNT(*) AS amount
        FROM requests
        WHERE user_id = ?
          AND status = 'published'
        """,
        (target_id,),
    )

    text = (
        "👤 <b>ПРОФИЛЬ АВТОРА</b>\n\n"

        f"ID: <code>{target_id}</code>\n"

        f"Имя: {escape_html(get_user_display_name(target_id))}\n"

        f"Всего обращений: {int(total_requests_row['amount'] or 0)}\n"

        f"Опубликовано: {int(published_row['amount'] or 0)}\n"

        f"Активных предупреждений: {warnings}/3\n"

        f"Блокировка: "
        f"{'Да' if int(profile['is_banned'] or 0) else 'Нет'}\n"
    )

    keyboard = InlineKeyboardMarkup(
        [
            [
                button(
                    "📜 История предупреждений",
                    f"admin:warnings:{target_id}",
                )
            ],
            [
                button(
                    "⬅️ К обращению",
                    f"admin:request:{request_id}",
                )
            ],
        ]
    )

    await query.edit_message_text(
        text,
        parse_mode=ParseMode.HTML,
        reply_markup=keyboard,
    )


# ============================================================
# 186. СПИСОК АДМИНИСТРАТОРОВ
# ============================================================

async def admin_list_command(
    update,
    context,
):
    """
    /adminlist
    """

    if not await admin_access_or_return(update):
        return

    rows = db_fetchall(
        """
        SELECT user_id, added_by, created, role
        FROM admins
        ORDER BY created ASC
        """
    )

    lines = [
        "🛡 <b>СПИСОК АДМИНИСТРАТОРОВ</b>",
        "",
        f"👑 Владелец: <code>{OWNER_ID}</code>",
        "",
    ]

    if not rows:

        lines.append(
            "Дополнительных администраторов пока нет."
        )

    else:

        for index, row in enumerate(rows, start=1):

            lines.append(
                f"{index}. <code>{row['user_id']}</code> "
                f"— {escape_html(row['role'])}"
            )

    await safe_reply(
        update,
        "\n".join(lines),
    )


# ============================================================
# 187. ПРОСМОТР ИСТОРИИ ПРЕДУПРЕЖДЕНИЙ
# ============================================================

async def warnings_command(
    update,
    context,
):
    """
    /warnings USER_ID
    """

    if not await admin_access_or_return(update):
        return

    if not context.args:

        await safe_reply(
            update,
            "Использование: <code>/warnings USER_ID</code>",
        )

        return

    try:

        target_id = int(
            context.args[0]
        )

    except ValueError:

        await safe_reply(
            update,
            "ID должен быть числом.",
        )

        return

    rows = db_fetchall(
        """
        SELECT *
        FROM warnings
        WHERE user_id = ?
        ORDER BY id DESC
        LIMIT 30
        """,
        (target_id,),
    )

    lines = [
        f"⚠️ <b>ПРЕДУПРЕЖДЕНИЯ {target_id}</b>",
        "",
    ]

    if not rows:

        lines.append(
            "Предупреждений нет."
        )

    else:

        for row in rows:

            status = (
                "Активно"
                if int(row["active"])
                else "Снято"
            )

            lines.append(
                f"#{row['id']} — {status}\n"
                f"Причина: {escape_html(row['reason'])}\n"
                f"Дата: {escape_html(row['created'])}\n"
            )

    await safe_reply(
        update,
        "\n".join(lines),
    )


# ============================================================
# 188. ПРОСМОТР ЛИЧНОЙ СТАТИСТИКИ АДМИНИСТРАТОРА
# ============================================================

async def admin_status_command(
    update,
    context,
):
    """
    /admin_status
    """

    if not await admin_access_or_return(update):
        return

    admin_id = update.effective_user.id

    accepted = db_fetchone(
        """
        SELECT COUNT(*) AS amount
        FROM requests
        WHERE moderator_id = ?
          AND status = 'published'
        """,
        (admin_id,),
    )

    rejected = db_fetchone(
        """
        SELECT COUNT(*) AS amount
        FROM requests
        WHERE moderator_id = ?
          AND status = 'rejected'
        """,
        (admin_id,),
    )

    warnings = db_fetchone(
        """
        SELECT COUNT(*) AS amount
        FROM warnings
        WHERE admin_id = ?
        """,
        (admin_id,),
    )

    text = (
        "📊 <b>МОЯ АДМИНИСТРАТИВНАЯ СТАТИСТИКА</b>\n\n"

        f"ID: <code>{admin_id}</code>\n"

        f"Принято: {int(accepted['amount'] or 0)}\n"

        f"Отклонено: {int(rejected['amount'] or 0)}\n"

        f"Выдано предупреждений: {int(warnings['amount'] or 0)}"
    )

    await safe_reply(
        update,
        text,
    )


# ============================================================
# 189. ОБЩАЯ СТАТИСТИКА ДЛЯ АДМИНИСТРАТОРОВ
# ============================================================

async def stats_command(
    update,
    context,
):
    """
    /stats
    """

    if not await admin_access_or_return(update):
        return

    stats = get_moderation_statistics()

    warnings_row = db_fetchone(
        """
        SELECT COUNT(*) AS amount
        FROM warnings
        WHERE active = 1
        """
    )

    banned_row = db_fetchone(
        """
        SELECT COUNT(*) AS amount
        FROM users
        WHERE is_banned = 1
        """
    )

    text = (
        "📊 <b>СТАТИСТИКА БОТА</b>\n\n"

        f"Пользователей: {stats['users']}\n"

        f"Обращений: {stats['total']}\n"

        f"Ожидают: {stats['pending']}\n"

        f"Опубликовано: {stats['published']}\n"

        f"Отклонено: {stats['rejected']}\n"

        f"Активных предупреждений: {int(warnings_row['amount'] or 0)}\n"

        f"Заблокировано пользователей: {int(banned_row['amount'] or 0)}"
    )

    await safe_reply(
        update,
        text,
    )


# ============================================================
# 190. ИСТОРИЯ ДЕЙСТВИЙ АДМИНИСТРАТОРОВ
# ============================================================

async def moderation_history_command(
    update,
    context,
):
    """
    /adminlog
    """

    if not await admin_access_or_return(update):
        return

    if (
        update.effective_user.id != OWNER_ID
        and not is_admin(update.effective_user.id)
    ):

        await deny_admin_access(update)
        return

    rows = db_fetchall(
        """
        SELECT *
        FROM moderation_logs
        ORDER BY id DESC
        LIMIT 30
        """
    )

    lines = [
        "📜 <b>ЖУРНАЛ АДМИНИСТРАТИВНЫХ ДЕЙСТВИЙ</b>",
        "",
    ]

    if not rows:

        lines.append(
            "Записей пока нет."
        )

    else:

        for row in rows:

            details = (
                row["details"]
                or "Без подробностей"
            )

            lines.append(
                f"#{row['id']} — "
                f"<b>{escape_html(row['action'])}</b>\n"
                f"Администратор: <code>{row['admin_id']}</code>\n"
                f"Пользователь: "
                f"<code>{row['target_user_id'] or '—'}</code>\n"
                f"Обращение: "
                f"<code>{row['request_id'] or '—'}</code>\n"
                f"Подробности: {escape_html(details)}\n"
                f"Дата: {escape_html(row['created'])}\n"
            )

    await safe_reply(
        update,
        "\n".join(lines),
    )


# ============================================================
# 191. ПОИСК ПОЛЬЗОВАТЕЛЯ ПО ID
# ============================================================

async def userinfo_command(
    update,
    context,
):
    """
    /userinfo USER_ID
    """

    if not await admin_access_or_return(update):
        return

    if not context.args:

        await safe_reply(
            update,
            "Использование: <code>/userinfo USER_ID</code>",
        )

        return

    try:

        target_id = int(
            context.args[0]
        )

    except ValueError:

        await safe_reply(
            update,
            "ID должен быть числом.",
        )

        return

    user = db_fetchone(
        """
        SELECT *
        FROM users
        WHERE user_id = ?
        LIMIT 1
        """,
        (target_id,),
    )

    if user is None:

        await safe_reply(
            update,
            "Пользователь не найден.",
        )

        return

    request_stats = db_fetchone(
        """
        SELECT
            COUNT(*) AS total,
            SUM(CASE WHEN status = 'published' THEN 1 ELSE 0 END) AS published,
            SUM(CASE WHEN status = 'rejected' THEN 1 ELSE 0 END) AS rejected,
            SUM(CASE WHEN status = 'pending' THEN 1 ELSE 0 END) AS pending
        FROM requests
        WHERE user_id = ?
        """,
        (target_id,),
    )

    warnings = count_active_warnings(
        target_id
    )

    text = (
        "👤 <b>ИНФОРМАЦИЯ О ПОЛЬЗОВАТЕЛЕ</b>\n\n"

        f"ID: <code>{target_id}</code>\n"

        f"Имя: {escape_html(get_user_display_name(target_id))}\n"

        f"Username: @{escape_html(user['username'] or 'не указан')}\n"

        f"Всего обращений: {int(request_stats['total'] or 0)}\n"

        f"Опубликовано: {int(request_stats['published'] or 0)}\n"

        f"Отклонено: {int(request_stats['rejected'] or 0)}\n"

        f"Ожидают: {int(request_stats['pending'] or 0)}\n"

        f"Предупреждений: {warnings}/3\n"

        f"Заблокирован: "
        f"{'Да' if int(user['is_banned'] or 0) else 'Нет'}"
    )

    await safe_reply(
        update,
        text,
    )


# ============================================================
# 192. ОБРАБОТЧИК ТЕКСТА ДЛЯ МОДЕРАЦИИ
# ============================================================

async def admin_moderation_text_handler(
    update,
    context,
):
    """
    Обрабатывает текст, когда администратор
    вводит причину отклонения или предупреждения.
    """

    admin = update.effective_user

    if admin is None or not require_admin(admin.id):
        return False

    session = get_user_session(
        admin.id
    )

    mode = session["mode"]

    if mode == "moderation_reject_reason":

        await process_rejection_reason(
            update,
            context,
            update.effective_message.text or "",
        )

        return True

    if mode == "moderation_warning_reason":

        await process_warning_reason(
            update,
            context,
            update.effective_message.text or "",
        )

        return True

    return False


# ============================================================
# 193. ОБРАБОТЧИК АДМИНСКИХ CALLBACK
# ============================================================

async def admin_callback_router(
    update,
    context,
):
    """
    Маршрутизирует кнопки административной панели.
    """

    query = update.callback_query
    user = update.effective_user

    if query is None or user is None:
        return

    data = query.data or ""

    if not data.startswith(
        "admin:"
    ):

        return

    if not require_admin(user.id):

        await deny_admin_access(update)
        return

    parts = data.split(":")

    action = (
        parts[1]
        if len(parts) > 1
        else ""
    )

    # Эти callback-и раньше регистрировались отдельными обработчиками
    # ПОСЛЕ общего admin_callback_router. В python-telegram-bot первый
    # подходящий обработчик в группе перехватывает update, поэтому
    # admin:unmute и admin:find_user до отдельных функций не доходили.
    # Теперь они маршрутизируются здесь, в общем admin-роутере.
    if action == "unmute":
        await admin_unmute_callback(update, context)
        return

    if action == "find_user":
        await admin_find_user_callback(update, context)
        return

    if action == "panel":

        await query.answer()

        stats = get_moderation_statistics()

        text = (
            "🛡 <b>АДМИНИСТРАТИВНАЯ ПАНЕЛЬ</b>\n\n"
            f"Пользователей: {stats['users']}\n"
            f"Ожидают: {stats['pending']}\n"
            f"Опубликовано: {stats['published']}\n"
            f"Отклонено: {stats['rejected']}"
        )

        keyboard = InlineKeyboardMarkup(
            [
                [
                    button(
                        "📥 Очередь",
                        "admin:pending:0",
                    )
                ],
                [
                    button(
                        "📊 Статистика",
                        "admin:stats",
                    )
                ],
                [
                    button(
                        "🚩 Жалобы",
                        "admin:reports",
                    )
                ],
                [
                    button(
                        "⬅️ Главное меню",
                        "home",
                    )
                ],
            ]
        )

        await query.edit_message_text(
            text,
            parse_mode=ParseMode.HTML,
            reply_markup=keyboard,
        )

        return

    if action == "pending":

        try:

            page = int(parts[2])

        except (IndexError, ValueError):

            page = 0

        await query.answer()

        await show_pending_requests(
            update,
            context,
            page,
        )

        return

    if action == "request":

        try:

            request_id = int(parts[2])

        except (IndexError, ValueError):

            await query.answer(
                "Некорректный ID.",
                show_alert=True,
            )

            return

        await query.answer()

        await show_admin_request(
            update,
            context,
            request_id,
        )

        return

    if action == "stats":

        await query.answer()

        stats = get_moderation_statistics()

        text = (
            "📊 <b>СТАТИСТИКА</b>\n\n"
            f"Пользователей: {stats['users']}\n"
            f"Обращений: {stats['total']}\n"
            f"Ожидают: {stats['pending']}\n"
            f"Опубликовано: {stats['published']}\n"
            f"Отклонено: {stats['rejected']}"
        )

        await query.edit_message_text(
            text,
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(
                [
                    [
                        button(
                            "⬅️ Назад",
                            "admin:panel",
                        )
                    ]
                ]
            ),
        )

        return

    if action == "logs":

        await query.answer()

        await moderation_history_command(
            update,
            context,
        )

        return

    await query.answer(
        "Неизвестное действие.",
        show_alert=True,
    )


# ============================================================
# 194. ОБРАБОТЧИК CALLBACK МОДЕРАЦИИ
# ============================================================

async def moderation_callback_router(
    update,
    context,
):
    """
    Обрабатывает кнопки:
    moderate:accept:ID
    moderate:reject:ID
    moderate:warn:ID
    moderate:priority:ID
    moderate:profile:ID
    """

    query = update.callback_query
    user = update.effective_user

    if query is None or user is None:
        return

    data = query.data or ""

    if not data.startswith(
        "moderate:"
    ):
        return

    if not require_admin(user.id):

        await deny_admin_access(update)
        return

    parts = data.split(":")

    if len(parts) != 3:

        await query.answer(
            "Некорректная команда.",
            show_alert=True,
        )

        return

    action = parts[1]

    if action == "accept":

        await moderate_accept_callback(
            update,
            context,
        )

    elif action == "reject":

        await moderate_reject_callback(
            update,
            context,
        )

    elif action == "warn":

        await moderate_warn_callback(
            update,
            context,
        )

    elif action == "priority":

        await moderate_priority_callback(
            update,
            context,
        )

    else:

        await query.answer(
            "Неизвестное действие.",
            show_alert=True,
        )


# ============================================================
# 195. ПОДКЛЮЧЕНИЕ ОБРАБОТЧИКОВ МОДЕРАЦИИ
# ============================================================

def register_moderation_handlers(application):
    """
    Регистрирует callback-обработчики модерации.

    Вызывать при создании Application.
    """

    application.add_handler(
        CallbackQueryHandler(
            moderation_callback_router,
            pattern=r"^moderate:",
        )
    )

    application.add_handler(
        CallbackQueryHandler(
            admin_callback_router,
            pattern=r"^admin:",
        )
    )


# ============================================================
# 196. КОНЕЦ ЧАСТИ 5
# ============================================================# ============================================================
# ТЕНЬ ФАСТОВА 3.0
# ЧАСТЬ 6 — БЛОКИРОВКИ И УПРАВЛЕНИЕ ПОЛЬЗОВАТЕЛЯМИ
# ============================================================


# ============================================================
# 197. ДОПОЛНИТЕЛЬНАЯ МИГРАЦИЯ СИСТЕМЫ БЕЗОПАСНОСТИ
# ============================================================

def ensure_security_column(
    table_name,
    column_name,
    definition,
):
    """
    Добавляет колонку, если её ещё нет.
    Названия таблиц и колонок используются только
    из внутренних констант программы.
    """

    allowed_tables = {
        "users",
        "requests",
        "warnings",
        "restrictions",
    }

    if table_name not in allowed_tables:
        raise ValueError(
            "Недопустимая таблица миграции."
        )

    existing = db_fetchall(
        f"PRAGMA table_info({table_name})"
    )

    existing_names = {
        row["name"]
        for row in existing
    }

    if column_name in existing_names:
        return

    db_execute(
        f"""
        ALTER TABLE {table_name}
        ADD COLUMN {column_name} {definition}
        """
    )


def migrate_security_schema():
    """
    Гарантирует наличие полей для блокировок,
    предупреждений и модерации.
    """

    db_execute(
        """
        CREATE TABLE IF NOT EXISTS warnings(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            admin_id INTEGER NOT NULL,
            reason TEXT NOT NULL,
            warning_number INTEGER DEFAULT 1,
            active INTEGER DEFAULT 1,
            created TEXT NOT NULL,
            expires_at TEXT
        )
        """
    )

    db_execute(
        """
        CREATE TABLE IF NOT EXISTS restrictions(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            restricted_until TEXT,
            reason TEXT,
            created TEXT NOT NULL,
            admin_id INTEGER,
            active INTEGER DEFAULT 1,
            restriction_type TEXT DEFAULT 'submission'
        )
        """
    )

    db_execute(
        """
        CREATE INDEX IF NOT EXISTS idx_warnings_user_active
        ON warnings(user_id, active)
        """
    )

    db_execute(
        """
        CREATE INDEX IF NOT EXISTS idx_restrictions_user_active
        ON restrictions(user_id, active)
        """
    )

    # Поля пользователей.
    ensure_security_column(
        "users",
        "is_banned",
        "INTEGER DEFAULT 0",
    )

    ensure_security_column(
        "users",
        "ban_reason",
        "TEXT",
    )

    ensure_security_column(
        "users",
        "banned_at",
        "TEXT",
    )

    ensure_security_column(
        "users",
        "banned_by",
        "INTEGER",
    )

    ensure_security_column(
        "users",
        "restricted_until",
        "TEXT",
    )

    ensure_security_column(
        "users",
        "warnings_count",
        "INTEGER DEFAULT 0",
    )

    # Поля обращений, используемые модерацией.
    ensure_security_column(
        "requests",
        "priority",
        "INTEGER DEFAULT 0",
    )

    ensure_security_column(
        "requests",
        "moderator_id",
        "INTEGER",
    )

    ensure_security_column(
        "requests",
        "moderated_at",
        "TEXT",
    )

    ensure_security_column(
        "requests",
        "channel_message_id",
        "INTEGER",
    )

    ensure_security_column(
        "requests",
        "rejection_reason",
        "TEXT",
    )

    ensure_security_column(
        "warnings",
        "warning_number",
        "INTEGER DEFAULT 1",
    )

    ensure_security_column(
        "warnings",
        "active",
        "INTEGER DEFAULT 1",
    )

    ensure_security_column(
        "warnings",
        "expires_at",
        "TEXT",
    )

    ensure_security_column(
        "restrictions",
        "active",
        "INTEGER DEFAULT 1",
    )

    ensure_security_column(
        "restrictions",
        "restriction_type",
        "TEXT DEFAULT 'submission'",
    )


# ============================================================
# 198. ПОЛУЧЕНИЕ ДАННЫХ О БЛОКИРОВКЕ
# ============================================================

def get_user_ban_info(user_id):
    """
    Возвращает сведения о блокировке пользователя.
    """

    return db_fetchone(
        """
        SELECT
            user_id,
            is_banned,
            ban_reason,
            banned_at,
            banned_by
        FROM users
        WHERE user_id = ?
        LIMIT 1
        """,
        (int(user_id),),
    )


def is_user_banned(user_id):
    """
    Проверяет постоянную блокировку.
    """

    row = get_user_ban_info(
        user_id
    )

    if row is None:
        return False

    return bool(
        int(row["is_banned"] or 0)
    )


# ============================================================
# 199. БЕЗОПАСНОЕ ЧТЕНИЕ ДАТЫ
# ============================================================

def parse_utc_datetime(value):
    """
    Преобразует ISO-дату в datetime с UTC.
    """

    if not value:
        return None

    try:

        result = datetime.fromisoformat(
            str(value)
        )

        if result.tzinfo is None:

            result = result.replace(
                tzinfo=timezone.utc
            )

        return result.astimezone(
            timezone.utc
        )

    except (
        TypeError,
        ValueError,
        OverflowError,
    ):

        return None


# ============================================================
# 200. ПОИСК ДЕЙСТВУЮЩЕГО ОГРАНИЧЕНИЯ
# ============================================================

def get_active_restriction(user_id):
    """
    Возвращает последнее действующее ограничение
    на отправку обращений.
    """

    now = datetime.now(
        timezone.utc
    )

    rows = db_fetchall(
        """
        SELECT *
        FROM restrictions
        WHERE user_id = ?
          AND active = 1
        ORDER BY id DESC
        LIMIT 20
        """,
        (int(user_id),),
    )

    for row in rows:

        expires = parse_utc_datetime(
            row["restricted_until"]
        )

        if expires is None:
            continue

        if expires > now:
            return row

        db_execute(
            """
            UPDATE restrictions
            SET active = 0
            WHERE id = ?
            """,
            (int(row["id"]),),
        )

    # Синхронизируем поле users.restricted_until.
    current = db_fetchone(
        """
        SELECT restricted_until
        FROM users
        WHERE user_id = ?
        LIMIT 1
        """,
        (int(user_id),),
    )

    if current is not None:

        user_expiry = parse_utc_datetime(
            current["restricted_until"]
        )

        if user_expiry is not None and user_expiry <= now:

            db_execute(
                """
                UPDATE users
                SET restricted_until = NULL
                WHERE user_id = ?
                """,
                (int(user_id),),
            )

    return None


# ============================================================
# 201. ПРОВЕРКА ВРЕМЕННОГО ОГРАНИЧЕНИЯ
# ============================================================

def is_user_submission_restricted(user_id):
    """
    True, если пользователь временно не может
    отправлять новые обращения.
    """

    return (
        get_active_restriction(user_id)
        is not None
    )


# ============================================================
# 202. ПОЛУЧЕНИЕ ОСТАВШЕГОСЯ ВРЕМЕНИ
# ============================================================

def get_restriction_remaining(user_id):
    """
    Возвращает оставшееся время ограничения.
    """

    restriction = get_active_restriction(
        user_id
    )

    if restriction is None:
        return None

    expires = parse_utc_datetime(
        restriction["restricted_until"]
    )

    if expires is None:
        return None

    remaining = expires - datetime.now(
        timezone.utc
    )

    if remaining.total_seconds() <= 0:
        return None

    return remaining


def format_remaining_time(delta):
    """
    Форматирует timedelta для сообщений.
    """

    if delta is None:
        return "неизвестно"

    total_seconds = max(
        0,
        int(delta.total_seconds()),
    )

    days, remainder = divmod(
        total_seconds,
        86400,
    )

    hours, remainder = divmod(
        remainder,
        3600,
    )

    minutes, _ = divmod(
        remainder,
        60,
    )

    parts = []

    if days:
        parts.append(
            f"{days} д."
        )

    if hours:
        parts.append(
            f"{hours} ч."
        )

    if minutes or not parts:
        parts.append(
            f"{minutes} мин."
        )

    return " ".join(parts)


# ============================================================
# 203. ПРОВЕРКА ПРАВА НА НОВОЕ ОБРАЩЕНИЕ
# ============================================================

def get_submission_access_error(user_id):
    """
    Возвращает текст запрета или None,
    если пользователь может отправлять обращения.

    Администраторы и владелец не получают
    пользовательские ограничения модерации.
    """

    user_id = int(user_id)

    if is_admin(user_id):
        return None

    if is_user_banned(user_id):

        info = get_user_ban_info(
            user_id
        )

        reason = (
            info["ban_reason"]
            if info is not None
            else None
        )

        if reason:

            return (
                "⛔ <b>Твой аккаунт заблокирован.</b>\n\n"
                f"Причина: {escape_html(reason)}"
            )

        return (
            "⛔ <b>Твой аккаунт заблокирован.</b>\n\n"
            "Отправка обращений недоступна."
        )

    restriction = get_active_restriction(
        user_id
    )

    if restriction is not None:

        remaining = get_restriction_remaining(
            user_id
        )

        reason = (
            restriction["reason"]
            or "Нарушение правил сообщества"
        )

        return (
            "⏳ <b>Отправка обращений временно ограничена.</b>\n\n"
            f"Осталось: {format_remaining_time(remaining)}\n"
            f"Причина: {escape_html(reason)}"
        )

    return None


# ============================================================
# 204. КОМАНДА БЛОКИРОВКИ ПОЛЬЗОВАТЕЛЯ
# ============================================================

async def ban_command(
    update,
    context,
):
    """
    /ban USER_ID причина
    """

    if not await admin_access_or_return(update):
        return

    if len(context.args) < 2:

        await safe_reply(
            update,
            (
                "Использование:\n"
                "<code>/ban USER_ID причина</code>\n\n"
                "Пример:\n"
                "<code>/ban 123456789 Нарушение правил</code>"
            ),
        )

        return

    try:

        target_id = int(
            context.args[0]
        )

    except ValueError:

        await safe_reply(
            update,
            "ID пользователя должен быть числом.",
        )

        return

    admin_id = update.effective_user.id

    reason = clean_text(
        " ".join(context.args[1:]),
        1000,
    ).strip()

    if target_id == OWNER_ID:

        await safe_reply(
            update,
            "⛔ Нельзя заблокировать владельца бота.",
        )

        return

    if is_admin(target_id):

        await safe_reply(
            update,
            "⛔ Нельзя заблокировать другого администратора.",
        )

        return

    target = get_user(
        target_id
    )

    if target is None:

        await safe_reply(
            update,
            "Пользователь не найден в базе бота.",
        )

        return

    db_execute(
        """
        UPDATE users
        SET
            is_banned = 1,
            ban_reason = ?,
            banned_at = ?,
            banned_by = ?
        WHERE user_id = ?
        """,
        (
            reason,
            utc_iso(),
            admin_id,
            target_id,
        ),
    )

    # Отменяем активные ограничения отправки,
    # так как постоянная блокировка уже сильнее.
    db_execute(
        """
        UPDATE restrictions
        SET active = 0
        WHERE user_id = ?
        """,
        (target_id,),
    )

    write_moderation_log(
        admin_id,
        "user_banned",
        target_user_id=target_id,
        details=reason,
    )

    await safe_send(
        context,
        target_id,
        (
            "⛔ <b>Твой аккаунт заблокирован.</b>\n\n"
            f"Причина: {escape_html(reason)}"
        ),
    )

    await safe_reply(
        update,
        (
            f"✅ Пользователь <code>{target_id}</code> заблокирован.\n"
            f"Причина: {escape_html(reason)}"
        ),
    )


# ============================================================
# 205. СНЯТИЕ БЛОКИРОВКИ
# ============================================================

async def unban_command(
    update,
    context,
):
    """
    /unban USER_ID
    """

    if not await admin_access_or_return(update):
        return

    if not context.args:

        await safe_reply(
            update,
            "Использование: <code>/unban USER_ID</code>",
        )

        return

    try:

        target_id = int(
            context.args[0]
        )

    except ValueError:

        await safe_reply(
            update,
            "ID должен быть числом.",
        )

        return

    target = get_user(
        target_id
    )

    if target is None:

        await safe_reply(
            update,
            "Пользователь не найден.",
        )

        return

    if not is_user_banned(target_id):

        await safe_reply(
            update,
            "Этот пользователь не заблокирован.",
        )

        return

    db_execute(
        """
        UPDATE users
        SET
            is_banned = 0,
            ban_reason = NULL,
            banned_at = NULL,
            banned_by = NULL
        WHERE user_id = ?
        """,
        (target_id,),
    )

    write_moderation_log(
        update.effective_user.id,
        "user_unbanned",
        target_user_id=target_id,
        details="Блокировка снята.",
    )

    await safe_send(
        context,
        target_id,
        (
            "✅ <b>Блокировка твоего аккаунта снята.</b>\n\n"
            "Ты снова можешь пользоваться ботом "
            "в соответствии с правилами."
        ),
    )

    await safe_reply(
        update,
        f"✅ Блокировка пользователя <code>{target_id}</code> снята.",
    )


# ============================================================
# 206. СОЗДАНИЕ ВРЕМЕННОГО ОГРАНИЧЕНИЯ
# ============================================================

def create_submission_restriction(
    user_id,
    admin_id,
    hours,
    reason,
):
    """
    Создаёт ограничение на отправку обращений.
    """

    user_id = int(user_id)
    admin_id = int(admin_id)
    hours = int(hours)

    if hours < 1 or hours > 720:
        raise ValueError(
            "Срок ограничения должен быть от 1 до 720 часов."
        )

    now = datetime.now(
        timezone.utc
    )

    expires = now + timedelta(
        hours=hours
    )

    created_text = now.isoformat()
    expires_text = expires.isoformat()

    reason = clean_text(
        reason,
        1000,
    ).strip()

    db_execute(
        """
        UPDATE restrictions
        SET active = 0
        WHERE user_id = ?
          AND active = 1
        """,
        (user_id,),
    )

    db_execute(
        """
        INSERT INTO restrictions(
            user_id,
            restricted_until,
            reason,
            created,
            admin_id,
            active,
            restriction_type
        )
        VALUES(?, ?, ?, ?, ?, 1, 'submission')
        """,
        (
            user_id,
            expires_text,
            reason,
            created_text,
            admin_id,
        ),
    )

    db_execute(
        """
        UPDATE users
        SET restricted_until = ?
        WHERE user_id = ?
        """,
        (
            expires_text,
            user_id,
        ),
    )

    return expires_text


# ============================================================
# 207. КОМАНДА ВРЕМЕННОГО ОГРАНИЧЕНИЯ
# ============================================================

async def mute_command(
    update,
    context,
):
    """
    /mute USER_ID HOURS причина

    Ограничивает отправку обращений,
    но не блокирует доступ к боту полностью.
    """

    if not await admin_access_or_return(update):
        return

    if len(context.args) < 3:

        await safe_reply(
            update,
            (
                "Использование:\n"
                "<code>/mute USER_ID HOURS причина</code>\n\n"
                "Пример:\n"
                "<code>/mute 123456789 24 Нарушение правил</code>"
            ),
        )

        return

    try:

        target_id = int(
            context.args[0]
        )

        hours = int(
            context.args[1]
        )

    except ValueError:

        await safe_reply(
            update,
            "ID и срок ограничения должны быть числами.",
        )

        return

    reason = clean_text(
        " ".join(context.args[2:]),
        1000,
    ).strip()

    admin_id = update.effective_user.id

    if target_id == OWNER_ID or is_admin(target_id):

        await safe_reply(
            update,
            "⛔ Нельзя ограничить владельца или администратора.",
        )

        return

    if get_user(target_id) is None:

        await safe_reply(
            update,
            "Пользователь не найден.",
        )

        return

    try:

        expires = create_submission_restriction(
            target_id,
            admin_id,
            hours,
            reason,
        )

    except ValueError as error:

        await safe_reply(
            update,
            escape_html(str(error)),
        )

        return

    write_moderation_log(
        admin_id,
        "user_restricted",
        target_user_id=target_id,
        details=(
            f"Срок: {hours} ч. Причина: {reason}"
        ),
    )

    await safe_send(
        context,
        target_id,
        (
            "⏳ <b>Отправка новых обращений временно ограничена.</b>\n\n"
            f"Срок: {hours} ч.\n"
            f"Причина: {escape_html(reason)}\n"
            f"Ограничение действует до: {escape_html(expires)}"
        ),
    )

    await safe_reply(
        update,
        (
            f"✅ Пользователю <code>{target_id}</code> "
            f"установлено ограничение на {hours} ч."
        ),
    )


# ============================================================
# 208. СНЯТИЕ ВРЕМЕННОГО ОГРАНИЧЕНИЯ
# ============================================================

async def unmute_command(
    update,
    context,
):
    """
    /unmute USER_ID
    """

    if not await admin_access_or_return(update):
        return

    if not context.args:

        await safe_reply(
            update,
            "Использование: <code>/unmute USER_ID</code>",
        )

        return

    try:

        target_id = int(
            context.args[0]
        )

    except ValueError:

        await safe_reply(
            update,
            "ID должен быть числом.",
        )

        return

    if get_user(target_id) is None:

        await safe_reply(
            update,
            "Пользователь не найден.",
        )

        return

    db_execute(
        """
        UPDATE restrictions
        SET active = 0
        WHERE user_id = ?
          AND active = 1
        """,
        (target_id,),
    )

    db_execute(
        """
        UPDATE users
        SET restricted_until = NULL
        WHERE user_id = ?
        """,
        (target_id,),
    )

    write_moderation_log(
        update.effective_user.id,
        "user_restriction_removed",
        target_user_id=target_id,
        details="Временное ограничение снято.",
    )

    await safe_send(
        context,
        target_id,
        (
            "✅ <b>Временное ограничение снято.</b>\n\n"
            "Ты снова можешь отправлять обращения."
        ),
    )

    await safe_reply(
        update,
        f"✅ Ограничение пользователя <code>{target_id}</code> снято.",
    )


# ============================================================
# 209. РУЧНАЯ ВЫДАЧА ПРЕДУПРЕЖДЕНИЯ
# ============================================================

async def warn_command(
    update,
    context,
):
    """
    /warn USER_ID причина
    """

    if not await admin_access_or_return(update):
        return

    if len(context.args) < 2:

        await safe_reply(
            update,
            (
                "Использование:\n"
                "<code>/warn USER_ID причина</code>"
            ),
        )

        return

    try:

        target_id = int(
            context.args[0]
        )

    except ValueError:

        await safe_reply(
            update,
            "ID должен быть числом.",
        )

        return

    if target_id == OWNER_ID or is_admin(target_id):

        await safe_reply(
            update,
            "⛔ Нельзя выдать предупреждение владельцу или администратору.",
        )

        return

    if get_user(target_id) is None:

        await safe_reply(
            update,
            "Пользователь не найден.",
        )

        return

    reason = clean_text(
        " ".join(context.args[1:]),
        1000,
    ).strip()

    warning_number, expires = issue_warning(
        target_id,
        update.effective_user.id,
        reason,
    )

    write_moderation_log(
        update.effective_user.id,
        "warning_issued",
        target_user_id=target_id,
        details=reason,
    )

    if warning_number >= 3:

        message_text = (
            "⛔ <b>Выдано третье предупреждение.</b>\n\n"
            "Отправка новых обращений ограничена на 24 часа.\n\n"
            f"Причина: {escape_html(reason)}"
        )

    else:

        message_text = (
            f"⚠️ <b>Предупреждение №{warning_number}.</b>\n\n"
            f"Причина: {escape_html(reason)}\n"
            f"Активных предупреждений: {warning_number}/3."
        )

    await safe_send(
        context,
        target_id,
        message_text,
    )

    await safe_reply(
        update,
        (
            f"✅ Пользователю <code>{target_id}</code> "
            f"выдано предупреждение №{warning_number}."
        ),
    )


# ============================================================
# 210. ПРОСМОТР ТЕКУЩЕГО ОГРАНИЧЕНИЯ
# ============================================================

async def restriction_command(
    update,
    context,
):
    """
    /restriction USER_ID
    """

    if not await admin_access_or_return(update):
        return

    if not context.args:

        await safe_reply(
            update,
            "Использование: <code>/restriction USER_ID</code>",
        )

        return

    try:

        target_id = int(
            context.args[0]
        )

    except ValueError:

        await safe_reply(
            update,
            "ID должен быть числом.",
        )

        return

    if get_user(target_id) is None:

        await safe_reply(
            update,
            "Пользователь не найден.",
        )

        return

    restriction = get_active_restriction(
        target_id
    )

    if restriction is None:

        await safe_reply(
            update,
            (
                f"Пользователь <code>{target_id}</code> "
                "не имеет активного временного ограничения."
            ),
        )

        return

    remaining = get_restriction_remaining(
        target_id
    )

    text = (
        "⏳ <b>АКТИВНОЕ ОГРАНИЧЕНИЕ</b>\n\n"
        f"Пользователь: <code>{target_id}</code>\n"
        f"Причина: {escape_html(restriction['reason'] or 'Не указана')}\n"
        f"Осталось: {format_remaining_time(remaining)}\n"
        f"До: {escape_html(restriction['restricted_until'])}\n"
        f"Выдал: <code>{restriction['admin_id'] or 'Неизвестно'}</code>"
    )

    await safe_reply(
        update,
        text,
    )


# ============================================================
# 211. СНЯТИЕ ОТДЕЛЬНОГО ПРЕДУПРЕЖДЕНИЯ
# ============================================================

async def remove_warning(
    warning_id,
    admin_id,
):
    """
    Деактивирует одно предупреждение.
    """

    warning = db_fetchone(
        """
        SELECT *
        FROM warnings
        WHERE id = ?
          AND active = 1
        LIMIT 1
        """,
        (int(warning_id),),
    )

    if warning is None:
        return None

    db_execute(
        """
        UPDATE warnings
        SET active = 0
        WHERE id = ?
        """,
        (int(warning_id),),
    )

    target_id = int(
        warning["user_id"]
    )

    remaining = count_active_warnings(
        target_id
    )

    db_execute(
        """
        UPDATE users
        SET warnings_count = ?
        WHERE user_id = ?
        """,
        (
            remaining,
            target_id,
        ),
    )

    # Если предупреждений стало меньше трёх,
    # автоматически снимаем ограничение,
    # созданное именно системой трёх предупреждений.
    if remaining < 3:

        db_execute(
            """
            UPDATE restrictions
            SET active = 0
            WHERE user_id = ?
              AND active = 1
              AND reason LIKE 'Три активных предупреждения:%'
            """,
            (target_id,),
        )

        db_execute(
            """
            UPDATE users
            SET restricted_until = NULL
            WHERE user_id = ?
            """,
            (target_id,),
        )

    write_moderation_log(
        admin_id,
        "warning_removed",
        target_user_id=target_id,
        details=f"Снято предупреждение #{warning_id}",
    )

    return target_id


# ============================================================
# 212. КОМАНДА СНЯТИЯ ПРЕДУПРЕЖДЕНИЯ
# ============================================================

async def unwarn_command(
    update,
    context,
):
    """
    /unwarn WARNING_ID
    """

    if not await admin_access_or_return(update):
        return

    if not context.args:

        await safe_reply(
            update,
            "Использование: <code>/unwarn WARNING_ID</code>",
        )

        return

    try:

        warning_id = int(
            context.args[0]
        )

    except ValueError:

        await safe_reply(
            update,
            "ID предупреждения должен быть числом.",
        )

        return

    target_id = remove_warning(
        warning_id,
        update.effective_user.id,
    )

    if target_id is None:

        await safe_reply(
            update,
            "Активное предупреждение с таким ID не найдено.",
        )

        return

    await safe_send(
        context,
        target_id,
        (
            "ℹ️ Одно из предупреждений в твоей истории "
            "было снято администрацией."
        ),
    )

    await safe_reply(
        update,
        (
            f"✅ Предупреждение #{warning_id} снято.\n"
            f"Пользователь: <code>{target_id}</code>"
        ),
    )


# ============================================================
# 213. ПРОСМОТР ПОЛНОЙ ИНФОРМАЦИИ ОБ ОГРАНИЧЕНИЯХ
# ============================================================

async def security_info_command(
    update,
    context,
):
    """
    /security USER_ID
    """

    if not await admin_access_or_return(update):
        return

    if not context.args:

        await safe_reply(
            update,
            "Использование: <code>/security USER_ID</code>",
        )

        return

    try:

        target_id = int(
            context.args[0]
        )

    except ValueError:

        await safe_reply(
            update,
            "ID должен быть числом.",
        )

        return

    user = get_user(
        target_id
    )

    if user is None:

        await safe_reply(
            update,
            "Пользователь не найден.",
        )

        return

    warnings = db_fetchall(
        """
        SELECT id, reason, active, created
        FROM warnings
        WHERE user_id = ?
        ORDER BY id DESC
        LIMIT 20
        """,
        (target_id,),
    )

    restriction = get_active_restriction(
        target_id
    )

    ban_status = (
        "Заблокирован"
        if is_user_banned(target_id)
        else "Нет"
    )

    lines = [
        "🔐 <b>БЕЗОПАСНОСТЬ ПОЛЬЗОВАТЕЛЯ</b>",
        "",
        f"ID: <code>{target_id}</code>",
        f"Блокировка: <b>{ban_status}</b>",
        f"Активных предупреждений: {count_active_warnings(target_id)}/3",
        "",
        "<b>История предупреждений:</b>",
    ]

    if warnings:

        for warning in warnings:

            state = (
                "активно"
                if int(warning["active"])
                else "снято"
            )

            lines.append(
                f"#{warning['id']} — {state}: "
                f"{escape_html(warning['reason'])}"
            )

    else:

        lines.append(
            "Предупреждений нет."
        )

    lines.append("")

    if restriction is not None:

        lines.append(
            "⏳ <b>Временное ограничение активно.</b>"
        )

        lines.append(
            f"Осталось: {format_remaining_time(get_restriction_remaining(target_id))}"
        )

        lines.append(
            f"Причина: {escape_html(restriction['reason'] or 'Не указана')}"
        )

    else:

        lines.append(
            "Временных ограничений нет."
        )

    await safe_reply(
        update,
        "\n".join(lines),
    )


# ============================================================
# 214. ОБРАБОТЧИК ПРОВЕРКИ ОГРАНИЧЕНИЙ
# ============================================================

async def enforce_submission_security(
    update,
):
    """
    Вызывается перед созданием нового обращения.

    Возвращает True, если отправку нужно остановить.
    """

    user = update.effective_user

    if user is None:
        return True

    error_text = get_submission_access_error(
        user.id
    )

    if error_text is None:
        return False

    await safe_reply(
        update,
        error_text,
    )

    return True


# ============================================================
# 215. УВЕДОМЛЕНИЕ О СНЯТИИ ОГРАНИЧЕНИЯ
# ============================================================

async def notify_restriction_removed(
    context,
    user_id,
):
    """
    Уведомляет пользователя о снятии ограничения.
    """

    await safe_send(
        context,
        int(user_id),
        (
            "✅ <b>Временное ограничение снято.</b>\n\n"
            "Отправка новых обращений снова доступна."
        ),
    )


# ============================================================
# 216. ОБРАБОТЧИК СНЯТИЯ ОГРАНИЧЕНИЯ
# ============================================================

async def admin_unmute_callback(
    update,
    context,
):
    """
    Callback:
    admin:unmute:USER_ID
    """

    query = update.callback_query
    admin = update.effective_user

    if (
        query is None
        or admin is None
        or not require_admin(admin.id)
    ):

        await deny_admin_access(update)
        return

    try:

        target_id = int(
            query.data.split(":")[2]
        )

    except (IndexError, ValueError):

        await query.answer(
            "Некорректный ID пользователя.",
            show_alert=True,
        )

        return

    if get_user(target_id) is None:

        await query.answer(
            "Пользователь не найден.",
            show_alert=True,
        )

        return

    db_execute(
        """
        UPDATE restrictions
        SET active = 0
        WHERE user_id = ?
          AND active = 1
        """,
        (target_id,),
    )

    db_execute(
        """
        UPDATE users
        SET restricted_until = NULL
        WHERE user_id = ?
        """,
        (target_id,),
    )

    write_moderation_log(
        admin.id,
        "user_restriction_removed",
        target_user_id=target_id,
        details="Ограничение снято кнопкой.",
    )

    await query.answer(
        "Ограничение снято."
    )

    await notify_restriction_removed(
        context,
        target_id,
    )

    try:

        await query.edit_message_text(
            (
                f"✅ Ограничение пользователя "
                f"<code>{target_id}</code> снято."
            ),
            parse_mode=ParseMode.HTML,
        )

    except TelegramError:
        pass


# ============================================================
# 217. ОБРАБОТЧИК ПОИСКА ПОЛЬЗОВАТЕЛЯ В АДМИН-ПАНЕЛИ
# ============================================================

async def admin_find_user_callback(
    update,
    context,
):
    """
    Callback:
    admin:find_user
    """

    query = update.callback_query
    admin = update.effective_user

    if (
        query is None
        or admin is None
        or not require_admin(admin.id)
    ):

        await deny_admin_access(update)
        return

    set_user_mode(
        admin.id,
        "admin_find_user",
        {},
    )

    await query.answer()

    await query.message.reply_text(
        (
            "🔎 <b>ПОИСК ПОЛЬЗОВАТЕЛЯ</b>\n\n"
            "Отправь числовой Telegram ID пользователя.\n"
            "Я покажу его профиль и состояние ограничений."
        ),
        parse_mode=ParseMode.HTML,
        reply_markup=cancel_keyboard(),
    )


# ============================================================
# 218. ОБРАБОТКА ВВЕДЁННОГО ID ДЛЯ ПОИСКА
# ============================================================

async def process_admin_user_search(
    update,
    context,
    value,
):
    """
    Обрабатывает ID пользователя,
    введённый в режиме admin_find_user.
    """

    admin = update.effective_user

    if admin is None or not require_admin(admin.id):
        return False

    session = get_user_session(
        admin.id
    )

    if session["mode"] != "admin_find_user":
        return False

    value = str(value).strip()

    if not value.isdigit():

        await safe_reply(
            update,
            "ID должен состоять только из цифр. Попробуй ещё раз.",
        )

        return True

    target_id = int(value)

    clear_user_mode(
        admin.id
    )

    if get_user(target_id) is None:

        await safe_reply(
            update,
            "Пользователь с таким ID не найден в базе.",
        )

        return True

    warnings = count_active_warnings(
        target_id
    )

    restriction = get_active_restriction(
        target_id
    )

    text = (
        "👤 <b>РЕЗУЛЬТАТ ПОИСКА</b>\n\n"
        f"ID: <code>{target_id}</code>\n"
        f"Имя: {escape_html(get_user_display_name(target_id))}\n"
        f"Блокировка: {'Да' if is_user_banned(target_id) else 'Нет'}\n"
        f"Предупреждения: {warnings}/3\n"
        f"Временное ограничение: {'Да' if restriction else 'Нет'}"
    )

    keyboard = InlineKeyboardMarkup(
        [
            [
                button(
                    "📋 Полная информация",
                    f"admin:userinfo:{target_id}",
                )
            ],
            [
                button(
                    "⚠️ Предупреждения",
                    f"admin:warnings:{target_id}",
                )
            ],
            [
                button(
                    "🔓 Снять ограничение",
                    f"admin:unmute:{target_id}",
                )
            ],
            [
                button(
                    "⬅️ Админ-панель",
                    "admin:panel",
                )
            ],
        ]
    )

    await safe_reply(
        update,
        text,
        reply_markup=keyboard,
    )

    return True


# ============================================================
# 219. ОБРАБОТЧИК ТЕКСТА АДМИНСКОГО ПОИСКА
# ============================================================

async def admin_security_text_handler(
    update,
    context,
):
    """
    Дополнительный текстовый маршрутизатор.
    Вызывается до обычного пользовательского ввода.
    """

    admin = update.effective_user

    if admin is None or not require_admin(admin.id):
        return False

    session = get_user_session(
        admin.id
    )

    if session["mode"] == "admin_find_user":

        return await process_admin_user_search(
            update,
            context,
            update.effective_message.text or "",
        )

    return False


# ============================================================
# 220. КОМАНДА ПРОВЕРКИ СОБСТВЕННОГО СТАТУСА
# ============================================================

async def my_security_command(
    update,
    context,
):
    """
    /mysecurity
    Пользователь видит только собственный статус.
    """

    user = update.effective_user

    if user is None:
        return

    warnings = count_active_warnings(
        user.id
    )

    if is_user_banned(user.id):

        await safe_reply(
            update,
            "⛔ Твой аккаунт заблокирован.",
        )

        return

    restriction = get_active_restriction(
        user.id
    )

    if restriction is None:

        await safe_reply(
            update,
            (
                "🔐 <b>СТАТУС АККАУНТА</b>\n\n"
                f"Активных предупреждений: {warnings}/3\n"
                "Временных ограничений нет.\n"
                "Ты можешь отправлять обращения."
            ),
        )

        return

    await safe_reply(
        update,
        (
            "🔐 <b>СТАТУС АККАУНТА</b>\n\n"
            f"Активных предупреждений: {warnings}/3\n"
            "⏳ Отправка обращений временно ограничена.\n"
            f"Осталось: {format_remaining_time(get_restriction_remaining(user.id))}\n"
            f"Причина: {escape_html(restriction['reason'] or 'Не указана')}"
        ),
    )


# ============================================================
# 221. РЕГИСТРАЦИЯ КОМАНД БЕЗОПАСНОСТИ
# ============================================================

def register_security_handlers(application):
    """Подключает команды безопасности, отсутствующие в основной админ-регистрации."""
    application.add_handler(CommandHandler("mute", mute_command))
    application.add_handler(CommandHandler("unwarn", unwarn_command))
    application.add_handler(CommandHandler("security", security_info_command))
    application.add_handler(CommandHandler("mysecurity", my_security_command))
    # Callback-и admin:unmute и admin:find_user обрабатываются
    # централизованно в admin_callback_router. Не регистрируем их здесь,
    # чтобы не создавать конфликт порядка обработчиков.


# ============================================================
# 222. КОНЕЦ ЧАСТИ 6
# ============================================================# ============================================================
# ТЕНЬ ФАСТОВА 3.0
# ЧАСТЬ 7 — РАССЫЛКИ, УВЕДОМЛЕНИЯ И ПОДДЕРЖКА
# ============================================================


# ============================================================
# 223. МИГРАЦИЯ ТАБЛИЦЫ ОБРАЩЕНИЙ В ПОДДЕРЖКУ
# ============================================================

def migrate_support_schema():
    """
    Создаёт таблицы поддержки и уведомлений.
    """

    db_execute(
        """
        CREATE TABLE IF NOT EXISTS support_messages(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            message TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open',
            admin_id INTEGER,
            admin_reply TEXT,
            created TEXT NOT NULL,
            updated TEXT NOT NULL,
            replied_at TEXT
        )
        """
    )

    db_execute(
        """
        CREATE INDEX IF NOT EXISTS idx_support_user
        ON support_messages(user_id, created)
        """
    )

    db_execute(
        """
        CREATE INDEX IF NOT EXISTS idx_support_status
        ON support_messages(status, created)
        """
    )

    db_execute(
        """
        CREATE TABLE IF NOT EXISTS notification_log(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            notification_type TEXT NOT NULL,
            message TEXT NOT NULL,
            created TEXT NOT NULL,
            delivered INTEGER DEFAULT 0
        )
        """
    )

    db_execute(
        """
        CREATE INDEX IF NOT EXISTS idx_notification_user
        ON notification_log(user_id, created)
        """
    )

    db_execute(
        """
        CREATE TABLE IF NOT EXISTS broadcast_history(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            admin_id INTEGER NOT NULL,
            message TEXT NOT NULL,
            audience TEXT NOT NULL,
            total INTEGER DEFAULT 0,
            delivered INTEGER DEFAULT 0,
            failed INTEGER DEFAULT 0,
            created TEXT NOT NULL,
            finished TEXT
        )
        """
    )

    ensure_security_column(
        "users",
        "notifications_enabled",
        "INTEGER DEFAULT 1",
    )

    ensure_security_column(
        "users",
        "last_notification_at",
        "TEXT",
    )


# ============================================================
# 224. ПОЛУЧЕНИЕ НАСТРОЙКИ УВЕДОМЛЕНИЙ ПОЛЬЗОВАТЕЛЯ
# ============================================================

def are_user_notifications_enabled(user_id):
    """
    Проверяет, включены ли уведомления.
    По умолчанию они включены.
    """

    row = db_fetchone(
        """
        SELECT notifications_enabled
        FROM users
        WHERE user_id = ?
        LIMIT 1
        """,
        (int(user_id),),
    )

    if row is None:
        return True

    value = row["notifications_enabled"]

    if value is None:
        return True

    return bool(
        int(value)
    )


# ============================================================
# 225. ИЗМЕНЕНИЕ НАСТРОЙКИ УВЕДОМЛЕНИЙ
# ============================================================

def set_user_notifications(
    user_id,
    enabled,
):
    """
    Включает или отключает уведомления.
    """

    db_execute(
        """
        UPDATE users
        SET notifications_enabled = ?
        WHERE user_id = ?
        """,
        (
            1 if enabled else 0,
            int(user_id),
        ),
    )


# ============================================================
# 226. СОХРАНЕНИЕ УВЕДОМЛЕНИЯ В ИСТОРИЮ
# ============================================================

def save_notification(
    user_id,
    notification_type,
    message,
    delivered=False,
):
    """
    Записывает уведомление в историю.
    """

    db_execute(
        """
        INSERT INTO notification_log(
            user_id,
            notification_type,
            message,
            created,
            delivered
        )
        VALUES(?, ?, ?, ?, ?)
        """,
        (
            int(user_id),
            str(notification_type),
            clean_text(message, 3500),
            utc_iso(),
            1 if delivered else 0,
        ),
    )


# ============================================================
# 227. ОТПРАВКА УВЕДОМЛЕНИЯ ПОЛЬЗОВАТЕЛЮ
# ============================================================

async def send_user_notification(
    context,
    user_id,
    message,
    notification_type="general",
    force=False,
):
    """
    Отправляет уведомление с учётом настроек пользователя.

    force=True используется для важных сообщений,
    например о блокировке или ответе поддержки.
    """

    user_id = int(user_id)

    if (
        not force
        and not are_user_notifications_enabled(user_id)
    ):

        save_notification(
            user_id,
            notification_type,
            message,
            delivered=False,
        )

        return False

    try:

        await context.bot.send_message(
            chat_id=user_id,
            text=message,
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )

        save_notification(
            user_id,
            notification_type,
            message,
            delivered=True,
        )

        db_execute(
            """
            UPDATE users
            SET last_notification_at = ?
            WHERE user_id = ?
            """,
            (
                utc_iso(),
                user_id,
            ),
        )

        return True

    except TelegramError as error:

        log.warning(
            "Не удалось отправить уведомление пользователю %s: %s",
            user_id,
            error,
        )

        save_notification(
            user_id,
            notification_type,
            message,
            delivered=False,
        )

        return False


# ============================================================
# 228. УВЕДОМЛЕНИЕ О СТАТУСЕ ОБРАЩЕНИЯ
# ============================================================

async def notify_request_status(
    context,
    user_id,
    request_id,
    status,
    reason=None,
):
    """
    Уведомляет пользователя об изменении статуса обращения.
    """

    status = str(status).lower()

    if status == "published":

        message = (
            f"✅ <b>Обращение #{request_id} опубликовано!</b>\n\n"
            "Твоя публикация появилась в канале сообщества."
        )

    elif status == "rejected":

        message = (
            f"❌ <b>Обращение #{request_id} отклонено.</b>\n\n"
        )

        if reason:

            message += (
                f"Причина: {escape_html(reason)}\n\n"
            )

        message += (
            "Ты можешь ознакомиться с правилами "
            "и отправить новое обращение."
        )

    elif status == "scheduled":

        message = (
            f"🕒 <b>Обращение #{request_id} поставлено в очередь.</b>\n\n"
            "Оно будет опубликовано по расписанию "
            "после завершения проверки."
        )

    elif status == "pending":

        message = (
            f"📥 <b>Обращение #{request_id} принято ботом.</b>\n\n"
            "Оно ожидает проверки администратора."
        )

    else:

        message = (
            f"ℹ️ Статус обращения #{request_id} изменён: "
            f"{escape_html(status)}"
        )

    await send_user_notification(
        context,
        user_id,
        message,
        notification_type="request_status",
    )


# ============================================================
# 229. ПОСЛЕДНИЕ УВЕДОМЛЕНИЯ ПОЛЬЗОВАТЕЛЯ
# ============================================================

def get_user_notifications(
    user_id,
    limit=20,
):
    """
    Получает историю уведомлений.
    """

    limit = max(
        1,
        min(int(limit), 100),
    )

    return db_fetchall(
        """
        SELECT *
        FROM notification_log
        WHERE user_id = ?
        ORDER BY id DESC
        LIMIT ?
        """,
        (
            int(user_id),
            limit,
        ),
    )


# ============================================================
# 230. КОМАНДА ИСТОРИИ УВЕДОМЛЕНИЙ
# ============================================================

async def notifications_command(
    update,
    context,
):
    """
    /notifications
    """

    user = update.effective_user

    if user is None:
        return

    rows = get_user_notifications(
        user.id,
        limit=15,
    )

    if not rows:

        await safe_reply(
            update,
            "🔔 У тебя пока нет уведомлений.",
        )

        return

    lines = [
        "🔔 <b>МОИ УВЕДОМЛЕНИЯ</b>",
        "",
    ]

    for row in rows:

        state = (
            "Доставлено"
            if int(row["delivered"])
            else "Не доставлено"
        )

        lines.append(
            f"• <b>{escape_html(row['notification_type'])}</b>\n"
            f"{escape_html(row['message'])}\n"
            f"<i>{escape_html(row['created'])}</i>\n"
            f"Статус: {state}\n"
        )

    await safe_reply(
        update,
        "\n".join(lines),
    )


# ============================================================
# 231. ПЕРЕКЛЮЧЕНИЕ УВЕДОМЛЕНИЙ
# ============================================================

async def notifications_toggle_callback(
    update,
    context,
):
    """
    Callback:
    notifications:toggle
    """

    query = update.callback_query
    user = update.effective_user

    if query is None or user is None:
        return

    current = are_user_notifications_enabled(
        user.id
    )

    new_value = not current

    set_user_notifications(
        user.id,
        new_value,
    )

    await query.answer(
        (
            "Уведомления включены."
            if new_value
            else "Уведомления отключены."
        ),
        show_alert=True,
    )

    text = (
        "🔔 <b>НАСТРОЙКИ УВЕДОМЛЕНИЙ</b>\n\n"
        f"Сейчас: {'Включены' if new_value else 'Отключены'}\n\n"
        "Важные системные сообщения могут отправляться "
        "независимо от этой настройки."
    )

    keyboard = InlineKeyboardMarkup(
        [
            [
                button(
                    (
                        "🔕 Отключить"
                        if new_value
                        else "🔔 Включить"
                    ),
                    "notifications:toggle",
                )
            ],
            [
                button(
                    "📜 История уведомлений",
                    "notifications:history",
                )
            ],
            [
                button(
                    "⬅️ Настройки",
                    "settings",
                )
            ],
        ]
    )

    try:

        await query.edit_message_text(
            text,
            parse_mode=ParseMode.HTML,
            reply_markup=keyboard,
        )

    except TelegramError:
        pass


# ============================================================
# 232. ОТКРЫТИЕ НАСТРОЕК УВЕДОМЛЕНИЙ
# ============================================================

async def notifications_settings_callback(
    update,
    context,
):
    """
    Callback:
    notifications:settings
    """

    query = update.callback_query
    user = update.effective_user

    if query is None or user is None:
        return

    enabled = are_user_notifications_enabled(
        user.id
    )

    text = (
        "🔔 <b>НАСТРОЙКИ УВЕДОМЛЕНИЙ</b>\n\n"
        f"Уведомления: {'Включены' if enabled else 'Отключены'}\n\n"
        "Здесь можно управлять обычными уведомлениями "
        "о публикациях и событиях бота."
    )

    keyboard = InlineKeyboardMarkup(
        [
            [
                button(
                    (
                        "🔕 Отключить"
                        if enabled
                        else "🔔 Включить"
                    ),
                    "notifications:toggle",
                )
            ],
            [
                button(
                    "📜 История",
                    "notifications:history",
                )
            ],
            [
                button(
                    "⬅️ Настройки",
                    "settings",
                )
            ],
        ]
    )

    await query.answer()

    await query.edit_message_text(
        text,
        parse_mode=ParseMode.HTML,
        reply_markup=keyboard,
    )


# ============================================================
# 233. ПОКАЗ ИСТОРИИ УВЕДОМЛЕНИЙ ЧЕРЕЗ КНОПКУ
# ============================================================

async def notifications_history_callback(
    update,
    context,
):
    """
    Callback:
    notifications:history
    """

    query = update.callback_query
    user = update.effective_user

    if query is None or user is None:
        return

    rows = get_user_notifications(
        user.id,
        limit=10,
    )

    lines = [
        "📜 <b>ИСТОРИЯ УВЕДОМЛЕНИЙ</b>",
        "",
    ]

    if not rows:

        lines.append(
            "Уведомлений пока нет."
        )

    else:

        for row in rows:

            lines.append(
                f"• {escape_html(row['created'])}\n"
                f"{escape_html(row['message'])}\n"
            )

    keyboard = InlineKeyboardMarkup(
        [
            [
                button(
                    "⬅️ Назад",
                    "notifications:settings",
                )
            ]
        ]
    )

    await query.answer()

    await query.edit_message_text(
        "\n".join(lines),
        parse_mode=ParseMode.HTML,
        reply_markup=keyboard,
    )


# ============================================================
# 234. СОЗДАНИЕ ОБРАЩЕНИЯ В ПОДДЕРЖКУ
# ============================================================

def create_support_message(
    user_id,
    message,
):
    """
    Сохраняет обращение пользователя в поддержку.
    """

    message = clean_text(
        message,
        3000,
    ).strip()

    if len(message) < 5:
        raise ValueError(
            "Сообщение слишком короткое."
        )

    inserted_id = db_insert(
        """
        INSERT INTO support_messages(
            user_id,
            message,
            status,
            created,
            updated
        )
        VALUES(?, ?, 'open', ?, ?)
        """,
        (
            int(user_id),
            message,
            utc_iso(),
            utc_iso(),
        ),
    )

    return int(inserted_id)


# ============================================================
# 235. КОМАНДА ОБРАЩЕНИЯ В ПОДДЕРЖКУ
# ============================================================

async def support_command(
    update,
    context,
):
    """
    /support
    """

    user = update.effective_user

    if user is None:
        return

    set_user_mode(
        user.id,
        "support_message",
        {},
    )

    await safe_reply(
        update,
        (
            "💬 <b>ОБРАЩЕНИЕ В ПОДДЕРЖКУ</b>\n\n"
            "Напиши сообщение администрации.\n"
            "Можно сообщить об ошибке, задать вопрос "
            "или предложить улучшение.\n\n"
            "Не отправляй пароли и другие секретные данные."
        ),
        reply_markup=cancel_keyboard(),
    )


# ============================================================
# 236. ПЕРЕСЫЛКА ОБРАЩЕНИЯ АДМИНИСТРАТОРАМ
# ============================================================

async def deliver_support_message_to_admins(
    context,
    support_id,
):
    """
    Отправляет обращение в административный чат
    и личные сообщения администраторам.
    """

    support = db_fetchone(
        """
        SELECT *
        FROM support_messages
        WHERE id = ?
        LIMIT 1
        """,
        (int(support_id),),
    )

    if support is None:
        return 0

    user_id = int(
        support["user_id"]
    )

    user_name = get_user_display_name(
        user_id
    )

    text = (
        "💬 <b>НОВОЕ ОБРАЩЕНИЕ В ПОДДЕРЖКУ</b>\n\n"
        f"Номер: <code>#{support_id}</code>\n"
        f"Пользователь: {escape_html(user_name)}\n"
        f"ID: <code>{user_id}</code>\n\n"
        "<b>Сообщение:</b>\n"
        f"{escape_html(support['message'])}"
    )

    keyboard = InlineKeyboardMarkup(
        [
            [
                button(
                    "✍️ Ответить",
                    f"support:reply:{support_id}",
                )
            ],
            [
                button(
                    "✅ Закрыть",
                    f"support:close:{support_id}",
                )
            ],
        ]
    )

    delivered = 0

    admin_chat = get_admin_chat_id()

    # Поддержка также должна попадать только в административный чат.
    # Никаких автоматических личных сообщений администраторам.
    if admin_chat:

        try:

            await context.bot.send_message(
                chat_id=admin_chat,
                text=text,
                parse_mode=ParseMode.HTML,
                reply_markup=keyboard,
            )

            delivered = 1

        except TelegramError:

            log.exception(
                "Не удалось отправить обращение в админский чат."
            )

    return delivered


# ============================================================
# 237. СОХРАНЕНИЕ СООБЩЕНИЯ ПОЛЬЗОВАТЕЛЯ В ПОДДЕРЖКУ
# ============================================================

async def process_support_message(
    update,
    context,
    message_text,
):
    """
    Завершает отправку обращения в поддержку.
    """

    user = update.effective_user

    if user is None:
        return False

    session = get_user_session(
        user.id
    )

    if session["mode"] != "support_message":
        return False

    message_text = clean_text(
        message_text,
        3000,
    ).strip()

    if len(message_text) < 5:

        await safe_reply(
            update,
            "Сообщение слишком короткое. Опиши вопрос подробнее.",
        )

        return True

    try:

        support_id = create_support_message(
            user.id,
            message_text,
        )

    except ValueError as error:

        await safe_reply(
            update,
            escape_html(str(error)),
        )

        return True

    clear_user_mode(
        user.id
    )

    delivered = await deliver_support_message_to_admins(
        context,
        support_id,
    )

    if delivered:

        await safe_reply(
            update,
            (
                f"✅ Обращение в поддержку <b>#{support_id}</b> отправлено.\n\n"
                "Администрация сможет ответить тебе через бота."
            ),
        )

    else:

        await safe_reply(
            update,
            (
                f"⚠️ Обращение <b>#{support_id}</b> сохранено, "
                "но уведомить администрацию не удалось.\n\n"
                "Попробуй позже или сообщи владельцу бота."
            ),
        )

    return True


# ============================================================
# 238. ПОЛУЧЕНИЕ ОБРАЩЕНИЯ ПОДДЕРЖКИ
# ============================================================

def get_support_message(support_id):
    return db_fetchone(
        """
        SELECT *
        FROM support_messages
        WHERE id = ?
        LIMIT 1
        """,
        (int(support_id),),
    )


# ============================================================
# 239. СПИСОК ОТКРЫТЫХ ОБРАЩЕНИЙ
# ============================================================

def get_open_support_messages(
    limit=20,
    offset=0,
):
    limit = max(
        1,
        min(int(limit), 50),
    )

    offset = max(
        0,
        int(offset),
    )

    return db_fetchall(
        """
        SELECT *
        FROM support_messages
        WHERE status = 'open'
        ORDER BY created ASC
        LIMIT ?
        OFFSET ?
        """,
        (
            limit,
            offset,
        ),
    )


# ============================================================
# 240. КОМАНДА СПИСКА ОБРАЩЕНИЙ ПОДДЕРЖКИ
# ============================================================

async def support_pending_command(
    update,
    context,
):
    """
    /support_pending
    """

    if not await admin_access_or_return(update):
        return

    rows = get_open_support_messages(
        limit=20,
    )

    if not rows:

        await safe_reply(
            update,
            "📭 Открытых обращений в поддержку нет.",
        )

        return

    lines = [
        "💬 <b>ОТКРЫТЫЕ ОБРАЩЕНИЯ</b>",
        "",
    ]

    keyboard_rows = []

    for item in rows:

        support_id = int(
            item["id"]
        )

        lines.append(
            f"• #{support_id} — "
            f"пользователь <code>{item['user_id']}</code>"
        )

        keyboard_rows.append(
            [
                button(
                    f"Открыть обращение #{support_id}",
                    f"support:open:{support_id}",
                )
            ]
        )

    keyboard_rows.append(
        [
            button(
                "⬅️ Админ-панель",
                "admin:panel",
            )
        ]
    )

    await safe_reply(
        update,
        "\n".join(lines),
        reply_markup=InlineKeyboardMarkup(
            keyboard_rows
        ),
    )


# ============================================================
# 241. ОТКРЫТИЕ ОБРАЩЕНИЯ ПОДДЕРЖКИ
# ============================================================

async def support_open_callback(
    update,
    context,
    support_id,
):
    query = update.callback_query
    admin = update.effective_user

    if (
        query is None
        or admin is None
        or not require_admin(admin.id)
    ):

        await deny_admin_access(update)
        return

    support = get_support_message(
        support_id
    )

    if support is None:

        await query.answer(
            "Обращение не найдено.",
            show_alert=True,
        )

        return

    status = (
        "Открыто"
        if support["status"] == "open"
        else "Закрыто"
    )

    text = (
        "💬 <b>ОБРАЩЕНИЕ В ПОДДЕРЖКУ</b>\n\n"
        f"Номер: <code>#{support_id}</code>\n"
        f"Пользователь: <code>{support['user_id']}</code>\n"
        f"Статус: <b>{status}</b>\n"
        f"Создано: {escape_html(support['created'])}\n\n"
        "<b>Текст:</b>\n"
        f"{escape_html(support['message'])}"
    )

    if support["admin_reply"]:

        text += (
            "\n\n<b>Последний ответ:</b>\n"
            f"{escape_html(support['admin_reply'])}"
        )

    buttons = []

    if support["status"] == "open":

        buttons.append(
            [
                button(
                    "✍️ Ответить",
                    f"support:reply:{support_id}",
                )
            ]
        )

        buttons.append(
            [
                button(
                    "✅ Закрыть",
                    f"support:close:{support_id}",
                )
            ]
        )

    buttons.append(
        [
            button(
                "⬅️ К списку",
                "support:list",
            )
        ]
    )

    await query.answer()

    await query.edit_message_text(
        text,
        parse_mode=ParseMode.HTML,
        reply_markup=InlineKeyboardMarkup(
            buttons
        ),
    )


# ============================================================
# 242. НАЧАЛО ОТВЕТА НА ОБРАЩЕНИЕ
# ============================================================

async def support_reply_callback(
    update,
    context,
    support_id,
):
    query = update.callback_query
    admin = update.effective_user

    if (
        query is None
        or admin is None
        or not require_admin(admin.id)
    ):

        await deny_admin_access(update)
        return

    support = get_support_message(
        support_id
    )

    if support is None:

        await query.answer(
            "Обращение не найдено.",
            show_alert=True,
        )

        return

    if support["status"] != "open":

        await query.answer(
            "Обращение уже закрыто.",
            show_alert=True,
        )

        return

    set_user_mode(
        admin.id,
        "support_admin_reply",
        {
            "support_id": int(support_id),
        },
    )

    await query.answer()

    await query.message.reply_text(
        (
            f"✍️ Напиши ответ на обращение #{support_id}.\n\n"
            "Ответ будет отправлен пользователю через бота."
        ),
        reply_markup=cancel_keyboard(),
    )


# ============================================================
# 243. СОХРАНЕНИЕ ОТВЕТА АДМИНИСТРАТОРА
# ============================================================

async def process_support_admin_reply(
    update,
    context,
    reply_text,
):
    admin = update.effective_user

    if admin is None or not require_admin(admin.id):
        return False

    session = get_user_session(
        admin.id
    )

    if session["mode"] != "support_admin_reply":
        return False

    support_id = session["data"].get(
        "support_id"
    )

    if not support_id:

        clear_user_mode(
            admin.id
        )

        await safe_reply(
            update,
            "Не удалось определить обращение.",
        )

        return True

    reply_text = clean_text(
        reply_text,
        3000,
    ).strip()

    if len(reply_text) < 2:

        await safe_reply(
            update,
            "Ответ слишком короткий. Напиши его подробнее.",
        )

        return True

    support = get_support_message(
        support_id
    )

    if support is None:

        clear_user_mode(
            admin.id
        )

        await safe_reply(
            update,
            "Обращение больше не существует.",
        )

        return True

    if support["status"] != "open":

        clear_user_mode(
            admin.id
        )

        await safe_reply(
            update,
            "Это обращение уже закрыто.",
        )

        return True

    db_execute(
        """
        UPDATE support_messages
        SET
            admin_id = ?,
            admin_reply = ?,
            replied_at = ?,
            updated = ?
        WHERE id = ?
          AND status = 'open'
        """,
        (
            admin.id,
            reply_text,
            utc_iso(),
            utc_iso(),
            int(support_id),
        ),
    )

    clear_user_mode(
        admin.id
    )

    user_message = (
        f"💬 <b>Ответ администрации на обращение #{support_id}</b>\n\n"
        f"{escape_html(reply_text)}"
    )

    delivered = await send_user_notification(
        context,
        int(support["user_id"]),
        user_message,
        notification_type="support_reply",
        force=True,
    )

    write_moderation_log(
        admin.id,
        "support_reply_sent",
        target_user_id=support["user_id"],
        details=f"Ответ на обращение поддержки #{support_id}",
    )

    if delivered:

        await safe_reply(
            update,
            f"✅ Ответ на обращение #{support_id} отправлен пользователю.",
        )

    else:

        await safe_reply(
            update,
            (
                "⚠️ Ответ сохранён, но Telegram не доставил сообщение пользователю.\n"
                "Возможно, пользователь заблокировал бота."
            ),
        )

    return True


# ============================================================
# 244. ЗАКРЫТИЕ ОБРАЩЕНИЯ ПОДДЕРЖКИ
# ============================================================

async def support_close_callback(
    update,
    context,
    support_id,
):
    query = update.callback_query
    admin = update.effective_user

    if (
        query is None
        or admin is None
        or not require_admin(admin.id)
    ):

        await deny_admin_access(update)
        return

    support = get_support_message(
        support_id
    )

    if support is None:

        await query.answer(
            "Обращение не найдено.",
            show_alert=True,
        )

        return

    if support["status"] == "closed":

        await query.answer(
            "Обращение уже закрыто.",
            show_alert=True,
        )

        return

    db_execute(
        """
        UPDATE support_messages
        SET
            status = 'closed',
            admin_id = ?,
            updated = ?
        WHERE id = ?
          AND status = 'open'
        """,
        (
            admin.id,
            utc_iso(),
            int(support_id),
        ),
    )

    write_moderation_log(
        admin.id,
        "support_closed",
        target_user_id=support["user_id"],
        details=f"Закрыто обращение поддержки #{support_id}",
    )

    await query.answer(
        "Обращение закрыто."
    )

    try:

        await query.edit_message_text(
            (
                f"✅ <b>Обращение #{support_id} закрыто.</b>\n\n"
                f"Пользователь: <code>{support['user_id']}</code>"
            ),
            parse_mode=ParseMode.HTML,
        )

    except TelegramError:
        pass


# ============================================================
# 245. ПОВТОРНОЕ ОТКРЫТИЕ ОБРАЩЕНИЯ
# ============================================================

async def support_reopen_command(
    update,
    context,
):
    """
    /support_reopen SUPPORT_ID
    """

    if not await admin_access_or_return(update):
        return

    if not context.args:

        await safe_reply(
            update,
            "Использование: <code>/support_reopen SUPPORT_ID</code>",
        )

        return

    try:

        support_id = int(
            context.args[0]
        )

    except ValueError:

        await safe_reply(
            update,
            "ID обращения должен быть числом.",
        )

        return

    support = get_support_message(
        support_id
    )

    if support is None:

        await safe_reply(
            update,
            "Обращение не найдено.",
        )

        return

    db_execute(
        """
        UPDATE support_messages
        SET
            status = 'open',
            updated = ?
        WHERE id = ?
        """,
        (
            utc_iso(),
            support_id,
        ),
    )

    write_moderation_log(
        update.effective_user.id,
        "support_reopened",
        target_user_id=support["user_id"],
        details=f"Повторно открыто обращение #{support_id}",
    )

    await safe_reply(
        update,
        f"✅ Обращение #{support_id} снова открыто.",
    )


# ============================================================
# 246. МАССОВАЯ РАССЫЛКА: ПОЛУЧЕНИЕ АУДИТОРИИ
# ============================================================

def get_broadcast_recipients(
    audience="all",
):
    """
    Подготавливает список пользователей для рассылки.

    all — все зарегистрированные пользователи.
    active — пользователи, которые не заблокированы.
    """

    if audience == "active":

        rows = db_fetchall(
            """
            SELECT user_id
            FROM users
            WHERE COALESCE(is_banned, 0) = 0
            ORDER BY user_id ASC
            """
        )

    else:

        rows = db_fetchall(
            """
            SELECT user_id
            FROM users
            ORDER BY user_id ASC
            """
        )

    result = []

    for row in rows:

        try:

            user_id = int(
                row["user_id"]
            )

        except (TypeError, ValueError):
            continue

        if user_id == OWNER_ID:
            continue

        if is_admin(user_id):
            continue

        result.append(
            user_id
        )

    return result


# ============================================================
# 247. СОЗДАНИЕ ЗАПИСИ РАССЫЛКИ
# ============================================================

def create_broadcast_record(
    admin_id,
    message,
    audience,
    total,
):
    inserted_id = db_insert(
        """
        INSERT INTO broadcast_history(
            admin_id,
            message,
            audience,
            total,
            delivered,
            failed,
            created
        )
        VALUES(?, ?, ?, ?, 0, 0, ?)
        """,
        (
            int(admin_id),
            clean_text(message, 3500),
            str(audience),
            int(total),
            utc_iso(),
        ),
    )

    return int(inserted_id)


# ============================================================
# 248. ОБНОВЛЕНИЕ РЕЗУЛЬТАТОВ РАССЫЛКИ
# ============================================================

def update_broadcast_record(
    broadcast_id,
    delivered,
    failed,
    finished=False,
):
    db_execute(
        """
        UPDATE broadcast_history
        SET
            delivered = ?,
            failed = ?,
            finished = ?
        WHERE id = ?
        """,
        (
            int(delivered),
            int(failed),
            utc_iso() if finished else None,
            int(broadcast_id),
        ),
    )


# ============================================================
# 249. КОМАНДА НАЧАЛА РАССЫЛКИ
# ============================================================

async def broadcast_command(
    update,
    context,
):
    """
    /broadcast текст

    Команда не запускает рассылку немедленно.
    Сначала создаёт черновик и просит подтверждение.
    """

    if not await admin_access_or_return(update):
        return

    if not context.args:

        await safe_reply(
            update,
            (
                "Использование:\n"
                "<code>/broadcast текст сообщения</code>\n\n"
                "Перед отправкой бот покажет предпросмотр "
                "и запросит подтверждение."
            ),
        )

        return

    message_text = clean_text(
        " ".join(context.args),
        3500,
    ).strip()

    if len(message_text) < 2:

        await safe_reply(
            update,
            "Текст рассылки слишком короткий.",
        )

        return

    recipients = get_broadcast_recipients(
        "active"
    )

    if not recipients:

        await safe_reply(
            update,
            "Нет пользователей для рассылки.",
        )

        return

    set_user_mode(
        update.effective_user.id,
        "broadcast_confirmation",
        {
            "message": message_text,
            "audience": "active",
            "total": len(recipients),
        },
    )

    preview = (
        "📢 <b>ПРЕДПРОСМОТР РАССЫЛКИ</b>\n\n"
        f"{escape_html(message_text)}\n\n"
        f"Получателей: <b>{len(recipients)}</b>\n\n"
        "Отправить это сообщение всем активным пользователям?"
    )

    keyboard = InlineKeyboardMarkup(
        [
            [
                button(
                    "✅ Подтвердить",
                    "broadcast:confirm",
                )
            ],
            [
                button(
                    "❌ Отменить",
                    "broadcast:cancel",
                )
            ],
        ]
    )

    await safe_reply(
        update,
        preview,
        reply_markup=keyboard,
    )


# ============================================================
# 250. ОТМЕНА РАССЫЛКИ
# ============================================================

async def broadcast_cancel_callback(
    update,
    context,
):
    query = update.callback_query
    admin = update.effective_user

    if (
        query is None
        or admin is None
        or not require_admin(admin.id)
    ):

        await deny_admin_access(update)
        return

    session = get_user_session(
        admin.id
    )

    if session["mode"] != "broadcast_confirmation":

        await query.answer(
            "Нет ожидающей рассылки.",
            show_alert=True,
        )

        return

    clear_user_mode(
        admin.id
    )

    await query.answer(
        "Рассылка отменена."
    )

    try:

        await query.edit_message_text(
            "❌ Рассылка отменена.",
        )

    except TelegramError:
        pass


# ============================================================
# 251. ПОДТВЕРЖДЕНИЕ И ВЫПОЛНЕНИЕ РАССЫЛКИ
# ============================================================

async def broadcast_confirm_callback(
    update,
    context,
):
    """
    Запускает рассылку после подтверждения администратора.
    """

    query = update.callback_query
    admin = update.effective_user

    if (
        query is None
        or admin is None
        or not require_admin(admin.id)
    ):

        await deny_admin_access(update)
        return

    session = get_user_session(
        admin.id
    )

    if session["mode"] != "broadcast_confirmation":

        await query.answer(
            "Нет ожидающей рассылки.",
            show_alert=True,
        )

        return

    data = session["data"]

    message_text = data.get(
        "message",
        "",
    )

    audience = data.get(
        "audience",
        "active",
    )

    clear_user_mode(
        admin.id
    )

    if not message_text:

        await query.answer(
            "Текст рассылки не найден.",
            show_alert=True,
        )

        return

    recipients = get_broadcast_recipients(
        audience
    )

    if not recipients:

        await query.answer(
            "Получателей нет.",
            show_alert=True,
        )

        return

    broadcast_id = create_broadcast_record(
        admin.id,
        message_text,
        audience,
        len(recipients),
    )

    await query.answer(
        "Рассылка запущена."
    )

    try:

        await query.edit_message_text(
            (
                f"📢 <b>РАССЫЛКА #{broadcast_id} ЗАПУЩЕНА</b>\n\n"
                f"Получателей: {len(recipients)}\n"
                "Результат появится после завершения."
            ),
            parse_mode=ParseMode.HTML,
        )

    except TelegramError:
        pass

    delivered = 0
    failed = 0

    safe_message = (
        "📢 <b>НОВОСТИ ТЕНЬ ФАСТОВА</b>\n\n"
        f"{escape_html(message_text)}"
    )

    for index, user_id in enumerate(recipients, start=1):

        try:

            await context.bot.send_message(
                chat_id=user_id,
                text=safe_message,
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=True,
            )

            delivered += 1

        except TelegramError as error:

            failed += 1

            log.warning(
                "Ошибка рассылки пользователю %s: %s",
                user_id,
                error,
            )

        if index % 20 == 0:

            update_broadcast_record(
                broadcast_id,
                delivered,
                failed,
                finished=False,
            )

        # Пауза снижает риск превышения ограничений Telegram.
        await asyncio.sleep(0.06)

    update_broadcast_record(
        broadcast_id,
        delivered,
        failed,
        finished=True,
    )

    write_moderation_log(
        admin.id,
        "broadcast_completed",
        details=(
            f"Рассылка #{broadcast_id}; "
            f"доставлено: {delivered}; ошибок: {failed}"
        ),
    )

    await safe_send(
        context,
        admin.id,
        (
            f"✅ <b>РАССЫЛКА #{broadcast_id} ЗАВЕРШЕНА</b>\n\n"
            f"Всего получателей: {len(recipients)}\n"
            f"Доставлено: {delivered}\n"
            f"Не доставлено: {failed}"
        ),
    )


# ============================================================
# 252. ИСТОРИЯ РАССЫЛОК
# ============================================================

async def broadcast_history_command(
    update,
    context,
):
    """
    /broadcast_history
    """

    if not await admin_access_or_return(update):
        return

    rows = db_fetchall(
        """
        SELECT *
        FROM broadcast_history
        ORDER BY id DESC
        LIMIT 20
        """
    )

    lines = [
        "📢 <b>ИСТОРИЯ РАССЫЛОК</b>",
        "",
    ]

    if not rows:

        lines.append(
            "Рассылок пока не было."
        )

    else:

        for row in rows:

            lines.append(
                f"#{row['id']} — "
                f"доставлено: {row['delivered']}, "
                f"ошибок: {row['failed']}\n"
                f"Получателей: {row['total']}\n"
                f"Дата: {escape_html(row['created'])}\n"
            )

    await safe_reply(
        update,
        "\n".join(lines),
    )


# ============================================================
# 253. ОТМЕНА ТЕКУЩЕГО РЕЖИМА РАССЫЛКИ ИЛИ ПОДДЕРЖКИ
# ============================================================

async def cancel_support_or_broadcast_mode(
    update,
    context,
):
    """
    Возвращает True, если режим был отменён.
    """

    user = update.effective_user

    if user is None:
        return False

    session = get_user_session(
        user.id
    )

    modes = {
        "support_message",
        "support_admin_reply",
        "broadcast_confirmation",
    }

    if session["mode"] not in modes:
        return False

    clear_user_mode(
        user.id
    )

    await safe_reply(
        update,
        "❌ Действие отменено.",
    )

    return True


# ============================================================
# 254. ОБРАБОТЧИК ТЕКСТА ПОДДЕРЖКИ И РАССЫЛКИ
# ============================================================

async def support_broadcast_text_handler(
    update,
    context,
):
    """
    Единая точка обработки текстовых режимов:
    - сообщение в поддержку;
    - ответ администратора;
    - поиск пользователя;
    - причины модерации;
    - подтверждение рассылки не обрабатывается текстом.
    """

    user = update.effective_user
    message = update.effective_message

    if user is None or message is None:
        return False

    text_value = (
        message.text
        or message.caption
        or ""
    )

    session = get_user_session(
        user.id
    )

    mode = session["mode"]

    if mode == "support_message":

        return await process_support_message(
            update,
            context,
            text_value,
        )

    if mode == "support_admin_reply":

        return await process_support_admin_reply(
            update,
            context,
            text_value,
        )

    if mode == "broadcast_confirmation":

        await safe_reply(
            update,
            (
                "Рассылка ожидает подтверждения кнопкой. "
                "Нажми «Подтвердить» или «Отменить»."
            ),
        )

        return True

    return False


# ============================================================
# 255. ОБРАБОТЧИК КНОПОК ПОДДЕРЖКИ
# ============================================================

async def support_callback_router(
    update,
    context,
):
    """
    Маршрутизирует:
    support:open:ID
    support:reply:ID
    support:close:ID
    support:list
    """

    query = update.callback_query
    admin = update.effective_user

    if query is None or admin is None:
        return

    data = query.data or ""

    if not data.startswith("support:"):
        return

    if not require_admin(admin.id):

        await deny_admin_access(update)
        return

    parts = data.split(":")

    if len(parts) == 2 and parts[1] == "list":

        await query.answer()

        rows = get_open_support_messages(
            limit=20,
        )

        if not rows:

            await query.edit_message_text(
                "📭 Открытых обращений нет.",
                reply_markup=InlineKeyboardMarkup(
                    [
                        [
                            button(
                                "⬅️ Админ-панель",
                                "admin:panel",
                            )
                        ]
                    ]
                ),
            )

            return

        lines = [
            "💬 <b>ОТКРЫТЫЕ ОБРАЩЕНИЯ</b>",
            "",
        ]

        keyboard_rows = []

        for item in rows:

            support_id = int(
                item["id"]
            )

            lines.append(
                f"• #{support_id} — "
                f"<code>{item['user_id']}</code>"
            )

            keyboard_rows.append(
                [
                    button(
                        f"Открыть #{support_id}",
                        f"support:open:{support_id}",
                    )
                ]
            )

        keyboard_rows.append(
            [
                button(
                    "⬅️ Админ-панель",
                    "admin:panel",
                )
            ]
        )

        await query.edit_message_text(
            "\n".join(lines),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(
                keyboard_rows
            ),
        )

        return

    if len(parts) != 3:

        await query.answer(
            "Некорректная команда.",
            show_alert=True,
        )

        return

    action = parts[1]

    try:

        support_id = int(parts[2])

    except ValueError:

        await query.answer(
            "Некорректный ID.",
            show_alert=True,
        )

        return

    if action == "open":

        await support_open_callback(
            update,
            context,
            support_id,
        )

    elif action == "reply":

        await support_reply_callback(
            update,
            context,
            support_id,
        )

    elif action == "close":

        await support_close_callback(
            update,
            context,
            support_id,
        )

    else:

        await query.answer(
            "Неизвестное действие.",
            show_alert=True,
        )


# ============================================================
# 256. ОБРАБОТЧИК КНОПОК РАССЫЛКИ
# ============================================================

async def broadcast_callback_router(
    update,
    context,
):
    """
    Маршрутизирует подтверждение и отмену рассылки.
    """

    query = update.callback_query
    admin = update.effective_user

    if query is None or admin is None:
        return

    data = query.data or ""

    if not data.startswith("broadcast:"):
        return

    if not require_admin(admin.id):

        await deny_admin_access(update)
        return

    if data == "broadcast:confirm":

        await broadcast_confirm_callback(
            update,
            context,
        )

    elif data == "broadcast:cancel":

        await broadcast_cancel_callback(
            update,
            context,
        )

    else:

        await query.answer(
            "Неизвестное действие.",
            show_alert=True,
        )


# ============================================================
# 257. РЕГИСТРАЦИЯ ОБРАБОТЧИКОВ УВЕДОМЛЕНИЙ
# ============================================================

def register_notification_handlers(application):
    """
    Подключает пользовательские уведомления.
    """

    application.add_handler(
        CommandHandler(
            "notifications",
            notifications_command,
        )
    )

    application.add_handler(
        CallbackQueryHandler(
            notifications_toggle_callback,
            pattern=r"^notifications:toggle$",
        )
    )

    application.add_handler(
        CallbackQueryHandler(
            notifications_settings_callback,
            pattern=r"^notifications:settings$",
        )
    )

    application.add_handler(
        CallbackQueryHandler(
            notifications_history_callback,
            pattern=r"^notifications:history$",
        )
    )


# ============================================================
# 258. РЕГИСТРАЦИЯ ОБРАБОТЧИКОВ ПОДДЕРЖКИ
# ============================================================

def register_support_handlers(application):
    """
    Подключает систему поддержки.
    """

    application.add_handler(
        CommandHandler(
            "support",
            support_command,
        )
    )

    application.add_handler(
        CommandHandler(
            "support_pending",
            support_pending_command,
        )
    )

    application.add_handler(
        CommandHandler(
            "support_reopen",
            support_reopen_command,
        )
    )

    application.add_handler(
        CallbackQueryHandler(
            support_callback_router,
            pattern=r"^support:",
        )
    )


# ============================================================
# 259. РЕГИСТРАЦИЯ ОБРАБОТЧИКОВ РАССЫЛКИ
# ============================================================

def register_broadcast_handlers(application):
    """
    Подключает рассылки.
    """

    application.add_handler(
        CommandHandler(
            "broadcast",
            broadcast_command,
        )
    )

    application.add_handler(
        CommandHandler(
            "broadcast_history",
            broadcast_history_command,
        )
    )

    application.add_handler(
        CallbackQueryHandler(
            broadcast_callback_router,
            pattern=r"^broadcast:",
        )
    )


# ============================================================
# 260. ОБЩАЯ РЕГИСТРАЦИЯ ЧАСТИ 7
# ============================================================

def register_communication_handlers(application):
    """
    Регистрирует уведомления, поддержку и рассылки.
    """

    register_notification_handlers(
        application
    )

    register_support_handlers(
        application
    )

    register_broadcast_handlers(
        application
    )


# ============================================================
# 261. КОНЕЦ ЧАСТИ 7
# ============================================================# ============================================================
# 262. МИГРАЦИЯ ПРОФИЛЕЙ И ДОСТИЖЕНИЙ
# ============================================================

def migrate_profile_schema():
    statements = [
        """
        CREATE TABLE IF NOT EXISTS user_profiles (
            user_id INTEGER PRIMARY KEY,
            display_name TEXT DEFAULT '',
            bio TEXT DEFAULT '',
            joined_at TEXT,
            experience INTEGER DEFAULT 0,
            level INTEGER DEFAULT 1,
            profile_public INTEGER DEFAULT 1,
            updated_at TEXT
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS achievements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT UNIQUE NOT NULL,
            title TEXT NOT NULL,
            description TEXT DEFAULT '',
            experience INTEGER DEFAULT 0
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS user_achievements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            achievement_code TEXT NOT NULL,
            earned_at TEXT,
            UNIQUE(user_id, achievement_code)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS user_activity (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            activity_type TEXT NOT NULL,
            activity_value INTEGER DEFAULT 1,
            created_at TEXT
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS daily_tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            task_date TEXT NOT NULL,
            task_code TEXT NOT NULL,
            progress INTEGER DEFAULT 0,
            completed INTEGER DEFAULT 0,
            UNIQUE(user_id, task_date, task_code)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS anonymous_votes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            item_type TEXT NOT NULL,
            item_id INTEGER NOT NULL,
            voter_id INTEGER NOT NULL,
            vote INTEGER NOT NULL,
            created_at TEXT,
            UNIQUE(item_type, item_id, voter_id)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS time_capsule_entries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            content TEXT NOT NULL,
            created_at TEXT,
            open_at TEXT NOT NULL,
            opened INTEGER DEFAULT 0
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS secret_box_entries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            content TEXT NOT NULL,
            created_at TEXT,
            published INTEGER DEFAULT 0
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS daily_quotes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            quote TEXT NOT NULL,
            quote_author TEXT DEFAULT '',
            active_date TEXT,
            added_by INTEGER
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS user_suggestions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            suggestion TEXT NOT NULL,
            status TEXT DEFAULT 'pending',
            created_at TEXT,
            reviewed_by INTEGER,
            reviewed_at TEXT
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS photo_battles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            first_file_id TEXT NOT NULL,
            second_file_id TEXT NOT NULL,
            first_votes INTEGER DEFAULT 0,
            second_votes INTEGER DEFAULT 0,
            status TEXT DEFAULT 'active',
            created_at TEXT,
            finished_at TEXT
        )
        """
    ]

    for statement in statements:
        db_execute(statement)

    default_achievements = [
        (
            "first_post",
            "Первый шаг",
            "Ты отправил первую публикацию.",
            10
        ),
        (
            "five_posts",
            "Активный участник",
            "Ты отправил пять публикаций.",
            25
        ),
        (
            "ten_posts",
            "Постоянный автор",
            "Ты отправил десять публикаций.",
            50
        ),
        (
            "first_comment",
            "Первый комментарий",
            "Ты впервые принял участие в обсуждении.",
            10
        ),
        (
            "old_member",
            "Старожил",
            "Ты давно с нами.",
            30
        ),
        (
            "helpful_member",
            "Полезный участник",
            "Ты помог сообществу.",
            25
        )
    ]

    for code, title, description, experience in default_achievements:
        db_execute(
            """
            INSERT OR IGNORE INTO achievements
            (code, title, description, experience)
            VALUES (?, ?, ?, ?)
            """,
            (code, title, description, experience)
        )


# ============================================================
# 263. ПРОФИЛЬ ПОЛЬЗОВАТЕЛЯ
# ============================================================

def ensure_user_profile(user_id):
    user_id = int(user_id)

    db_execute(
        """
        INSERT OR IGNORE INTO user_profiles
        (user_id, joined_at, updated_at)
        VALUES (?, ?, ?)
        """,
        (user_id, utc_iso(), utc_iso())
    )


def get_user_profile(user_id):
    ensure_user_profile(user_id)

    return db_fetchone(
        """
        SELECT *
        FROM user_profiles
        WHERE user_id = ?
        """,
        (int(user_id),)
    )


def update_profile_name(user_id, display_name):
    ensure_user_profile(user_id)

    display_name = clean_text(display_name, 60)

    db_execute(
        """
        UPDATE user_profiles
        SET display_name = ?, updated_at = ?
        WHERE user_id = ?
        """,
        (display_name, utc_iso(), int(user_id))
    )


def update_profile_bio(user_id, bio):
    ensure_user_profile(user_id)

    bio = clean_text(bio, 250)

    db_execute(
        """
        UPDATE user_profiles
        SET bio = ?, updated_at = ?
        WHERE user_id = ?
        """,
        (bio, utc_iso(), int(user_id))
    )


def set_profile_visibility(user_id, enabled):
    ensure_user_profile(user_id)

    db_execute(
        """
        UPDATE user_profiles
        SET profile_public = ?, updated_at = ?
        WHERE user_id = ?
        """,
        (1 if enabled else 0, utc_iso(), int(user_id))
    )


def get_profile_post_count(user_id):
    row = db_fetchone(
        """
        SELECT COUNT(*) AS total
        FROM requests
        WHERE user_id = ?
        """,
        (int(user_id),)
    )

    return int(row["total"] or 0) if row else 0


def get_profile_published_count(user_id):
    row = db_fetchone(
        """
        SELECT COUNT(*) AS total
        FROM requests
        WHERE user_id = ?
          AND status = 'published'
        """,
        (int(user_id),)
    )

    return int(row["total"] or 0) if row else 0


def get_profile_level(experience):
    experience = max(0, int(experience))

    level = 1
    remaining = experience
    required = 100

    while remaining >= required:
        remaining -= required
        level += 1
        required = 100 + (level - 1) * 25

    return level


def get_next_level_progress(experience):
    experience = max(0, int(experience))

    level = 1
    remaining = experience
    required = 100

    while remaining >= required:
        remaining -= required
        level += 1
        required = 100 + (level - 1) * 25

    return remaining, required, level


def add_profile_experience(user_id, amount, reason="activity"):
    amount = max(0, int(amount))

    if amount == 0:
        return False

    ensure_user_profile(user_id)

    profile = get_user_profile(user_id)
    old_level = int(profile["level"] or 1) if profile else 1

    db_execute(
        """
        UPDATE user_profiles
        SET experience = experience + ?,
            updated_at = ?
        WHERE user_id = ?
        """,
        (amount, utc_iso(), int(user_id))
    )

    profile = get_user_profile(user_id)
    experience = int(profile["experience"] or 0)
    new_level = get_profile_level(experience)

    db_execute(
        """
        UPDATE user_profiles
        SET level = ?
        WHERE user_id = ?
        """,
        (new_level, int(user_id))
    )

    db_execute(
        """
        INSERT INTO user_activity
        (user_id, activity_type, activity_value, created_at)
        VALUES (?, ?, ?, ?)
        """,
        (int(user_id), reason, amount, utc_iso())
    )

    return new_level > old_level


async def notify_level_up(context, user_id, new_level):
    try:
        await safe_send(
            context,
            user_id,
            (
                "🎉 <b>Новый уровень!</b>\n\n"
                f"Твой уровень в «Тени Фастова»: <b>{new_level}</b>.\n"
                "Продолжай участвовать в жизни сообщества!"
            )
        )
    except Exception:
        log.exception("Не удалось отправить уведомление о новом уровне")


# ============================================================
# 264. ДОСТИЖЕНИЯ
# ============================================================

def get_user_achievements(user_id):
    return db_fetchall(
        """
        SELECT
            a.code,
            a.title,
            a.description,
            a.experience,
            ua.earned_at
        FROM user_achievements ua
        JOIN achievements a
          ON a.code = ua.achievement_code
        WHERE ua.user_id = ?
        ORDER BY ua.earned_at DESC
        """,
        (int(user_id),)
    )


def has_achievement(user_id, code):
    row = db_fetchone(
        """
        SELECT id
        FROM user_achievements
        WHERE user_id = ?
          AND achievement_code = ?
        """,
        (int(user_id), str(code))
    )

    return row is not None


def award_achievement(user_id, code):
    achievement = db_fetchone(
        """
        SELECT *
        FROM achievements
        WHERE code = ?
        """,
        (str(code),)
    )

    if not achievement:
        return False

    if has_achievement(user_id, code):
        return False

    db_execute(
        """
        INSERT OR IGNORE INTO user_achievements
        (user_id, achievement_code, earned_at)
        VALUES (?, ?, ?)
        """,
        (int(user_id), str(code), utc_iso())
    )

    add_profile_experience(
        user_id,
        int(achievement["experience"] or 0),
        "achievement"
    )

    return True


async def check_user_achievements(context, user_id):
    post_count = get_profile_post_count(user_id)

    earned = []

    if post_count >= 1:
        if award_achievement(user_id, "first_post"):
            earned.append("Первый шаг")

    if post_count >= 5:
        if award_achievement(user_id, "five_posts"):
            earned.append("Активный участник")

    if post_count >= 10:
        if award_achievement(user_id, "ten_posts"):
            earned.append("Постоянный автор")

    for title in earned:
        try:
            await safe_send(
                context,
                user_id,
                f"🏅 Получено достижение: <b>{escape_html(title)}</b>"
            )
        except Exception:
            log.exception("Не удалось отправить достижение")


def format_achievements(user_id):
    achievements = get_user_achievements(user_id)

    if not achievements:
        return "Пока нет достижений. Отправь первую публикацию!"

    lines = ["🏅 <b>Твои достижения</b>\n"]

    for achievement in achievements:
        lines.append(
            f"• <b>{escape_html(achievement['title'])}</b>\n"
            f"  {escape_html(achievement['description'])}"
        )

    return "\n\n".join(lines)


# ============================================================
# 265. КОМАНДА ПРОФИЛЯ
# ============================================================

async def profile_command(update, context):
    user = update.effective_user

    if not user:
        return

    if not await register_and_check(update, context):
        return

    ensure_user_profile(user.id)

    profile = get_user_profile(user.id)

    if not profile:
        await safe_reply(update, "Не удалось загрузить профиль.")
        return

    experience = int(profile["experience"] or 0)
    current_progress, next_level, level = get_next_level_progress(
        experience
    )

    total_posts = get_profile_post_count(user.id)
    published_posts = get_profile_published_count(user.id)

    achievements = get_user_achievements(user.id)

    name = (
        profile["display_name"]
        or user.full_name
        or "Участник"
    )

    bio = profile["bio"] or "Описание пока не добавлено."

    visibility = (
        "Открыт"
        if int(profile["profile_public"] or 0)
        else "Скрыт"
    )

    text = (
        "👤 <b>ТВОЙ ПРОФИЛЬ</b>\n\n"
        f"Имя: {escape_html(name)}\n"
        f"Описание: {escape_html(bio)}\n"
        f"Уровень: <b>{level}</b>\n"
        f"Опыт: {experience} XP\n"
        f"Прогресс уровня: {current_progress}/{next_level}\n\n"
        f"Всего обращений: <b>{total_posts}</b>\n"
        f"Опубликовано: <b>{published_posts}</b>\n"
        f"Достижений: <b>{len(achievements)}</b>\n"
        f"Видимость профиля: <b>{visibility}</b>"
    )

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "🏅 Достижения",
                callback_data="profile_achievements"
            )
        ],
        [
            InlineKeyboardButton(
                "✏️ Изменить описание",
                callback_data="profile_edit_bio"
            )
        ],
        [
            InlineKeyboardButton(
                "👁 Видимость профиля",
                callback_data="profile_visibility"
            )
        ],
        [
            InlineKeyboardButton(
                "⬅️ В главное меню",
                callback_data="profile_main"
            )
        ]
    ])

    await safe_reply(
        update,
        text,
        reply_markup=keyboard
    )


async def profile_callback(update, context):
    query = update.callback_query

    if not query:
        return

    await query.answer()

    user_id = query.from_user.id
    data = query.data

    if data == "profile_achievements":
        await query.edit_message_text(
            format_achievements(user_id),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([
                [
                    InlineKeyboardButton(
                        "⬅️ Назад",
                        callback_data="profile_back"
                    )
                ]
            ])
        )
        return

    if data == "profile_edit_bio":
        set_user_mode(
            user_id,
            "profile_edit_bio"
        )

        await query.edit_message_text(
            "✏️ Отправь новое описание профиля.\n"
            "Максимум 250 символов.\n\n"
            "Для отмены напиши /cancel."
        )
        return

    if data == "profile_visibility":
        profile = get_user_profile(user_id)
        current = int(profile["profile_public"] or 0)

        set_profile_visibility(
            user_id,
            not bool(current)
        )

        new_status = "открыт" if not current else "скрыт"

        await query.edit_message_text(
            f"Видимость профиля изменена. Теперь профиль {new_status}."
        )
        return

    if data == "profile_back":
        profile = get_user_profile(user_id)

        await query.edit_message_text(
            (
                "👤 <b>Профиль</b>\n\n"
                f"Уровень: {profile['level']}\n"
                f"Опыт: {profile['experience']} XP"
            ),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([
                [
                    InlineKeyboardButton(
                        "🏅 Достижения",
                        callback_data="profile_achievements"
                    )
                ],
                [
                    InlineKeyboardButton(
                        "✏️ Изменить описание",
                        callback_data="profile_edit_bio"
                    )
                ],
                [
                    InlineKeyboardButton(
                        "👁 Видимость профиля",
                        callback_data="profile_visibility"
                    )
                ]
            ])
        )
        return

    if data == "profile_main":
        await query.edit_message_text(
            "Возвращайся в главное меню командой /start."
        )


# ============================================================
# 266. РЕЙТИНГ УЧАСТНИКОВ
# ============================================================

def get_user_rating(limit=10):
    limit = max(1, min(int(limit), 50))

    return db_fetchall(
        """
        SELECT
            p.user_id,
            p.display_name,
            p.level,
            p.experience,
            COUNT(DISTINCT a.id) AS achievements_count
        FROM user_profiles p
        LEFT JOIN user_achievements a
          ON a.user_id = p.user_id
        WHERE p.profile_public = 1
        GROUP BY p.user_id
        ORDER BY p.experience DESC, p.level DESC
        LIMIT ?
        """,
        (limit,)
    )


async def rating_command(update, context):
    if not await register_and_check(update, context):
        return

    users = get_user_rating(10)

    if not users:
        await safe_reply(
            update,
            "Пока рейтинг пуст. Стань одним из первых участников!"
        )
        return

    lines = ["🏆 <b>РЕЙТИНГ УЧАСТНИКОВ</b>\n"]

    for index, item in enumerate(users, start=1):
        name = item["display_name"] or f"Участник {index}"

        lines.append(
            f"{index}. <b>{escape_html(name)}</b>\n"
            f"   Уровень: {item['level']} · "
            f"Опыт: {item['experience']} XP"
        )

    lines.append(
        "\nРейтинг учитывает только открытые профили."
    )

    await safe_reply(
        update,
        "\n\n".join(lines)
    )


# ============================================================
# 267. ЕЖЕДНЕВНЫЕ ЗАДАНИЯ
# ============================================================

def get_today_date():
    return datetime.now(timezone.utc).date().isoformat()


def ensure_daily_tasks(user_id):
    today = get_today_date()

    tasks = [
        ("visit", "Зайти в бота", 1),
        ("send_post", "Отправить публикацию", 1),
        ("read_archive", "Открыть архив", 1)
    ]

    for code, title, target in tasks:
        db_execute(
            """
            INSERT OR IGNORE INTO daily_tasks
            (user_id, task_date, task_code, progress, completed)
            VALUES (?, ?, ?, 0, 0)
            """,
            (int(user_id), today, code)
        )


def get_daily_tasks(user_id):
    ensure_daily_tasks(user_id)

    return db_fetchall(
        """
        SELECT *
        FROM daily_tasks
        WHERE user_id = ?
          AND task_date = ?
        ORDER BY id
        """,
        (int(user_id), get_today_date())
    )


def update_daily_task(user_id, task_code, amount=1):
    ensure_daily_tasks(user_id)

    today = get_today_date()

    db_execute(
        """
        UPDATE daily_tasks
        SET progress = MIN(progress + ?, 1)
        WHERE user_id = ?
          AND task_date = ?
          AND task_code = ?
          AND completed = 0
        """,
        (
            int(amount),
            int(user_id),
            today,
            str(task_code)
        )
    )

    db_execute(
        """
        UPDATE daily_tasks
        SET completed = 1
        WHERE user_id = ?
          AND task_date = ?
          AND task_code = ?
          AND progress >= 1
          AND completed = 0
        """,
        (
            int(user_id),
            today,
            str(task_code)
        )
    )

    row = db_fetchone(
        """
        SELECT completed
        FROM daily_tasks
        WHERE user_id = ?
          AND task_date = ?
          AND task_code = ?
        """,
        (int(user_id), today, str(task_code))
    )

    if row and int(row["completed"] or 0):
        add_profile_experience(
            user_id,
            5,
            "daily_task"
        )


async def daily_tasks_command(update, context):
    if not await register_and_check(update, context):
        return

    tasks = get_daily_tasks(update.effective_user.id)

    lines = ["📋 <b>ЗАДАНИЯ НА СЕГОДНЯ</b>\n"]

    names = {
        "visit": "Зайти в бота",
        "send_post": "Отправить публикацию",
        "read_archive": "Открыть архив"
    }

    for task in tasks:
        status = (
            "✅ Выполнено"
            if int(task["completed"] or 0)
            else "⌛ Не выполнено"
        )

        lines.append(
            f"• {names.get(task['task_code'], task['task_code'])}\n"
            f"  {status}"
        )

    lines.append("\nЗа выполнение задания начисляется 5 XP.")

    await safe_reply(
        update,
        "\n\n".join(lines)
    )


# ============================================================
# 268. ТАЙНАЯ ЗАПИСКА — АНОНИМНЫЙ ЯЩИК
# ============================================================

def create_secret_box_entry(user_id, content):
    content = clean_text(content, 1500)

    if not content:
        return None

    inserted_id = db_insert(
        """
        INSERT INTO secret_box_entries
        (user_id, content, created_at, published)
        VALUES (?, ?, ?, 0)
        """,
        (int(user_id), content, utc_iso())
    )

    return inserted_id


async def secret_box_command(update, context):
    if not await register_and_check(update, context):
        return

    set_user_mode(
        update.effective_user.id,
        "secret_box"
    )

    await safe_reply(
        update,
        (
            "📦 <b>СЕКРЕТНЫЙ ЯЩИК</b>\n\n"
            "Напиши анонимную записку для сообщества.\n"
            "Перед публикацией она будет отправлена на модерацию.\n\n"
            "Не указывай чужие личные данные.\n"
            "Для отмены напиши /cancel."
        )
    )


async def process_secret_box_text(update, context):
    user = update.effective_user
    message = update.effective_message

    if not user or not message or not message.text:
        return False

    session = get_user_session(user.id)

    if not session or session.get("mode") != "secret_box":
        return False

    content = clean_text(message.text, 1500)

    if len(content) < 3:
        await safe_reply(update, "Записка слишком короткая.")
        return True

    entry_id = create_secret_box_entry(
        user.id,
        content
    )

    clear_user_mode(user.id)

    if not entry_id:
        await safe_reply(
            update,
            "Не удалось сохранить записку. Попробуй ещё раз."
        )
        return True

    await safe_reply(
        update,
        "✅ Записка отправлена на модерацию."
    )

    for admin_id in get_admin_ids():
        try:
            await safe_send(
                context,
                admin_id,
                (
                    "📦 <b>Новая записка в секретном ящике</b>\n\n"
                    f"Номер: <code>{entry_id}</code>\n"
                    f"ID отправителя: <code>{user.id}</code>\n\n"
                    f"{escape_html(content)}"
                )
            )
        except Exception:
            log.exception("Не удалось уведомить администратора")

    return True


# ============================================================
# 269. ПРЕДЛОЖЕНИЯ ДЛЯ РАЗВИТИЯ СООБЩЕСТВА
# ============================================================

def create_user_suggestion(user_id, content):
    content = clean_text(content, 2000)

    if not content:
        return None

    inserted_id = db_insert(
        """
        INSERT INTO user_suggestions
        (user_id, suggestion, status, created_at)
        VALUES (?, ?, 'pending', ?)
        """,
        (int(user_id), content, utc_iso())
    )

    return inserted_id


async def suggestion_command(update, context):
    if not await register_and_check(update, context):
        return

    set_user_mode(
        update.effective_user.id,
        "community_suggestion"
    )

    await safe_reply(
        update,
        (
            "💡 <b>ПРЕДЛОЖЕНИЕ ДЛЯ БОТА</b>\n\n"
            "Напиши, какую функцию или изменение ты хочешь увидеть.\n"
            "Предложение попадёт администрации.\n\n"
            "Для отмены напиши /cancel."
        )
    )


async def process_suggestion_text(update, context):
    user = update.effective_user
    message = update.effective_message

    if not user or not message or not message.text:
        return False

    session = get_user_session(user.id)

    if not session or session.get("mode") != "community_suggestion":
        return False

    content = clean_text(message.text, 2000)

    if len(content) < 5:
        await safe_reply(update, "Добавь немного больше подробностей.")
        return True

    suggestion_id = create_user_suggestion(
        user.id,
        content
    )

    clear_user_mode(user.id)

    await safe_reply(
        update,
        "✅ Спасибо! Предложение отправлено администрации."
    )

    for admin_id in get_admin_ids():
        try:
            await safe_send(
                context,
                admin_id,
                (
                    "💡 <b>Новое предложение</b>\n\n"
                    f"Номер: <code>{suggestion_id}</code>\n"
                    f"От пользователя: <code>{user.id}</code>\n\n"
                    f"{escape_html(content)}"
                )
            )
        except Exception:
            log.exception("Ошибка отправки предложения администратору")

    return True


# ============================================================
# 270. ТАЙМ-КАПСУЛА
# ============================================================

def create_time_capsule(user_id, content, open_at):
    content = clean_text(content, 2000)

    if not content:
        return None

    inserted_id = db_insert(
        """
        INSERT INTO time_capsule_entries
        (user_id, content, created_at, open_at, opened)
        VALUES (?, ?, ?, ?, 0)
        """,
        (
            int(user_id),
            content,
            utc_iso(),
            open_at
        )
    )

    return inserted_id


async def time_capsule_command(update, context):
    if not await register_and_check(update, context):
        return

    set_user_mode(
        update.effective_user.id,
        "time_capsule"
    )

    await safe_reply(
        update,
        (
            "⏳ <b>КАПСУЛА ВРЕМЕНИ</b>\n\n"
            "Напиши послание самому себе.\n"
            "Оно будет сохранено и станет доступно через 30 дней.\n\n"
            "Для отмены напиши /cancel."
        )
    )


async def process_time_capsule_text(update, context):
    user = update.effective_user
    message = update.effective_message

    if not user or not message or not message.text:
        return False

    session = get_user_session(user.id)

    if not session or session.get("mode") != "time_capsule":
        return False

    content = clean_text(message.text, 2000)

    if len(content) < 3:
        await safe_reply(update, "Послание слишком короткое.")
        return True

    open_at = (
        datetime.now(timezone.utc) + timedelta(days=30)
    ).isoformat()

    capsule_id = create_time_capsule(
        user.id,
        content,
        open_at
    )

    clear_user_mode(user.id)

    await safe_reply(
        update,
        (
            "✅ Капсула времени сохранена.\n\n"
            "Она станет доступна через 30 дней.\n"
            f"Номер капсулы: <code>{capsule_id}</code>"
        )
    )

    return True


async def open_time_capsules_job(context):
    now = datetime.now(timezone.utc).isoformat()

    capsules = db_fetchall(
        """
        SELECT *
        FROM time_capsule_entries
        WHERE opened = 0
          AND open_at <= ?
        LIMIT 100
        """,
        (now,)
    )

    for capsule in capsules:
        user_id = int(capsule["user_id"])

        try:
            await safe_send(
                context,
                user_id,
                (
                    "⏳ <b>Твоя капсула времени открыта!</b>\n\n"
                    f"{escape_html(capsule['content'])}"
                )
            )

            db_execute(
                """
                UPDATE time_capsule_entries
                SET opened = 1
                WHERE id = ?
                """,
                (int(capsule["id"]),)
            )
        except Exception:
            log.exception("Не удалось открыть капсулу времени")


# ============================================================
# 271. ЦИТАТА ДНЯ
# ============================================================

def get_quote_of_day():
    today = get_today_date()

    quote = db_fetchone(
        """
        SELECT *
        FROM daily_quotes
        WHERE active_date = ?
        ORDER BY id DESC
        LIMIT 1
        """,
        (today,)
    )

    if quote:
        return quote

    return db_fetchone(
        """
        SELECT *
        FROM daily_quotes
        ORDER BY RANDOM()
        LIMIT 1
        """
    )


async def quote_command(update, context):
    if not await register_and_check(update, context):
        return

    quote = get_quote_of_day()

    if not quote:
        await safe_reply(
            update,
            "Сегодня цитата ещё не добавлена."
        )
        return

    author = quote["quote_author"] or "Тень Фастова"

    await safe_reply(
        update,
        (
            "💬 <b>ЦИТАТА ДНЯ</b>\n\n"
            f"«{escape_html(quote['quote'])}»\n\n"
            f"— {escape_html(author)}"
        )
    )


async def add_quote_command(update, context):
    if not await require_admin(update, context):
        return

    if not context.args:
        await safe_reply(
            update,
            "Использование: /addquote текст цитаты"
        )
        return

    quote_text = clean_text(" ".join(context.args), 500)

    db_execute(
        """
        INSERT INTO daily_quotes
        (quote, quote_author, active_date, added_by)
        VALUES (?, ?, ?, ?)
        """,
        (
            quote_text,
            "Сообщество",
            get_today_date(),
            update.effective_user.id
        )
    )

    await safe_reply(update, "✅ Цитата добавлена.")


# ============================================================
# 272. АНОНИМНОЕ ГОЛОСОВАНИЕ
# ============================================================

def save_anonymous_vote(item_type, item_id, voter_id, vote):
    item_type = clean_text(item_type, 30)

    db_execute(
        """
        INSERT INTO anonymous_votes
        (item_type, item_id, voter_id, vote, created_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(item_type, item_id, voter_id)
        DO UPDATE SET
            vote = excluded.vote,
            created_at = excluded.created_at
        """,
        (
            item_type,
            int(item_id),
            int(voter_id),
            int(vote),
            utc_iso()
        )
    )


def get_anonymous_vote_counts(item_type, item_id):
    rows = db_fetchall(
        """
        SELECT vote, COUNT(*) AS total
        FROM anonymous_votes
        WHERE item_type = ?
          AND item_id = ?
        GROUP BY vote
        """,
        (str(item_type), int(item_id))
    )

    result = {-1: 0, 1: 0}

    for row in rows:
        result[int(row["vote"])] = int(row["total"])

    return result


async def anonymous_vote_callback(update, context):
    query = update.callback_query

    if not query:
        return

    data = query.data.split(":")

    if len(data) != 3:
        await query.answer("Некорректное голосование.", show_alert=True)
        return

    _, item_id, vote = data

    try:
        item_id = int(item_id)
        vote = int(vote)
    except ValueError:
        await query.answer("Некорректные данные.", show_alert=True)
        return

    if vote not in (-1, 1):
        await query.answer("Недопустимый вариант.", show_alert=True)
        return

    save_anonymous_vote(
        "publication",
        item_id,
        query.from_user.id,
        vote
    )

    counts = get_anonymous_vote_counts(
        "publication",
        item_id
    )

    await query.answer(
        f"Голос учтён. За: {counts[1]}, против: {counts[-1]}."
    )


# ============================================================
# 273. АДМИН-ПАНЕЛЬ ПРЕДЛОЖЕНИЙ
# ============================================================

def get_pending_suggestions(limit=30):
    return db_fetchall(
        """
        SELECT *
        FROM user_suggestions
        WHERE status = 'pending'
        ORDER BY created_at ASC
        LIMIT ?
        """,
        (int(limit),)
    )


async def suggestions_admin_command(update, context):
    if not await require_admin(update, context):
        return

    suggestions = get_pending_suggestions()

    if not suggestions:
        await safe_reply(update, "Новых предложений нет.")
        return

    for item in suggestions:
        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton(
                    "✅ Принять",
                    callback_data=f"suggestion_accept:{item['id']}"
                ),
                InlineKeyboardButton(
                    "❌ Отклонить",
                    callback_data=f"suggestion_reject:{item['id']}"
                )
            ]
        ])

        await safe_send(
            context,
            update.effective_chat.id,
            (
                f"💡 <b>Предложение №{item['id']}</b>\n"
                f"От пользователя: <code>{item['user_id']}</code>\n\n"
                f"{escape_html(item['suggestion'])}"
            ),
            reply_markup=keyboard
        )


async def suggestion_admin_callback(update, context):
    query = update.callback_query

    if not query:
        return

    if not is_admin(query.from_user.id):
        await query.answer(
            "Недостаточно прав.",
            show_alert=True
        )
        return

    try:
        action, suggestion_id = query.data.split(":")
        suggestion_id = int(suggestion_id)
    except (ValueError, TypeError):
        await query.answer("Некорректная команда.")
        return

    status = (
        "accepted"
        if action == "suggestion_accept"
        else "rejected"
    )

    db_execute(
        """
        UPDATE user_suggestions
        SET status = ?,
            reviewed_by = ?,
            reviewed_at = ?
        WHERE id = ?
          AND status = 'pending'
        """,
        (
            status,
            query.from_user.id,
            utc_iso(),
            suggestion_id
        )
    )

    await query.answer("Решение сохранено.")

    try:
        await query.edit_message_reply_markup(
            reply_markup=None
        )
    except Exception:
        pass


# ============================================================
# 274. СТАТИСТИКА ПРОФИЛЯ ДЛЯ АДМИНИСТРАТОРА
# ============================================================

async def user_profile_admin_command(update, context):
    if not await require_admin(update, context):
        return

    if not context.args:
        await safe_reply(
            update,
            "Использование: /userprofile ID"
        )
        return

    try:
        user_id = int(context.args[0])
    except ValueError:
        await safe_reply(update, "ID должен быть числом.")
        return

    profile = get_user_profile(user_id)

    if not profile:
        await safe_reply(update, "Профиль не найден.")
        return

    achievements = get_user_achievements(user_id)

    text = (
        "👤 <b>ПРОФИЛЬ ПОЛЬЗОВАТЕЛЯ</b>\n\n"
        f"ID: <code>{user_id}</code>\n"
        f"Имя профиля: {escape_html(profile['display_name'] or 'Не задано')}\n"
        f"Уровень: {profile['level']}\n"
        f"Опыт: {profile['experience']} XP\n"
        f"Достижения: {len(achievements)}\n"
        f"Публикации: {get_profile_post_count(user_id)}\n"
        f"Опубликовано: {get_profile_published_count(user_id)}"
    )

    await safe_reply(update, text)


# ============================================================
# 275. ОБРАБОТЧИКИ ТЕКСТОВЫХ РЕЖИМОВ ЧАСТИ 8
# ============================================================

async def profile_and_extra_text_handler(update, context):
    user = update.effective_user
    message = update.effective_message

    if not user or not message or not message.text:
        return False

    session = get_user_session(user.id)

    if not session:
        return False

    mode = session.get("mode")

    if mode == "profile_edit_bio":
        bio = clean_text(message.text, 250)

        if len(bio) > 250:
            await safe_reply(
                update,
                "Описание слишком длинное. Максимум 250 символов."
            )
            return True

        update_profile_bio(user.id, bio)
        clear_user_mode(user.id)

        await safe_reply(
            update,
            "✅ Описание профиля обновлено."
        )
        return True

    if mode == "secret_box":
        return await process_secret_box_text(update, context)

    if mode == "community_suggestion":
        return await process_suggestion_text(update, context)

    if mode == "time_capsule":
        return await process_time_capsule_text(update, context)

    return False


# ============================================================
# 276. КОМАНДЫ ДОПОЛНИТЕЛЬНЫХ ФУНКЦИЙ
# ============================================================

async def achievements_command(update, context):
    if not await register_and_check(update, context):
        return

    await safe_reply(
        update,
        format_achievements(update.effective_user.id)
    )


async def secret_room_command(update, context):
    if not await register_and_check(update, context):
        return

    await safe_reply(
        update,
        (
            "🔐 <b>СЕКРЕТНАЯ КОМНАТА</b>\n\n"
            "Здесь собраны дополнительные анонимные функции.\n\n"
            "📦 /secretbox — секретный ящик\n"
            "⏳ /capsule — капсула времени\n"
            "💡 /suggest — предложение для бота\n"
            "💬 /quote — цитата дня\n"
            "📋 /tasks — задания на сегодня\n"
            "🏅 /achievements — достижения"
        )
    )


async def capsule_command(update, context):
    await time_capsule_command(update, context)


async def tasks_command(update, context):
    await daily_tasks_command(update, context)


async def suggest_command(update, context):
    await suggestion_command(update, context)


# ============================================================
# 277. ЕЖЕДНЕВНОЕ ОБНОВЛЕНИЕ АКТИВНОСТИ
# ============================================================

async def register_daily_activity(update, context):
    user = update.effective_user

    if not user:
        return

    ensure_user_profile(user.id)

    update_daily_task(
        user.id,
        "visit"
    )


async def award_post_activity(context, user_id):
    leveled_up = add_profile_experience(
        user_id,
        5,
        "publication"
    )

    update_daily_task(
        user_id,
        "send_post"
    )

    await check_user_achievements(
        context,
        user_id
    )

    if leveled_up:
        profile = get_user_profile(user_id)
        await notify_level_up(
            context,
            user_id,
            int(profile["level"])
        )


# ============================================================
# 278. РЕГИСТРАЦИЯ ОБРАБОТЧИКОВ ЧАСТИ 8
# ============================================================

def register_profile_handlers(application):
    application.add_handler(
        CommandHandler("profile", profile_command)
    )

    application.add_handler(
        CommandHandler("rating", rating_command)
    )

    application.add_handler(
        CommandHandler("achievements", achievements_command)
    )

    application.add_handler(
        CommandHandler("tasks", daily_tasks_command)
    )

    application.add_handler(
        CommandHandler("secretroom", secret_room_command)
    )

    application.add_handler(
        CommandHandler("secretbox", secret_box_command)
    )

    application.add_handler(
        CommandHandler("capsule", time_capsule_command)
    )

    application.add_handler(
        CommandHandler("quote", quote_command)
    )

    application.add_handler(
        CommandHandler("suggest", suggestion_command)
    )

    application.add_handler(
        CommandHandler("addquote", add_quote_command)
    )

    application.add_handler(
        CommandHandler("suggestions", suggestions_admin_command)
    )

    application.add_handler(
        CommandHandler("userprofile", user_profile_admin_command)
    )

    application.add_handler(
        CallbackQueryHandler(
            profile_callback,
            pattern=r"^profile_"
        )
    )

    application.add_handler(
        CallbackQueryHandler(
            anonymous_vote_callback,
            pattern=r"^anonymous_vote:"
        )
    )

    application.add_handler(
        CallbackQueryHandler(
            suggestion_admin_callback,
            pattern=r"^suggestion_(accept|reject):"
        )
    )


# ============================================================
# 279. ИНИЦИАЛИЗАЦИЯ ВСЕХ НОВЫХ ТАБЛИЦ
# ============================================================

def initialize_version_3_database():
    migrate_profile_schema()
    migrate_support_schema()
    migrate_moderation_schema()


# ============================================================
# 280. ОБЩИЙ ТЕКСТОВЫЙ ДИСПЕТЧЕР
# ============================================================

async def process_all_special_text_modes(update, context):
    """
    Вызывать из основного текстового обработчика до обычной
    обработки сообщений пользователя.

    Возвращает True, если сообщение уже обработано.
    """

    # Сначала режимы поддержки, ответов администраторов и рассылки.
    if await support_broadcast_text_handler(update, context):
        return True

    # Затем режимы профиля и дополнительных функций.
    if await profile_and_extra_text_handler(update, context):
        return True

    return False


# ============================================================
# 281. БЕЗОПАСНАЯ ПРОВЕРКА АДМИНСКОГО ЧАТА
# ============================================================

def is_private_user_chat(update):
    chat = update.effective_chat

    if not chat:
        return False

    return chat.type == "private"


def can_show_user_interface(update):
    """
    Пользовательские меню показываются только в личном чате.
    В группах администраторов и публичном канале меню не появляются.
    """

    if not is_private_user_chat(update):
        return False

    user = update.effective_user

    if not user:
        return False

    return not is_admin_chat(update)


# ============================================================
# 282. ДОПОЛНИТЕЛЬНЫЕ КОМАНДЫ ВЛАДЕЛЬЦА
# ============================================================

async def owner_profile_stats_command(update, context):
    if not await require_owner(update, context):
        return

    total_profiles = db_fetchone(
        "SELECT COUNT(*) AS total FROM user_profiles"
    )

    total_experience = db_fetchone(
        "SELECT COALESCE(SUM(experience), 0) AS total "
        "FROM user_profiles"
    )

    total_achievements = db_fetchone(
        "SELECT COUNT(*) AS total FROM user_achievements"
    )

    await safe_reply(
        update,
        (
            "📊 <b>СТАТИСТИКА ПРОФИЛЕЙ</b>\n\n"
            f"Профилей: {total_profiles['total'] if total_profiles else 0}\n"
            f"Суммарный опыт: {total_experience['total'] if total_experience else 0} XP\n"
            f"Получено достижений: {total_achievements['total'] if total_achievements else 0}"
        )
    )


async def owner_add_experience_command(update, context):
    if not await require_owner(update, context):
        return

    if len(context.args) < 2:
        await safe_reply(
            update,
            "Использование: /addxp ID количество"
        )
        return

    try:
        user_id = int(context.args[0])
        amount = int(context.args[1])
    except ValueError:
        await safe_reply(
            update,
            "ID и количество опыта должны быть числами."
        )
        return

    if amount < 1 or amount > 10000:
        await safe_reply(
            update,
            "Можно начислить от 1 до 10000 XP."
        )
        return

    leveled_up = add_profile_experience(
        user_id,
        amount,
        "owner_bonus"
    )

    profile = get_user_profile(user_id)

    await safe_reply(
        update,
        (
            "✅ Опыт начислен.\n"
            f"Пользователь: <code>{user_id}</code>\n"
            f"Начислено: <b>{amount} XP</b>\n"
            f"Текущий уровень: <b>{profile['level']}</b>"
        )
    )

    if leveled_up:
        await notify_level_up(
            context,
            user_id,
            int(profile["level"])
        )


def register_profile_owner_commands(application):
    application.add_handler(
        CommandHandler(
            "profilestats",
            owner_profile_stats_command
        )
    )

    application.add_handler(
        CommandHandler(
            "addxp",
            owner_add_experience_command
        )
    )


# ============================================================
# 283. ПЕРИОДИЧЕСКИЕ ЗАДАЧИ
# ============================================================

def register_version_3_jobs(application):
    job_queue = application.job_queue

    if job_queue is None:
        log.warning(
            "JobQueue недоступен. Проверь установку "
            "python-telegram-bot[job-queue]."
        )
        return

    job_queue.run_repeating(
        open_time_capsules_job,
        interval=3600,
        first=30,
        name="open_time_capsules"
    )


# ============================================================
# 284. РЕГИСТРАЦИЯ НОВЫХ ФУНКЦИЙ
# ============================================================

def register_version_3_features(application):
    register_profile_handlers(application)
    register_profile_owner_commands(application)
    register_communication_handlers(application)
    register_daily_tasks_handlers_if_available(application)


def register_daily_tasks_handlers_if_available(application):
    """
    Оставлено отдельной функцией, чтобы регистрацию заданий
    можно было расширять без дублирования обработчиков.
    """
    return


# ============================================================
# 285. ПРОВЕРКА КРИТИЧЕСКИХ НАСТРОЕК
# ============================================================

def validate_bot_configuration():
    errors = []
    if not TOKEN or TOKEN == "ВСТАВЬ_НОВЫЙ_ТОКЕН_СЮДА":
        errors.append("Не указан действующий токен Telegram в TOKEN.")
    if not isinstance(OWNER_ID, int) or OWNER_ID <= 0:
        errors.append("OWNER_ID должен быть положительным целым числом.")
    if not DEFAULT_CHANNEL:
        errors.append("Не указан DEFAULT_CHANNEL.")
    if not DB_FILE:
        errors.append("Не указан путь к базе данных DB_FILE.")
    if errors:
        for error in errors:
            log.error(error)
        return False
    return True


# ============================================================
# 286. ПОДГОТОВКА БАЗЫ ПЕРЕД ЗАПУСКОМ
# ============================================================

async def post_init_version_3(application):
    try:
        initialize_version_3_database()
        register_version_3_jobs(application)

        log.info(
            "Дополнительные таблицы и фоновые задачи подготовлены."
        )

    except Exception:
        log.exception(
            "Ошибка инициализации дополнительных функций."
        )
        raise


# ============================================================
# 287. ФИНАЛЬНЫЙ СПИСОК НОВЫХ КОМАНД
# ============================================================

VERSION_3_NEW_COMMANDS = """
ПОЛЬЗОВАТЕЛЯМ:

/profile — мой профиль
/rating — рейтинг участников
/achievements — достижения
/tasks — задания на сегодня
/secretroom — секретная комната
/secretbox — секретный ящик
/capsule — капсула времени
/quote — цитата дня
/suggest — предложение для бота

АДМИНИСТРАТОРАМ:

/suggestions — предложения на рассмотрении
/userprofile ID — профиль пользователя

ВЛАДЕЛЬЦУ:

/profilestats — статистика профилей
/addxp ID количество — начислить опыт
/addquote текст — добавить цитату
""".strip()


# ============================================================
# 288. ЗАВЕРШЕНИЕ ЧАСТИ 8
# ============================================================

log.info(
    "Разделы профилей, достижений и дополнительных функций загружены."
)# ============================================================
# 289. ФИНАЛЬНЫЙ ДИСПЕТЧЕР ТЕКСТОВЫХ СООБЩЕНИЙ
# ============================================================

async def final_text_dispatch(update, context):
    """
    Единая точка обработки обычного текста.

    Важное правило:
    пользовательский интерфейс работает только в личной переписке.
    Администраторский чат не должен превращать обычные сообщения
    администраторов в пользовательское меню.

    В админском чате разрешаются только специальные режимы,
    которые действительно нужны администрации: причины модерации,
    поиск пользователя, ответы поддержки и подтверждение рассылки.
    Обычный текст администратора просто игнорируется.
    """

    if await process_v4_text_modes(update, context):
        return

    user = update.effective_user
    message = update.effective_message

    if user is None or message is None:
        return

    # НИКОГДА не запускаем обычное пользовательское меню в
    # настроенном админском чате.
    if is_admin_chat(update):
        if not require_admin(user.id):
            return

        # Сначала обслуживаем только реальные административные
        # текстовые режимы.
        if await admin_moderation_text_handler(
            update,
            context,
        ):
            return

        if await admin_security_text_handler(
            update,
            context,
        ):
            return

        if await support_broadcast_text_handler(
            update,
            context,
        ):
            return

        return

    # В группах и каналах пользовательское меню тоже не показываем.
    chat = update.effective_chat
    if chat is not None and chat.type != "private":
        return

    allowed, reason = can_access_bot(user.id)
    if not allowed:
        await safe_reply(update, get_access_error(reason))
        return

    # Сначала обрабатываем специальные режимы.
    if await process_all_special_text_modes(update, context):
        return

    # Затем обычные пользовательские режимы.
    await dispatch_user_text(update, context)


# ============================================================
# 290. ФИНАЛЬНЫЙ ДИСПЕТЧЕР МЕДИА
# ============================================================

async def final_media_dispatch(update, context):
    user = update.effective_user
    message = update.effective_message

    if user is None or message is None:
        return

    # В админском чате медиа не должно запускать пользовательское меню.
    if is_admin_chat(update):
        return

    # В группах и каналах пользовательский интерфейс не показываем.
    chat = update.effective_chat
    if chat is not None and chat.type != "private":
        return

    allowed, reason = can_access_bot(user.id)
    if not allowed:
        await safe_reply(update, get_access_error(reason))
        return

    await dispatch_user_media(update, context)


# ============================================================
# 291. ОБРАБОТКА НЕИЗВЕСТНЫХ СООБЩЕНИЙ
# ============================================================

async def final_unknown_dispatch(update, context):
    if not update.effective_user:
        return

    if not update.effective_message:
        return

    if not can_show_user_interface(update):
        return

    await safe_reply(
        update,
        "Не понял сообщение. Используй меню или команду /help."
    )


# ============================================================
# 292. ОБЩАЯ ПРОВЕРКА ДОСТУПА
# ============================================================

async def final_access_guard(update, context):
    user = update.effective_user

    if not user:
        return False

    allowed, reason = can_access_bot(user.id)
    if not allowed:
        await safe_reply(update, get_access_error(reason))
        return False

    return True


# ============================================================
# 293. ГЛОБАЛЬНЫЙ ОБРАБОТЧИК ОШИБОК
# ============================================================

async def final_error_handler(update, context):
    error = context.error

    log.error(
        "Ошибка при обработке обновления: %s",
        error,
        exc_info=(
            type(error),
            error,
            error.__traceback__
        ) if error else None
    )

    if update and update.callback_query:
        # Если callback-обработчик упал до query.answer(), Telegram
        # иначе продолжает показывать индикатор загрузки. Повторный
        # answer безопасно игнорируем: запрос мог быть подтверждён ранее.
        try:
            await update.callback_query.answer(
                "Не удалось выполнить действие. Попробуй ещё раз.",
                show_alert=True,
            )
        except Exception:
            pass

    # Для callback достаточно alert: отдельное сообщение в чат
    # создавало дубли и могло выглядеть как «бот пишет сам себе».
    if update and update.callback_query:
        return

    if update and update.effective_message:
        try:
            await update.effective_message.reply_text(
                "Произошла внутренняя ошибка. "
                "Попробуй выполнить действие ещё раз."
            )
        except Exception:
            pass


# ============================================================
# 294. ПРОВЕРКА ПОДКЛЮЧЕНИЯ БАЗЫ
# ============================================================

def verify_database_connection():
    try:
        db_execute("SELECT 1")
        return True

    except Exception:
        log.exception("Ошибка подключения к базе данных")
        return False


# ============================================================
# 295. ПОДГОТОВКА БАЗЫ ДАННЫХ
# ============================================================


def repair_legacy_schema_compatibility():
    """Согласует старые id и новые user_id/created без удаления данных."""
    with db_transaction() as connection:
        # users: ранняя версия использовала id, новые разделы читают user_id.
        ensure_column(connection, "users", "user_id", "INTEGER")
        connection.execute("UPDATE users SET user_id = id WHERE user_id IS NULL")
        connection.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_user_id ON users(user_id)"
        )

        # admins: совместимость обеих схем администраторов.
        ensure_column(connection, "admins", "user_id", "INTEGER")
        ensure_column(connection, "admins", "created", "TEXT")
        ensure_column(connection, "admins", "added_at", "TEXT")
        connection.execute(
            "UPDATE admins SET user_id = id WHERE user_id IS NULL AND id IS NOT NULL"
        )
        connection.execute(
            "UPDATE admins SET added_at = COALESCE(added_at, created, ?)"
            " WHERE added_at IS NULL",
            (utc_iso(),),
        )
        connection.execute(
            "UPDATE admins SET created = COALESCE(created, added_at, ?)",
            (utc_iso(),),
        )
        connection.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_admins_user_id ON admins(user_id)"
        )

        # restrictions: ранняя таблица использовала user_id как PK,
        # поздняя логика обращается к id. Добавляем совместимый идентификатор.
        ensure_column(connection, "restrictions", "id", "INTEGER")
        connection.execute(
            "UPDATE restrictions SET id = rowid WHERE id IS NULL"
        )
        connection.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_restrictions_id ON restrictions(id)"
        )

        # Поля, используемые поздними командами безопасности.
        ensure_column(connection, "restrictions", "restriction_type", "TEXT DEFAULT 'submission'")
        ensure_column(connection, "restrictions", "removed_at", "TEXT")
        ensure_column(connection, "restrictions", "removed_by", "INTEGER")



def migrate_update_v4_schema():
    """Новые функции сообщества и совместимость старой БД."""
    db_execute("""
        CREATE TABLE IF NOT EXISTS publication_comments(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            request_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            parent_id INTEGER,
            content TEXT NOT NULL,
            created TEXT NOT NULL,
            status TEXT DEFAULT 'published'
        )
    """)
    db_execute("""
        CREATE TABLE IF NOT EXISTS publication_reports(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            request_id INTEGER NOT NULL,
            reporter_id INTEGER NOT NULL,
            reason TEXT NOT NULL,
            created TEXT NOT NULL,
            status TEXT DEFAULT 'pending',
            moderator_id INTEGER,
            moderated_at TEXT,
            UNIQUE(request_id, reporter_id)
        )
    """)
    db_execute("""
        CREATE TABLE IF NOT EXISTS community_polls(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            question TEXT NOT NULL,
            options TEXT NOT NULL,
            created_by INTEGER NOT NULL,
            created TEXT NOT NULL,
            status TEXT DEFAULT 'active'
        )
    """)
    db_execute("""
        CREATE TABLE IF NOT EXISTS community_poll_votes(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            poll_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            option_index INTEGER NOT NULL,
            created TEXT NOT NULL,
            UNIQUE(poll_id, user_id)
        )
    """)
    db_execute("CREATE INDEX IF NOT EXISTS idx_pub_comments_request ON publication_comments(request_id, created)")
    db_execute("CREATE INDEX IF NOT EXISTS idx_pub_reports_status ON publication_reports(status, created)")
    db_execute("CREATE INDEX IF NOT EXISTS idx_polls_status ON community_polls(status, created)")
    with db_connection() as connection:
        ensure_column(connection, "requests", "edit_version", "INTEGER DEFAULT 0")
        ensure_column(connection, "requests", "scheduled_at", "TEXT")
        ensure_column(connection, "requests", "deleted_at", "TEXT")
        ensure_column(connection, "requests", "deleted_by", "INTEGER")

def final_database_initialization():
    """
    Все миграции выполняются после создания базовых таблиц.
    """

    init_db()
    migrate_update_v4_schema()

    migrate_moderation_schema()
    migrate_security_schema()
    migrate_support_schema()
    migrate_profile_schema()
    repair_legacy_schema_compatibility()

    if not verify_database_connection():
        raise RuntimeError(
            "Не удалось проверить подключение к SQLite."
        )

    log.info("База данных успешно подготовлена.")


# ============================================================
# 296. РЕГИСТРАЦИЯ ПОЛЬЗОВАТЕЛЬСКИХ КОМАНД
# ============================================================


# ============================================================
# 304. НОВЫЕ ФУНКЦИИ СООБЩЕСТВА И РАСШИРЕННАЯ МОДЕРАЦИЯ
# ============================================================

async def community_comment_start(update, context, request_id):
    user = update.effective_user
    if not user:
        return
    request = get_request(request_id)
    if not request or request["status"] != "published":
        await update.callback_query.answer("Publication is unavailable.", show_alert=True)
        return
    set_user_mode(user.id, "community_comment", {"request_id": int(request_id)})
    await update.callback_query.answer()
    await safe_reply(update, ui(user.id, "comment_prompt"), reply_markup=cancel_keyboard())

async def process_community_comment(update, context):
    user = update.effective_user
    message = update.effective_message
    if not user or not message or not message.text:
        return False
    session = get_user_session(user.id)
    if session.get("mode") != "community_comment":
        return False
    content = clean_text(message.text, 1500)
    request_id = int(session["data"].get("request_id", 0))
    request = get_request(request_id)
    if not request or request["status"] != "published" or len(content) < 2:
        await safe_reply(update, ui(user.id, "comment_added") if len(content) >= 2 else "Comment is too short.")
        return True
    db_insert(
        "INSERT INTO publication_comments(request_id,user_id,content,created,status) VALUES(?,?,?,?, 'published')",
        (request_id, user.id, content, utc_iso())
    )
    clear_user_mode(user.id)
    await safe_reply(update, ui(user.id, "comment_added"), reply_markup=back_keyboard())
    return True

async def show_public_comments(update, context, request_id):
    user = update.effective_user
    query = update.callback_query
    if not user or not query:
        return
    rows = db_fetchall(
        """SELECT id, content, created FROM publication_comments
           WHERE request_id=? AND status='published'
           ORDER BY id ASC LIMIT 50""", (int(request_id),)
    )
    lines = [ui(user.id, "comments"), ""]
    if not rows:
        lines.append(ui(user.id, "no_comments"))
    else:
        for row in rows:
            lines.append(f"💬 <b>#{row['id']}</b>\n{escape_html(row['content'])}")
    await query.answer()
    await query.edit_message_text(
        "\n\n".join(lines),
        parse_mode=ParseMode.HTML,
        reply_markup=InlineKeyboardMarkup([
            [button(ui(user.id, "add_comment"), f"comment:add:{int(request_id)}")],
            [button(ui(user.id, "back"), f"public:view:{int(request_id)}")],
        ])
    )

async def report_publication_start(update, context, request_id):
    user = update.effective_user
    query = update.callback_query
    if not user or not query:
        return
    reasons = {
        "spam": "Спам / реклама",
        "abuse": "Оскорбления",
        "privacy": "Личные данные",
        "other": "Другое",
    }
    rows = [[button(v, f"report:reason:{request_id}:{k}")] for k,v in reasons.items()]
    rows.append([button(ui(user.id, "back"), f"public:view:{request_id}")])
    await query.answer()
    await query.edit_message_text(ui(user.id, "report_prompt"), reply_markup=InlineKeyboardMarkup(rows))

async def report_publication_reason(update, context, request_id, reason):
    user = update.effective_user
    query = update.callback_query
    if not user or not query:
        return
    labels = {"spam":"spam", "abuse":"abuse", "privacy":"privacy", "other":"other"}
    reason = labels.get(reason, "other")
    try:
        db_execute(
            "INSERT INTO publication_reports(request_id,reporter_id,reason,created) VALUES(?,?,?,?)",
            (int(request_id), user.id, reason, utc_iso())
        )
        await query.answer(ui(user.id, "report_added"))
    except sqlite3.IntegrityError:
        await query.answer(ui(user.id, "already_reported"), show_alert=True)
    await show_publication(update, context, request_id)

async def community_poll_start(update, context):
    user = update.effective_user
    query = update.callback_query
    if not user or not query:
        return
    set_user_mode(user.id, "community_poll_question", {})
    await query.answer()
    await query.edit_message_text(ui(user.id, "poll_question"), reply_markup=cancel_keyboard())

async def process_poll_question(update, context):
    user = update.effective_user
    message = update.effective_message
    if not user or not message or not message.text:
        return False
    session = get_user_session(user.id)
    if session.get("mode") != "community_poll_question":
        return False
    question = clean_text(message.text, 500)
    if len(question) < 3:
        await safe_reply(update, "Question is too short.")
        return True
    set_user_mode(user.id, "community_poll_options", {"question": question})
    await safe_reply(update, ui(user.id, "poll_options"), reply_markup=cancel_keyboard())
    return True

async def process_poll_options(update, context):
    user = update.effective_user
    message = update.effective_message
    if not user or not message or not message.text:
        return False
    session = get_user_session(user.id)
    if session.get("mode") != "community_poll_options":
        return False
    options = [clean_text(x, 80) for x in message.text.split(";") if clean_text(x,80)]
    if len(options) < 2 or len(options) > 8:
        await safe_reply(update, "Нужно от 2 до 8 вариантов через ;")
        return True
    poll_id = db_insert(
        "INSERT INTO community_polls(question,options,created_by,created,status) VALUES(?,?,?,?, 'active')",
        (session["data"]["question"], json.dumps(options, ensure_ascii=False), user.id, utc_iso())
    )
    clear_user_mode(user.id)
    await safe_reply(update, ui(user.id, "poll_created"), reply_markup=back_keyboard())
    return True

async def vote_community_poll(update, context, poll_id, option_index):
    user = update.effective_user
    query = update.callback_query
    if not user or not query:
        return
    try:
        db_execute(
            "INSERT INTO community_poll_votes(poll_id,user_id,option_index,created) VALUES(?,?,?,?)",
            (int(poll_id), user.id, int(option_index), utc_iso())
        )
        await query.answer(ui(user.id, "poll_voted"))
    except sqlite3.IntegrityError:
        await query.answer(ui(user.id, "poll_exists"), show_alert=True)

async def show_community_polls(update, context):
    user = update.effective_user
    query = update.callback_query
    if not user or not query:
        return
    poll = db_fetchone("SELECT * FROM community_polls WHERE status='active' ORDER BY id DESC LIMIT 1")
    if not poll:
        await query.answer("No active polls.", show_alert=True)
        return
    options = json.loads(poll["options"] or "[]")
    rows = [[button(opt, f"poll:vote:{poll['id']}:{i}")] for i,opt in enumerate(options)]
    rows.append([button(ui(user.id, "back"), "menu:community")])
    await query.answer()
    await query.edit_message_text(
        f"🗳 <b>{escape_html(poll['question'])}</b>",
        parse_mode=ParseMode.HTML,
        reply_markup=InlineKeyboardMarkup(rows)
    )

async def start_moderation_edit(update, context, request_id):
    admin = update.effective_user
    if not admin or not require_admin(admin.id):
        await deny_admin_access(update); return
    request = get_request_for_moderation(request_id)
    if not request or request["status"] != "pending":
        await update.callback_query.answer("Обращение уже обработано.", show_alert=True); return
    set_user_mode(admin.id, "moderation_edit_text", {"request_id": int(request_id)})
    await update.callback_query.answer()
    await safe_reply(update, ui(admin.id, "edit_prompt"), reply_markup=cancel_keyboard())

async def start_moderation_category(update, context, request_id):
    admin = update.effective_user
    if not admin or not require_admin(admin.id):
        await deny_admin_access(update); return
    await update.callback_query.answer()
    await update.callback_query.edit_message_text(
        ui(admin.id, "category_prompt"),
        reply_markup=categories_keyboard(admin.id)
    )
    # Session remembers the moderation request; category callback is handled separately.
    set_user_mode(admin.id, "moderation_category", {"request_id": int(request_id)})

async def process_moderation_edit_text(update, context):
    admin = update.effective_user
    message = update.effective_message
    if not admin or not message or not message.text or not require_admin(admin.id):
        return False
    session = get_user_session(admin.id)
    if session.get("mode") != "moderation_edit_text":
        return False
    request_id = int(session["data"].get("request_id", 0))
    content = clean_text(message.text, MAX_MESSAGE_LENGTH)
    if len(content) < 3:
        await safe_reply(update, "Текст слишком короткий.")
        return True
    db_execute("UPDATE requests SET content=?, edit_version=COALESCE(edit_version,0)+1, updated=? WHERE id=? AND status='pending'",
               (content, utc_iso(), request_id))
    log_moderation(request_id, admin.id, "text_edited")
    clear_user_mode(admin.id)
    await safe_reply(update, ui(admin.id, "preview"), reply_markup=InlineKeyboardMarkup([
        [button("📨 Открыть обращение", f"admin:request:{request_id}")]
    ]))
    return True

async def apply_moderation_category(update, context, category):
    admin = update.effective_user
    if not admin or not require_admin(admin.id):
        return
    session = get_user_session(admin.id)
    if session.get("mode") != "moderation_category":
        return
    request_id = int(session["data"].get("request_id", 0))
    db_execute("UPDATE requests SET category=?, edit_version=COALESCE(edit_version,0)+1, updated=? WHERE id=? AND status='pending'",
               (category, utc_iso(), request_id))
    log_moderation(request_id, admin.id, "category_changed", category)
    clear_user_mode(admin.id)
    await update.callback_query.answer()
    await show_admin_request(update, context, request_id)

async def schedule_moderation_request(update, context, request_id):
    admin = update.effective_user
    if not admin or not require_admin(admin.id):
        await deny_admin_access(update); return
    set_user_mode(admin.id, "moderation_schedule", {"request_id": int(request_id)})
    await update.callback_query.answer()
    await safe_reply(update, ui(admin.id, "schedule_prompt"), reply_markup=cancel_keyboard())

async def process_moderation_schedule(update, context):
    admin = update.effective_user
    message = update.effective_message
    if not admin or not message or not message.text or not require_admin(admin.id):
        return False
    session = get_user_session(admin.id)
    if session.get("mode") != "moderation_schedule":
        return False
    try:
        minutes = int(message.text.strip())
    except ValueError:
        await safe_reply(update, "Введи целое число минут.")
        return True
    if minutes < 1 or minutes > 10080:
        await safe_reply(update, "Допустимо от 1 до 10080 минут.")
        return True
    request_id = int(session["data"].get("request_id", 0))
    publish_at = utc_iso(utc_now() + timedelta(minutes=minutes))
    db_execute("UPDATE requests SET status='scheduled', scheduled_at=?, updated=? WHERE id=? AND status='pending'",
               (publish_at, publish_at, request_id))
    db_execute("INSERT OR REPLACE INTO scheduled(request_id,publish_at,created_by,created,status) VALUES(?,?,?,?, 'waiting')",
               (request_id, publish_at, admin.id, utc_iso()))
    log_moderation(request_id, admin.id, "scheduled", publish_at)
    clear_user_mode(admin.id)
    request = get_request(request_id)
    if request:
        await notify_request_status(context, int(request["user_id"]), request_id, "scheduled")
    await safe_reply(update, ui(admin.id, "scheduled"), reply_markup=back_keyboard())
    return True

async def process_scheduled_posts(context):
    rows = db_fetchall("""
        SELECT s.request_id FROM scheduled s
        JOIN requests r ON r.id=s.request_id
        WHERE s.status='waiting' AND s.publish_at <= ?
        ORDER BY s.publish_at ASC LIMIT 20
    """, (utc_iso(),))
    for row in rows:
        request = get_request(row["request_id"])
        if not request or request["status"] != "scheduled":
            db_execute("UPDATE scheduled SET status='cancelled' WHERE request_id=?", (row["request_id"],))
            continue
        sent = await publish_request_to_channel(context, request)
        if sent:
            with db_transaction() as connection:
                connection.execute("UPDATE requests SET status='published', published_at=?, moderated_at=?, channel_message_id=?, updated=? WHERE id=? AND status='scheduled'",
                                   (utc_iso(), utc_iso(), sent.message_id, utc_iso(), request["id"]))
                connection.execute("UPDATE scheduled SET status='published' WHERE request_id=?", (request["id"],))
            await notify_request_status(context, int(request["user_id"]), request["id"], "published")
            log_moderation(request["id"], request["moderator_id"] or OWNER_ID, "scheduled_published")

async def delete_published_request(update, context, request_id):
    admin = update.effective_user
    query = update.callback_query
    if not admin or not query or not require_admin(admin.id):
        await deny_admin_access(update); return
    request = get_request(request_id)
    if not request or request["status"] != "published":
        await query.answer("Публикация уже недоступна.", show_alert=True); return
    channel = get_channel()
    try:
        if request["channel_message_id"]:
            await context.bot.delete_message(chat_id=channel, message_id=int(request["channel_message_id"]))
    except TelegramError:
        log.warning("Не удалось удалить сообщение публикации #%s из канала.", request_id)
    db_execute("UPDATE requests SET status='deleted', deleted_at=?, deleted_by=?, updated=? WHERE id=?",
               (utc_iso(), admin.id, utc_iso(), request_id))
    db_execute("INSERT INTO deleted_requests(original_request_id,user_id,category,content,deleted_by,deleted_at,reason) VALUES(?,?,?,?,?,?,?)",
               (request["id"], request["user_id"], request["category"], request["content"], admin.id, utc_iso(), "Удалено модератором"))
    log_moderation(request_id, admin.id, "published_deleted")
    await query.answer(ui(admin.id, "deleted"))
    await query.edit_message_reply_markup(reply_markup=InlineKeyboardMarkup([[button("⬅️ К очереди", "admin:pending:0")]]))

async def send_anonymous_admin_reply(update, context, request_id):
    admin = update.effective_user
    query = update.callback_query
    if not admin or not query or not require_admin(admin.id):
        await deny_admin_access(update); return
    request = get_request(request_id)
    if not request:
        await query.answer("Обращение не найдено.", show_alert=True); return
    set_user_mode(admin.id, "anonymous_admin_reply", {"request_id": int(request_id), "user_id": int(request["user_id"])})
    await query.answer()
    await safe_reply(update, ui(admin.id, "admin_reply_prompt"), reply_markup=cancel_keyboard())

async def process_anonymous_admin_reply(update, context):
    admin = update.effective_user
    message = update.effective_message
    if not admin or not message or not message.text or not require_admin(admin.id):
        return False
    session = get_user_session(admin.id)
    if session.get("mode") != "anonymous_admin_reply":
        return False
    target = int(session["data"].get("user_id", 0))
    request_id = int(session["data"].get("request_id", 0))
    text = clean_text(message.text, 2000)
    if len(text) < 2:
        await safe_reply(update, "Ответ слишком короткий.")
        return True
    db_insert("INSERT INTO admin_replies(user_id,admin_id,request_id,message,created,delivered) VALUES(?,?,?,?,?,0)",
              (target, admin.id, request_id, text, utc_iso()))
    await send_user_notification(context, target, f"💬 <b>Анонимный ответ администрации</b>\n\n{escape_html(text)}", notification_type="admin_reply", force=True)
    db_execute("UPDATE admin_replies SET delivered=1 WHERE user_id=? AND admin_id=? AND request_id=? ORDER BY id DESC LIMIT 1",
               (target, admin.id, request_id))
    log_action(admin.id, "anonymous_admin_reply", text, request_id=request_id, target_user_id=target)
    clear_user_mode(admin.id)
    await safe_reply(update, ui(admin.id, "admin_reply_sent"), reply_markup=back_keyboard())
    return True

async def process_v4_text_modes(update, context):
    for handler in (
        process_community_comment,
        process_poll_question,
        process_poll_options,
        process_moderation_edit_text,
        process_moderation_schedule,
        process_anonymous_admin_reply,
    ):
        try:
            if await handler(update, context):
                return True
        except Exception:
            log.exception("Ошибка нового текстового режима")
    return False


def moderation_keyboard(request_id):
    request_id = int(request_id)
    return InlineKeyboardMarkup([
        [button("✅ Принять", f"moderate:accept:{request_id}"),
         button("❌ Отклонить", f"moderate:reject:{request_id}")],
        [button("✏️ Текст", f"moderate:edit:{request_id}"),
         button("📁 Категория", f"moderate:category:{request_id}")],
        [button("👁 Предпросмотр", f"moderate:preview:{request_id}"),
         button("🕒 Отложить", f"moderate:schedule:{request_id}")],
        [button("⚠️ Предупреждение", f"moderate:warn:{request_id}"),
         button("⭐ Приоритет", f"moderate:priority:{request_id}")],
        [button("👤 Профиль", f"moderate:profile:{request_id}"),
         button("💬 Ответить", f"moderate:reply:{request_id}")],
        [button("🗑 Удалить публикацию", f"moderate:deletepub:{request_id}")],
    ])

async def moderation_callback_router(update, context):
    query = update.callback_query
    admin = update.effective_user
    if query is None or admin is None or not query.data.startswith("moderate:"):
        return
    if not require_admin(admin.id):
        await deny_admin_access(update); return
    parts=query.data.split(":")
    if len(parts)!=3:
        await query.answer("Некорректная команда.", show_alert=True); return
    action=parts[1]
    try:
        request_id=int(parts[2])
    except ValueError:
        await query.answer("Некорректный ID.", show_alert=True); return
    if action=="accept": await moderate_accept_callback(update,context)
    elif action=="reject": await moderate_reject_callback(update,context)
    elif action=="warn": await moderate_warn_callback(update,context)
    elif action=="priority": await moderate_priority_callback(update,context)
    elif action=="profile": await moderate_profile_callback(update,context)
    elif action=="edit": await start_moderation_edit(update,context,request_id)
    elif action=="category": await start_moderation_category(update,context,request_id)
    elif action=="preview":
        request=get_request_for_moderation(request_id)
        if not request:
            await query.answer("Обращение не найдено.", show_alert=True); return
        await query.answer()
        await query.edit_message_text(
            build_publication_text(request),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[button("⬅️ К обращению",f"admin:request:{request_id}")]])
        )
    elif action=="schedule": await schedule_moderation_request(update,context,request_id)
    elif action=="deletepub": await delete_published_request(update,context,request_id)
    elif action=="reply": await send_anonymous_admin_reply(update,context,request_id)
    else: await query.answer("Неизвестное действие.", show_alert=True)


async def admin_reports_command(update, context):
    admin = update.effective_user
    if not admin or not require_admin(admin.id):
        await deny_admin_access(update); return
    rows = db_fetchall("""
        SELECT pr.id, pr.request_id, pr.reason, pr.created, r.content
        FROM publication_reports pr
        LEFT JOIN requests r ON r.id=pr.request_id
        WHERE pr.status='pending'
        ORDER BY pr.id DESC LIMIT 30
    """)
    if not rows:
        await safe_reply(update, "🚩 Жалоб пока нет.", reply_markup=back_keyboard("admin:panel"))
        return
    lines=["🚩 <b>ЖАЛОБЫ НА ПУБЛИКАЦИИ</b>",""]
    buttons=[]
    for row in rows:
        preview=escape_html((row["content"] or "Медиа")[:100])
        lines.append(f"#{row['id']} · публикация #{row['request_id']}\nПричина: {escape_html(row['reason'])}\n{preview}")
        buttons.append([button(f"Открыть жалобу #{row['id']}", f"admin:report:{row['id']}")])
    buttons.append([button("⬅️ Панель", "admin:panel")])
    await safe_reply(update, "\n\n".join(lines), reply_markup=InlineKeyboardMarkup(buttons))

async def admin_report_callback(update, context, report_id):
    admin=update.effective_user; query=update.callback_query
    if not admin or not query or not require_admin(admin.id):
        await deny_admin_access(update); return
    row=db_fetchone("""
        SELECT pr.*, r.content, r.status
        FROM publication_reports pr
        LEFT JOIN requests r ON r.id=pr.request_id
        WHERE pr.id=?
    """,(int(report_id),))
    if not row:
        await query.answer("Жалоба не найдена.", show_alert=True); return
    text=(f"🚩 <b>ЖАЛОБА #{row['id']}</b>\n\n"
          f"Публикация: #{row['request_id']}\n"
          f"Причина: {escape_html(row['reason'])}\n"
          f"Статус публикации: {escape_html(row['status'] or '—')}\n\n"
          f"{escape_html(row['content'] or 'Медиа без текста')}")
    await query.answer()
    await query.edit_message_text(text, parse_mode=ParseMode.HTML,
        reply_markup=InlineKeyboardMarkup([
            [button("🗑 Удалить публикацию", f"admin:reportdelete:{row['id']}"),
             button("✅ Закрыть жалобу", f"admin:reportclose:{row['id']}")],
            [button("⬅️ Жалобы", "admin:reports")]
        ]))

async def admin_report_action(update, context, report_id, action):
    admin=update.effective_user; query=update.callback_query
    if not admin or not query or not require_admin(admin.id):
        await deny_admin_access(update); return
    row=db_fetchone("SELECT * FROM publication_reports WHERE id=?",(int(report_id),))
    if not row:
        await query.answer("Жалоба не найдена.", show_alert=True); return
    if action=="delete":
        await delete_published_request(update, context, int(row["request_id"]))
        db_execute("UPDATE publication_reports SET status='resolved', moderator_id=?, moderated_at=? WHERE id=?",
                   (admin.id, utc_iso(), int(report_id)))
    else:
        db_execute("UPDATE publication_reports SET status='closed', moderator_id=?, moderated_at=? WHERE id=?",
                   (admin.id, utc_iso(), int(report_id)))
        await query.answer("Жалоба закрыта.")
        await query.edit_message_reply_markup(reply_markup=InlineKeyboardMarkup([[button("⬅️ Жалобы","admin:reports")]]))

async def deletepost_command(update, context):
    admin=update.effective_user
    if not admin or not require_admin(admin.id):
        await deny_admin_access(update); return
    if not context.args:
        await safe_reply(update, "Использование: /deletepost ID")
        return
    try:
        request_id=int(context.args[0])
    except ValueError:
        await safe_reply(update, "ID должен быть числом."); return
    request=get_request(request_id)
    if not request:
        await safe_reply(update, "Публикация не найдена."); return
    if request["status"]!="published":
        await safe_reply(update, "Эта публикация не имеет статуса published."); return
    # Direct deletion without callback context.
    try:
        if request["channel_message_id"]:
            await context.bot.delete_message(get_channel(), int(request["channel_message_id"]))
    except TelegramError:
        log.warning("Не удалось удалить публикацию #%s из канала.", request_id)
    db_execute("UPDATE requests SET status='deleted', deleted_at=?, deleted_by=?, updated=? WHERE id=?",
               (utc_iso(), admin.id, utc_iso(), request_id))
    db_execute("INSERT INTO deleted_requests(original_request_id,user_id,category,content,deleted_by,deleted_at,reason) VALUES(?,?,?,?,?,?,?)",
               (request["id"],request["user_id"],request["category"],request["content"],admin.id,utc_iso(),"Удалено администратором"))
    log_moderation(request_id,admin.id,"published_deleted")
    await safe_reply(update, ui(admin.id,"deleted"))

_legacy_admin_callback_router = admin_callback_router

async def admin_callback_router(update, context):
    data = (update.callback_query.data or "") if update.callback_query else ""
    if data == "admin:reports":
        await admin_reports_command(update, context); return
    if data.startswith("admin:report:"):
        await admin_report_callback(update, context, int(data.split(":")[2])); return
    if data.startswith("admin:reportdelete:"):
        await admin_report_action(update, context, int(data.split(":")[2]), "delete"); return
    if data.startswith("admin:reportclose:"):
        await admin_report_action(update, context, int(data.split(":")[2]), "close"); return
    await _legacy_admin_callback_router(update, context)

def register_final_user_commands(application):
    """Регистрирует только базовые команды; остальные подключают свои модули."""
    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("id", id_command))
    application.add_handler(CommandHandler("rules", rules_command))
    application.add_handler(CommandHandler("cancel", cancel_command))
    application.add_handler(CommandHandler("requests", requests_command))
    application.add_handler(CommandHandler("favorites", favorites_command))
    application.add_handler(CommandHandler("notifications", notifications_command))
    application.add_handler(CommandHandler("profile", profile_command))
    application.add_handler(CommandHandler("new", new_command))


# ============================================================
# 297. РЕГИСТРАЦИЯ АДМИНСКИХ КОМАНД
# ============================================================

def register_final_admin_commands(application):
    register_admin_commands(application)
    application.add_handler(CommandHandler("deletepost", deletepost_command))
    application.add_handler(CommandHandler("reports", admin_reports_command))

    register_profile_owner_commands(application)


# ============================================================
# 298. РЕГИСТРАЦИЯ ОБЩИХ ОБРАБОТЧИКОВ
# ============================================================

def register_final_message_handlers(application):

    # Текстовые сообщения.
    application.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            final_text_dispatch
        ),
        group=10
    )

    # Фотографии.
    application.add_handler(
        MessageHandler(
            filters.PHOTO & ~filters.COMMAND,
            final_media_dispatch
        ),
        group=10
    )

    # Видео.
    application.add_handler(
        MessageHandler(
            filters.VIDEO & ~filters.COMMAND,
            final_media_dispatch
        ),
        group=10
    )

    # Документы.
    application.add_handler(
        MessageHandler(
            filters.Document.ALL & ~filters.COMMAND,
            final_media_dispatch
        ),
        group=10
    )


# ============================================================
# 299. ПОДГОТОВКА ПРИ ЗАПУСКЕ
# ============================================================

async def final_post_init(application):
    global application_instance
    globals()["application"] = application
    application_instance = application

    final_database_initialization()

    register_version_3_jobs(application)
    try:
        if application.job_queue:
            application.job_queue.run_repeating(
                process_scheduled_posts,
                interval=30,
                first=5,
                name="scheduled_publications",
            )
    except Exception:
        log.exception("Не удалось запустить планировщик публикаций.")

    log.info(
        "%s: подготовка завершена.",
        BOT_NAME
    )


# ============================================================
# 300. СОЗДАНИЕ ПРИЛОЖЕНИЯ
# ============================================================

def build_application():

    if not TOKEN:
        raise RuntimeError(
            "Не найден BOT_TOKEN. "
            "Укажи токен через переменную окружения."
        )

    application = (
        Application.builder()
        .token(TOKEN)
        .post_init(final_post_init)
        .build()
    )

    return application


# ============================================================
# 301. ОСНОВНОЙ РОУТЕР ПОЛЬЗОВАТЕЛЬСКИХ CALLBACK
# ============================================================

async def core_callback_router(update, context):
    """
    Обрабатывает основные кнопки пользовательского интерфейса.

    В предыдущей версии для части callback_data не было
    зарегистрированного CallbackQueryHandler, поэтому Telegram
    показывал пользователю сообщение об устаревшей кнопке.
    """

    query = update.callback_query
    user = update.effective_user

    if query is None or user is None:
        return

    data = query.data or ""

    # Не перехватываем callback-и других роутеров.
    if (
        data.startswith("admin:")
        or data.startswith("moderate:")
        or data.startswith("support:")
        or data.startswith("broadcast:")
        or data.startswith("notifications:")
        or data.startswith("profile_")
        or data.startswith("anonymous_vote:")
        or data.startswith("suggestion_")
        or data.startswith("owner:")
    ):
        return

    # Callback из админского чата не должен открывать
    # пользовательское меню.
    if is_admin_chat(update):
        if require_admin(user.id):
            try:
                await query.answer()
            except TelegramError:
                pass
        return

    if data == "new_request":
        try:
            await query.answer()
        except TelegramError:
            pass

        await begin_new_request(
            update,
            context,
            edit=True,
        )
        return

    if data.startswith("category:"):
        category = data.split(":", 1)[1]
        session = get_user_session(user.id)
        if session.get("mode") == "moderation_category" and is_admin(user.id):
            await apply_moderation_category(update, context, category)
            return
        await choose_request_category(
            update,
            context,
            category,
        )
        return

    if data == "home":
        await query.answer()
        await show_main_menu(
            update,
            context,
            edit=True,
        )
        return

    if data == "settings":
        await query.answer()
        await show_settings(
            update,
            context,
            edit=True,
        )
        return

    if data == "rules":
        await query.answer()
        rules_text = RULES_TEXT
        if user_language(user.id) == "en":
            rules_text = "📜 <b>RULES</b>\n\nBe respectful. Do not publish personal data or illegal content. The administration is not responsible for user submissions.\n\nBy using the bot you agree to these rules."
        elif user_language(user.id) == "uk":
            rules_text = "📜 <b>ПРАВИЛА</b>\n\nПоважай інших. Не публікуй персональні дані чи незаконний контент. Адміністрація не несе відповідальності за повідомлення користувачів."
        elif user_language(user.id) == "pl":
            rules_text = "📜 <b>ZASADY</b>\n\nSzanuj innych. Nie publikuj danych osobowych ani nielegalnych treści. Administracja nie odpowiada za wiadomości użytkowników."
        elif user_language(user.id) == "be":
            rules_text = "📜 <b>ПРАВІЛЫ</b>\n\nПаважай іншых. Не публікуй асабістыя дадзеныя або незаконны кантэнт. Адміністрацыя не нясе адказнасці за паведамленні карыстальнікаў."
        try:
            await query.edit_message_text(
                rules_text,
                parse_mode=ParseMode.HTML,
                reply_markup=back_keyboard(),
            )
        except TelegramError:
            await safe_send(context, user.id, rules_text, parse_mode=ParseMode.HTML, reply_markup=back_keyboard())
        return

    if data == "cancel_action":
        await cancel_action(
            update,
            context,
        )
        return

    if data.startswith("my_requests:"):
        try:
            page = int(data.split(":", 1)[1])
        except (ValueError, IndexError):
            page = 0

        await query.answer()
        await show_my_requests(
            update,
            context,
            max(0, page),
        )
        return

    if data == "settings:language":
        await show_language_settings(update, context)
        return

    if data.startswith("language:"):
        language = data.split(":", 1)[1]
        await set_language_callback(
            update,
            context,
            language,
        )
        return

    if data == "search:start":
        await query.answer()
        await begin_public_search(
            update,
            context,
        )
        return

    if data == "help":
        await query.answer()
        await help_command(
            update,
            context,
        )
        return

    if data == "menu:games":
        await query.answer()
        await show_main_menu(update, context, edit=True)
        return

    if data.startswith("public:view:"):
        try:
            request_id = int(data.split(":", 2)[2])
        except (ValueError, IndexError):
            await query.answer("Invalid publication ID.", show_alert=True)
            return
        await show_publication(update, context, request_id)
        return

    if data.startswith("favorite:add:"):
        parts = data.split(":")
        if len(parts) != 4:
            await query.answer("Invalid favorite action.", show_alert=True)
            return
        try:
            item_id = int(parts[3])
        except ValueError:
            await query.answer("Invalid publication ID.", show_alert=True)
            return
        await add_favorite_callback(update, context, parts[2], item_id)
        return

    if data == "favorites":
        await query.answer()
        await show_favorites(update, context)
        return

    if data.startswith("comment:add:"):
        try:
            request_id = int(data.split(":")[2])
        except (ValueError, IndexError):
            await query.answer("Invalid publication ID.", show_alert=True); return
        await community_comment_start(update, context, request_id)
        return

    if data.startswith("comments:view:"):
        try:
            request_id = int(data.split(":")[2])
        except (ValueError, IndexError):
            await query.answer("Invalid publication ID.", show_alert=True); return
        await show_public_comments(update, context, request_id)
        return

    if data.startswith("report:publication:"):
        try:
            request_id = int(data.split(":")[2])
        except (ValueError, IndexError):
            await query.answer("Invalid publication ID.", show_alert=True); return
        await report_publication_start(update, context, request_id)
        return

    if data.startswith("report:reason:"):
        parts = data.split(":")
        if len(parts) != 4:
            await query.answer("Invalid report.", show_alert=True); return
        try:
            request_id = int(parts[2])
        except ValueError:
            await query.answer("Invalid publication ID.", show_alert=True); return
        await report_publication_reason(update, context, request_id, parts[3])
        return

    if data.startswith("poll:vote:"):
        parts=data.split(":")
        if len(parts)!=4:
            await query.answer("Invalid vote.", show_alert=True); return
        try:
            poll_id=int(parts[2]); option=int(parts[3])
        except ValueError:
            await query.answer("Invalid vote.", show_alert=True); return
        await vote_community_poll(update, context, poll_id, option)
        return

    if data == "community:comments":
        await query.answer("Открой публикацию и выбери «Комментарии».")
        return

    if data == "community:polls":
        await show_community_polls(update, context)
        return

    if data == "community:poll:create":
        await community_poll_start(update, context)
        return

    if data == "profile:me":
        await query.answer()
        await profile_command(update, context)
        return

    if data.startswith("menu:"):
        section = data.split(":", 1)[1]

        section_data = {
            "anonymous": (
                ui(user.id, "anonymous_title"),
                [
                    [button(ui(user.id, "secret_room"), "feature:secretroom"),
                     button(ui(user.id, "secret_box"), "feature:secretbox")],
                    [button(ui(user.id, "community_suggest"), "feature:suggest"),
                     button(ui(user.id, "capsule"), "feature:capsule")],
                    [button(ui(user.id, "home"), "home")],
                ],
            ),
            "community": (
                ui(user.id, "community_title"),
                [
                    [button(ui(user.id, "profile"), "profile:me"),
                     button(ui(user.id, "favorites"), "favorites")],
                    [button(ui(user.id, "comments"), "community:comments"),
                     button(ui(user.id, "polls"), "community:polls")],
                    [button(ui(user.id, "create_poll"), "community:poll:create")],
                    [button(ui(user.id, "rating"), "feature:rating"),
                     button(ui(user.id, "tasks"), "feature:tasks")],
                    [button(ui(user.id, "support"), "support:list")],
                    [button(ui(user.id, "home"), "home")],
                ],
            ),
            "time": (
                ui(user.id, "time_title"),
                [
                    [button(ui(user.id, "capsule"), "feature:capsule")],
                    [button(ui(user.id, "home"), "home")],
                ],
            ),
        }

        if section not in section_data:
            await query.answer(
                "Раздел не найден.",
                show_alert=True,
            )
            return

        text, rows = section_data[section]
        await query.answer()

        await query.edit_message_text(
            text,
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(rows),
        )
        return

    if data.startswith("feature:"):
        feature = data.split(":", 1)[1]

        # Эти функции уже существуют в проекте и вызываются
        # напрямую после подтверждения callback.
        feature_map = {
            "secretroom": secret_room_command,
            "secretbox": secret_box_command,
            "suggest": suggestion_command,
            "capsule": time_capsule_command,
            "rating": rating_command,
            "tasks": daily_tasks_command,
        }

        handler = feature_map.get(feature)

        if handler is None:
            await query.answer(
                "Эта функция пока недоступна.",
                show_alert=True,
            )
            return

        await query.answer()
        await handler(
            update,
            context,
        )
        return

    # Неизвестный callback оставляем fallback-обработчику.
    return


# ============================================================
# 302. РОУТЕР КНОПОК ВЛАДЕЛЬЦА
# ============================================================

async def owner_callback_router(update, context):
    """
    Обрабатывает кнопки панели владельца, которые не входят
    в админский роутер.
    """

    query = update.callback_query
    user = update.effective_user

    if query is None or user is None:
        return

    data = query.data or ""

    if not data.startswith("owner:"):
        return

    if not is_owner(user.id):
        await deny_admin_access(update)
        return

    action = data.split(":", 1)[1]

    if action == "stats":
        await query.answer()
        await ownerstats_command(update, context)
        return

    if action == "admins":
        await query.answer()
        await admin_list_command(update, context)
        return

    if action == "maintenance":
        current = maintenance_enabled()
        await query.answer(
            "Технический режим: "
            + ("включён." if current else "выключен.")
        )
        try:
            await query.edit_message_text(
                (
                    "🔧 <b>ТЕХНИЧЕСКИЙ РЕЖИМ</b>\n\n"
                    f"Сейчас: <b>{'включён' if current else 'выключен'}</b>\n\n"
                    "Для изменения используй:\n"
                    "<code>/maintenance on</code>\n"
                    "<code>/maintenance off</code>"
                ),
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup(
                    [[button("⬅️ Панель владельца", "owner:back")]]
                ),
            )
        except TelegramError:
            pass
        return

    if action == "channel":
        channel = get_channel()
        await query.answer()
        try:
            await query.edit_message_text(
                (
                    "📢 <b>НАСТРОЙКИ КАНАЛА</b>\n\n"
                    f"Текущий канал: <code>{escape_html(str(channel))}</code>\n\n"
                    "Для изменения используй:\n"
                    "<code>/setchannel @channel</code>"
                ),
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup(
                    [[button("⬅️ Панель владельца", "owner:back")]]
                ),
            )
        except TelegramError:
            pass
        return

    if action == "backup":
        await query.answer("Создаю резервную копию...")
        await backup_command(update, context)
        return

    if action == "systeminfo":
        await query.answer()
        await systeminfo_command(update, context)
        return

    if action == "back":
        await query.answer()
        stats = get_moderation_statistics()
        text = (
            "👑 <b>ПАНЕЛЬ ВЛАДЕЛЬЦА</b>\n\n"
            f"Пользователей: {stats['users']}\n"
            f"Ожидают модерации: {stats['pending']}\n"
            f"Опубликовано: {stats['published']}\n"
            f"Отклонено: {stats['rejected']}\n\n"
            "Выбери раздел управления."
        )
        await query.edit_message_text(
            text,
            parse_mode=ParseMode.HTML,
            reply_markup=owner_panel_keyboard(),
        )
        return

    # В том числе owner:restore:* — если такой callback уже
    # существует в старом сообщении, не показываем пользовательское меню.
    await query.answer(
        "Эта кнопка больше не используется. Открой панель владельца заново.",
        show_alert=True,
    )


# ============================================================
# 303. ЗАЩИТА ОТ НЕОБРАБОТАННЫХ CALLBACK-ЗАПРОСОВ
# ============================================================

async def unhandled_callback_fallback(update, context):
    """
    Последний обработчик callback-запросов.

    Если старое сообщение содержит callback, которого уже нет
    в текущей версии, не оставляем пользователя с бесконечным
    «устаревшая кнопка»: в личном чате открываем актуальное меню.
    В админском чате пользовательское меню никогда не показываем.
    """

    query = getattr(update, "callback_query", None)
    user = getattr(update, "effective_user", None)

    if query is None:
        return

    try:
        if is_admin_chat(update):
            await query.answer(
                "Старая кнопка больше не используется. "
                "Открой актуальную панель.",
                show_alert=True,
            )
            return

        await query.answer()

        if user is not None:
            await show_main_menu(
                update,
                context,
                edit=True,
            )

    except TelegramError:
        # Сообщение могло быть удалено/изменено или callback
        # уже был подтверждён другим обработчиком.
        try:
            await query.answer()
        except Exception:
            pass
    except Exception:
        log.exception(
            "Не удалось обработать устаревший callback."
        )


# ============================================================
# 302. РЕГИСТРАЦИЯ ВСЕХ ОБРАБОТЧИКОВ
# ============================================================

def register_all_handlers(application):

    # Пользовательские команды.
    register_final_user_commands(application)

    # Команды и callback-обработчики администрации.
    register_final_admin_commands(application)
    register_moderation_handlers(application)
    register_security_handlers(application)

    # Уведомления, поддержка и рассылки.
    register_communication_handlers(application)

    # Профили, достижения и дополнительные функции.
    register_profile_handlers(application)

    # Основные сообщения.
    register_final_message_handlers(application)

    # Основные пользовательские callback-и.
    application.add_handler(
        CallbackQueryHandler(
            core_callback_router,
            pattern=(
                r"^(new_request|home|settings|rules|cancel_action|help|"
                r"search:start|favorites|public:view:.+|favorite:add:.+|comments:view:.+|comment:add:.+|report:.+|poll:.+|profile:.+|community:.+|settings:.+|category:.+|my_requests:.+|language:.+|menu:.+|feature:.+)$"
            ),
        ),
    )

    # Callback-и панели владельца.
    application.add_handler(
        CallbackQueryHandler(
            owner_callback_router,
            pattern=r"^owner:",
        ),
    )

    # Последняя страховка: отвечает на действительно неизвестные
    # callback-и.
    application.add_handler(
        CallbackQueryHandler(
            unhandled_callback_fallback,
            pattern=r"(?s).*",
        ),
        group=0,
    )

    # Ошибки.
    application.add_error_handler(
        final_error_handler
    )

    log.info("Обработчики зарегистрированы.")


# ============================================================
# 303. ФИНАЛЬНАЯ ФУНКЦИЯ MAIN
# ============================================================

def main():

    if not validate_bot_configuration():
        raise RuntimeError(
            "Конфигурация бота содержит ошибки."
        )

    application = build_application()

    register_all_handlers(application)

    log.info(
        "Запуск %s...",
        BOT_NAME
    )

    application.run_polling(
        allowed_updates=Update.ALL_TYPES,
        drop_pending_updates=False
    )


# ============================================================
# 304. ЗАПУСК ПРОГРАММЫ
# ============================================================

if __name__ == "__main__":
    main()
# ============================================================
# END AUDITED VERSION
# ============================================================

# AUDIT: legacy direct-to-admin private-message logic intentionally disabled.
# The moderation queue is delivered only to the configured admin chat.
