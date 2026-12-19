import logging
import os
import sys
import time
import telebot
from telebot import types

# Loglarni darhol Railway konsoliga chiqarish (buffered bo'lmasligi uchun)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("davomatbot")

BOT_TOKEN = (os.getenv("BOT_TOKEN") or "").strip()
DB_PATH = (os.getenv("DB_PATH") or "/app/data/davomat.db").strip()

if not BOT_TOKEN:
    logger.error("BOT_TOKEN environment variable topilmadi!")
    sys.exit(1)

# Volume papkasini tekshirish
db_dir = os.path.dirname(DB_PATH)
if db_dir:
    os.makedirs(db_dir, exist_ok=True)
logger.info("DB_PATH sozlandi: %s", DB_PATH)

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")


def main_menu() -> types.ReplyKeyboardMarkup:
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row("👥 Guruhlar", "✍️ Davomatni tahrirlash")
    kb.row("🗓 Jadval", "🔔 Eslatmalar")
    kb.row("📣 Xabarnoma", "🛡 Foydalanuvchilar")
    kb.row("⚙️ Sozlamalar", "💾 Bazani saqlash")
    kb.row("📄 Excel yuklab olish", "🧾 CSV yuklab olish", "📕 PDF yuklab olish")
    return kb


@bot.message_handler(commands=["start"])
def handle_start(message: types.Message):
    logger.info("/start from user_id=%s", message.from_user.id)
    bot.send_message(
        message.chat.id,
        "Bot faol. Kerakli bo'limni tanlang:",
        reply_markup=main_menu(),
    )


@bot.message_handler(func=lambda m: True)
def handle_menu(message: types.Message):
    text = (message.text or "").strip()
    logger.info("Message from %s: %s", message.from_user.id, text)

    # Bu yerga o'zingizning mavjud DB/Excel/CSV/PDF/Eslatma funksiyalaringizni ulang
    responses = {
        "👥 Guruhlar": "Guruhlar bo'limi tayyor.",
        "✍️ Davomatni tahrirlash": "Davomatni tahrirlash bo'limi tayyor.",
        "🗓 Jadval": "Jadval bo'limi tayyor.",
        "🔔 Eslatmalar": "Eslatmalar bo'limi (cheklovsiz) tayyor.",
        "📣 Xabarnoma": "Xabarnoma bo'limi tayyor.",
        "🛡 Foydalanuvchilar": "Foydalanuvchilar bo'limi tayyor.",
        "⚙️ Sozlamalar": "Sozlamalar bo'limi tayyor.",
        "💾 Bazani saqlash": f"Baza yo'li: <code>{DB_PATH}</code>",
        "📄 Excel yuklab olish": "Excel eksport funksiyasini ulang.",
        "🧾 CSV yuklab olish": "CSV eksport funksiyasini ulang.",
        "📕 PDF yuklab olish": "PDF eksport funksiyasini ulang.",
    }
    bot.send_message(
        message.chat.id,
        responses.get(text, "Buyruq qabul qilindi."),
        reply_markup=main_menu(),
    )


def run_bot():
    # Eski webhook qolgan bo'lsa o'chirish
    try:
        bot.remove_webhook()
        logger.info("Webhook tozalandi.")
    except Exception as e:
        logger.warning("remove_webhook xatosi: %s", e)

    logger.info("POLLING STARTED")
    while True:
        try:
            bot.infinity_polling(
                skip_pending=True,
                timeout=30,
                long_polling_timeout=25,
                logger_level=logging.INFO,
            )
        except Exception as e:
            err_text = str(e)
            logger.error("Polling xatosi: %s", err_text)
            if "409" in err_text or "Conflict" in err_text:
                logger.warning("409 Conflict aniqlandi — 15s kutilyapti...")
                time.sleep(15)
            else:
                time.sleep(5)


if __name__ == "__main__":
    run_bot()
