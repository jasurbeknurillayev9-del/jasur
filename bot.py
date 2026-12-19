import csv
import io
import os
import sqlite3
from datetime import datetime

import telebot
from telebot import types

TOKEN = os.environ.get("BOT_TOKEN")
if not TOKEN:
    raise RuntimeError("BOT_TOKEN environment variable o'rnatilmagan!")

bot = telebot.TeleBot(TOKEN)

DB_PATH = os.environ.get("DB_PATH", "davomat.db")

# Ixtiyoriy: ADMIN_IDS = {123456789} — bo'sh qoldirilsa hammaga ruxsat
ADMIN_IDS = set()

user_states = {}


def is_allowed(user_id: int) -> bool:
    return not ADMIN_IDS or user_id in ADMIN_IDS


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
    conn.commit()
    conn.close()


def main_menu():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row("📝 Davomat olish", "📊 Bugungi hisobot")
    kb.row("👥 Guruhlar", "📁 CSV yuklab olish")
    kb.row("❌ Bekor qilish")
    return kb


def groups_menu():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row("➕ Guruh qo‘shish", "📋 Guruhlar ro‘yxati")
    kb.row("👤 O‘quvchi qo‘shish", "🗑 Guruhni o‘chirish")
    kb.row("⬅️ Orqaga")
    return kb


def attendance_kb(session_id: int, student_id: int):
    kb = types.InlineKeyboardMarkup(row_width=3)
    kb.add(
        types.InlineKeyboardButton("✅ Keldi", callback_data=f"att:{session_id}:{student_id}:Keldi"),
        types.InlineKeyboardButton("📄 Sababli", callback_data=f"att:{session_id}:{student_id}:Sababli"),
        types.InlineKeyboardButton("❌ Kemadi", callback_data=f"att:{session_id}:{student_id}:Kemadi"),
    )
    return kb


@bot.message_handler(commands=["start"])
def cmd_start(message):
    if not is_allowed(message.from_user.id):
        return
    user_states.pop(message.from_user.id, None)
    bot.send_message(
        message.chat.id,
        "Davomat botiga xush kelibsiz!\nPastdagi menyudan foydalaning.",
        reply_markup=main_menu(),
    )


@bot.message_handler(func=lambda m: m.text == "❌ Bekor qilish")
def cancel_action(message):
    if not is_allowed(message.from_user.id):
        return
    user_states.pop(message.from_user.id, None)
    bot.send_message(message.chat.id, "Amal bekor qilindi.", reply_markup=main_menu())


@bot.message_handler(func=lambda m: m.text == "⬅️ Orqaga")
def back_to_main(message):
    if not is_allowed(message.from_user.id):
        return
    user_states.pop(message.from_user.id, None)
    bot.send_message(message.chat.id, "Asosiy menyu:", reply_markup=main_menu())


@bot.message_handler(func=lambda m: m.text == "👥 Guruhlar")
def open_groups_panel(message):
    if not is_allowed(message.from_user.id):
        return
    bot.send_message(message.chat.id, "Guruhlar paneli:", reply_markup=groups_menu())


@bot.message_handler(func=lambda m: m.text == "➕ Guruh qo‘shish")
def ask_group_name(message):
    if not is_allowed(message.from_user.id):
        return
    user_states[message.from_user.id] = {"step": "add_group"}
    bot.send_message(message.chat.id, "Yangi guruh nomini kiriting (masalan: Multi-Level 1):")


@bot.message_handler(func=lambda m: user_states.get(m.from_user.id, {}).get("step") == "add_group")
def save_group(message):
    name = (message.text or "").strip()
    if not name:
        bot.send_message(message.chat.id, "Guruh nomi bo'sh bo'lmasligi kerak.")
        return

    conn = get_conn()
    cur = conn.cursor()
    try:
        cur.execute(
            "INSERT INTO groups (name, created_at) VALUES (?, ?)",
            (name, datetime.now().strftime("%Y-%m-%d %H:%M")),
        )
        conn.commit()
        bot.send_message(message.chat.id, f"✅ Guruh qo‘shildi: {name}", reply_markup=groups_menu())
    except sqlite3.IntegrityError:
        bot.send_message(message.chat.id, "⚠️ Bunday guruh allaqachon mavjud.", reply_markup=groups_menu())
    finally:
        conn.close()
    user_states.pop(message.from_user.id, None)


@bot.message_handler(func=lambda m: m.text == "📋 Guruhlar ro‘yxati")
def list_groups(message):
    if not is_allowed(message.from_user.id):
        return
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT g.name, COUNT(s.id)
        FROM groups g
        LEFT JOIN students s ON s.group_id = g.id
        GROUP BY g.id, g.name
        ORDER BY g.name
        """
    )
    rows = cur.fetchall()
    conn.close()

    if not rows:
        bot.send_message(message.chat.id, "Hali guruhlar yo‘q.", reply_markup=groups_menu())
        return

    text = "📋 Guruhlar ro‘yxati:\n" + "\n".join(f"• {name} — {cnt} ta o‘quvchi" for name, cnt in rows)
    bot.send_message(message.chat.id, text, reply_markup=groups_menu())


@bot.message_handler(func=lambda m: m.text == "👤 O‘quvchi qo‘shish")
def ask_student_group(message):
    if not is_allowed(message.from_user.id):
        return
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT id, name FROM groups ORDER BY name")
    groups = cur.fetchall()
    conn.close()

    if not groups:
        bot.send_message(message.chat.id, "Avval guruh qo‘shing.", reply_markup=groups_menu())
        return

    kb = types.InlineKeyboardMarkup(row_width=1)
    for gid, name in groups:
        kb.add(types.InlineKeyboardButton(name, callback_data=f"add_stu_grp:{gid}"))

    user_states[message.from_user.id] = {"step": "pick_student_group"}
    bot.send_message(message.chat.id, "O‘quvchi qo‘shiladigan guruhni tanlang:", reply_markup=kb)


@bot.callback_query_handler(func=lambda c: c.data.startswith("add_stu_grp:"))
def on_pick_student_group(call):
    gid = int(call.data.split(":")[1])
    user_states[call.from_user.id] = {"step": "wait_student_name", "group_id": gid}
    bot.answer_callback_query(call.id)
    bot.send_message(call.message.chat.id, "O‘quvchi ism-familiyasini kiriting:")


@bot.message_handler(func=lambda m: user_states.get(m.from_user.id, {}).get("step") == "wait_student_name")
def save_student(message):
    state = user_states.pop(message.from_user.id, None)
    gid = state["group_id"]
    full_name = (message.text or "").strip()
    if not full_name:
        bot.send_message(message.chat.id, "Ism-familiya bo'sh bo'lmasligi kerak.", reply_markup=groups_menu())
        return

    conn = get_conn()
    cur = conn.cursor()
    cur.execute("INSERT INTO students (group_id, full_name) VALUES (?, ?)", (gid, full_name))
    conn.commit()
    conn.close()

    bot.send_message(message.chat.id, f"✅ Qo‘shildi: {full_name}", reply_markup=groups_menu())


@bot.message_handler(func=lambda m: m.text == "🗑 Guruhni o‘chirish")
def ask_delete_group(message):
    if not is_allowed(message.from_user.id):
        return
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT id, name FROM groups ORDER BY name")
    groups = cur.fetchall()
    conn.close()

    if not groups:
        bot.send_message(message.chat.id, "O‘chirish uchun guruh yo‘q.", reply_markup=groups_menu())
        return

    kb = types.InlineKeyboardMarkup(row_width=1)
    for gid, name in groups:
        kb.add(types.InlineKeyboardButton(f"❌ {name}", callback_data=f"del_grp:{gid}"))

    bot.send_message(message.chat.id, "Qaysi guruhni o‘chirmoqchisiz?", reply_markup=kb)


@bot.callback_query_handler(func=lambda c: c.data.startswith("del_grp:"))
def on_delete_group(call):
    gid = int(call.data.split(":")[1])
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("DELETE FROM students WHERE group_id = ?", (gid,))
    cur.execute("DELETE FROM groups WHERE id = ?", (gid,))
    conn.commit()
    conn.close()

    bot.answer_callback_query(call.id, "O‘chirildi")
    bot.edit_message_text("🗑 Guruh o‘chirildi.", call.message.chat.id, call.message.message_id)


def send_next_student(chat_id: int, user_id: int, message_id: int | None = None):
    state = user_states.get(user_id)
    if not state or state.get("step") != "taking_attendance":
        return

    students = state["students"]
    idx = state["index"]
    group_name = state["group_name"]
    session_id = state["session_id"]

    if idx >= len(students):
        user_states.pop(user_id, None)
        text = f"✅ <b>{group_name}</b> guruhi bo‘yicha davomat yakunlandi!"
        if message_id:
            bot.edit_message_text(text, chat_id, message_id, parse_mode="HTML")
        else:
            bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=main_menu())
        return

    student_id, full_name = students[idx]
    text = (
        f"Guruh: <b>{group_name}</b> ({idx + 1}/{len(students)})\n"
        f"Ism: <b>{full_name}</b>\n"
        f"Holatni tanlang:"
    )
    kb = attendance_kb(session_id, student_id)
    if message_id:
        bot.edit_message_text(text, chat_id, message_id, parse_mode="HTML", reply_markup=kb)
    else:
        bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=kb)


@bot.message_handler(func=lambda m: m.text == "📝 Davomat olish")
def start_attendance(message):
    if not is_allowed(message.from_user.id):
        return
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT id, name FROM groups ORDER BY name")
    groups = cur.fetchall()
    conn.close()

    if not groups:
        bot.send_message(
            message.chat.id,
            "Avval 👥 Guruhlar bo‘limidan guruh yarating.",
            reply_markup=main_menu(),
        )
        return

    kb = types.InlineKeyboardMarkup(row_width=1)
    for gid, name in groups:
        kb.add(types.InlineKeyboardButton(name, callback_data=f"att_grp:{gid}"))

    bot.send_message(message.chat.id, "Davomat olinadigan guruhni tanlang:", reply_markup=kb)


@bot.callback_query_handler(func=lambda c: c.data.startswith("att_grp:"))
def on_pick_attendance_group(call):
    gid = int(call.data.split(":")[1])
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT name FROM groups WHERE id = ?", (gid,))
    row = cur.fetchone()
    if not row:
        conn.close()
        bot.answer_callback_query(call.id, "Guruh topilmadi")
        return

    group_name = row[0]
    cur.execute("SELECT id, full_name FROM students WHERE group_id = ? ORDER BY id", (gid,))
    students = cur.fetchall()
    conn.close()

    if not students:
        bot.answer_callback_query(call.id)
        bot.edit_message_text(
            f"⚠️ <b>{group_name}</b> guruhida o‘quvchilar yo‘q. Avval o‘quvchi qo‘shing.",
            call.message.chat.id,
            call.message.message_id,
            parse_mode="HTML",
        )
        return

    session_id = int(datetime.now().timestamp())
    user_states[call.from_user.id] = {
        "step": "taking_attendance",
        "session_id": session_id,
        "group_name": group_name,
        "students": students,
        "index": 0,
    }
    bot.answer_callback_query(call.id)
    send_next_student(call.message.chat.id, call.from_user.id, call.message.message_id)


@bot.callback_query_handler(func=lambda c: c.data.startswith("att:"))
def on_mark_attendance(call):
    _, session_id_s, student_id_s, status = call.data.split(":")
    session_id = int(session_id_s)
    student_id = int(student_id_s)

    state = user_states.get(call.from_user.id)
    if not state or state.get("session_id") != session_id:
        bot.answer_callback_query(call.id, "Sessiya eskirgan, qaytadan boshlang.")
        return

    students = state["students"]
    idx = state["index"]
    if idx >= len(students) or students[idx][0] != student_id:
        bot.answer_callback_query(call.id, "Bu o‘quvchi allaqachon belgilangan.")
        return

    _, full_name = students[idx]
    date_str = datetime.now().strftime("%Y-%m-%d %H:%M")

    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO attendance (group_name, student_name, status, date) VALUES (?, ?, ?, ?)",
        (state["group_name"], full_name, status, date_str),
    )
    conn.commit()
    conn.close()

    state["index"] += 1
    bot.answer_callback_query(call.id, f"{full_name}: {status}")
    send_next_student(call.message.chat.id, call.from_user.id, call.message.message_id)


@bot.message_handler(func=lambda m: m.text == "📊 Bugungi hisobot")
def today_report(message):
    if not is_allowed(message.from_user.id):
        return
    today = datetime.now().strftime("%Y-%m-%d")
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "SELECT group_name, status, COUNT(*) FROM attendance WHERE date LIKE ? GROUP BY group_name, status ORDER BY group_name",
        (f"{today}%",),
    )
    rows = cur.fetchall()
    conn.close()

    if not rows:
        bot.send_message(message.chat.id, f"Bugun ({today}) uchun davomat yozuvlari yo‘q.", reply_markup=main_menu())
        return

    grouped = {}
    for group_name, status, cnt in rows:
        grouped.setdefault(group_name, {"Keldi": 0, "Sababli": 0, "Kemadi": 0})
        grouped[group_name][status] = cnt

    lines = [f"📊 Bugungi hisobot ({today}):"]
    for gname, stats in grouped.items():
        lines.append(
            f"• {gname}: Keldi {stats['Keldi']} | Sababli {stats['Sababli']} | Kemadi {stats['Kemadi']}"
        )
    bot.send_message(message.chat.id, "\n".join(lines), reply_markup=main_menu())


@bot.message_handler(func=lambda m: m.text == "📁 CSV yuklab olish")
def export_csv(message):
    if not is_allowed(message.from_user.id):
        return
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT id, group_name, student_name, status, date FROM attendance ORDER BY id DESC")
    rows = cur.fetchall()
    conn.close()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "group_name", "student_name", "status", "date"])
    writer.writerows(rows)

    data = io.BytesIO(buf.getvalue().encode("utf-8-sig"))
    data.name = f"davomat_{datetime.now().strftime('%Y-%m-%d')}.csv"
    bot.send_document(message.chat.id, data, reply_markup=main_menu())


if __name__ == "__main__":
    init_db()
    bot.infinity_polling(skip_pending=True)
