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
        "no_perm": "⛔ Sizda bu amal uchun ruxsat yo‘q.",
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
        "no_perm": "⛔ Недостаточно прав.",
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
        "no_perm": "⛔ Permission denied.",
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
        "no_perm": "⛔ Рұқсат жоқ.",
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
            role TEXT DEFAULT 'editor'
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
    cur.execute("SELECT COUNT(*) FROM user_roles")
    total = cur.fetchone()[0]
    cur.execute("SELECT role FROM user_roles WHERE user_id = ?", (user_id,))
    row = cur.fetchone()
    if not row:
        role = "admin" if total == 0 else "editor"
        cur.execute("INSERT INTO user_roles (user_id, role) VALUES (?, ?)", (user_id, role))
        conn.commit()
        role_val = role
    else:
        role_val = row[0]
    conn.close()
    return role_val


def get_role(user_id: int) -> str:
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT role FROM user_roles WHERE user_id = ?", (user_id,))
    row = cur.fetchone()
    conn.close()
    return row[0] if row else "editor"


def has_role(user_id: int, allowed: set) -> bool:
    return get_role(user_id) in allowed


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


# --- Guruhlar ---
@bot.message_handler(func=lambda m: is_any(m.text or "", "groups"))
def open_groups(message):
    uid = message.from_user.id
    bot.send_message(message.chat.id, t(uid, "groups_panel"), reply_markup=groups_menu(uid))


@bot.message_handler(func=lambda m: is_any(m.text or "", "add_group"))
def ask_add_group(message):
    uid = message.from_user.id
    if not has_role(uid, {"admin", "editor"}):
        bot.send_message(message.chat.id, t(uid, "no_perm"))
        return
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
    if not has_role(uid, {"admin", "editor"}):
        bot.send_message(message.chat.id, t(uid, "no_perm"))
        return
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


@bot.message_handler(func=lambda m: user_states.get(m.from_user.id, {}).get("step") == "add_student")
def save_student(message):
    uid = message.from_user.id
    st = user_states.pop(uid, None)
    name = (message.text or "").strip()
    if not name:
        return
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("INSERT INTO students (group_id, full_name) VALUES (?, ?)", (st["gid"], name))
    conn.commit()
    conn.close()
    bot.send_message(message.chat.id, f"✅ {name}", reply_markup=groups_menu(uid))


@bot.message_handler(func=lambda m: is_any(m.text or "", "del_student"))
def ask_del_student(message):
    uid = message.from_user.id
    if not has_role(uid, {"admin"}):
        bot.send_message(message.chat.id, t(uid, "no_perm"))
        return
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT id, name FROM groups ORDER BY name")
    groups = cur.fetchall()
    conn.close()
    kb = types.InlineKeyboardMarkup(row_width=1)
    for gid, name in groups:
        kb.add(types.InlineKeyboardButton(name, callback_data=f"del_stu_grp:{gid}"))
    bot.send_message(message.chat.id, t(uid, "groups"), reply_markup=kb)


@bot.callback_query_handler(func=lambda c: c.data.startswith("del_stu_grp:"))
def on_del_stu_grp(call):
    gid = int(call.data.split(":")[1])
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT id, full_name FROM students WHERE group_id = ? ORDER BY full_name", (gid,))
    students = cur.fetchall()
    conn.close()
    kb = types.InlineKeyboardMarkup(row_width=1)
    for sid, name in students:
        kb.add(types.InlineKeyboardButton(f"❌ {name}", callback_data=f"del_stu:{sid}"))
    bot.answer_callback_query(call.id)
    bot.edit_message_text(t(call.from_user.id, "del_student"), call.message.chat.id, call.message.message_id, reply_markup=kb)


@bot.callback_query_handler(func=lambda c: c.data.startswith("del_stu:"))
def on_del_stu(call):
    sid = int(call.data.split(":")[1])
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("DELETE FROM students WHERE id = ?", (sid,))
    conn.commit()
    conn.close()
    bot.answer_callback_query(call.id, "OK")
    bot.edit_message_text("🗑", call.message.chat.id, call.message.message_id)


@bot.message_handler(func=lambda m: is_any(m.text or "", "del_group"))
def ask_del_group(message):
    uid = message.from_user.id
    if not has_role(uid, {"admin"}):
        bot.send_message(message.chat.id, t(uid, "no_perm"))
        return
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT id, name FROM groups ORDER BY name")
    groups = cur.fetchall()
    conn.close()
    kb = types.InlineKeyboardMarkup(row_width=1)
    for gid, name in groups:
        kb.add(types.InlineKeyboardButton(f"❌ {name}", callback_data=f"del_grp:{gid}"))
    bot.send_message(message.chat.id, t(uid, "del_group"), reply_markup=kb)


@bot.callback_query_handler(func=lambda c: c.data.startswith("del_grp:"))
def on_del_grp(call):
    gid = int(call.data.split(":")[1])
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("DELETE FROM students WHERE group_id = ?", (gid,))
    cur.execute("DELETE FROM group_schedules WHERE group_id = ?", (gid,))
    cur.execute("DELETE FROM groups WHERE id = ?", (gid,))
    conn.commit()
    conn.close()
    bot.answer_callback_query(call.id, "OK")
    bot.edit_message_text("🗑", call.message.chat.id, call.message.message_id)


# --- Statistika ---
@bot.message_handler(func=lambda m: is_any(m.text or "", "stats"))
def show_stats(message):
    uid = message.from_user.id
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT status, COUNT(*) FROM attendance GROUP BY status")
    totals = dict(cur.fetchall())
    total_all = sum(totals.values()) or 1
    cur.execute(
        "SELECT student_name, COUNT(*) FROM attendance WHERE status = 'Kemadi' GROUP BY student_name ORDER BY COUNT(*) DESC LIMIT 5"
    )
    absent_top = cur.fetchall()
    conn.close()

    lines = [
        "📈 Statistika:",
        f"• Keldi: {totals.get('Keldi', 0)} ({totals.get('Keldi', 0)*100//total_all}%)",
        f"• Sababli: {totals.get('Sababli', 0)} ({totals.get('Sababli', 0)*100//total_all}%)",
        f"• Kemadi: {totals.get('Kemadi', 0)} ({totals.get('Kemadi', 0)*100//total_all}%)",
    ]
    if absent_top:
        lines.append("Top Kemadi:")
        lines.extend(f"  - {n}: {c}" for n, c in absent_top)
    bot.send_message(message.chat.id, "\n".join(lines), reply_markup=main_menu(uid))


# --- Davomatni tahrirlash ---
@bot.message_handler(func=lambda m: is_any(m.text or "", "edit_att"))
def open_edit_att(message):
    uid = message.from_user.id
    if not has_role(uid, {"admin", "editor"}):
        bot.send_message(message.chat.id, t(uid, "no_perm"))
        return
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT id, group_name, student_name, status FROM attendance ORDER BY id DESC LIMIT 10")
    rows = cur.fetchall()
    conn.close()
    if not rows:
        bot.send_message(message.chat.id, t(uid, "no_records"))
        return
    kb = types.InlineKeyboardMarkup(row_width=1)
    for aid, g, s, st in rows:
        kb.add(types.InlineKeyboardButton(f"#{aid} {g} — {s} ({st})", callback_data=f"edit_pick:{aid}"))
    bot.send_message(message.chat.id, t(uid, "edit_att"), reply_markup=kb)


@bot.callback_query_handler(func=lambda c: c.data.startswith("edit_pick:"))
def on_edit_pick(call):
    aid = int(call.data.split(":")[1])
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton("✅ Keldi", callback_data=f"edit_set:{aid}:Keldi"),
        types.InlineKeyboardButton("📄 Sababli", callback_data=f"edit_set:{aid}:Sababli"),
        types.InlineKeyboardButton("❌ Kemadi", callback_data=f"edit_set:{aid}:Kemadi"),
        types.InlineKeyboardButton("🗑 O‘chirish", callback_data=f"edit_del:{aid}"),
    )
    bot.answer_callback_query(call.id)
    bot.edit_message_text(f"#{aid}", call.message.chat.id, call.message.message_id, reply_markup=kb)


@bot.callback_query_handler(func=lambda c: c.data.startswith("edit_set:"))
def on_edit_set(call):
    _, aid_s, status = call.data.split(":")
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("UPDATE attendance SET status = ? WHERE id = ?", (status, int(aid_s)))
    conn.commit()
    conn.close()
    bot.answer_callback_query(call.id, status)
    bot.edit_message_text(f"✅ #{aid_s} -> {status}", call.message.chat.id, call.message.message_id)


@bot.callback_query_handler(func=lambda c: c.data.startswith("edit_del:"))
def on_edit_del(call):
    aid = int(call.data.split(":")[1])
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("DELETE FROM attendance WHERE id = ?", (aid,))
    conn.commit()
    conn.close()
    bot.answer_callback_query(call.id, "OK")
    bot.edit_message_text(f"🗑 #{aid}", call.message.chat.id, call.message.message_id)


# --- Jadval ---
@bot.message_handler(func=lambda m: is_any(m.text or "", "schedule"))
def open_schedule(message):
    uid = message.from_user.id
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT id, name FROM groups ORDER BY name")
    groups = cur.fetchall()
    conn.close()
    kb = types.InlineKeyboardMarkup(row_width=1)
    for gid, name in groups:
        kb.add(types.InlineKeyboardButton(name, callback_data=f"sched_grp:{gid}"))
    bot.send_message(message.chat.id, t(uid, "schedule"), reply_markup=kb)


@bot.callback_query_handler(func=lambda c: c.data.startswith("sched_grp:"))
def on_sched_grp(call):
    gid = int(call.data.split(":")[1])
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT days FROM group_schedules WHERE group_id = ?", (gid,))
    row = cur.fetchone()
    conn.close()
    active = set((row[0] if row else "Mon,Tue,Wed,Thu,Fri,Sat").split(","))
    kb = types.InlineKeyboardMarkup(row_width=4)
    buttons = [
        types.InlineKeyboardButton(f"{'✅' if d in active else '⬜'} {d}", callback_data=f"sched_tog:{gid}:{d}")
        for d in DAYS
    ]
    kb.add(*buttons)
    bot.answer_callback_query(call.id)
    bot.edit_message_text("Dars kunlari:", call.message.chat.id, call.message.message_id, reply_markup=kb)


@bot.callback_query_handler(func=lambda c: c.data.startswith("sched_tog:"))
def on_sched_tog(call):
    _, gid_s, day = call.data.split(":")
    gid = int(gid_s)
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT days FROM group_schedules WHERE group_id = ?", (gid,))
    row = cur.fetchone()
    active = set((row[0] if row and row[0] else "").split(",")) - {""}
    if day in active:
        active.remove(day)
    else:
        active.add(day)
    new_days = ",".join(d for d in DAYS if d in active)
    cur.execute(
        "INSERT INTO group_schedules (group_id, days) VALUES (?, ?) ON CONFLICT(group_id) DO UPDATE SET days = excluded.days",
        (gid, new_days),
    )
    conn.commit()
    conn.close()
    kb = types.InlineKeyboardMarkup(row_width=4)
    kb.add(
        *[
            types.InlineKeyboardButton(f"{'✅' if d in active else '⬜'} {d}", callback_data=f"sched_tog:{gid}:{d}")
            for d in DAYS
        ]
    )
    bot.answer_callback_query(call.id, new_days or "—")
    bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=kb)


# --- Eslatmalar nazorati ---
@bot.message_handler(func=lambda m: is_any(m.text or "", "reminders"))
def open_reminders(message):
    uid = message.from_user.id
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT enabled, slots FROM reminder_config WHERE id = 1")
    enabled, slots = cur.fetchone()
    cur.execute("SELECT slot, answer, created_at FROM reminder_answers ORDER BY id DESC LIMIT 8")
    ans = cur.fetchall()
    conn.close()

    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton("Toggle ON/OFF", callback_data="rem_cfg:toggle"),
        types.InlineKeyboardButton("Set 15:50,17:50", callback_data="rem_cfg:default"),
    )
    text = f"🔔 Enabled: {bool(enabled)} | Slots: {slots}\n" + "\n".join(
        f"• [{dt}] {sl}: {a}" for sl, a, dt in ans
    )
    bot.send_message(message.chat.id, text, reply_markup=kb)


@bot.callback_query_handler(func=lambda c: c.data.startswith("rem_cfg:"))
def on_rem_cfg(call):
    if not has_role(call.from_user.id, {"admin"}):
        bot.answer_callback_query(call.id, "Admin only")
        return
    action = call.data.split(":")[1]
    conn = get_conn()
    cur = conn.cursor()
    if action == "toggle":
        cur.execute("UPDATE reminder_config SET enabled = CASE WHEN enabled = 1 THEN 0 ELSE 1 END WHERE id = 1")
    else:
        cur.execute("UPDATE reminder_config SET slots = '15:50,17:50' WHERE id = 1")
    conn.commit()
    conn.close()
    bot.answer_callback_query(call.id, "OK")
    bot.edit_message_text("✅ Updated", call.message.chat.id, call.message.message_id)


# --- Xabarnoma ---
@bot.message_handler(func=lambda m: is_any(m.text or "", "notify"))
def open_notify(message):
    uid = message.from_user.id
    if not has_role(uid, {"admin", "editor"}):
        bot.send_message(message.chat.id, t(uid, "no_perm"))
        return
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "SELECT student_name, COUNT(*) FROM attendance WHERE status = 'Kemadi' GROUP BY student_name HAVING COUNT(*) >= 2"
    )
    risk = cur.fetchall()
    conn.close()
    text = "📣 Risk (2+ Kemadi):\n" + ("\n".join(f"• {n}: {c}" for n, c in risk) if risk else "Yo‘q")
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("📤 Barchaga ogohlantirish yuborish", callback_data="send_risk_alert"))
    bot.send_message(message.chat.id, text, reply_markup=kb)


@bot.callback_query_handler(func=lambda c: c.data == "send_risk_alert")
def on_send_risk_alert(call):
    if not has_role(call.from_user.id, {"admin"}):
        bot.answer_callback_query(call.id, "Admin only")
        return
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT chat_id FROM subscribers")
    chats = [r[0] for r in cur.fetchall()]
    cur.execute(
        "SELECT student_name, COUNT(*) FROM attendance WHERE status = 'Kemadi' GROUP BY student_name HAVING COUNT(*) >= 2"
    )
    risk = cur.fetchall()
    conn.close()
    msg = "📣 Diqqat! Ketma-ket/ko‘p dars qoldirganlar:\n" + ("\n".join(f"• {n} ({c})" for n, c in risk) if risk else "Yo‘q")
    for cid in chats:
        try:
            bot.send_message(cid, msg)
        except Exception:
            pass
    bot.answer_callback_query(call.id, "Sent")


# --- Foydalanuvchilar / Rollar ---
@bot.message_handler(func=lambda m: is_any(m.text or "", "users"))
def open_users(message):
    uid = message.from_user.id
    if not has_role(uid, {"admin"}):
        bot.send_message(message.chat.id, t(uid, "no_perm"))
        return
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT user_id, role FROM user_roles ORDER BY user_id")
    rows = cur.fetchall()
    conn.close()
    text = "🛡 Users:\n" + "\n".join(f"• {u}: {r}" for u, r in rows)
    user_states[uid] = {"step": "set_role"}
    bot.send_message(message.chat.id, text + "\n\nFormat: USER_ID admin|editor|viewer")


@bot.message_handler(func=lambda m: user_states.get(m.from_user.id, {}).get("step") == "set_role")
def save_role(message):
    uid = message.from_user.id
    user_states.pop(uid, None)
    parts = (message.text or "").strip().split()
    if len(parts) != 2 or parts[1] not in {"admin", "editor", "viewer"}:
        return
    target_id, role = int(parts[0]), parts[1]
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO user_roles (user_id, role) VALUES (?, ?) ON CONFLICT(user_id) DO UPDATE SET role = excluded.role",
        (target_id, role),
    )
    conn.commit()
    conn.close()
    bot.send_message(message.chat.id, f"✅ {target_id} -> {role}", reply_markup=main_menu(uid))


# --- Bazani saqlash (Backup) ---
@bot.message_handler(func=lambda m: is_any(m.text or "", "backup"))
def send_backup(message):
    uid = message.from_user.id
    if not has_role(uid, {"admin"}):
        bot.send_message(message.chat.id, t(uid, "no_perm"))
        return
    if not os.path.exists(DB_PATH):
        bot.send_message(message.chat.id, t(uid, "no_records"))
        return
    with open(DB_PATH, "rb") as f:
        buf = io.BytesIO(f.read())
    buf.name = f"davomat_backup_{datetime.now(TZ).strftime('%Y-%m-%d')}.db"
    bot.send_document(message.chat.id, buf, reply_markup=main_menu(uid))


# --- Sozlamalar (Til + Ism almashtirish) ---
@bot.message_handler(func=lambda m: is_any(m.text or "", "settings"))
def open_settings(message):
    uid = message.from_user.id
    bot.send_message(message.chat.id, t(uid, "settings_panel"), reply_markup=settings_menu(uid))


@bot.message_handler(func=lambda m: is_any(m.text or "", "choose_lang"))
def ask_lang(message):
    uid = message.from_user.id
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(*[types.InlineKeyboardButton(v, callback_data=f"set_lang:{k}") for k, v in LANG_NAMES.items()])
    bot.send_message(message.chat.id, t(uid, "choose_lang"), reply_markup=kb)


@bot.callback_query_handler(func=lambda c: c.data.startswith("set_lang:"))
def on_set_lang(call):
    uid = call.from_user.id
    lang = call.data.split(":")[1]
    set_lang(uid, lang)
    bot.answer_callback_query(call.id, LANG_NAMES.get(lang, lang))
    bot.send_message(call.message.chat.id, t(uid, "main_menu"), reply_markup=main_menu(uid))


@bot.message_handler(func=lambda m: is_any(m.text or "", "rename_student"))
def ask_rename_grp(message):
    uid = message.from_user.id
    if not has_role(uid, {"admin", "editor"}):
        bot.send_message(message.chat.id, t(uid, "no_perm"))
        return
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT id, name FROM groups ORDER BY name")
    groups = cur.fetchall()
    conn.close()
    kb = types.InlineKeyboardMarkup(row_width=1)
    for gid, name in groups:
        kb.add(types.InlineKeyboardButton(name, callback_data=f"ren_grp:{gid}"))
    bot.send_message(message.chat.id, t(uid, "groups"), reply_markup=kb)


@bot.callback_query_handler(func=lambda c: c.data.startswith("ren_grp:"))
def on_ren_grp(call):
    gid = int(call.data.split(":")[1])
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT id, full_name FROM students WHERE group_id = ? ORDER BY full_name", (gid,))
    students = cur.fetchall()
    conn.close()
    kb = types.InlineKeyboardMarkup(row_width=1)
    for sid, name in students:
        kb.add(types.InlineKeyboardButton(f"✏️ {name}", callback_data=f"ren_stu:{sid}"))
    bot.answer_callback_query(call.id)
    bot.edit_message_text(t(call.from_user.id, "rename_student"), call.message.chat.id, call.message.message_id, reply_markup=kb)


@bot.callback_query_handler(func=lambda c: c.data.startswith("ren_stu:"))
def on_ren_stu(call):
    sid = int(call.data.split(":")[1])
    user_states[call.from_user.id] = {"step": "rename_stu", "sid": sid}
    bot.answer_callback_query(call.id)
    bot.send_message(call.message.chat.id, t(call.from_user.id, "ask_new_name"))


@bot.message_handler(func=lambda m: user_states.get(m.from_user.id, {}).get("step") == "rename_stu")
def save_rename_stu(message):
    uid = message.from_user.id
    st = user_states.pop(uid, None)
    new_name = (message.text or "").strip()
    if not new_name:
        return
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("UPDATE students SET full_name = ? WHERE id = ?", (new_name, st["sid"]))
    conn.commit()
    conn.close()
    bot.send_message(message.chat.id, f"✅ {new_name}", reply_markup=settings_menu(uid))


# --- Davomatlar tarixi ---
@bot.message_handler(func=lambda m: is_any(m.text or "", "history"))
def show_history(message):
    uid = message.from_user.id
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT group_name, student_name, status, date FROM attendance ORDER BY id DESC LIMIT 20")
    rows = cur.fetchall()
    conn.close()
    text = "\n".join(f"• [{d}] {g} — {s}: {st}" for g, s, st, d in rows) if rows else t(uid, "no_records")
    bot.send_message(message.chat.id, text, reply_markup=main_menu(uid))


# --- Davomat olish (bitta-bitta) ---
def send_student_card(chat_id: int, uid: int):
    state = user_states.get(uid)
    if not state or state.get("step") != "att":
        return
    students = state["students"]
    idx = state["idx"]
    if idx >= len(students):
        user_states.pop(uid, None)
        bot.send_message(chat_id, f"✅ {state['group_name']}", reply_markup=main_menu(uid))
        return
    sid, name = students[idx]
    bot.send_message(
        chat_id,
        f"Guruh: <b>{state['group_name']}</b> ({idx+1}/{len(students)})\nIsm: <b>{name}</b>",
        parse_mode="HTML",
        reply_markup=attendance_kb(state["session_id"], sid),
    )


@bot.message_handler(func=lambda m: is_any(m.text or "", "take_att"))
def start_att(message):
    uid = message.from_user.id
    if not has_role(uid, {"admin", "editor"}):
        bot.send_message(message.chat.id, t(uid, "no_perm"))
        return
    register_subscriber(message.chat.id)
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT id, name FROM groups ORDER BY name")
    groups = cur.fetchall()
    conn.close()
    kb = types.InlineKeyboardMarkup(row_width=1)
    for gid, name in groups:
        kb.add(types.InlineKeyboardButton(name, callback_data=f"att_grp:{gid}"))
    bot.send_message(message.chat.id, t(uid, "take_att"), reply_markup=kb)


@bot.callback_query_handler(func=lambda c: c.data.startswith("att_grp:"))
def on_att_grp(call):
    gid = int(call.data.split(":")[1])
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT name FROM groups WHERE id = ?", (gid,))
    row = cur.fetchone()
    if not row:
        conn.close()
        return
    gname = row[0]
    cur.execute("SELECT id, full_name FROM students WHERE group_id = ? ORDER BY id", (gid,))
    students = cur.fetchall()
    conn.close()
    if not students:
        bot.answer_callback_query(call.id)
        return
    user_states[call.from_user.id] = {
        "step": "att",
        "session_id": int(datetime.now(TZ).timestamp()),
        "group_name": gname,
        "students": students,
        "idx": 0,
    }
    bot.answer_callback_query(call.id)
    bot.edit_message_text(f"📋 <b>{gname}</b>", call.message.chat.id, call.message.message_id, parse_mode="HTML")
    send_student_card(call.message.chat.id, call.from_user.id)


@bot.callback_query_handler(func=lambda c: c.data.startswith("att:"))
def on_att_mark(call):
    _, sess_s, sid_s, status = call.data.split(":")
    uid = call.from_user.id
    state = user_states.get(uid)
    if not state or state.get("session_id") != int(sess_s):
        bot.answer_callback_query(call.id)
        return
    students = state["students"]
    idx = state["idx"]
    if idx >= len(students) or students[idx][0] != int(sid_s):
        bot.answer_callback_query(call.id)
        return
    _, name = students[idx]
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO attendance (group_name, student_name, status, date) VALUES (?, ?, ?, ?)",
        (state["group_name"], name, status, datetime.now(TZ).strftime("%Y-%m-%d %H:%M")),
    )
    conn.commit()
    conn.close()
    icon = {"Keldi": "✅", "Sababli": "📄", "Kemadi": "❌"}.get(status, "")
    bot.edit_message_text(
        f"Guruh: <b>{state['group_name']}</b> ({idx+1}/{len(students)})\nIsm: <b>{name}</b> — {icon} <b>{status}</b>",
        call.message.chat.id,
        call.message.message_id,
        parse_mode="HTML",
    )
    state["idx"] += 1
    bot.answer_callback_query(call.id, status)
    send_student_card(call.message.chat.id, uid)


@bot.callback_query_handler(func=lambda c: c.data.startswith("rem:"))
def on_rem_ans(call):
    _, slot, ans = call.data.split(":")
    label = "Ha" if ans == "Ha" else "Yo‘q"
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO reminder_answers (chat_id, slot, answer, created_at) VALUES (?, ?, ?, ?)",
        (call.message.chat.id, slot, label, datetime.now(TZ).strftime("%Y-%m-%d %H:%M")),
    )
    conn.commit()
    conn.close()
    bot.answer_callback_query(call.id, label)
    bot.edit_message_text(f"⏰ {slot} — <b>{label}</b>", call.message.chat.id, call.message.message_id, parse_mode="HTML")


@bot.message_handler(func=lambda m: is_any(m.text or "", "today_rep"))
def today_rep(message):
    uid = message.from_user.id
    today = datetime.now(TZ).strftime("%Y-%m-%d")
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "SELECT group_name, status, COUNT(*) FROM attendance WHERE date LIKE ? GROUP BY group_name, status",
        (f"{today}%",),
    )
    rows = cur.fetchall()
    conn.close()
    if not rows:
        bot.send_message(message.chat.id, t(uid, "no_records"), reply_markup=main_menu(uid))
        return
    grouped = {}
    for g, st, c in rows:
        grouped.setdefault(g, {"Keldi": 0, "Sababli": 0, "Kemadi": 0})
        grouped[g][st] = c
    lines = [f"📊 {today}:"] + [
        f"• {g}: Keldi {d['Keldi']} | Sababli {d['Sababli']} | Kemadi {d['Kemadi']}" for g, d in grouped.items()
    ]
    bot.send_message(message.chat.id, "\n".join(lines), reply_markup=main_menu(uid))


# --- Eksportlar ---
def fetch_rows():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT id, group_name, student_name, status, date FROM attendance ORDER BY id DESC")
    rows = cur.fetchall()
    conn.close()
    return rows


@bot.message_handler(func=lambda m: is_any(m.text or "", "excel"))
def exp_excel(message):
    uid = message.from_user.id
    wb = Workbook()
    ws = wb.active
    ws.title = "Davomat"
    ws.append(["ID", "Guruh", "O'quvchi", "Holat", "Sana/Vaqt"])
    for r in fetch_rows():
        ws.append(list(r))
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    buf.name = f"davomat_{datetime.now(TZ).strftime('%Y-%m-%d')}.xlsx"
    bot.send_document(message.chat.id, buf, reply_markup=main_menu(uid))


@bot.message_handler(func=lambda m: is_any(m.text or "", "csv"))
def exp_csv(message):
    uid = message.from_user.id
    s = io.StringIO()
    w = csv.writer(s)
    w.writerow(["id", "group_name", "student_name", "status", "date"])
    w.writerows(fetch_rows())
    buf = io.BytesIO(s.getvalue().encode("utf-8-sig"))
    buf.name = f"davomat_{datetime.now(TZ).strftime('%Y-%m-%d')}.csv"
    bot.send_document(message.chat.id, buf, reply_markup=main_menu(uid))


@bot.message_handler(func=lambda m: is_any(m.text or "", "pdf"))
def exp_pdf(message):
    uid = message.from_user.id
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4)
    styles = getSampleStyleSheet()
    data = [["ID", "Guruh", "O'quvchi", "Holat", "Sana/Vaqt"]] + [[str(x) for x in r] for r in fetch_rows()]
    tbl = Table(data, colWidths=[35, 110, 175, 75, 115])
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2b4c7e")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
            ]
        )
    )
    doc.build([Paragraph(f"Davomat ({datetime.now(TZ).strftime('%Y-%m-%d')})", styles["Heading2"]), Spacer(1, 12), tbl])
    buf.seek(0)
    buf.name = f"davomat_{datetime.now(TZ).strftime('%Y-%m-%d')}.pdf"
    bot.send_document(message.chat.id, buf, reply_markup=main_menu(uid))


def reminder_loop():
    while True:
        now = datetime.now(TZ)
        hhmm = now.strftime("%H:%M")
        key = f"{now.strftime('%Y-%m-%d')}_{hhmm}"
        conn = get_conn()
        cur = conn.cursor()
        cur.execute("SELECT enabled, slots FROM reminder_config WHERE id = 1")
        enabled, slots_raw = cur.fetchone()
        slots = {s.strip() for s in (slots_raw or "").split(",") if s.strip()}
        if enabled and hhmm in slots and key not in reminder_sent_log:
            reminder_sent_log.add(key)
            cur.execute("SELECT chat_id FROM subscribers")
            chats = [r[0] for r in cur.fetchall()]
            conn.close()
            for cid in chats:
                try:
                    bot.send_message(cid, t(cid, "reminder_q").format(slot=hhmm), reply_markup=reminder_kb(hhmm, cid))
                except Exception:
                    pass
        else:
            conn.close()
        time.sleep(20)


if __name__ == "__main__":
    init_db()
    threading.Thread(target=reminder_loop, daemon=True).start()
    bot.infinity_polling(skip_pending=True)
