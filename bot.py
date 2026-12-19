import csv
import io
import logging
import os
import sqlite3
import sys
import tempfile
import threading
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

DAYS_UZ = [
    ("mon", "Dushanba"),
    ("tue", "Seshanba"),
    ("wed", "Chorshanba"),
    ("thu", "Payshanba"),
    ("fri", "Juma"),
    ("sat", "Shanba"),
]

BTN_GROUPS = "👥 Guruhlar"
BTN_EDIT = "✍️ Davomatni tahrirlash"
BTN_SCHEDULE = "🗓 Jadval"
BTN_REMINDERS = "🔔 Eslatmalar"
BTN_BROADCAST = "📣 Xabarnoma"
BTN_USERS = "🛡 Foydalanuvchilar"
BTN_SETTINGS = "⚙️ Sozlamalar"
BTN_BACKUP = "💾 Bazani saqlash"
BTN_XLSX = "📄 Excel yuklab olish"
BTN_CSV = "🧾 CSV yuklab olish"
BTN_PDF = "📕 PDF yuklab olish"

STATUS_LABELS = {
    "present": "✅ Keldi",
    "absent": "❌ Kelmadi",
    "late": "⏰ Kechikdi",
}


def now_tz() -> datetime:
    return datetime.now(TZ)


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


def init_db():
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                full_name TEXT,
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
                UNIQUE(group_name, full_name)
            );
            CREATE TABLE IF NOT EXISTS attendance (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                group_name TEXT NOT NULL,
                student_name TEXT NOT NULL,
                att_date TEXT NOT NULL,
                status TEXT NOT NULL,
                UNIQUE(group_name, student_name, att_date)
            );
            CREATE TABLE IF NOT EXISTS schedules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                group_name TEXT NOT NULL,
                day_key TEXT NOT NULL,
                time_slot TEXT NOT NULL,
                subject TEXT NOT NULL,
                UNIQUE(group_name, day_key, time_slot, subject)
            );
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS reminder_logs (
                slot_key TEXT PRIMARY KEY,
                sent_at TEXT NOT NULL
            );
            INSERT OR IGNORE INTO settings (key, value) VALUES ('reminders_enabled', '1');
            INSERT OR IGNORE INTO settings (key, value) VALUES ('reminder_times', '15:50,17:50');
            INSERT OR IGNORE INTO settings (key, value) VALUES ('risk_threshold', '2');
            """
        )
        conn.commit()


def track_user(message: types.Message):
    u = message.from_user
    if not u:
        return
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO users (user_id, username, full_name, last_seen)
            VALUES (?, ?, ?, ?)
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


def get_setting(key: str, default: str = "") -> str:
    with get_conn() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default


def set_setting(key: str, value: str):
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )
        conn.commit()


def main_menu() -> types.ReplyKeyboardMarkup:
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row(BTN_GROUPS, BTN_EDIT)
    kb.row(BTN_SCHEDULE, BTN_REMINDERS)
    kb.row(BTN_BROADCAST, BTN_USERS)
    kb.row(BTN_SETTINGS, BTN_BACKUP)
    kb.row(BTN_XLSX, BTN_CSV, BTN_PDF)
    return kb


def schedule_days_kb() -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        *[
            types.InlineKeyboardButton(label, callback_data=f"sch_day:{key}")
            for key, label in DAYS_UZ
        ]
    )
    kb.add(
        types.InlineKeyboardButton("➕ Dars qo'shish", callback_data="sch_add"),
        types.InlineKeyboardButton("🗑 ID bo'yicha o'chirish", callback_data="sch_del"),
    )
    return kb


def format_schedule(day_key: str) -> str:
    label = dict(DAYS_UZ).get(day_key, day_key)
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, group_name, time_slot, subject FROM schedules WHERE day_key=? ORDER BY time_slot, group_name",
            (day_key,),
        ).fetchall()
    if not rows:
        return f"🗓 <b>{label}</b> uchun jadval hali kiritilmagan."
    lines = [f"🗓 <b>{label} jadvali:</b>\n"]
    for r in rows:
        lines.append(
            f"• ID <code>{r['id']}</code> | <code>{r['time_slot']}</code> | "
            f"<b>{r['group_name']}</b> — {r['subject']}"
        )
    return "\n".join(lines)


def fetch_attendance_rows():
    with get_conn() as conn:
        return conn.execute(
            """
            SELECT group_name, student_name, att_date, status
            FROM attendance
            ORDER BY att_date DESC, group_name, student_name
            """
        ).fetchall()


def fetch_risk_students(threshold: int):
    with get_conn() as conn:
        return conn.execute(
            """
            SELECT group_name, student_name, COUNT(*) AS absent_count
            FROM attendance
            WHERE status = 'absent'
            GROUP BY group_name, student_name
            HAVING absent_count >= ?
            ORDER BY absent_count DESC, student_name ASC
            """,
            (threshold,),
        ).fetchall()


@bot.message_handler(commands=["start"])
def cmd_start(message: types.Message):
    track_user(message)
    bot.send_message(
        message.chat.id,
        "✅ <b>Davomat boti faol</b> (barcha panellar va funksiyalar ochiq).\nKerakli bo'limni tanlang:",
        reply_markup=main_menu(),
    )


# 1. GURUHLAR
@bot.message_handler(func=lambda m: m.text == BTN_GROUPS)
def menu_groups(message: types.Message):
    track_user(message)
    with get_conn() as conn:
        groups = conn.execute(
            """
            SELECT g.id, g.name,
                   (SELECT COUNT(*) FROM students s WHERE s.group_name = g.name) AS cnt
            FROM groups_tbl g
            ORDER BY g.name
            """
        ).fetchall()

    text = "👥 <b>Guruhlar:</b>\n" + (
        "\n".join(f"• ID <code>{g['id']}</code> — <b>{g['name']}</b> ({g['cnt']} o'quvchi)" for g in groups)
        if groups
        else "Hali guruh yo'q."
    )
