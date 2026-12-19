import sqlite3

# DB_PATH sizda avvaldan bor (masalan: /app/data/davomat.db)
DAYS_UZ = [
    ("mon", "Dushanba"),
    ("tue", "Seshanba"),
    ("wed", "Chorshanba"),
    ("thu", "Payshanba"),
    ("fri", "Juma"),
    ("sat", "Shanba"),
]


def init_schedule_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schedules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                group_name TEXT NOT NULL,
                day_key TEXT NOT NULL,
                time_slot TEXT NOT NULL,
                subject TEXT NOT NULL,
                UNIQUE(group_name, day_key, time_slot, subject)
            )
            """
        )
        conn.commit()


def schedule_days_keyboard() -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup(row_width=2)
    buttons = [
        types.InlineKeyboardButton(text=label, callback_data=f"sched_day:{key}")
        for key, label in DAYS_UZ
    ]
    kb.add(*buttons)
    kb.add(types.InlineKeyboardButton(text="➕ Dars qo'shish", callback_data="sched_add"))
    return kb


def format_schedule_text(day_key: str) -> str:
    day_label = dict(DAYS_UZ).get(day_key, day_key)
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute(
            """
            SELECT id, group_name, time_slot, subject
            FROM schedules
            WHERE day_key = ?
            ORDER BY time_slot, group_name
            """,
            (day_key,),
        ).fetchall()

    if not rows:
        return f"🗓 <b>{day_label}</b> uchun jadval hali kiritilmagan."

    lines = [f"🗓 <b>{day_label} jadvali:</b>\n"]
    for row_id, group_name, time_slot, subject in rows:
        lines.append(f"• <code>{time_slot}</code> | <b>{group_name}</b> — {subject} (ID: {row_id})")
    return "\n".join(lines)


# handle_menu ichida:
# elif text == "🗓 Jadval":
#     bot.send_message(
#         message.chat.id,
#         "Qaysi kunning jadvalini ko'rmoqchisiz?",
#         reply_markup=schedule_days_keyboard(),
#     )


@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("sched_day:"))
def cb_schedule_day(call: types.CallbackQuery):
    day_key = call.data.split(":", 1)[1]
    text = format_schedule_text(day_key)
    bot.edit_message_text(
        text,
        chat_id=call.message.chat.id,
        message_id=call.message.message_id,
        reply_markup=schedule_days_keyboard(),
    )
    bot.answer_callback_query(call.id)


@bot.callback_query_handler(func=lambda c: c.data == "sched_add")
def cb_schedule_add(call: types.CallbackQuery):
    bot.answer_callback_query(call.id)
    msg = bot.send_message(
        call.message.chat.id,
        "Yangi darsni quyidagi formatda yuboring:\n"
        "<code>Guruh | Kun(mon..sat) | Vaqt | Fan</code>\n"
        "Masalan: <code>English 1 | mon | 15:50-17:50 | IELTS</code>",
    )
    bot.register_next_step_handler(msg, save_schedule_entry)


def save_schedule_entry(message: types.Message):
    parts = [p.strip() for p in (message.text or "").split("|")]
    valid_days = {k for k, _ in DAYS_UZ}
    if len(parts) != 4 or parts[1].lower() not in valid_days:
        bot.send_message(
            message.chat.id,
            "❌ Format noto'g'ri. Namuna: <code>English 1 | mon | 15:50-17:50 | IELTS</code>",
            reply_markup=main_menu(),
        )
        return

    group_name, day_key, time_slot, subject = parts[0], parts[1].lower(), parts[2], parts[3]
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO schedules (group_name, day_key, time_slot, subject)
            VALUES (?, ?, ?, ?)
            """,
            (group_name, day_key, time_slot, subject),
        )
        conn.commit()

    bot.send_message(
        message.chat.id,
        f"✅ Jadvalga qo'shildi: <b>{group_name}</b> ({day_key}, <code>{time_slot}</code> — {subject})",
        reply_markup=main_menu(),
    )
