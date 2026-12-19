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
DB_PATH = (os.getenv("DB_PATH") or "/data/davomat.db").strip()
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
    },
}

ALL_KEYS = ("menu_groups", "menu_att", "menu_stats", "menu_parents", "menu_settings", "menu_excel", "menu_backup")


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
                group_name TEXT NOT NULL,
                full_name TEXT NOT NULL,
                parent_phone TEXT DEFAULT '',
                UNIQUE(group_name, full_name)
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
                group_name TEXT NOT NULL,
                student_id INTEGER NOT NULL,
                att_date TEXT NOT NULL,
                status TEXT NOT NULL,
                UNIQUE(student_id, att_date)
            )
            """
        )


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
                status TEXT NOT NULL,
                UNIQUE(student_id, att_date)
            );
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


def detect_menu_key(text: str | None) -> str | None:
    if not text:
        return None
    clean = text.strip()
    for key in ALL_KEYS:
        if any(lang_pack[key] == clean for lang_pack in TEXTS.values()):
            return key
    return None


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
    return t(user_id, {"present": "st_present", "absent": "st_absent", "excused": "st_excused"}.get(st, "st_present"))


@bot.message_handler(commands=["start", "lang"])
def cmd_start(message: types.Message):
    track_user(message)
    uid = message.from_user.id
    bot.send_message(message.chat.id, f"👋 <b>{t(uid, 'welcome')}</b>", reply_markup=lang_kb())


@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("lang:"))
def cb_lang(call: types.CallbackQuery):
    lang = call.data.split(":", 1)[1]
    uid = call.from_user.id
    set_lang(uid, lang)
    bot.answer_callback_query(call.id)
    bot.edit_message_text(t(uid, "lang_set"), call.message.chat.id, call.message.message_id)
    bot.send_message(call.message.chat.id, "👇", reply_markup=main_menu(uid))


def handle_groups(message: types.Message):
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


def handle_attendance(message: types.Message):
    with get_conn() as conn:
        groups = conn.execute("SELECT id, name FROM groups_tbl ORDER BY name").fetchall()
    if not groups:
        bot.send_message(message.chat.id, "Avval guruh qo'shing.")
        return
    kb = types.InlineKeyboardMarkup(row_width=2)
    for g in groups[:20]:
        kb.add(types.InlineKeyboardButton(f"📌 {g['name']}", callback_data=f"att_g:{g['id']}"))
    bot.send_message(message.chat.id, "Guruhni tanlang:", reply_markup=kb)


def handle_stats(message: types.Message):
    with get_conn() as conn:
        most = conn.execute(
            """
            SELECT s.full_name, s.group_name,
                   COALESCE(SUM(CASE WHEN a.status='present' THEN 1 ELSE 0 END), 0) AS p_cnt
            FROM students s
            LEFT JOIN attendance a ON a.student_id = s.id
            GROUP BY s.id
            ORDER BY p_cnt DESC, s.full_name ASC
            LIMIT 10
            """
        ).fetchall()
        least = conn.execute(
            """
            SELECT s.full_name, s.group_name,
                   COALESCE(SUM(CASE WHEN a.status='present' THEN 1 ELSE 0 END), 0) AS p_cnt,
                   COALESCE(SUM(CASE WHEN a.status='absent' THEN 1 ELSE 0 END), 0) AS ab_cnt
            FROM students s
            LEFT JOIN attendance a ON a.student_id = s.id
            GROUP BY s.id
            ORDER BY p_cnt ASC, ab_cnt DESC, s.full_name ASC
            LIMIT 10
            """
        ).fetchall()

    most_txt = "\n".join(f"• {r['full_name']} [{r['group_name']}]: <b>{r['p_cnt']}</b>" for r in most) or "—"
    least_txt = (
        "\n".join(
            f"• {r['full_name']} [{r['group_name']}]: keldi <b>{r['p_cnt']}</b>, kelmadi <b>{r['ab_cnt']}</b>"
            for r in least
        )
        or "—"
    )
    bot.send_message(
        message.chat.id,
        f"📊 <b>Statistika paneli</b>\n\n"
        f"🏆 <b>Eng ko'p keladiganlar:</b>\n{most_txt}\n\n"
        f"⚠️ <b>Eng kam keladiganlar:</b>\n{least_txt}",
    )


def handle_parents(message: types.Message):
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, group_name, full_name, parent_phone FROM students ORDER BY group_name, full_name"
        ).fetchall()
    if not rows:
        bot.send_message(message.chat.id, "O'quvchilar ro'yxati bo'sh.")
        return
    lines = ["📞 <b>Guruh ota-onalari raqamlari:</b>\n"]
    for r in rows[:60]:
        phone = r["parent_phone"] or "—"
        lines.append(f"• ID <code>{r['id']}</code> | [{r['group_name']}] <b>{r['full_name']}</b>: <code>{phone}</code>")
    bot.send_message(message.chat.id, "\n".join(lines))


def handle_settings(message: types.Message):
    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(
        types.InlineKeyboardButton("✏️ O'quvchi ismini to'g'rilash", callback_data="fix_name"),
        types.InlineKeyboardButton("📞 Ota-ona raqamini yangilash", callback_data="fix_phone"),
        types.InlineKeyboardButton("🌐 Tilni o'zgartirish", callback_data="fix_lang"),
    )
    bot.send_message(message.chat.id, "⚙️ <b>Sozlamalar:</b>", reply_markup=kb)


def build_simple_pdf(lines: list[str]) -> bytes:
    def esc(s: str) -> str:
        s = s.encode("latin-1", "replace").decode("latin-1")
        return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    wrapped = []
    for line in lines:
        while len(line) > 85:
            wrapped.append(line[:85])
            line = line[85:]
        wrapped.append(line)

    pages = [wrapped[i : i + 55] for i in range(0, max(len(wrapped), 1), 55)]
    objs = []
    page_ids = []
    nid = 3
    for p in pages:
        cmds = ["BT", "/F1 9 Tf", "40 790 Td", "13 TL"]
        for i, l in enumerate(p):
            cmds.append(f"({esc(l)}) Tj" if i == 0 else f"T* ({esc(l)}) Tj")
        cmds.append("ET")
        stream = "\n".join(cmds).encode("latin-1", "replace")
        cid, pid = nid, nid + 1
        nid += 2
        page_ids.append(pid)
        objs.append((cid, f"<< /Length {len(stream)} >>\nstream\n".encode("ascii") + stream + b"\nendstream"))
        objs.append(
            (
                pid,
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
                f"/Resources << /Font << /F1 1 0 R >> >> /Contents {cid} 0 R >>".encode("ascii"),
            )
        )
    font_obj = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    pages_obj = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("ascii")
    all_objs = [(1, font_obj), (2, pages_obj)] + objs
    cat_id = nid
    all_objs.append((cat_id, b"<< /Type /Catalog /Pages 2 0 R >>"))
    all_objs.sort(key=lambda x: x[0])

    out = bytearray(b"%PDF-1.4\n")
    offsets = {0: 0}
    for oid, body in all_objs:
        offsets[oid] = len(out)
        out.extend(f"{oid} 0 obj\n".encode("ascii") + body + b"\nendobj\n")
    xref = len(out)
    out.extend(f"xref\n0 {cat_id + 1}\n0000000000 65535 f \n".encode("ascii"))
    for i in range(1, cat_id + 1):
        out.extend(f"{offsets[i]:010d} 00000 n \n".encode("ascii"))
    out.extend(f"trailer\n<< /Size {cat_id + 1} /Root {cat_id} 0 R >>\nstartxref\n{xref}\n%%EOF".encode("ascii"))
    return bytes(out)


def handle_excel_today(message: types.Message):
    today = now_tz().strftime("%Y-%m-%d")
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT a.group_name, s.full_name, s.parent_phone, a.status
            FROM attendance a
            JOIN students s ON s.id = a.student_id
            WHERE a.att_date = ?
            ORDER BY a.group_name, s.full_name
            """,
            (today,),
        ).fetchall()

    try:
        import openpyxl

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = f"Bugun_{today}"
        ws.append(["Guruh", "Ism Familiya", "Ota-ona raqami", "Holat"])
        for r in rows:
            ws.append([r["group_name"], r["full_name"], r["parent_phone"], r["status"]])
        bio_xlsx = io.BytesIO()
        wb.save(bio_xlsx)
        bio_xlsx.seek(0)
        bio_xlsx.name = f"davomat_{today}.xlsx"
        bot.send_document(message.chat.id, bio_xlsx, caption=f"📄 Bugungi hisobot ({today})")
    except Exception as e:
        logger.warning("Excel yaratishda fallback CSV: %s", e)
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["group", "student", "phone", "status"])
        for r in rows:
            w.writerow([r["group_name"], r["full_name"], r["parent_phone"], r["status"]])
        bio_csv = io.BytesIO(buf.getvalue().encode("utf-8-sig"))
        bio_csv.name = f"davomat_{today}.csv"
        bot.send_document(message.chat.id, bio_csv, caption=f"📄 Bugungi hisobot CSV ({today})")

    pdf_lines = [f"BUGUNGI DAVOMAT HISOBOTI ({today})", ""] + [
        f"{r['group_name']} | {r['full_name']} | {r['parent_phone']} | {r['status']}" for r in rows
    ]
    bio_pdf
