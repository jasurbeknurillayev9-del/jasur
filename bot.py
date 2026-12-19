import csv
import io
import json
import logging
import os
import sqlite3
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone

import telebot
from telebot import types
from telebot.types import BotCommand, BotCommandScopeDefault, MenuButtonWebApp, WebAppInfo

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("davomatbot")

BOT_TOKEN = (os.getenv("BOT_TOKEN") or "").strip()
DB_PATH = (os.getenv("DB_PATH") or "/data/davomat.db").strip()
TZ_OFFSET_HOURS = int((os.getenv("TZ_OFFSET") or "5").strip())
TZ = timezone(timedelta(hours=TZ_OFFSET_HOURS))
WEBAPP_URL = (os.getenv("WEBAPP_URL") or "").strip()

ADMIN_IDS: set[int] = {
    int(x.strip())
    for x in (os.getenv("ADMIN_IDS") or "").split(",")
    if x.strip().isdigit()
}
DEFAULT_OWNER_ID: int | None = min(ADMIN_IDS) if ADMIN_IDS else None

if not BOT_TOKEN:
    logger.error("BOT_TOKEN topilmadi!")
    sys.exit(1)

db_dir = os.path.dirname(DB_PATH)
if db_dir:
    os.makedirs(db_dir, exist_ok=True)

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")

LANG_LABELS = {
    "uz": "🇺🇿 O'zbek",
    "en": "🇬🇧 English",
    "ru": "🇷🇺 Русский",
    "kk": "🇰🇿 Қазақша",
}

TEXTS = {
    "uz": {
        "welcome": "Botga xush kelibsiz! Tilni tanlang:",
        "lang_set": "✅ Til tanlandi: <b>O'zbek</b>",
        "menu_groups": "👥 Guruhlar",
        "menu_att": "✍️ Davomat",
        "menu_stats": "📊 Statistika",
        "menu_parents": "📞 Ota-onalar raqami",
        "menu_settings": "⚙️ Sozlamalar",
        "menu_excel": "📄 Excel (Bugun + PDF)",
        "menu_backup": "💾 Zaxira",
        "menu_webapp": "🌐 Web App",
        "st_present": "✅ Keldi",
        "st_absent": "❌ Kelmadi",
        "st_excused": "📝 Sababli",
    },
    "en": {
        "welcome": "Welcome to the bot! Choose a language:",
        "lang_set": "✅ Language set: <b>English</b>",
        "menu_groups": "👥 Groups",
        "menu_att": "✍️ Attendance",
        "menu_stats": "📊 Statistics",
        "menu_parents": "📞 Parents' numbers",
        "menu_settings": "⚙️ Settings",
        "menu_excel": "📄 Excel (Today + PDF)",
        "menu_backup": "💾 Backup",
        "menu_webapp": "🌐 Web App",
        "st_present": "✅ Present",
        "st_absent": "❌ Absent",
        "st_excused": "📝 Excused",
    },
    "ru": {
        "welcome": "Добро пожаловать в бот! Выберите язык:",
        "lang_set": "✅ Язык выбран: <b>Русский</b>",
        "menu_groups": "👥 Группы",
        "menu_att": "✍️ Посещаемость",
        "menu_stats": "📊 Статистика",
        "menu_parents": "📞 Номера родителей",
        "menu_settings": "⚙️ Настройки",
        "menu_excel": "📄 Excel (Сегодня + PDF)",
        "menu_backup": "💾 Бэкап",
        "menu_webapp": "🌐 Web App",
        "st_present": "✅ Был",
        "st_absent": "❌ Не был",
        "st_excused": "📝 Уважительная",
    },
    "kk": {
        "welcome": "Ботқа қош келдіңіз! Тілді таңдаңыз:",
        "lang_set": "✅ Тіл таңдалды: <b>Қазақша</b>",
        "menu_groups": "👥 Топтар",
        "menu_att": "✍️ Қатысу",
        "menu_stats": "📊 Статистика",
        "menu_parents": "📞 Ата-ана нөмірлері",
        "menu_settings": "⚙️ Баптаулар",
        "menu_excel": "📄 Excel (Бүгін + PDF)",
        "menu_backup": "💾 Резерв",
        "menu_webapp": "🌐 Web App",
        "st_present": "✅ Келді",
        "st_absent": "❌ Келмеді",
        "st_excused": "📝 Себепті",
    },
}

MENU_KEYS = (
    "menu_groups",
    "menu_att",
    "menu_stats",
    "menu_parents",
    "menu_settings",
    "menu_excel",
    "menu_backup",
)


def now_tz() -> datetime:
    return datetime.now(TZ)


def is_super_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


def _table_columns(conn: sqlite3.Connection, table_name: str) -> set[str]:
    rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    return {row["name"] for row in rows}


def ensure_owner_columns(conn: sqlite3.Connection):
    for tbl in ("groups_tbl", "students", "attendance"):
        cols = _table_columns(conn, tbl)
        if cols and "owner_id" not in cols:
            logger.warning("Eski %s jadvaliga owner_id qo'shilyapti...", tbl)
            conn.execute(f"ALTER TABLE {tbl} ADD COLUMN owner_id INTEGER")
            if DEFAULT_OWNER_ID is not None:
                conn.execute(
                    f"UPDATE {tbl} SET owner_id = ? WHERE owner_id IS NULL",
                    (DEFAULT_OWNER_ID,),
                )

    conn.execute("CREATE INDEX IF NOT EXISTS idx_groups_owner ON groups_tbl(owner_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_students_owner ON students(owner_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_att_owner_date ON attendance(owner_id, att_date)")


def ensure_schema_compat(conn: sqlite3.Connection):
    stamp = now_tz().strftime("%Y%m%d_%H%M%S")

    users_cols = _table_columns(conn, "users")
    if users_cols and "lang" not in users_cols:
        conn.execute("ALTER TABLE users ADD COLUMN lang TEXT DEFAULT 'uz'")

    students_cols = _table_columns(conn, "students")
    if students_cols and "group_name" not in students_cols:
        backup_tbl = f"students_old_{stamp}"
        logger.warning("Eski students sxemasi -> %s", backup_tbl)
        conn.execute(f"ALTER TABLE students RENAME TO {backup_tbl}")
        conn.execute(
            """
            CREATE TABLE students (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_id INTEGER NOT NULL,
                group_name TEXT NOT NULL,
                full_name TEXT NOT NULL,
                parent_phone TEXT DEFAULT '',
                UNIQUE(owner_id, group_name, full_name)
            )
            """
        )
    elif students_cols and "parent_phone" not in students_cols:
        conn.execute("ALTER TABLE students ADD COLUMN parent_phone TEXT DEFAULT ''")

    att_cols = _table_columns(conn, "attendance")
    if att_cols and "student_id" not in att_cols:
        backup_tbl = f"attendance_old_{stamp}"
        logger.warning("Eski attendance sxemasi -> %s", backup_tbl)
        conn.execute(f"ALTER TABLE attendance RENAME TO {backup_tbl}")
        conn.execute(
            """
            CREATE TABLE attendance (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_id INTEGER NOT NULL,
                group_name TEXT NOT NULL,
                student_id INTEGER NOT NULL,
                att_date TEXT NOT NULL,
                status TEXT NOT NULL,
                UNIQUE(student_id, att_date)
            )
            """
        )

    ensure_owner_columns(conn)


def init_db():
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                full_name TEXT,
                lang TEXT DEFAULT 'uz',
                last_seen TEXT
            );
            CREATE TABLE IF NOT EXISTS groups_tbl (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                UNIQUE(owner_id, name)
            );
            CREATE TABLE IF NOT EXISTS group_shares (
                group_id INTEGER NOT NULL,
