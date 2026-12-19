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


def is_super_admin(user_id: int) -> bool
