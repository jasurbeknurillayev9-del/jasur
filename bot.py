import csv
import os
import sqlite3
from datetime import datetime
import telebot
from telebot import types

TOKEN=os.environ.get("9189866914:AAExuCAlbuAX1lWklKn7v1Yo3z47a0XM41E")
bot = telebot.TeleBot(TOKEN)

DB_PATH = "davomat.db"
# Xohlasangiz o'z Telegram ID raqamingizni yozing (masalan: ADMIN_IDS = {123456789})
# Bo'sh qoldirilsa, hozircha hamma foydalanuvchiga ruxsat beriladi.
ADMIN_IDS = set()

user_states = {}  # {user_id: {"step": ..., "name": ..., "group": ...}}


def init_db():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS attendance (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT NOT NULL,
            time TEXT NOT NULL,
            group_name TEXT NOT NULL,
            student_name TEXT NOT NULL,
            status TEXT NOT NULL,
            marked_by INTEGER NOT NULL
        )
        """
    )
    conn.commit()
    conn.close()


def is_admin(user_id: int) -> bool:
    return True if not ADMIN_IDS else user_id in ADMIN_IDS


def main_menu():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row("📝 Davomat olish", "📊 Bugungi hisobot")
    kb.row("📁 CSV yuklab olish", "❌ Bekor qilish")
    return kb


def status_keyboard():
    kb = types.InlineKeyboardMarkup()
    kb.row(
        types.InlineKeyboardButton("✅ Keldi", callback_data="st:Keldi"),
        types.InlineKeyboardButton("⏰ Kechikdi", callback_data="st:Kechikdi"),
        types.InlineKeyboardButton("📄 Sababli", callback_data="st:Sababli"),
    )
    return kb


@bot.message_handler(commands=["start"])
def cmd_start(message):
    if not is_admin(message.from_user.id):
        bot.reply_to(message, "Sizda bu botdan foydalanish huquqi yo‘q.")
        return
    user_states.pop(message.from_user.id, None)
    bot.send_message(
        message.chat.id,
        "Davomat botiga xush kelibsiz!\nPastdagi menyudan foydalaning.",
        reply_markup=main_menu(),
    )


@bot.message_handler(func=lambda m: m.text == "❌ Bekor qilish")
def cancel_action(message):
    user_states.pop(message.from_user.id, None)
    bot.send_message(message.chat.id, "Amal bekor qilindi.", reply_markup=main_menu())


@bot.message_handler(func=lambda m: m.text == "📝 Davomat olish")
def start_attendance(message):
    if not is_admin(message.from_user.id):
        return
    uid = message.from_user.id
    user_states[uid] = {"step": "group"}
    bot.send_message(message.chat.id, "Guruh nomini kiriting (masalan: `Multi-Level 1`):", parse_mode="Markdown")


@bot.message_handler(func=lambda m: m.text == "📊 Bugungi hisobot")
def today_report(message):
    if not is_admin(message.from_user.id):
        return
    today = datetime.now().strftime("%Y-%m-%d")
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        "SELECT group_name, student_name, status, time FROM attendance WHERE date = ? ORDER BY id ASC",
        (today,),
    )
    rows = cur.fetchall()
    conn.close()

    if not rows:
        bot.send_message(message.chat.id, f"Bugun ({today}) uchun davomat yozuvlari yo‘q.")
        return

    keldi = sum(1 for r in rows if r[2] == "Keldi")
    kechikdi = sum(1 for r in rows if r[2] == "Kechikdi")
    sababli = sum(1 for r in rows if r[2] == "Sababli")

    lines = [f"📊 *Bugungi davomat ({today})*", f"Jami: {len(rows)} | ✅ {keldi} | ⏰ {kechikdi} | 📄 {sababli}", ""]
    for grp, name, st, tm in rows:
        emoji = "✅" if st == "Keldi" else ("⏰" if st == "Kechikdi" else "📄")
        lines.append(f"{emoji} *{name}* ({grp}) — {st} [{tm}]")

    text = "\n".join(lines)
    for i in range(0, len(text), 4000):
        bot.send_message(message.chat.id, text[i : i + 4000], parse_mode="Markdown")


@bot.message_handler(func=lambda m: m.text == "📁 CSV yuklab olish")
def export_csv(message):
    if not is_admin(message.from_user.id):
        return
    today = datetime.now().strftime("%Y-%m-%d")
    filename = f"davomat_{today}.csv"

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        "SELECT date, time, group_name, student_name, status FROM attendance WHERE date = ? ORDER BY id ASC",
        (today,),
    )
    rows = cur.fetchall()
    conn.close()

    if not rows:
        bot.send_message(message.chat.id, f"Bugun ({today}) uchun eksport qilinadigan ma’lumot yo‘q.")
        return

    with open(filename, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["Sana", "Vaqt", "Guruh", "Ism-familiya", "Holat"])
        writer.writerows(rows)

    try:
        with open(filename, "rb") as doc:
            bot.send_document(message.chat.id, doc, caption=f"Davomat hisoboti: {today}")
    finally:
        if os.path.exists(filename):
            os.remove(filename)


@bot.message_handler(func=lambda m: True)
def handle_flow(message):
    uid = message.from_user.id
    if not is_admin(uid):
        return

    state = user_states.get(uid)
    if not state:
        bot.send_message(message.chat.id, "Davomat boshlash uchun *📝 Davomat olish* tugmasini bosing.", parse_mode="Markdown")
        return

    if state["step"] == "group":
        state["group"] = message.text.strip()
        state["step"] = "name"
        bot.send_message(message.chat.id, "O‘quvchi/talabaning ism-familiyasini kiriting:")
    elif state["step"] == "name":
        state["name"] = message.text.strip()
        state["step"] = "status"
        bot.send_message(
            message.chat.id,
            f"Guruh: *{state['group']}*\nIsm: *{state['name']}*\nHolatni tanlang:",
            parse_mode="Markdown",
            reply_markup=status_keyboard(),
        )


@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("st:"))
def on_status_click(call):
    uid = call.from_user.id
    state = user_states.get(uid)
    if not state or state.get("step") != "status":
        bot.answer_callback_query(call.id, "Avval ismni kiriting.")
        return

    status = call.data.split(":", 1)[1]
    now = datetime.now()
    date_str = now.strftime("%Y-%m-%d")
    time_str = now.strftime("%H:%M")

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO attendance (date, time, group_name, student_name, status, marked_by)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (date_str, time_str, state["group"], state["name"], status, uid),
    )
    conn.commit()
    conn.close()

    bot.answer_callback_query(call.id, f"Saqlandi: {status}")
    bot.edit_message_text(
        f"✅ Saqlandi: *{state['name']}* ({state['group']}) — *{status}* [{time_str}]",
        chat_id=call.message.chat.id,
        message_id=call.message.message_id,
        parse_mode="Markdown",
    )

    # Keyingi o'quvchini tez kiritish uchun darhol ism so'raymiz
    user_states[uid] = {"step": "name", "group": state["group"]}
    bot.send_message(call.message.chat.id, "Keyingi ism-familiyani kiriting (yoki *❌ Bekor qilish*):", parse_mode="Markdown")


if __name__ == "__main__":
    init_db()
    print("Davomat bot ishga tushdi...")
    bot.polling(none_stop=True)
