import csv
import io
import os
import sqlite3
import threading
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import telebot
from openpyxl import Workbook
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from telebot import types

TOKEN = os.environ.get("BOT_TOKEN")
if not TOKEN:
    raise RuntimeError("BOT_TOKEN environment variable o'rnatilmagan!")

bot = telebot.TeleBot(TOKEN)
DB_PATH = os.environ.get("DB_PATH", "davomat.db")
TZ = ZoneInfo("Asia/Tashkent")

user_states = {}
reminder_sent_log = set()

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

LANG_NAMES = {
    "uz": "🇺🇿 O‘zbekcha",
    "ru": "🇷🇺 Русский",
    "en": "🇬🇧 English",
    "kk": "🇰🇿 Қазақша",
}

I18N = {
    "uz": {
        "welcome": "Davomat botiga xush kelibsiz!",
        "cancelled": "Amal bekor qilindi.",
        "main_menu": "Asosiy menyu:",
        "groups_panel": "Guruhlar paneli:",
        "settings_panel": "Sozlamalar paneli:",
        "history_panel": "Davomatlar tarixi:",
        "take_att": "📝 Davomat olish",
        "today_rep": "📊 Bugungi hisobot",
        "history": "🕒 Davomatlar tarixi",
        "groups": "👥 Guruhlar",
        "settings": "⚙️ Sozlamalar",
        "stats": "📈 Statistika",
        "reminders": "🔔 Eslatmalar",
        "notify": "📣 Xabarnoma",
        "edit_att": "✍️ Davomatni tahrirlash",
        "users": "🛡 Foydalanuvchilar",
        "backup": "🗄 Bazani saqlash",
        "schedule": "🗓 Jadval",
        "excel": "📑 Excel yuklab olish",
        "csv": "📁 CSV yuklab olish",
        "pdf": "📄 PDF yuklab olish",
        "cancel": "❌ Bekor qilish",
        "back": "⬅️ Orqaga",
        "add_group": "➕ Guruh qo‘shish",
        "list_groups": "📋 Guruhlar ro‘yxati",
        "add_student": "👤 O‘quvchi qo‘shish",
        "del_student": "👤 O‘quvchini o‘chirish",
        "del_group": "🗑 Guruhni o‘chirish",
        "rename_student": "✏️ O‘quvchi ismini almashtirish",
        "choose_lang": "🌐 Til tanlash",
        "no_records": "Yozuvlar topilmadi.",
        "ask_new_name": "Yangi ism-familiyani kiriting:",
        "reminder_q": "⏰ {slot} — Davomat qildizmi?",
        "yes": "Ha",
        "no": "Yo‘q",
    },
    "ru": {
        "welcome": "Добро пожаловать в бот посещаемости!",
        "cancelled": "Действие отменено.",
        "main_menu": "Главное меню:",
        "groups_panel": "Панель групп:",
        "settings_panel": "Панель настроек:",
        "history_panel": "История посещаемости:",
        "take_att": "📝 Отметить посещаемость",
        "today_rep": "📊 Отчёт за сегодня",
        "history": "🕒 История посещаемости",
        "groups": "👥 Группы",
        "settings": "⚙️ Настройки",
        "stats": "📈 Статистика",
        "reminders": "🔔 Напоминания",
        "notify": "📣 Уведомления",
        "edit_att": "✍️ Редактировать",
        "users": "🛡 Пользователи",
        "backup": "🗄 Бэкап БД",
        "schedule": "🗓 Расписание",
        "excel": "📑 Скачать Excel",
        "csv": "📁 Скачать CSV",
        "pdf": "📄 Скачать PDF",
        "cancel": "❌ Отмена",
        "back": "⬅️ Назад",
        "add_group": "➕ Добавить группу",
        "list_groups": "📋 Список групп",
        "add_student": "👤 Добавить ученика",
        "del_student": "👤 Удалить ученика",
        "del_group": "🗑 Удалить группу",
        "rename_student": "✏️ Изменить имя ученика",
        "choose_lang": "🌐 Выбор языка",
        "no_records": "Записи не найдены.",
        "ask_new_name": "Введите новое имя и фамилию:",
        "reminder_q": "⏰ {slot} — Вы отметили посещаемость?",
        "yes": "Да",
        "no": "Нет",
    },
    "en": {
        "welcome": "Welcome to the Attendance Bot!",
        "cancelled": "Action cancelled.",
        "main_menu": "Main menu:",
        "groups_panel": "Groups panel:",
        "settings_panel": "Settings panel:",
        "history_panel": "Attendance history:",
        "take_att": "📝 Take attendance",
        "today_rep": "📊 Today's report",
        "history": "🕒 Attendance history",
        "groups": "👥 Groups",
        "settings": "⚙️ Settings",
        "stats": "📈 Statistics",
        "reminders": "🔔 Reminders",
        "notify": "📣 Notifications",
        "edit_att": "✍️ Edit attendance",
        "users": "🛡 Users",
        "backup": "🗄 Backup DB",
        "schedule": "🗓 Schedule",
        "excel": "📑 Download Excel",
        "csv": "📁 Download CSV",
        "pdf": "📄 Download PDF",
        "cancel": "❌ Cancel",
        "back": "⬅️ Back",
        "add_group": "➕ Add group",
        "list_groups": "📋 Groups list",
        "add_student": "👤 Add student",
        "del_student": "👤 Delete student",
        "del_group": "🗑 Delete group",
        "rename_student": "✏️ Rename student",
        "choose_lang": "🌐 Choose language",
        "no_records": "No records found.",
        "ask_new_name": "Enter new full name:",
        "reminder_q": "⏰ {slot} — Did you take attendance?",
        "yes": "Yes",
        "no": "No",
    },
    "kk": {
        "welcome": "Қатысу ботына қош келдіңіз!",
        "cancelled": "Әрекет тоқтатылды.",
        "main_menu": "Негізгі мәзір:",
        "groups_panel": "Топтар панелі:",
        "settings_panel": "Баптаулар панелі:",
        "history_panel": "Қатысу тарихы:",
        "take_att": "📝 Қатысуды белгілеу",
        "today_rep": "📊 Бүгінгі есеп",
        "history": "🕒 Қатысу тарихы",
        "groups": "👥 Топтар",
        "settings": "⚙️ Баптаулар",
        "stats": "📈 Статистика",
        "reminders": "🔔 Еске салулар",
        "notify": "📣 Хабарландыру",
        "edit_att": "✍️ Түзету",
        "users": "🛡 Пайдаланушылар",
        "backup": "🗄 Базаны сақтау",
        "schedule": "🗓 Кесте",
        "excel": "📑 Excel жүктеу",
        "csv": "📁 CSV жүктеу",
        "pdf": "📄 PDF жүктеу",
        "cancel": "❌ Болдырмау",
        "back": "⬅️ Артқа",
        "add_group": "➕ Топ қосу",
        "list_groups": "📋 Топтар тізімі",
        "add_student": "👤 Оқушы қосу",
        "del_student": "👤 Оқушыны өшіру",
        "del_group": "🗑 Топты өшіру",
        "rename_student": "✏️ Оқушы атын өзгерту",
        "choose_lang": "🌐 Тіл таңдау",
        "no_records": "Жазбалар табылмады.",
        "ask_new_name": "Жаңа аты-жөнін енгізіңіз:",
        "reminder_q": "⏰ {slot} — Қатысуды белгіледіңіз бе?",
        "yes": "Иә",
        "no": "Жоқ",
    },
}


def get_conn():
    db_dir = os.path.dirname(DB_PATH)
    if db_dir:
        os.makedirs(db_dir, exist_ok=True)
    return sqlite3.connect(DB_PATH)


def init_db():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS attendance (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            group_name TEXT,
            student_name TEXT,
            status TEXT,
            date TEXT
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS groups (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE,
            created_at TEXT
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            group_id INTEGER,
            full_name TEXT,
            FOREIGN KEY (group_id) REFERENCES groups (id) ON DELETE CASCADE
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS subscribers (
            chat_id INTEGER PRIMARY KEY,
            added_at TEXT
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS reminder_answers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id INTEGER,
            slot TEXT,
            answer TEXT,
            created_at TEXT
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS user_settings (
            user_id INTEGER PRIMARY KEY,
            lang TEXT DEFAULT 'uz'
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS user_roles (
            user_id INTEGER PRIMARY KEY,
            role TEXT DEFAULT 'admin'
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS reminder_config (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            enabled INTEGER DEFAULT 1,
            slots TEXT DEFAULT '15:50,17:50'
        )
        """
    )
    cur.execute("INSERT OR IGNORE INTO reminder_config (id, enabled, slots) VALUES (1, 1, '15:50,17:50')")
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS group_schedules (
            group_id INTEGER PRIMARY KEY,
            days TEXT DEFAULT 'Mon,Tue,Wed,Thu,Fri,Sat'
        )
        """
    )
    conn.commit()
    conn.close()


def ensure_role_on_start(user_id: int):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO user_roles (user_id, role) VALUES (?, 'admin')
        ON CONFLICT(user_id) DO UPDATE SET role = 'admin'
        """,
        (user_id,),
    )
    conn.commit()
    conn.close()
    return "admin"


def get_lang(user_id: int) -> str:
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT lang FROM user_settings WHERE user_id = ?", (user_id,))
    row = cur.fetchone()
    conn.close()
    return row[0] if row and row[0] in I18N else "uz"


def set_lang(user_id: int, lang: str):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO user_settings (user_id, lang) VALUES (?, ?)
        ON CONFLICT(user_id) DO UPDATE SET lang = excluded.lang
        """,
        (user_id, lang if lang in I18N else "uz"),
    )
    conn.commit()
    conn.close()


def t(user_id: int, key: str) -> str:
    lang = get_lang(user_id)
    return I18N.get(lang, I18N["uz"]).get(key, I18N["uz"][key])


def is_any(text: str, key: str) -> bool:
    return text in {lang_map.get(key) for lang_map in I18N.values()}


def register_subscriber(chat_id: int):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "INSERT OR IGNORE INTO subscribers (chat_id, added_at) VALUES (?, ?)",
        (chat_id, datetime.now(TZ).strftime("%Y-%m-%d %H:%M")),
    )
    conn.commit()
    conn.close()


def main_menu(uid: int):
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row(t(uid, "take_att"), t(uid, "today_rep"))
    kb.row(t(uid, "stats"), t(uid, "history"))
    kb.row(t(uid, "groups"), t(uid, "edit_att"))
    kb.row(t(uid, "schedule"), t(uid, "reminders"))
    kb.row(t(uid, "notify"), t(uid, "users"))
    kb.row(t(uid, "settings"), t(uid, "backup"))
    kb.row(t(uid, "excel"), t(uid, "csv"), t(uid, "pdf"))
    kb.row(t(uid, "cancel"))
    return kb


def groups_menu(uid: int):
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row(t(uid, "add_group"), t(uid, "list_groups"))
    kb.row(t(uid, "add_student"), t(uid, "del_student"))
    kb.row(t(uid, "del_group"), t(uid, "back"))
    return kb


def settings_menu(uid: int):
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row(t(uid, "rename_student"), t(uid, "choose_lang"))
    kb.row(t(uid, "back"))
    return kb


def attendance_kb(session_id: int, student_id: int):
    kb = types.InlineKeyboardMarkup(row_width=3)
    kb.add(
        types.InlineKeyboardButton("✅ Keldi", callback_data=f"att:{session_id}:{student_id}:Keldi"),
        types.InlineKeyboardButton("📄 Sababli", callback_data=f"att:{session_id}:{student_id}:Sababli"),
        types.InlineKeyboardButton("❌ Kemadi", callback_data=f"att:{session_id}:{student_id}:Kemadi"),
    )
    return kb


def reminder_kb(slot: str, uid: int):
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton(t(uid, "yes"), callback_data=f"rem:{slot}:Ha"),
        types.InlineKeyboardButton(t(uid, "no"), callback_data=f"rem:{slot}:Yoq"),
    )
    return kb


@bot.message_handler(commands=["start"])
def cmd_start(message):
    uid = message.from_user.id
    role = ensure_role_on_start(uid)
    register_subscriber(message.chat.id)
    user_states.pop(uid, None)
    bot.send_message(
        message.chat.id,
        f"{t(uid, 'welcome')}\nRole: <b>{role}</b>",
        parse_mode="HTML",
        reply_markup=main_menu(uid),
    )


@bot.message_handler(func=lambda m: is_any(m.text or "", "cancel") or is_any(m.text or "", "back"))
def back_or_cancel(message):
    uid = message.from_user.id
    user_states.pop(uid, None)
    bot.send_message(message.chat.id, t(uid, "main_menu"), reply_markup=main_menu(uid))


@bot.message_handler(func=lambda m: is_any(m.text or "", "groups"))
def open_groups(message):
    uid = message.from_user.id
    bot.send_message(message.chat.id, t(uid, "groups_panel"), reply_markup=groups_menu(uid))


@bot.message_handler(func=lambda m: is_any(m.text or "", "add_group"))
def ask_add_group(message):
    uid = message.from_user.id
    user_states[uid] = {"step": "add_group"}
    bot.send_message(message.chat.id, "Guruh nomi:")


@bot.message_handler(func=lambda m: user_states.get(m.from_user.id, {}).get("step") == "add_group")
def save_group(message):
    uid = message.from_user.id
    user_states.pop(uid, None)
    name = (message.text or "").strip()
    if not name:
        return
    conn = get_conn()
    cur = conn.cursor()
    try:
        cur.execute("INSERT INTO groups (name, created_at) VALUES (?, ?)", (name, datetime.now(TZ).strftime("%Y-%m-%d %H:%M")))
        gid = cur.lastrowid
        cur.execute("INSERT OR IGNORE INTO group_schedules (group_id, days) VALUES (?, 'Mon,Tue,Wed,Thu,Fri,Sat')", (gid,))
        conn.commit()
        bot.send_message(message.chat.id, f"✅ {name}", reply_markup=groups_menu(uid))
    except sqlite3.IntegrityError:
        bot.send_message(message.chat.id, "⚠️ Duplicate", reply_markup=groups_menu(uid))
    finally:
        conn.close()


@bot.message_handler(func=lambda m: is_any(m.text or "", "list_groups"))
def list_groups(message):
    uid = message.from_user.id
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "SELECT g.name, COUNT(s.id) FROM groups g LEFT JOIN students s ON s.group_id = g.id GROUP BY g.id ORDER BY g.name"
    )
    rows = cur.fetchall()
    conn.close()
    text = "\n".join(f"• {n} — {c}" for n, c in rows) if rows else t(uid, "no_records")
    bot.send_message(message.chat.id, text, reply_markup=groups_menu(uid))


@bot.message_handler(func=lambda m: is_any(m.text or "", "add_student"))
def ask_add_student(message):
    uid = message.from_user.id
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT id, name FROM groups ORDER BY name")
    groups = cur.fetchall()
    conn.close()
    kb = types.InlineKeyboardMarkup(row_width=1)
    for gid, name in groups:
        kb.add(types.InlineKeyboardButton(name, callback_data=f"add_stu_grp:{gid}"))
    bot.send_message(message.chat.id, t(uid, "groups"), reply_markup=kb)


@bot.callback_query_handler(func=lambda c: c.data.startswith("add_stu_grp:"))
def on_add_stu_grp(call):
    gid = int(call.data.split(":")[1])
    user_states[call.from_user.id] = {"step": "add_student", "gid": gid}
    bot.answer_callback_query(call.id)
    bot.send_message(call.message.chat.id, t(call.from_user.id, "ask_new_name"))


@
