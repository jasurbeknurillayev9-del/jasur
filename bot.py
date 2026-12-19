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
    conn.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS idx_students_owner_grp_name
        ON students(owner_id, group_name, full_name)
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
                owner_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                UNIQUE(owner_id, name)
            );
            CREATE TABLE IF NOT EXISTS group_shares (
                group_id INTEGER NOT NULL,
                shared_user_id INTEGER NOT NULL,
                PRIMARY KEY (group_id, shared_user_id)
            );
            CREATE TABLE IF NOT EXISTS students (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_id INTEGER NOT NULL,
                group_name TEXT NOT NULL,
                full_name TEXT NOT NULL,
                parent_phone TEXT DEFAULT '',
                UNIQUE(owner_id, group_name, full_name)
            );
            CREATE TABLE IF NOT EXISTS attendance (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_id INTEGER NOT NULL,
                group_name TEXT NOT NULL,
                student_id INTEGER NOT NULL,
                att_date TEXT NOT NULL,
                status TEXT NOT NULL,
                UNIQUE(student_id, att_date)
            );
            CREATE TABLE IF NOT EXISTS student_highlights (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_id INTEGER NOT NULL,
                group_name TEXT NOT NULL,
                student_id INTEGER NOT NULL,
                category TEXT NOT NULL,
                certificate TEXT DEFAULT '',
                note TEXT DEFAULT '',
                updated_at TEXT NOT NULL,
                UNIQUE(student_id, category)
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
    for key in MENU_KEYS:
        if any(pack[key] == clean for pack in TEXTS.values()):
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
    if WEBAPP_URL.startswith("https://"):
        kb.row(
            t(user_id, "menu_backup"),
            types.KeyboardButton(t(user_id, "menu_webapp"), web_app=WebAppInfo(url=WEBAPP_URL)),
        )
    else:
        kb.row(t(user_id, "menu_backup"))
    return kb


def status_label(user_id: int, st: str) -> str:
    mapping = {"present": "st_present", "absent": "st_absent", "excused": "st_excused"}
    return t(user_id, mapping.get(st, "st_present"))


def setup_menu_button():
    commands = [
        BotCommand("start", "Botni boshlash / til tanlash"),
        BotCommand("menu", "Asosiy menyuni ochish"),
        BotCommand("lang", "Tilni o'zgartirish"),
        BotCommand("webapp", "Web App menyuni ochish"),
    ]
    try:
        bot.set_my_commands(commands, scope=BotCommandScopeDefault())
    except Exception as e:
        logger.warning("set_my_commands xatosi: %s", e)

    if WEBAPP_URL.startswith("https://"):
        try:
            bot.set_chat_menu_button(
                menu_button=MenuButtonWebApp(
                    text="Web App",
                    web_app=WebAppInfo(url=WEBAPP_URL),
                )
            )
            logger.info("MenuButtonWebApp o'rnatildi: %s", WEBAPP_URL)
        except Exception as e:
            logger.warning("set_chat_menu_button xatosi: %s", e)
    else:
        try:
            from telebot.types import MenuButtonCommands
            bot.set_chat_menu_button(menu_button=MenuButtonCommands())
        except Exception as e:
            logger.warning("set_chat_menu_button fallback xatosi: %s", e)
        logger.warning("WEBAPP_URL https:// bilan boshlanmagan, MenuButtonWebApp o'rnatilmadi.")


def accessible_groups(conn: sqlite3.Connection, user_id: int) -> list[sqlite3.Row]:
    if is_super_admin(user_id):
        return conn.execute(
            """
            SELECT g.id, g.owner_id, g.name,
                   (SELECT COUNT(*) FROM students s
                    WHERE s.group_name=g.name AND s.owner_id=g.owner_id) AS cnt
            FROM groups_tbl g
            ORDER BY g.name
            """
        ).fetchall()
    return conn.execute(
        """
        SELECT g.id, g.owner_id, g.name,
               (SELECT COUNT(*) FROM students s
                WHERE s.group_name=g.name AND s.owner_id=g.owner_id) AS cnt
        FROM groups_tbl g
        WHERE g.owner_id = ?
           OR EXISTS (
               SELECT 1 FROM group_shares gs
               WHERE gs.group_id = g.id AND gs.shared_user_id = ?
           )
        ORDER BY g.name
        """,
        (user_id, user_id),
    ).fetchall()


def resolve_group_for_user(conn: sqlite3.Connection, user_id: int, group_name: str) -> tuple[int, str] | None:
    if is_super_admin(user_id):
        row = conn.execute(
            "SELECT owner_id, name FROM groups_tbl WHERE name=? LIMIT 1",
            (group_name,),
        ).fetchone()
        if row:
            return int(row["owner_id"]), row["name"]
        return user_id, group_name

    row = conn.execute(
        """
        SELECT g.owner_id, g.name
        FROM groups_tbl g
        WHERE g.name = ?
          AND (
              g.owner_id = ?
              OR EXISTS (
                  SELECT 1 FROM group_shares gs
                  WHERE gs.group_id = g.id AND gs.shared_user_id = ?
              )
          )
        LIMIT 1
        """,
        (group_name, user_id, user_id),
    ).fetchone()
    if row:
        return int(row["owner_id"]), row["name"]
    return None


def get_group_by_id_for_user(conn: sqlite3.Connection, user_id: int, gid: int) -> sqlite3.Row | None:
    if is_super_admin(user_id):
        return conn.execute("SELECT id, owner_id, name FROM groups_tbl WHERE id=?", (gid,)).fetchone()
    return conn.execute(
        """
        SELECT g.id, g.owner_id, g.name
        FROM groups_tbl g
        WHERE g.id = ?
          AND (
              g.owner_id = ?
              OR EXISTS (
                  SELECT 1 FROM group_shares gs
                  WHERE gs.group_id = g.id AND gs.shared_user_id = ?
              )
          )
        """,
        (gid, user_id, user_id),
    ).fetchone()


@bot.message_handler(commands=["start", "lang"])
def cmd_start(message: types.Message):
    uid = message.from_user.id if message.from_user else 0
    logger.info("START from %s", uid)
    track_user(message)
    bot.send_message(message.chat.id, f"👋 <b>{t(uid, 'welcome')}</b>", reply_markup=lang_kb())


@bot.message_handler(commands=["menu"])
def cmd_menu(message: types.Message):
    uid = message.from_user.id if message.from_user else 0
    track_user(message)
    bot.send_message(message.chat.id, "👇", reply_markup=main_menu(uid))


@bot.message_handler(commands=["webapp"])
def cmd_webapp(message: types.Message):
    uid = message.from_user.id if message.from_user else 0
    track_user(message)
    if not WEBAPP_URL.startswith("https://"):
        bot.send_message(
            message.chat.id,
            "⚠️ <b>WEBAPP_URL</b> sozlanmagan yoki <code>https://</code> emas.\n"
            "Railway Variables bo'limiga <code>WEBAPP_URL=https://...</code> kiriting.",
            reply_markup=main_menu(uid),
        )
        return
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton(t(uid, "menu_webapp"), web_app=WebAppInfo(url=WEBAPP_URL)))
    bot.send_message(message.chat.id, "🌐 Web App:", reply_markup=kb)


@bot.callback_query_handler(func=lambda c: bool(c.data and c.data.startswith("lang:")))
def cb_lang(call: types.CallbackQuery):
    lang = call.data.split(":", 1)[1]
    uid = call.from_user.id
    set_lang(uid, lang)
    bot.answer_callback_query(call.id)
    bot.edit_message_text(t(uid, "lang_set"), call.message.chat.id, call.message.message_id)
    bot.send_message(call.message.chat.id, "👇", reply_markup=main_menu(uid))


def handle_groups(message: types.Message):
    uid = message.from_user.id
    with get_conn() as conn:
        groups = accessible_groups(conn, uid)
    kb = types.InlineKeyboardMarkup(row_width=2)
    if groups:
        text = "👥 <b>Guruhlar ro'yxati</b> (ustiga bosing):"
        for g in groups[:30]:
            kb.add(types.InlineKeyboardButton(f"{g['name']} ({g['cnt']})", callback_data=f"grp_view:{g['id']}"))
    else:
        text = "👥 Hali guruhingiz yo'q."

    kb.add(
        types.InlineKeyboardButton("➕ Guruh qo'shish", callback_data="grp_add"),
        types.InlineKeyboardButton("➕ Odam qo'shish", callback_data="std_add"),
    )
    kb.add(
        types.InlineKeyboardButton("🔗 Guruhni ulashish", callback_data="grp_share"),
        types.InlineKeyboardButton("🗑 Guruhni o'chirish", callback_data="grp_del_menu"),
    )
    kb.add(types.InlineKeyboardButton("🗑 O'quvchini o'chirish", callback_data="std_del_menu"))
    bot.send_message(message.chat.id, text, reply_markup=kb)


def handle_attendance(message: types.Message):
    uid = message.from_user.id
    with get_conn() as conn:
        groups = accessible_groups(conn, uid)
    if not groups:
        bot.send_message(message.chat.id, "Avval guruh qo'shing.")
        return
    kb = types.InlineKeyboardMarkup(row_width=2)
    for g in groups[:20]:
        kb.add(types.InlineKeyboardButton(f"📌 {g['name']}", callback_data=f"att_g:{g['id']}"))
    kb.add(types.InlineKeyboardButton("✏️ Davomatni tahrirlash", callback_data="att_edit_menu"))
    bot.send_message(message.chat.id, "Guruhni tanlang:", reply_markup=kb)


def handle_stats(message: types.Message):
    uid = message.from_user.id
    with get_conn() as conn:
        if is_super_admin(uid):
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
            highlights = conn.execute(
                """
                SELECT h.category, h.certificate, h.note, s.full_name, s.group_name
                FROM student_highlights h
                JOIN students s ON s.id = h.student_id
                ORDER BY h.category, s.group_name, s.full_name
                """
            ).fetchall()
        else:
            most = conn.execute(
                """
                SELECT s.full_name, s.group_name,
                       COALESCE(SUM(CASE WHEN a.status='present' THEN 1 ELSE 0 END), 0) AS p_cnt
                FROM students s
                LEFT JOIN attendance a ON a.student_id = s.id
                WHERE s.owner_id = ?
                   OR EXISTS (
                       SELECT 1 FROM groups_tbl g
                       JOIN group_shares gs ON gs.group_id = g.id
                       WHERE g.name = s.group_name AND g.owner_id = s.owner_id AND gs.shared_user_id = ?
                   )
                GROUP BY s.id
                ORDER BY p_cnt DESC, s.full_name ASC
                LIMIT 10
                """,
                (uid, uid),
            ).fetchall()
            least = conn.execute(
                """
                SELECT s.full_name, s.group_name,
                       COALESCE(SUM(CASE WHEN a.status='present' THEN 1 ELSE 0 END), 0) AS p_cnt,
                       COALESCE(SUM(CASE WHEN a.status='absent' THEN 1 ELSE 0 END), 0) AS ab_cnt
                FROM students s
                LEFT JOIN attendance a ON a.student_id = s.id
                WHERE s.owner_id = ?
                   OR EXISTS (
                       SELECT 1 FROM groups_tbl g
                       JOIN group_shares gs ON gs.group_id = g.id
                       WHERE g.name = s.group_name AND g.owner_id = s.owner_id AND gs.shared_user_id = ?
                   )
                GROUP BY s.id
                ORDER BY p_cnt ASC, ab_cnt DESC, s.full_name ASC
                LIMIT 10
                """,
                (uid, uid),
            ).fetchall()
            highlights = conn.execute(
                """
                SELECT h.category, h.certificate, h.note, s.full_name, s.group_name
                FROM student_highlights h
                JOIN students s ON s.id = h.student_id
                WHERE h.owner_id = ?
                   OR EXISTS (
                       SELECT 1 FROM groups_tbl g
                       JOIN group_shares gs ON gs.group_id = g.id
                       WHERE g.name = s.group_name AND g.owner_id = s.owner_id AND gs.shared_user_id = ?
                   )
                ORDER BY h.category, s.group_name, s.full_name
                """,
                (uid, uid),
            ).fetchall()

    most_txt = "\n".join(f"• {r['full_name']} [{r['group_name']}]: <b>{r['p_cnt']}</b>" for r in most) or "—"
    least_txt = (
        "\n".join(
            f"• {r['full_name']} [{r['group_name']}]: keldi <b>{r['p_cnt']}</b>, kelmadi <b>{r['ab_cnt']}</b>"
            for r in least
        )
        or "—"
    )
    tops = [h for h in highlights if h["category"] == "top"]
    lows = [h for h in highlights if h["category"] == "low"]
    top_txt = "\n".join(
        f"• {h['full_name']} [{h['group_name']}] — Sertifikat: <b>{h['certificate'] or '—'}</b>"
        for h in tops
    ) or "—"
    low_txt = "\n".join(
        f"• {h['full_name']} [{h['group_name']}] — Sertifikat: <b>{h['certificate'] or '—'}</b>"
        for h in lows
    ) or "—"

    bot.send_message(
        message.chat.id,
        "📊 <b>Statistika paneli</b>\n\n"
        f"🏆 <b>Eng ko'p keladiganlar:</b>\n{most_txt}\n\n"
        f"⚠️ <b>Eng kam keladiganlar:</b>\n{least_txt}\n\n"
        f"🌟 <b>Top o'quvchilar va sertifikatlar:</b>\n{top_txt}\n\n"
        f"📉 <b>Past ko'rsatkichli o'quvchilar va sertifikatlar:</b>\n{low_txt}",
    )


def handle_parents(message: types.Message):
    uid = message.from_user.id
    with get_conn() as conn:
        groups = accessible_groups(conn, uid)
    if not groups:
        bot.send_message(message.chat.id, "Avval guruh qo'shing.")
        return
    kb = types.InlineKeyboardMarkup(row_width=2)
    for g in groups[:30]:
        kb.add(types.InlineKeyboardButton(f"📞 {g['name']}", callback_data=f"par_g:{g['id']}"))
    bot.send_message(message.chat.id, "Qaysi guruh o'quvchisining ota-ona raqamini kiritamiz?", reply_markup=kb)


def handle_settings(message: types.Message):
    uid = message.from_user.id
    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(
        types.InlineKeyboardButton("✏️ O'quvchi ismini to'g'rilash", callback_data="fix_name"),
        types.InlineKeyboardButton("✏️ Davomatni tahrirlash", callback_data="att_edit_menu"),
        types.InlineKeyboardButton("📞 Ota-ona raqamini yangilash", callback_data="fix_phone"),
        types.InlineKeyboardButton("🗑 O'quvchini o'chirish", callback_data="std_del_menu"),
        types.InlineKeyboardButton("🗑 Guruhni o'chirish", callback_data="grp_del_menu"),
        types.InlineKeyboardButton("🌐 Tilni o'zgartirish", callback_data="fix_lang"),
    )
    wa_status = WEBAPP_URL if WEBAPP_URL.startswith("https://") else "sozlanmagan (WEBAPP_URL)"
    bot.send_message(
        message.chat.id,
        f"⚙️ <b>Sozlamalar</b>\nWeb App: <code>{wa_status}</code>",
        reply_markup=kb,
    )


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
        for i, line in enumerate(p):
            cmds.append(f"({esc(line)}) Tj" if i == 0 else f"T* ({esc(line)}) Tj")
        cmds.append("ET")
        stream = "\n".join(cmds).encode("latin-1", "replace")
        cid, pid = nid, nid + 1
        nid += 2
        page_ids.append(pid)
        objs.append((cid, b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n" + stream + b"\nendstream"))
        page_dict = (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
            b"/Resources << /Font << /F1 1 0 R >> >> /Contents "
            + str(cid).encode("ascii")
            + b" 0 R >>"
        )
        objs.append((pid, page_dict))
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
    uid = message.from_user.id
    today = now_tz().strftime("%Y-%m-%d")
    with get_conn() as conn:
        if is_super_admin(uid):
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
        else:
            rows = conn.execute(
                """
                SELECT a.group_name, s.full_name, s.parent_phone, a.status
                FROM attendance a
                JOIN students s ON s.id = a.student_id
                WHERE a.att_date = ?
                  AND (
                      a.owner_id = ?
                      OR EXISTS (
                          SELECT 1 FROM groups_tbl g
                          JOIN group_shares gs ON gs.group_id = g.id
                          WHERE g.name = a.group_name AND g.owner_id = a.owner_id AND gs.shared_user_id = ?
                      )
                  )
                ORDER BY a.group_name, s.full_name
                """,
                (today, uid, uid),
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
    bio_pdf = io.BytesIO(build_simple_pdf(pdf_lines))
    bio_pdf.name = f"davomat_{today}.pdf"
    bot.send_document(message.chat.id, bio_pdf, caption="📕 PDF varianti")


def handle_backup(message: types.Message):
    if not os.path.exists(DB_PATH):
        bot.send_message(message.chat.id, "❌ Baza topilmadi.")
        return
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
            tmp_path = tmp.name
        with sqlite3.connect(DB_PATH, timeout=30) as src, sqlite3.connect(tmp_path) as dst:
            src.backup(dst)
        with open(tmp_path, "rb") as f:
            bot.send_document(
                message.chat.id,
                f,
                visible_file_name=f"backup_{now_tz().strftime('%Y-%m-%d_%H%M')}.db",
            )
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.remove(tmp_path)


@bot.message_handler(content_types=["web_app_data"])
def handle_webapp_data(message: types.Message):
    uid = message.from_user.id if message.from_user else 0
    track_user(message)
    try:
        data = json.loads(message.web_app_data.data)
    except Exception:
        bot.send_message(message.chat.id, "❌ Web App ma'lumoti o'qilmadi.")
        return

    action = data.get("action")
    if action == "attendance":
        grp = (data.get("group") or "").strip()
        name = (data.get("student") or "").strip()
        st = (data.get("status") or "present").strip()
        if not grp or not name:
            bot.send_message(message.chat.id, "❌ Guruh va o'quvchi ismi bo'sh bo'lmasligi kerak.")
            return
        if st not in ("present", "absent", "excused"):
            st = "present"
        today = now_tz().strftime("%Y-%m-%d")
        with get_conn() as conn:
            resolved = resolve_group_for_user(conn, uid, grp)
            if resolved is None:
                owner_id = uid
                conn.execute("INSERT OR IGNORE INTO groups_tbl (owner_id, name) VALUES (?, ?)", (owner_id, grp))
            else:
                owner_id, grp = resolved
            conn.execute(
                """
                INSERT INTO students (owner_id, group_name, full_name, parent_phone)
                VALUES (?, ?, ?, '')
                ON CONFLICT(owner_id, group_name, full_name) DO NOTHING
                """,
                (owner_id, grp, name),
            )
            s = conn.execute(
                "SELECT id FROM students WHERE owner_id=? AND group_name=? AND full_name=?",
                (owner_id, grp, name),
            ).fetchone()
            if s:
                conn.execute(
                    """
                    INSERT INTO attendance (owner_id, group_name, student_id, att_date, status)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(student_id, att_date) DO UPDATE SET status=excluded.status
                    """,
                    (owner_id, grp, s["id"], today, st),
                )
            conn.commit()
        bot.send_message(
            message.chat.id,
            f"✅ Saqlandi: <b>{name}</b> ({grp}) — {status_label(uid, st)}",
            reply_markup=main_menu(uid),
        )
    elif action == "highlight":
        grp = (data.get("group") or "").strip()
        name = (data.get("student") or "").strip()
        cat = "low" if (data.get("category") or "").strip() == "low" else "top"
        cert = (data.get("certificate") or "").strip()
        note = (data.get("note") or "").strip()
        if not grp or not name:
            bot.send_message(message.chat.id, "❌ Guruh va o'quvchi ismi bo'sh bo'lmasligi kerak.")
            return
        with get_conn() as conn:
            resolved = resolve_group_for_user(conn, uid, grp)
            if resolved is None:
                owner_id = uid
                conn.execute("INSERT OR IGNORE INTO groups_tbl (owner_id, name) VALUES (?, ?)", (owner_id, grp))
            else:
                owner_id, grp = resolved
            conn.execute(
                """
                INSERT INTO students (owner_id, group_name, full_name, parent_phone)
                VALUES (?, ?, ?, '')
                ON CONFLICT(owner_id, group_name, full_name) DO NOTHING
                """,
                (owner_id, grp, name),
            )
            s = conn.execute(
                "SELECT id FROM students WHERE owner_id=? AND group_name=? AND full_name=?",
                (owner_id, grp, name),
            ).fetchone()
            if s:
                conn.execute(
                    """
                    INSERT INTO student_highlights (owner_id, group_name, student_id, category, certificate, note, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(student_id, category) DO UPDATE SET
                        certificate=excluded.certificate,
                        note=excluded.note,
                        updated_at=excluded.updated_at
                    """,
                    (owner_id, grp, s["id"], cat, cert, note, now_tz().strftime("%Y-%m-%d %H:%M:%S")),
                )
            conn.commit()
        label = "Top o'quvchi" if cat == "top" else "Past ko'rsatkichli o'quvchi"
        bot.send_message(
            message.chat.id,
            f"✅ Saqlandi ({label}): <b>{name}</b> ({grp}) — Sertifikat: <b>{cert or '—'}</b>",
            reply_markup=main_menu(uid),
        )


@bot.callback_query_handler(func=lambda c: True)
def cb_all(call: types.CallbackQuery):
    data = call.data or ""
    uid = call.from_user.id
    chat_id = call.message.chat.id
    bot.answer_callback_query(call.id)

    try:
        if data == "grp_add":
            msg = bot.send_message(chat_id, "Guruh nomini kiriting:")
            bot.register_next_step_handler(msg, save_group)
        elif data.startswith("grp_view:"):
            gid = int(data.split(":", 1)[1])
            with get_conn() as conn:
                g = get_group_by_id_for_user(conn, uid, gid)
                if not g:
                    bot.send_message(chat_id, "❌ Guruh topilmadi yoki ruxsat yo'q.")
                    return
                students = conn.execute(
                    "SELECT full_name, parent_phone FROM students WHERE group_name=? AND owner_id=? ORDER BY full_name",
                    (g["name"], g["owner_id"]),
                ).fetchall()
            if not students:
                bot.send_message(chat_id, f"👥 <b>{g['name']}</b> guruhida hali o'quvchi yo'q.")
                return
            lines = [f"👥 <b>{g['name']}</b> ({len(students)} ta o'quvchi):\n"]
            for idx, s in enumerate(students, 1):
                phone = s["parent_phone"] or "—"
                lines.append(f"{idx}. <b>{s['full_name']}</b> — <code>{phone}</code>")
            bot.send_message(chat_id, "\n".join(lines))
        elif data == "grp_share":
            with get_conn() as conn:
                groups = accessible_groups(conn, uid)
            if not groups:
                bot.send_message(chat_id, "Avval guruh qo'shing.")
                return
            kb = types.InlineKeyboardMarkup(row_width=2)
            for g in groups[:30]:
                kb.add(types.InlineKeyboardButton(f"🔗 {g['name']}", callback_data=f"share_g:{g['id']}"))
            bot.send_message(chat_id, "Qaysi guruhni ulashamiz?", reply_markup=kb)
        elif data.startswith("share_g:"):
            gid = int(data.split(":", 1)[1])
            msg = bot.send_message(chat_id, "Ulashiladigan foydalanuvchi Telegram ID sini kiriting:")
            bot.register_next_step_handler(msg, save_group_share_by_id, gid)
        elif data == "std_add":
            with get_conn() as conn:
                groups = accessible_groups(conn, uid)
            if not groups:
                bot.send_message(chat_id, "Avval guruh qo'shing.")
                return
            kb = types.InlineKeyboardMarkup(row_width=2)
            for g in groups[:30]:
                kb.add(types.InlineKeyboardButton(f"📌 {g['name']}", callback_data=f"std_g:{g['id']}"))
            bot.send_message(chat_id, "Qaysi guruhga odam qo'shamiz?", reply_markup=kb)
        elif data.startswith("std_g:"):
            gid = int(data.split(":", 1)[1])
            with get_conn() as conn:
                g = get_group_by_id_for_user(conn, uid, gid)
            if not g:
                bot.send_message(chat_id, "❌ Guruh topilmadi yoki ruxsat yo'q.")
                return
            msg = bot.send_message(
                chat_id,
                f"<b>{g['name']}</b> guruhiga qo'shiladigan odamning <b>Ism Familiya</b>sini kiriting:",
            )
            bot.register_next_step_handler(msg, save_student_name_only, int(g["owner_id"]), g["name"])
        elif data.startswith("par_g:"):
            gid = int(data.split(":", 1)[1])
            with get_conn() as conn:
                g = get_group_by_id_for_user(conn, uid, gid)
                if not g:
                    bot.send_message(chat_id, "❌ Guruh topilmadi yoki ruxsat yo'q.")
                    return
                students = conn.execute(
                    "SELECT id, full_name, parent_phone FROM students WHERE group_name=? AND owner_id=? ORDER BY full_name",
                    (g["name"], g["owner_id"]),
                ).fetchall()
            if not students:
                bot.send_message(chat_id, f"<b>{g['name']}</b> guruhida o'quvchi yo'q.")
                return
            kb = types.InlineKeyboardMarkup(row_width=1)
            for s in students[:40]:
                phone = s["parent_phone"] or "raqam yo'q"
                kb.add(types.InlineKeyboardButton(f"{s['full_name']} ({phone})", callback_data=f"par_s:{s['id']}"))
            bot.send_message(chat_id, f"<b>{g['name']}</b> — o'quvchini tanlang:", reply_markup=kb)
        elif data.startswith("par_s:"):
            sid = int(data.split(":", 1)[1])
            with get_conn() as conn:
                s = conn.execute("SELECT id, owner_id, group_name, full_name FROM students WHERE id=?", (sid,)).fetchone()
                if not s or (not is_super_admin(uid) and resolve_group_for_user(conn, uid, s["group_name"]) is None):
                    bot.send_message(chat_id, "❌ O'quvchi topilmadi yoki ruxsat yo'q.")
                    return
            msg = bot.send_message(
                chat_id,
                f"<b>{s['full_name']}</b> ({s['group_name']}) uchun ota-ona raqamini kiriting (masalan: <code>+998901234567</code>):",
            )
            bot.register_next_step_handler(msg, save_parent_phone_for_student, sid)
        elif data.startswith("att_g:"):
            gid = int(data.split(":", 1)[1])
            today = now_tz().strftime("%Y-%m-%d")
            with get_conn() as conn:
                g = get_group_by_id_for_user(conn, uid, gid)
                if not g:
                    bot.send_message(chat_id, "❌ Guruh topilmadi yoki ruxsat yo'q.")
                    return
                students = conn.execute(
                    "SELECT id, full_name FROM students WHERE group_name=? AND owner_id=? ORDER BY full_name",
                    (g["name"], g["owner_id"]),
                ).fetchall()
            if not students:
                bot.send_message(chat_id, f"<b>{g['name']}</b> guruhida odam yo'q.")
                return
            for s in students[:30]:
                kb = types.InlineKeyboardMarkup(row_width=3)
                kb.add(
                    types.InlineKeyboardButton(t(uid, "st_present"), callback_data=f"mk:{s['id']}:present:{today}"),
                    types.InlineKeyboardButton(t(uid, "st_absent"), callback_data=f"mk:{s['id']}:absent:{today}"),
                    types.InlineKeyboardButton(t(uid, "st_excused"), callback_data=f"mk:{s['id']}:excused:{today}"),
                )
                bot.send_message(chat_id, f"<b>{s['full_name']}</b> ({g['name']}, {today})", reply_markup=kb)
        elif data.startswith("mk:"):
            _, sid_str, st, dt = data.split(":", 3)
            sid = int(sid_str)
            with get_conn() as conn:
                s = conn.execute("SELECT id, owner_id, group_name, full_name FROM students WHERE id=?", (sid,)).fetchone()
                if not s:
                    return
                if not is_super_admin(uid) and resolve_group_for_user(conn, uid, s["group_name"]) is None:
                    bot.send_message(chat_id, "❌ Ruxsat yo'q.")
                    return
                conn.execute(
                    """
                    INSERT INTO attendance (owner_id, group_name, student_id, att_date, status)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(student_id, att_date) DO UPDATE SET status=excluded.status
                    """,
                    (s["owner_id"], s["group_name"], sid, dt, st),
                )
                conn.commit()
            bot.edit_message_text(
                f"{status_label(uid, st)} — <b>{s['full_name']}</b> ({s['group_name']}, <code>{dt}</code>)",
                chat_id,
                call.message.message_id,
            )
        elif data == "grp_del_menu":
            with get_conn() as conn:
                groups = accessible_groups(conn, uid)
            if not groups:
                bot.send_message(chat_id, "O'chirish uchun guruh yo'q.")
                return
            kb = types.InlineKeyboardMarkup(row_width=2)
            for g in groups[:30]:
                kb.add(types.InlineKeyboardButton(f"🗑 {g['name']}", callback_data=f"grp_del_ask:{g['id']}"))
            bot.send_message(chat_id, "Qaysi guruhni o'chiramiz?", reply_markup=kb)
        elif data.startswith("grp_del_ask:"):
            gid = int(data.split(":", 1)[1])
            with get_conn() as conn:
                g = get_group_by_id_for_user(conn, uid, gid)
            if not g:
                bot.send_message(chat_id, "❌ Guruh topilmadi.")
                return
            kb = types.InlineKeyboardMarkup(row_width=2)
            kb.add(
                types.InlineKeyboardButton("✅ Ha, o'chirilsin", callback_data=f"grp_del_ok:{gid}"),
                types.InlineKeyboardButton("❌ Bekor qilish", callback_data="grp_del_cancel"),
            )
            bot.send_message(
                chat_id,
                f"⚠️ <b>{g['name']}</b> guruhi, uning o'quvchilari va davomat yozuvlari o'chiriladi. Tasdiqlaysizmi?",
                reply_markup=kb,
            )
        elif data == "grp_del_cancel":
            bot.send_message(chat_id, "Bekor qilindi.")
        elif data.startswith("grp_del_ok:"):
            gid = int(data.split(":", 1)[1])
            with get_conn() as conn:
                g = get_group_by_id_for_user(conn, uid, gid)
                if not g:
                    bot.send_message(chat_id, "❌ Guruh topilmadi.")
                    return
                if not is_super_admin(uid) and int(g["owner_id"]) != uid:
                    bot.send_message(chat_id, "❌ Faqat o'z guruhingizni o'chira olasiz.")
                    return
                owner_id, grp_name = int(g["owner_id"]), g["name"]
                conn.execute("DELETE FROM student_highlights WHERE owner_id=? AND group_name=?", (owner_id, grp_name))
                conn.execute("DELETE FROM attendance WHERE owner_id=? AND group_name=?", (owner_id, grp_name))
                conn.execute("DELETE FROM students WHERE owner_id=? AND group_name=?", (owner_id, grp_name))
                conn.execute("DELETE FROM group_shares WHERE group_id=?", (gid,))
                conn.execute("DELETE FROM groups_tbl WHERE id=?", (gid,))
                conn.commit()
            bot.send_message(chat_id, f"🗑 <b>{grp_name}</b> guruhi o'chirildi.")
        elif data == "std_del_menu":
            with get_conn() as conn:
                groups = accessible_groups(conn, uid)
            if not groups:
                bot.send_message(chat_id, "Guruhlar topilmadi.")
                return
            kb = types.InlineKeyboardMarkup(row_width=2)
            for g in groups[:30]:
                kb.add(types.InlineKeyboardButton(f"📌 {g['name']}", callback_data=f"std_del_g:{g['id']}"))
            bot.send_message(chat_id, "Qaysi guruhdan o'quvchini o'chiramiz?", reply_markup=kb)
        elif data.startswith("std_del_g:"):
            gid = int(data.split(":", 1)[1])
            with get_conn() as conn:
                g = get_group_by_id_for_user(conn, uid, gid)
                if not g:
                    bot.send_message(chat_id, "❌ Guruh topilmadi.")
                    return
                students = conn.execute(
                    "SELECT id, full_name FROM students WHERE group_name=? AND owner_id=? ORDER BY full_name",
                    (g["name"], g["owner_id"]),
                ).fetchall()
            if not students:
                bot.send_message(chat_id, f"<b>{g['name']}</b> guruhida o'quvchi yo'q.")
                return
            kb = types.InlineKeyboardMarkup(row_width=1)
            for s in students[:40]:
                kb.add(types.InlineKeyboardButton(f"🗑 {s['full_name']}", callback_data=f"std_del_s:{s['id']}"))
            bot.send_message(chat_id, f"<b>{g['name']}</b> — o'chiriladigan o'quvchini tanlang:", reply_markup=kb)
        elif data.startswith("std_del_s:"):
            sid = int(data.split(":", 1)[1])
            with get_conn() as conn:
                s = conn.execute("SELECT id, owner_id, group_name, full_name FROM students WHERE id=?", (sid,)).fetchone()
                if not s or (not is_super_admin(uid) and resolve_group_for_user(conn, uid, s["group_name"]) is None):
                    bot.send_message(chat_id, "❌ O'quvchi topilmadi yoki ruxsat yo'q.")
                    return
                conn.execute("DELETE FROM student_highlights WHERE student_id=?", (sid,))
                conn.execute("DELETE FROM attendance WHERE student_id=?", (sid,))
                conn.execute("DELETE FROM students WHERE id=?", (sid,))
                conn.commit()
            bot.send_message(chat_id, f"🗑 O'chirildi: <b>{s['full_name']}</b> ({s['group_name']})")
        elif data == "fix_name":
            with get_conn() as conn:
                groups = accessible_groups(conn, uid)
            if not groups:
                bot.send_message(chat_id, "Guruhlar topilmadi.")
                return
            kb = types.InlineKeyboardMarkup(row_width=2)
            for g in groups[:30]:
                kb.add(types.InlineKeyboardButton(f"✏️ {g['name']}", callback_data=f"fix_name_g:{g['id']}"))
            bot.send_message(chat_id, "Qaysi guruh o'quvchisining ismini tahrirlaymiz?", reply_markup=kb)
        elif data.startswith("fix_name_g:"):
            gid = int(data.split(":", 1)[1])
            with get_conn() as conn:
                g = get_group_by_id_for_user(conn, uid, gid)
                if not g:
                    bot.send_message(chat_id, "❌ Guruh topilmadi.")
                    return
                students = conn.execute(
                    "SELECT id, full_name FROM students WHERE group_name=? AND owner_id=? ORDER BY full_name",
                    (g["name"], g["owner_id"]),
                ).fetchall()
            if not students:
                bot.send_message(chat_id, f"<b>{g['name']}</b> guruhida o'quvchi yo'q.")
                return
            kb = types.InlineKeyboardMarkup(row_width=1)
            for s in students[:40]:
                kb.add(types.InlineKeyboardButton(s["full_name"], callback_data=f"fix_name_s:{s['id']}"))
            bot.send_message(chat_id, f"<b>{g['name']}</b> — o'quvchini tanlang:", reply_markup=kb)
        elif data.startswith("fix_name_s:"):
            sid = int(data.split(":", 1)[1])
            with get_conn() as conn:
                s = conn.execute("SELECT id, group_name, full_name FROM students WHERE id=?", (sid,)).fetchone()
                if not s or (not is_super_admin(uid) and resolve_group_for_user(conn, uid, s["group_name"]) is None):
                    bot.send_message(chat_id, "❌ O'quvchi topilmadi yoki ruxsat yo'q.")
                    return
            msg = bot.send_message(chat_id, f"<b>{s['full_name']}</b> uchun yangi ism-familiyani kiriting:")
            bot.register_next_step_handler(msg, save_fixed_name_for_student, sid)
        elif data == "att_edit_menu":
            today = now_tz()
            kb = types.InlineKeyboardMarkup(row_width=2)
            for offset in range(0, 7):
                dt = (today - timedelta(days=offset)).strftime("%Y-%m-%d")
                label = "Bugun" if offset == 0 else dt
                kb.add(types.InlineKeyboardButton(f"📅 {label}", callback_data=f"att_edit_d:{dt}"))
            bot.send_message(chat_id, "Davomatni tahrirlash uchun sanani tanlang:", reply_markup=kb)
        elif data.startswith("att_edit_d:"):
            dt = data.split(":", 1)[1]
            with get_conn() as conn:
                groups = accessible_groups(conn, uid)
            if not groups:
                bot.send_message(chat_id, "Guruhlar topilmadi.")
                return
            kb = types.InlineKeyboardMarkup(row_width=2)
            for g in groups[:30]:
                kb.add(types.InlineKeyboardButton(f"📌 {g['name']}", callback_data=f"att_edit_g:{g['id']}:{dt}"))
            bot.send_message(chat_id, f"<b>{dt}</b> — guruhni tanlang:", reply_markup=kb)
        elif data.startswith("att_edit_g:"):
            _, gid_str, dt = data.split(":", 2)
            gid = int(gid_str)
            with get_conn() as conn:
                g = get_group_by_id_for_user(conn, uid, gid)
                if not g:
                    bot.send_message(chat_id, "❌ Guruh topilmadi.")
                    return
                students = conn.execute(
                    """
                    SELECT s.id, s.full_name, a.status
                    FROM students s
                    LEFT JOIN attendance a ON a.student_id = s.id AND a.att_date = ?
                    WHERE s.group_name=? AND s.owner_id=?
                    ORDER BY s.full_name
                    """,
                    (dt, g["name"], g["owner_id"]),
                ).fetchall()
            if not students:
                bot.send_message(chat_id, f"<b>{g['name']}</b> guruhida o'quvchi yo'q.")
                return
            kb = types.InlineKeyboardMarkup(row_width=1)
            for s in students[:40]:
                st_txt = status_label(uid, s["status"]) if s["status"] else "—"
                kb.add(types.InlineKeyboardButton(f"{s['full_name']} ({st_txt})", callback_data=f"att_edit_s:{s['id']}:{dt}"))
            bot.send_message(chat_id, f"<b>{g['name']}</b> ({dt}) — o'quvchini tanlang:", reply_markup=kb)
        elif data.startswith("att_edit_s:"):
            _, sid_str, dt = data.split(":", 2)
            sid = int(sid_str)
            with get_conn() as conn:
                s = conn.execute("SELECT id, group_name, full_name FROM students WHERE id=?", (sid,)).fetchone()
                if not s or (not is_super_admin(uid) and resolve_group_for_user(conn, uid, s["group_name"]) is None):
                    bot.send_message(chat_id, "❌ O'quvchi topilmadi.")
                    return
            kb = types.InlineKeyboardMarkup(row_width=2)
            kb.add(
                types.InlineKeyboardButton(t(uid, "st_present"), callback_data=f"att_edit_set:{sid}:present:{dt}"),
                types.InlineKeyboardButton(t(uid, "st_absent"), callback_data=f"att_edit_set:{sid}:absent:{dt}"),
                types.InlineKeyboardButton(t(uid, "st_excused"), callback_data=f"att_edit_set:{sid}:excused:{dt}"),
                types.InlineKeyboardButton("🗑 Yozuvni o'chirish", callback_data=f"att_edit_clr:{sid}:{dt}"),
            )
            bot.send_message(chat_id, f"<b>{s['full_name']}</b> ({s['group_name']}, <code>{dt}</code>) — yangi holat:", reply_markup=kb)
        elif data.startswith("att_edit_set:"):
            _, sid_str, st, dt = data.split(":", 3)
            sid = int(sid_str)
            with get_conn() as conn:
                s = conn.execute("SELECT id, owner_id, group_name, full_name FROM students WHERE id=?", (sid,)).fetchone()
                if not s or (not is_super_admin(uid) and resolve_group_for_user(conn, uid, s["group_name"]) is None):
                    bot.send_message(chat_id, "❌ Ruxsat yo'q.")
                    return
                conn.execute(
                    """
                    INSERT INTO attendance (owner_id, group_name, student_id, att_date, status)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(student_id, att_date) DO UPDATE SET status=excluded.status
                    """,
                    (s["owner_id"], s["group_name"], sid, dt, st),
                )
                conn.commit()
            bot.edit_message_text(
                f"✅ Yangilandi: <b>{s['full_name']}</b> ({s['group_name']}, <code>{dt}</code>) — {status_label(uid, st)}",
                chat_id,
                call.message.message_id,
            )
        elif data.startswith("att_edit_clr:"):
            _, sid_str, dt = data.split(":", 2)
            sid = int(sid_str)
            with get_conn() as conn:
                s = conn.execute("SELECT id, group_name, full_name FROM students WHERE id=?", (sid,)).fetchone()
                if not s or (not is_super_admin(uid) and resolve_group_for_user(conn, uid, s["group_name"]) is None):
                    bot.send_message(chat_id, "❌ Ruxsat yo'q.")
                    return
                conn.execute("DELETE FROM attendance WHERE student_id=? AND att_date=?", (sid, dt))
                conn.commit()
            bot.edit_message_text(
                f"🗑 Davomat yozuvi o'chirildi: <b>{s['full_name']}</b> ({s['group_name']}, <code>{dt}</code>)",
                chat_id,
                call.message.message_id,
            )
        elif data == "fix_phone":
            handle_parents(call.message)
        elif data == "fix_lang":
            bot.send_message(chat_id, "Tilni tanlang:", reply_markup=lang_kb())
    except Exception as e:
        logger.exception("Callback xatosi (%s): %s", data, e)
        bot.send_message(chat_id, "❌ Xatolik yuz berdi, logni tekshiring.")


def save_group(message: types.Message):
    uid = message.from_user.id
    name = (message.text or "").strip()
    if not name or detect_menu_key(name):
        bot.send_message(message.chat.id, "❌ Guruh nomi bo'sh bo'lmasligi kerak.", reply_markup=main_menu(uid))
        return
    with get_conn() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO groups_tbl (owner_id, name) VALUES (?, ?)",
            (uid, name),
        )
        conn.commit()
    bot.send_message(message.chat.id, f"✅ Guruh qo'shildi: <b>{name}</b>", reply_markup=main_menu(uid))


def save_group_share_by_id(message: types.Message, gid: int):
    uid = message.from_user.id
    raw = (message.text or "").strip()
    if not raw.isdigit():
        bot.send_message(message.chat.id, "❌ Faqat raqamli Telegram ID kiriting.", reply_markup=main_menu(uid))
        return
    target_uid = int(raw)
    with get_conn() as conn:
        g = conn.execute("SELECT id, owner_id, name FROM groups_tbl WHERE id=?", (gid,)).fetchone()
        if not g:
            bot.send_message(message.chat.id, "❌ Guruh topilmadi.", reply_markup=main_menu(uid))
            return
        if not is_super_admin(uid) and int(g["owner_id"]) != uid:
            bot.send_message(message.chat.id, "❌ Faqat o'z guruhingizni ulasha olasiz.", reply_markup=main_menu(uid))
            return
        conn.execute(
            "INSERT OR IGNORE INTO group_shares (group_id, shared_user_id) VALUES (?, ?)",
            (gid, target_uid),
        )
        conn.commit()
    bot.send_message(
        message.chat.id,
        f"✅ <b>{g['name']}</b> guruhi ulashildi.",
        reply_markup=main_menu(uid),
    )


def save_student_name_only(message: types.Message, owner_id: int, group_name: str):
    uid = message.from_user.id if message.from_user else 0
    name = " ".join((message.text or "").split())
    if not name or detect_menu_key(name):
        bot.send_message(message.chat.id, "❌ Bekor qilindi.", reply_markup=main_menu(uid))
        return
    try:
        with get_conn() as conn:
            conn.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS idx_students_owner_grp_name
                ON students(owner_id, group_name, full_name)
                """
            )
            before = conn.total_changes
            conn.execute(
                """
                INSERT OR IGNORE INTO students (owner_id, group_name, full_name, parent_phone)
                VALUES (?, ?, ?, '')
                """,
                (owner_id, group_name, name),
            )
            conn.commit()
            added = (conn.total_changes - before) > 0
        if not added:
            bot.send_message(
                message.chat.id,
                f"⚠️ <b>{name}</b> ({group_name}) guruhida allaqachon bor.",
                reply_markup=main_menu(uid),
            )
            return
        bot.send_message(
            message.chat.id,
            f"✅ Qo'shildi: <b>{name}</b> ({group_name})\n"
            f"📞 Ota-ona raqamini <b>Ota-onalar raqami</b> menyusidan kiritishingiz mumkin.",
            reply_markup=main_menu(uid),
        )
    except Exception as e:
        logger.exception("save_student_name_only xatosi: %s", e)
        bot.send_message(
            message.chat.id,
            f"❌ Saqlashda xatolik: <code>{e}</code>",
            reply_markup=main_menu(uid),
        )


def save_parent_phone_for_student(message: types.Message, student_id: int):
    uid = message.from_user.id
    phone = (message.text or "").strip()
    if not phone or detect_menu_key(phone):
        bot.send_message(message.chat.id, "❌ Bekor qilindi.", reply_markup=main_menu(uid))
        return
    with get_conn() as conn:
        s = conn.execute("SELECT id, group_name, full_name FROM students WHERE id=?", (student_id,)).fetchone()
        if not s or (not is_super_admin(uid) and resolve_group_for_user(conn, uid, s["group_name"]) is None):
            bot.send_message(message.chat.id, "❌ Ruxsat yo'q.", reply_markup=main_menu(uid))
            return
        conn.execute("UPDATE students SET parent_phone=? WHERE id=?", (phone, student_id))
        conn.commit()
    bot.send_message(
        message.chat.id,
        f"✅ Saqlandi: <b>{s['full_name']}</b> ({s['group_name']}) — <code>{phone}</code>",
        reply_markup=main_menu(uid),
    )


def save_fixed_name_for_student(message: types.Message, student_id: int):
    uid = message.from_user.id
    new_name = (message.text or "").strip()
    if not new_name or detect_menu_key(new_name):
        bot.send_message(message.chat.id, "❌ Bekor qilindi.", reply_markup=main_menu(uid))
        return
    with get_conn() as conn:
        s = conn.execute("SELECT id, group_name, full_name FROM students WHERE id=?", (student_id,)).fetchone()
        if not s or (not is_super_admin(uid) and resolve_group_for_user(conn, uid, s["group_name"]) is None):
            bot.send_message(message.chat.id, "❌ Ruxsat yo'q.", reply_markup=main_menu(uid))
            return
        conn.execute("UPDATE students SET full_name=? WHERE id=?", (new_name, student_id))
        conn.commit()
    bot.send_message(
        message.chat.id,
        f"✅ Ism yangilandi: <b>{s['full_name']}</b> → <b>{new_name}</b>",
        reply_markup=main_menu(uid),
    )


def save_fixed_name(message: types.Message):
    uid = message.from_user.id
    parts = [p.strip() for p in (message.text or "").split("|")]
    if len(parts) != 3 or not all(parts):
        bot.send_message(message.chat.id, "❌ Format: <code>Guruh | Eski Ism | Yangi Ism</code>", reply_markup=main_menu(uid))
        return
    grp, old_name, new_name = parts
    with get_conn() as conn:
        resolved = resolve_group_for_user(conn, uid, grp)
        if not resolved:
            bot.send_message(message.chat.id, "❌ Guruh topilmadi.", reply_markup=main_menu(uid))
            return
        owner_id, grp_name = resolved
        cur = conn.execute(
            "UPDATE students SET full_name=? WHERE owner_id=? AND group_name=? AND full_name=?",
            (new_name, owner_id, grp_name, old_name),
        )
        conn.commit()
    if cur.rowcount == 0:
        bot.send_message(message.chat.id, "❌ O'quvchi topilmadi.", reply_markup=main_menu(uid))
        return
    bot.send_message(message.chat.id, "✅ Ism yangilandi.", reply_markup=main_menu(uid))


@bot.message_handler(func=lambda m: True)
def menu_router(message: types.Message):
    track_user(message)
    key = detect_menu_key(message.text)
    if not key:
        return
    try:
        if key == "menu_groups":
            handle_groups(message)
        elif key == "menu_att":
            handle_attendance(message)
        elif key == "menu_stats":
            handle_stats(message)
        elif key == "menu_parents":
            handle_parents(message)
        elif key == "menu_settings":
            handle_settings(message)
        elif key == "menu_excel":
            handle_excel_today(message)
        elif key == "menu_backup":
            handle_backup(message)
    except Exception as e:
        logger.exception("Menyu xatosi (%s): %s", key, e)
        bot.send_message(message.chat.id, "❌ Amalni bajarishda xatolik yuz berdi.")


def run_bot():
    init_db()
    try:
        bot.delete_webhook(drop_pending_updates=True)
        logger.info("Webhook tozalandi.")
    except Exception as e:
        logger.warning("delete_webhook xatosi: %s", e)

    setup_menu_button()

    logger.info("POLLING STARTED | DB_PATH=%s | ADMINS=%s", DB_PATH, sorted(ADMIN_IDS))
    while True:
        try:
            bot.infinity_polling(skip_pending=True, timeout=30, long_polling_timeout=25)
        except Exception as e:
            err = str(e)
            logger.error("Polling xatosi: %s", err)
            time.sleep(15 if ("409" in err or "Conflict" in err) else 5)


if __name__ == "__main__":
    run_bot()
