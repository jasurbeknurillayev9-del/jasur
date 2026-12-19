import csv
import io
import logging
import os
import sqlite3
import sys
import time
from datetime import datetime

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


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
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
                status TEXT NOT NULL, -- present | absent | late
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
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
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
    kb.add(types.InlineKeyboardButton("➕ Dars qo'shish", callback_data="sch_add"))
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
        lines.append(f"• <code>{r['time_slot']}</code> | <b>{r['group_name']}</b> — {r['subject']} (ID: {r['id']})")
    return "\n".join(lines)


@bot.message_handler(commands=["start"])
def cmd_start(message: types.Message):
    track_user(message)
    bot.send_message(
        message.chat.id,
        "✅ Davomat boti faol (barcha foydalanuvchilar uchun ochiq).\nKerakli bo'limni tanlang:",
        reply_markup=main_menu(),
    )


@bot.message_handler(func=lambda m: m.text == BTN_GROUPS)
def menu_groups(message: types.Message):
    track_user(message)
    with get_conn() as conn:
        groups = conn.execute("SELECT name FROM groups_tbl ORDER BY name").fetchall()
    text = "👥 <b>Guruhlar:</b>\n" + (
        "\n".join(f"• {g['name']}" for g in groups) if groups else "Hali guruh yo'q."
    )
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("➕ Guruh qo'shish", callback_data="grp_add"))
    kb.add(types.InlineKeyboardButton("➕ O'quvchi qo'shish", callback_data="std_add"))
    bot.send_message(message.chat.id, text, reply_markup=kb)


@bot.message_handler(func=lambda m: m.text == BTN_EDIT)
def menu_edit(message: types.Message):
    track_user(message)
    today = datetime.now().strftime("%Y-%m-%d")
    msg = bot.send_message(
        message.chat.id,
        "✍️ Davomat kiritish formati:\n"
        f"<code>Guruh | Ism Familiya | {today} | keldi</code>\n"
        "Holatlar: <code>keldi</code>, <code>kelmadi</code>, <code>kechikdi</code>",
    )
    bot.register_next_step_handler(msg, save_attendance)


def save_attendance(message: types.Message):
    parts = [p.strip() for p in (message.text or "").split("|")]
    status_map = {"keldi": "present", "present": "present", "kelmadi": "absent", "absent": "absent", "kechikdi": "late", "late": "late"}
    if len(parts) != 4 or parts[3].lower() not in status_map:
        bot.send_message(message.chat.id, "❌ Format noto'g'ri. Qayta urinib ko'ring.", reply_markup=main_menu())
        return
    grp, student, dt, st = parts[0], parts[1], parts[2], status_map[parts[3].lower()]
    with get_conn() as conn:
        conn.execute("INSERT OR IGNORE INTO groups_tbl (name) VALUES (?)", (grp,))
        conn.execute("INSERT OR IGNORE INTO students (group_name, full_name) VALUES (?, ?)", (grp, student))
        conn.execute(
            """
            INSERT INTO attendance (group_name, student_name, att_date, status)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(group_name, student_name, att_date) DO UPDATE SET status=excluded.status
            """,
            (grp, student, dt, st),
        )
        conn.commit()
    bot.send_message(message.chat.id, f"✅ Saqlandi: <b>{student}</b> ({grp}, {dt} — {st})", reply_markup=main_menu())


@bot.message_handler(func=lambda m: m.text == BTN_SCHEDULE)
def menu_schedule(message: types.Message):
    track_user(message)
    bot.send_message(message.chat.id, "Hafta kunini tanlang:", reply_markup=schedule_days_kb())


@bot.message_handler(func=lambda m: m.text == BTN_REMINDERS)
def menu_reminders(message: types.Message):
    track_user(message)
    enabled = get_setting("reminders_enabled", "1") == "1"
    times = get_setting("reminder_times", "15:50,17:50")
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("🔄 Toggle ON/OFF", callback_data="rem_toggle"))
    kb.add(types.InlineKeyboardButton("🕒 Vaqtlarni o'zgartirish", callback_data="rem_set_times"))
    bot.send_message(
        message.chat.id,
        f"🔔 <b>Eslatmalar:</b> {'YOQILGAN' if enabled else 'O‘CHIRILGAN'}\n"
        f"Vaqtlari: <code>{times}</code>",
        reply_markup=kb,
    )


@bot.message_handler(func=lambda m: m.text == BTN_BROADCAST)
def menu_broadcast(message: types.Message):
    track_user(message)
    msg = bot.send_message(message.chat.id, "📣 Barcha foydalanuvchilarga yuboriladigan matnni kiriting:")
    bot.register_next_step_handler(msg, do_broadcast)


def do_broadcast(message: types.Message):
    text = (message.text or "").strip()
    if not text:
        bot.send_message(message.chat.id, "❌ Bo'sh matn yuborilmadi.", reply_markup=main_menu())
        return
    with get_conn() as conn:
        users = conn.execute("SELECT user_id FROM users").fetchall()
    sent = 0
    for u in users:
        try:
            bot.send_message(u["user_id"], f"📣 <b>Xabarnoma:</b>\n{text}")
            sent += 1
        except Exception:
            pass
    bot.send_message(message.chat.id, f"✅ {sent} ta foydalanuvchiga yuborildi.", reply_markup=main_menu())


@bot.message_handler(func=lambda m: m.text == BTN_USERS)
def menu_users(message: types.Message):
    track_user(message)
    with get_conn() as conn:
        rows = conn.execute("SELECT user_id, full_name, username, last_seen FROM users ORDER BY last_seen DESC LIMIT 30").fetchall()
    if not rows:
        bot.send_message(message.chat.id, "Foydalanuvchilar hali yo'q.")
        return
    lines = ["🛡 <b>Foydalanuvchilar (oxirgi 30):</b>\n"]
    for r in rows:
        uname = f"@{r['username']}" if r["username"] else ""
        lines.append(f"• {r['full_name'] or 'User'} {uname} (<code>{r['user_id']}</code>)")
    bot.send_message(message.chat.id, "\n".join(lines))


@bot.message_handler(func=lambda m: m.text == BTN_SETTINGS)
def menu_settings(message: types.Message):
    track_user(message)
    risk = get_setting("risk_threshold", "2")
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("⚠️ Risk chegarasini o'zgartirish", callback_data="set_risk"))
    bot.send_message(
        message.chat.id,
        f"⚙️ <b>Sozlamalar:</b>\n"
        f"• Baza: <code>{DB_PATH}</code>\n"
        f"• Risk chegarasi (kelmaganlar): <code>{risk}+</code>",
        reply_markup=kb,
    )


@bot.message_handler(func=lambda m: m.text == BTN_BACKUP)
def menu_backup(message: types.Message):
    track_user(message)
    if not os.path.exists(DB_PATH):
        bot.send_message(message.chat.id, "❌ Baza fayli topilmadi.")
        return
    with open(DB_PATH, "rb") as f:
        bot.send_document(
            message.chat.id,
            f,
            visible_file_name=f"davomat_backup_{datetime.now().strftime('%Y-%m-%d_%H%M')}.db",
            caption="💾 SQLite zaxira nusxasi.",
        )


def fetch_attendance_rows():
    with get_conn() as conn:
        return conn.execute(
            "SELECT group_name, student_name, att_date, status FROM attendance ORDER BY att_date DESC, group_name, student_name"
        ).fetchall()


@bot.message_handler(func=lambda m: m.text == BTN_CSV)
def menu_csv(message: types.Message):
    track_user(message)
    rows = fetch_attendance_rows()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["group_name", "student_name", "att_date", "status"])
    for r in rows:
        writer.writerow([r["group_name"], r["student_name"], r["att_date"], r["status"]])
    data = io.BytesIO(buf.getvalue().encode("utf-8-sig"))
    data.name = f"davomat_{datetime.now().strftime('%Y-%m-%d')}.csv"
    bot.send_document(message.chat.id, data)


@bot.message_handler(func=lambda m: m.text == BTN_XLSX)
def menu_xlsx(message: types.Message):
    track_user(message)
    rows = fetch_attendance_rows()
    try:
        import openpyxl

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Davomat"
        ws.append(["Guruh", "O'quvchi", "Sana", "Holat"])
        for r in rows:
            ws.append([r["group_name"], r["student_name"], r["att_date"], r["status"]])
        out = io.BytesIO()
        wb.save(out)
        out.seek(0)
        out.name = f"davomat_{datetime.now().strftime('%Y-%m-%d')}.xlsx"
        bot.send_document(message.chat.id, out)
    except ImportError:
        menu_csv(message)


@bot.message_handler(func=lambda m: m.text == BTN_PDF)
def menu_pdf(message: types.Message):
    track_user(message)
    rows = fetch_attendance_rows()
    lines = [f"{r['att_date']} | {r['group_name']} | {r['student_name']} | {r['status']}" for r in rows[:80]]
    content = ("DAVOMAT HISOBOTI\n\n" + "\n".join(lines)) if lines else "DAVOMAT HISOBOTI\n\nMa'lumot yo'q."
    # Minimal valid PDF generator (dependency-free)
    escaped = content.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").replace("\n", ") Tj T* (")
    stream = f"BT /F1 9 Tf 40 760 Td 12 TL ({escaped}) Tj ET"
    pdf_bytes = (
        b"%PDF-1.4\n1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n"
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n"
        f"4 0 obj << /Length {len(stream)} >> stream\n{stream}\nendstream endobj\n".encode("latin-1", "replace")
        + b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n"
        b"xref\n0 6\n0000000000 65535 f \ntrailer << /Size 6 /Root 1 0 R >>\nstartxref\n0\n%%EOF"
    )
    bio = io.BytesIO(pdf_bytes)
    bio.name = f"davomat_{datetime.now().strftime('%Y-%m-%d')}.pdf"
    bot.send_document(message.chat.id, bio)


@bot.callback_query_handler(func=lambda c: True)
def callbacks(call: types.CallbackQuery):
    data = call.data or ""
    bot.answer_callback_query(call.id)

    if data.startswith("sch_day:"):
        day_key = data.split(":", 1)[1]
        bot.edit_message_text(
            format_schedule(day_key),
            call.message.chat.id,
            call.message.message_id,
            reply_markup=schedule_days_kb(),
        )
    elif data == "sch_add":
        msg = bot.send_message(call.message.chat.id, "Format: <code>Guruh | mon..sat | 15:50-17:50 | Fan</code>")
        bot.register_next_step_handler(msg, save_schedule_step)
    elif data == "grp_add":
        msg = bot.send_message(call.message.chat.id, "Yangi guruh nomini yuboring:")
        bot.register_next_step_handler(msg, save_group_step)
    elif data == "std_add":
        msg = bot.send_message(call.message.chat.id, "Format: <code>Guruh | Ism Familiya</code>")
        bot.register_next_step_handler(msg, save_student_step)
    elif data == "rem_toggle":
        cur = get_setting("reminders_enabled", "1")
        set_setting("reminders_enabled", "0" if cur == "1" else "1")
        bot.send_message(call.message.chat.id, f"✅ Eslatmalar: {'YOQILDI' if cur == '0' else 'O‘CHIRILDI'}")
    elif data == "rem_set_times":
        msg = bot.send_message(call.message.chat.id, "Vaqtlarni kiriting (masalan: <code>15:50,17:50</code>):")
        bot.register_next_step_handler(msg, save_times_step)
    elif data == "set_risk":
        msg = bot.send_message(call.message.chat.id, "Risk chegarasi sonini kiriting (masalan: <code>2</code>):")
        bot.register_next_step_handler(msg, save_risk_step)


def save_schedule_step(message: types.Message):
    parts = [p.strip() for p in (message.text or "").split("|")]
    valid_days = {k for k, _ in DAYS_UZ}
    if len(parts) != 4 or parts[1].lower() not in valid_days:
        bot.send_message(message.chat.id, "❌ Format noto'g'ri.", reply_markup=main_menu())
        return
    with get_conn() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO schedules (group_name, day_key, time_slot, subject) VALUES (?, ?, ?, ?)",
            (parts[0], parts[1].lower(), parts[2], parts[3]),
        )
        conn.commit()
    bot.send_message(message.chat.id, "✅ Jadvalga qo'shildi.", reply_markup=main_menu())


def save_group_step(message: types.Message):
    name = (message.text or "").strip()
    if not name:
        return
    with get_conn() as conn:
        conn.execute("INSERT OR IGNORE INTO groups_tbl (name) VALUES (?)", (name,))
        conn.commit()
    bot.send_message(message.chat.id, f"✅ Guruh qo'shildi: <b>{name}</b>", reply_markup=main_menu())


def save_student_step(message: types.Message):
    parts = [p.strip() for p in (message.text or "").split("|")]
    if len(parts) != 2:
        bot.send_message(message.chat.id, "❌ Format: <code>Guruh | Ism Familiya</code>", reply_markup=main_menu())
        return
    with get_conn() as conn:
        conn.execute("INSERT OR IGNORE INTO groups_tbl (name) VALUES (?)", (parts[0],))
        conn.execute("INSERT OR IGNORE INTO students (group_name, full_name) VALUES (?, ?)", (parts[0], parts[1]))
        conn.commit()
    bot.send_message(message.chat.id, "✅ O'quvchi qo'shildi.", reply_markup=main_menu())


def save_times_step(message: types.Message):
    val = (message.text or "").strip()
    if val:
        set_setting("reminder_times", val)
        bot.send_message(message.chat.id, f"✅ Vaqtlar yangilandi: <code>{val}</code>", reply_markup=main_menu())


def save_risk_step(message: types.Message):
    val = (message.text or "").strip()
    if val.isdigit():
        set_setting("risk_threshold", val)
        bot.send_message(message.chat.id, f"✅ Risk chegarasi: <code>{val}+</code>", reply_markup=main_menu())


def run_bot():
    init_db()
    try:
        bot.remove_webhook()
        logger.info("Webhook tozalandi.")
    except Exception as e:
        logger.warning("remove_webhook xatosi: %s", e)

    logger.info("POLLING STARTED | DB_PATH=%s", DB_PATH)
    while True:
        try:
            bot.infinity_polling(skip_pending=True, timeout=30, long_polling_timeout=25)
        except Exception as e:
            err = str(e)
            logger.error("Polling xatosi: %s", err)
            time.sleep(15 if ("409" in err or "Conflict" in err) else 5)


if __name__ == "__main__":
    run_bot()
