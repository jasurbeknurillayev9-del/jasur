import csv
import io
import logging
import os
import sqlite3
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone

import telebot
from telebot import types

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("davomatbot")

BOT_TOKEN = (os.getenv("BOT_TOKEN") or "").strip()
DB_PATH = (os.getenv("DB_PATH") or "/app/data/davomat.db").strip()
TZ_OFFSET_HOURS = int((os.getenv("TZ_OFFSET") or "5").strip())
TZ = timezone(timedelta(hours=TZ_OFFSET_HOURS))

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
        "st_present": "✅ Keldi",
        "st_absent": "❌ Kelmadi",
        "st_excused": "📝 Sababli",
        "st_late": "⏰ Kechikdi",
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
        "st_present": "✅ Present",
        "st_absent": "❌ Absent",
        "st_excused": "📝 Excused",
        "st_late": "⏰ Late",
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
        "st_present": "✅ Был",
        "st_absent": "❌ Не был",
        "st_excused": "📝 Уважительная",
        "st_late": "⏰ Опоздал",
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
        "st_present": "✅ Келді",
        "st_absent": "❌ Келмеді",
        "st_excused": "📝 Себепті",
        "st_late": "⏰ Кешікті",
    },
}


def now_tz() -> datetime:
    return datetime.now(TZ)


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


def _table_columns(conn: sqlite3.Connection, table_name: str) -> set[str]:
    rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    return {row["name"] for row in rows}


def ensure_schema_compat(conn: sqlite3.Connection):
    stamp = now_tz().strftime("%Y%m%d_%H%M%S")

    students_cols = _table_columns(conn, "students")
    if students_cols and "group_name" not in students_cols:
        backup_tbl = f"students_old_{stamp}"
        logger.warning("Eski students sxemasi aniqlandi (%s). %s ga ko'chirilyapti.", students_cols, backup_tbl)
        conn.execute(f"ALTER TABLE students RENAME TO {backup_tbl}")
        conn.execute(
            """
            CREATE TABLE students (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                group_name TEXT NOT NULL,
                full_name TEXT NOT NULL,
                parent_phone TEXT DEFAULT '',
                UNIQUE(group_name, full_name)
            )
            """
        )

    att_cols = _table_columns(conn, "attendance")
    if att_cols and "student_id" not in att_cols:
        backup_tbl = f"attendance_old_{stamp}"
        logger.warning("Eski attendance sxemasi aniqlandi (%s). %s ga ko'chirilyapti.", att_cols, backup_tbl)
        conn.execute(f"ALTER TABLE attendance RENAME TO {backup_tbl}")
        conn.execute(
            """
            CREATE TABLE attendance (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                group_name TEXT NOT NULL,
                student_id INTEGER NOT NULL,
                att_date TEXT NOT NULL,
                status TEXT NOT NULL,
                UNIQUE(student_id, att_date)
            )
            """
        )

    users_cols = _table_columns(conn, "users")
    if users_cols and "lang" not in users_cols:
        conn.execute("ALTER TABLE users ADD COLUMN lang TEXT DEFAULT 'uz'")

    students_cols_after = _table_columns(conn, "students")
    if students_cols_after and "parent_phone" not in students_cols_after:
        conn.execute("ALTER TABLE students ADD COLUMN parent_phone TEXT DEFAULT ''")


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
                name TEXT UNIQUE NOT NULL
            );
            CREATE TABLE IF NOT EXISTS students (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                group_name TEXT NOT NULL,
                full_name TEXT NOT NULL,
                parent_phone TEXT DEFAULT '',
                UNIQUE(group_name, full_name)
            );
            CREATE TABLE IF NOT EXISTS attendance (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                group_name TEXT NOT NULL,
                student_id INTEGER NOT NULL,
                att_date TEXT NOT NULL,
                status TEXT NOT NULL, -- present | absent | excused | late
                UNIQUE(student_id, att_date)
            );
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            INSERT OR IGNORE INTO settings (key, value) VALUES ('risk_threshold', '2');
            """
        )
        ensure_schema_compat(conn)
        conn.commit()


def track_user(message: types.Message):
    u = message.from_user
    if not u:
        return
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO users (user_id, username, full_name, lang, last_seen)
            VALUES (?, ?, ?, 'uz', ?)
            ON CONFLICT(user_id) DO UPDATE SET
                username=excluded.username,
                full_name=excluded.full_name,
                last_seen=excluded.last_seen
            """,
            (
                u.id,
                u.username or "",
                f"{u.first_name or ''} {u.last_name or ''}".strip(),
                now_tz().strftime("%Y-%m-%d %H:%M:%S"),
            ),
        )
        conn.commit()


def get_lang(user_id: int) -> str:
    with get_conn() as conn:
        row = conn.execute("SELECT lang FROM users WHERE user_id=?", (user_id,)).fetchone()
        return row["lang"] if row and row["lang"] in TEXTS else "uz"


def set_lang(user_id: int, lang: str):
    if lang not in TEXTS:
        lang = "uz"
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO users (user_id, lang, last_seen) VALUES (?, ?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET lang=excluded.lang",
            (user_id, lang, now_tz().strftime("%Y-%m-%d %H:%M:%S")),
        )
        conn.commit()


def t(user_id: int, key: str) -> str:
    return TEXTS.get(get_lang(user_id), TEXTS["uz"]).get(key, key)


def lang_kb() -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton(LANG_LABELS["uz"], callback_data="lang:uz"),
        types.InlineKeyboardButton(LANG_LABELS["en"], callback_data="lang:en"),
        types.InlineKeyboardButton(LANG_LABELS["ru"], callback_data="lang:ru"),
        types.InlineKeyboardButton(LANG_LABELS["kk"], callback_data="lang:kk"),
    )
    return kb


def main_menu(user_id: int) -> types.ReplyKeyboardMarkup:
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row(t(user_id, "menu_groups"), t(user_id, "menu_att"))
    kb.row(t(user_id, "menu_stats"), t(user_id, "menu_parents"))
    kb.row(t(user_id, "menu_settings"), t(user_id, "menu_excel"))
    kb.row(t(user_id, "menu_backup"))
    return kb


def status_label(user_id: int, st: str) -> str:
    mapping = {
        "present": "st_present",
        "absent": "st_absent",
        "excused": "st_excused",
        "late": "st_late",
    }
    return t(user_id, mapping.get(st, "st_present"))


@bot.message_handler(commands=["start"])
def cmd_start(message: types.Message):
    track_user(message)
    uid = message.from_user.id
    bot.send_message(
        message.chat.id,
        f"👋 <b>{t(uid, 'welcome')}</b>",
        reply_markup=lang_kb(),
    )


@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("lang:"))
def cb_lang(call: types.CallbackQuery):
    lang = call.data.split(":", 1)[1]
    uid = call.from_user.id
    set_lang(uid, lang)
    bot.answer_callback_query(call.id)
    bot.edit_message_text(t(uid, "lang_set"), call.message.chat.id, call.message.message_id)
    bot.send_message(call.message.chat.id, "👇", reply_markup=main_menu(uid))


# GURUHLAR VA ODAM QO'SHISH
@bot.message_handler(func=lambda m: m.text in [v["menu_groups"] for v in TEXTS.values()])
def menu_groups(message: types.Message):
    track_user(message)
    with get_conn() as conn:
        groups = conn.execute(
            """
            SELECT g.id, g.name,
                   (SELECT COUNT(*) FROM students s WHERE s.group_name=g.name) AS cnt
            FROM groups_tbl g ORDER BY g.name
            """
        ).fetchall()
    text = "👥 <b>Guruhlar:</b>\n" + (
        "\n".join(f"• ID <code>{g['id']}</code> — <b>{g['name']}</b> ({g['cnt']})" for g in groups)
        if groups
        else "Hali guruh yo'q."
    )
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton("➕ Guruh qo'shish", callback_data="grp_add"),
        types.InlineKeyboardButton("➕ Odam qo'shish", callback_data="std_add"),
    )
    bot.send_message(message.chat.id, text, reply_markup=kb)


@bot.callback_query_handler(func=lambda c: c.data == "grp_add")
def cb_grp_add(call: types.CallbackQuery):
    bot.answer_callback_query(call.id)
    msg = bot.send_message(call.message.chat.id, "Guruh nomini kiriting:")
    bot.register_next_step_handler(msg, save_group)


def save_group(message: types.Message):
    name = (message.text or "").strip()
    uid = message.from_user.id
    if not name:
        return
    with get_conn() as conn:
        conn.execute("INSERT OR IGNORE INTO groups_tbl (name) VALUES (?)", (name,))
        conn.commit()
    bot.send_message(message.chat.id, f"✅ Guruh qo'shildi: <b>{name}</b>", reply_markup=main_menu(uid))


@bot.callback_query_handler(func=lambda c: c.data == "std_add")
def cb_std_add(call: types.CallbackQuery):
    bot.answer_callback_query(call.id)
    msg = bot.send_message(
        call.message.chat.id,
        "Format: <code>Guruh | Ism Familiya | +998901234567</code>",
    )
    bot.register_next_step_handler(msg, save_student)


def save_student(message: types.Message):
    uid = message.from_user.id
    parts = [p.strip() for p in (message.text or "").split("|")]
    if len(parts) < 2:
        bot.send_message(
            message.chat.id,
            "❌ Format: <code>Guruh | Ism Familiya | +998...</code>",
            reply_markup=main_menu(uid),
        )
        return
    grp, name = parts[0], parts[1]
    phone = parts[2] if len(parts) >= 3 else ""
    with get_conn() as conn:
        conn.execute("INSERT OR IGNORE INTO groups_tbl (name) VALUES (?)", (grp,))
        conn.execute(
            """
            INSERT INTO students (group_name, full_name, parent_phone)
            VALUES (?, ?, ?)
            ON CONFLICT(group_name, full_name) DO UPDATE SET
                parent_phone=CASE WHEN excluded.parent_phone != '' THEN excluded.parent_phone ELSE students.parent_phone END
            """,
            (grp, name, phone),
        )
        conn.commit()
    bot.send_message(message.chat.id, f"✅ Qo'shildi: <b>{name}</b> ({grp})", reply_markup=main_menu(uid))


# DAVOMAT: KELDI / KELMADI / SABABLI
@bot.message_handler(func=lambda m: m.text in [v["menu_att"] for v in TEXTS.values()])
def menu_attendance(message: types.Message):
    track_user(message)
    with get_conn() as conn:
        groups = conn.execute("SELECT id, name FROM groups_tbl ORDER BY name").fetchall()
    if not groups:
        bot.send_message(message.chat
