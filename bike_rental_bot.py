"""
Велопрокат Бот — Астана
Установка: pip install python-telegram-bot
Запуск: python3 bike_rental_bot.py
"""

import logging
from datetime import datetime
from collections import Counter
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ConversationHandler,
    filters,
    ContextTypes,
)

BOT_TOKEN = "8482891610:AAFm_DMw-R6GwJrD3WTMHGnTJlx_mbQgLek"

BIKE_PRICES = {
    "обычный":    2000,
    "с корзиной": 3000,
    "горный":     3000,
    "шоссейный":  5000,
}

BIKE_EMOJIS = {
    "обычный":    "🚲",
    "с корзиной": "🧺",
    "горный":     "⛰️",
    "шоссейный":  "🏎️",
}

MAX_BIKES = 10
ASK_NAME, ASK_PHONE, ASK_BIKES, ASK_DEPOSIT, ASK_DEPOSIT_PHOTO = range(5)

active_rentals: dict = {}
closed_rentals: dict = {}
rental_counter = 0

logging.basicConfig(format="%(asctime)s - %(levelname)s - %(message)s", level=logging.INFO)
logger = logging.getLogger(__name__)


def new_rental_id() -> int:
    global rental_counter
    rental_counter += 1
    return rental_counter


def format_duration(seconds: float) -> str:
    total_minutes = int(seconds // 60)
    return f"{total_minutes // 60} ч {total_minutes % 60} мин"


def calculate_cost(bike: str, seconds: float) -> int:
    base = BIKE_PRICES[bike]
    total_minutes = seconds / 60
    if total_minutes <= 60:
        return base
    extra = total_minutes - 60
    half_hours = int(extra // 30) + (1 if extra % 30 > 0 else 0)
    return base + int(base * half_hours / 2)


def bikes_summary(bikes: list) -> str:
    counts = Counter(bikes)
    lines = []
    for bike, cnt in counts.items():
        e = BIKE_EMOJIS[bike]
        lines.append(f"{e} {bike.capitalize()}" + (f" ×{cnt}" if cnt > 1 else ""))
    return "\n".join(lines)


def total_cost(bikes: list, seconds: float) -> int:
    return sum(calculate_cost(b, seconds) for b in bikes)


def build_bike_keyboard(selected: list) -> InlineKeyboardMarkup:
    counts = Counter(selected)
    rows = []
    for bike, price in BIKE_PRICES.items():
        e = BIKE_EMOJIS[bike]
        cnt = counts.get(bike, 0)
        label = f"{e} {bike.capitalize()} — {price:,}₸/ч"
        if cnt > 0:
            label += f"   ✓×{cnt}"
        rows.append([InlineKeyboardButton(label, callback_data=f"addbike_{bike}")])
    bottom = []
    if selected:
        bottom.append(InlineKeyboardButton("⬅️ Убрать последний", callback_data="removebike"))
        bottom.append(InlineKeyboardButton(f"✅ Готово ({len(selected)} шт)", callback_data="bikesdone"))
        rows.append(bottom)
    return InlineKeyboardMarkup(rows)


def bike_selection_text(selected: list) -> str:
    if not selected:
        return "🚲 Выбери велосипеды (можно несколько, до 10):"
    summary = bikes_summary(selected)
    hint = sum(BIKE_PRICES[b] for b in selected)
    return f"🚲 Выбери велосипеды (до 10):\n\n*Выбрано:*\n{summary}\n\n_минималка за 1 ч: {hint:,} ₸_"


def rental_card_text(r: dict, rid: int) -> str:
    elapsed = (datetime.now() - r["start_time"]).total_seconds()
    cost = total_cost(r["bikes"], elapsed)
    deposit_str = f"🔒 Залог: {r['deposit_desc']}"
    return (
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🆔 Аренда #{rid}\n"
        f"👤 {r['name']}\n"
        f"📞 {r['phone']}\n"
        f"{bikes_summary(r['bikes'])}\n"
        f"{deposit_str}\n"
        f"🕐 Старт: {r['start_time'].strftime('%H:%M')}\n"
        f"⏱ Время: {format_duration(elapsed)}\n"
        f"💵 К оплате: {cost:,} ₸\n"
        f"━━━━━━━━━━━━━━━━━━━━"
    )


# ─── КОМАНДЫ ─────────────────────────────────────────────────────────────────

async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🚲 *Велопрокат — Астана*\n\n"
        "➕ /new — выдать велосипед(ы)\n"
        "📋 /list — активные аренды\n"
        "🔍 /find Имя — найти по имени\n"
        "❓ /help — помощь",
        parse_mode="Markdown"
    )


async def cmd_help(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    prices = "\n".join(f"  {BIKE_EMOJIS[b]} {b.capitalize()} — {p:,} ₸/ч" for b, p in BIKE_PRICES.items())
    await update.message.reply_text(
        f"📖 *Как пользоваться:*\n\n"
        f"1. /new — начать оформление\n"
        f"2. Имя → Телефон → велики → залог (описание + фото)\n"
        f"3. /find Имя — найти клиента\n"
        f"4. Нажми *Выполнено* — закрыть аренду\n\n"
        f"💰 *Цены (минималка 1 час):*\n{prices}\n\n"
        f"Сверх часа — каждые 30 мин доплата.",
        parse_mode="Markdown"
    )


# ─── ОФОРМЛЕНИЕ АРЕНДЫ ───────────────────────────────────────────────────────

async def cmd_new(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data.clear()
    await update.message.reply_text("👤 Введи *имя* клиента:", parse_mode="Markdown")
    return ASK_NAME


async def got_name(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data["name"] = update.message.text.strip()
    await update.message.reply_text("📞 Введи *номер телефона*:", parse_mode="Markdown")
    return ASK_PHONE


async def got_phone(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data["phone"] = update.message.text.strip()
    ctx.user_data["bikes"] = []
    await update.message.reply_text(
        bike_selection_text([]),
        reply_markup=build_bike_keyboard([]),
        parse_mode="Markdown",
    )
    return ASK_BIKES


async def bike_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data
    bikes: list = ctx.user_data.setdefault("bikes", [])

    if data.startswith("addbike_"):
        bike = data.replace("addbike_", "")
        if len(bikes) >= MAX_BIKES:
            await query.answer(f"Максимум {MAX_BIKES} велосипедов!", show_alert=True)
            return ASK_BIKES
        bikes.append(bike)
    elif data == "removebike":
        if bikes:
            bikes.pop()
    elif data == "bikesdone":
        if not bikes:
            await query.answer("Выбери хотя бы один велосипед!", show_alert=True)
            return ASK_BIKES
        summary = bikes_summary(bikes)
        await query.edit_message_text(
            f"*Выбрано:*\n{summary}\n\n"
            f"🔒 Что оставил в залог? Напиши описание\n"
            f"_(например: ключи от машины, паспорт, телефон)_",
            parse_mode="Markdown",
        )
        return ASK_DEPOSIT

    await query.edit_message_text(
        bike_selection_text(bikes),
        reply_markup=build_bike_keyboard(bikes),
        parse_mode="Markdown",
    )
    return ASK_BIKES


async def got_deposit(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Получаем описание залога текстом."""
    ctx.user_data["deposit_desc"] = update.message.text.strip()
    ctx.user_data["deposit_photo_id"] = None  # фото пока нет

    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("➡️ Пропустить фото", callback_data="skip_photo")]
    ])
    await update.message.reply_text(
        f"📸 Отправь *фото залога* или пропусти:",
        reply_markup=keyboard,
        parse_mode="Markdown",
    )
    return ASK_DEPOSIT_PHOTO


async def got_deposit_photo(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Получаем фото залога."""
    photo = update.message.photo[-1]  # берём максимальное качество
    ctx.user_data["deposit_photo_id"] = photo.file_id
    await _finish_rental(update, ctx)
    return ConversationHandler.END


async def skip_photo_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Пропуск фото через кнопку."""
    query = update.callback_query
    await query.answer()
    await query.edit_message_text("📸 Фото не добавлено.")
    await _finish_rental_from_callback(update, ctx)
    return ConversationHandler.END


async def _finish_rental(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Создаём аренду и отправляем подтверждение через message."""
    d = ctx.user_data
    d["start_time"] = datetime.now()
    rid = new_rental_id()
    active_rentals[rid] = {
        "name":             d["name"],
        "phone":            d["phone"],
        "bikes":            d["bikes"],
        "deposit_desc":     d["deposit_desc"],
        "deposit_photo_id": d.get("deposit_photo_id"),
        "start_time":       d["start_time"],
    }
    min_cost = sum(BIKE_PRICES[b] for b in d["bikes"])
    caption = (
        f"✅ *Аренда #{rid} открыта!*\n\n"
        f"👤 {d['name']}\n"
        f"📞 {d['phone']}\n"
        f"{bikes_summary(d['bikes'])}\n"
        f"🔒 Залог: {d['deposit_desc']}\n"
        f"🕐 Старт: {d['start_time'].strftime('%H:%M:%S')}\n"
        f"_минималка: {min_cost:,} ₸_"
    )
    photo_id = d.get("deposit_photo_id")
    if photo_id:
        await update.message.reply_photo(photo=photo_id, caption=caption, parse_mode="Markdown")
    else:
        await update.message.reply_text(caption, parse_mode="Markdown")
    ctx.user_data.clear()


async def _finish_rental_from_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Создаём аренду и отправляем подтверждение через callback (нет фото)."""
    d = ctx.user_data
    d["start_time"] = datetime.now()
    rid = new_rental_id()
    active_rentals[rid] = {
        "name":             d["name"],
        "phone":            d["phone"],
        "bikes":            d["bikes"],
        "deposit_desc":     d["deposit_desc"],
        "deposit_photo_id": None,
        "start_time":       d["start_time"],
    }
    min_cost = sum(BIKE_PRICES[b] for b in d["bikes"])
    text = (
        f"✅ *Аренда #{rid} открыта!*\n\n"
        f"👤 {d['name']}\n"
        f"📞 {d['phone']}\n"
        f"{bikes_summary(d['bikes'])}\n"
        f"🔒 Залог: {d['deposit_desc']}\n"
        f"🕐 Старт: {d['start_time'].strftime('%H:%M:%S')}\n"
        f"_минималка: {min_cost:,} ₸_"
    )
    await update.callback_query.message.reply_text(text, parse_mode="Markdown")
    ctx.user_data.clear()


async def cancel(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data.clear()
    await update.message.reply_text("❌ Отменено.")
    return ConversationHandler.END


# ─── СПИСОК АКТИВНЫХ АРЕНД ───────────────────────────────────────────────────

async def cmd_list(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not active_rentals:
        await update.message.reply_text("📭 Нет активных аренд.")
        return
    for rid, r in active_rentals.items():
        text = rental_card_text(r, rid)
        keyboard = InlineKeyboardMarkup([[InlineKeyboardButton("✅ Выполнено", callback_data=f"done_{rid}")]])
        photo_id = r.get("deposit_photo_id")
        if photo_id:
            await update.message.reply_photo(photo=photo_id, caption=text, reply_markup=keyboard, parse_mode="Markdown")
        else:
            await update.message.reply_text(text, reply_markup=keyboard, parse_mode="Markdown")


# ─── ПОИСК ПО ИМЕНИ ──────────────────────────────────────────────────────────

async def cmd_find(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not ctx.args:
        await update.message.reply_text("🔍 Используй: /find Имя\nНапример: /find Алия")
        return
    q = " ".join(ctx.args).lower()
    found = [(rid, r) for rid, r in active_rentals.items() if q in r["name"].lower()]
    if not found:
        await update.message.reply_text("😕 Клиент не найден.")
        return
    for rid, r in found:
        text = rental_card_text(r, rid)
        keyboard = InlineKeyboardMarkup([[InlineKeyboardButton("✅ Выполнено", callback_data=f"done_{rid}")]])
        photo_id = r.get("deposit_photo_id")
        if photo_id:
            await update.message.reply_photo(photo=photo_id, caption=text, reply_markup=keyboard, parse_mode="Markdown")
        else:
            await update.message.reply_text(text, reply_markup=keyboard, parse_mode="Markdown")


# ─── ЗАКРЫТИЕ АРЕНДЫ ─────────────────────────────────────────────────────────

async def close_rental(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    rid = int(query.data.replace("done_", ""))

    if rid not in active_rentals:
        await query.answer("⚠️ Эта аренда уже закрыта.", show_alert=True)
        return

    r = active_rentals.pop(rid)
    elapsed = (datetime.now() - r["start_time"]).total_seconds()
    cost = total_cost(r["bikes"], elapsed)
    closed_rentals[rid] = {**r, "end_time": datetime.now(), "cost": cost}

    change = cost  # залог — вещь, просто показываем сумму к получению

    text = (
        f"🏁 *Аренда #{rid} закрыта*\n\n"
        f"👤 {r['name']}\n"
        f"📞 {r['phone']}\n"
        f"{bikes_summary(r['bikes'])}\n"
        f"🔒 Залог: {r['deposit_desc']}\n"
        f"🕐 Старт: {r['start_time'].strftime('%H:%M')}\n"
        f"🕑 Конец: {datetime.now().strftime('%H:%M')}\n"
        f"⏱ Время: *{format_duration(elapsed)}*\n"
        f"💵 К получению: *{cost:,} ₸*"
    )
    hide_kb = InlineKeyboardMarkup([[InlineKeyboardButton("🗑 Скрыть", callback_data=f"hide_{rid}")]])

    # Если карточка была с фото — редактировать caption, иначе текст
    try:
        await query.edit_message_caption(caption=text, parse_mode="Markdown", reply_markup=hide_kb)
    except Exception:
        await query.edit_message_text(text, parse_mode="Markdown", reply_markup=hide_kb)


async def hide_message(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await query.delete_message()


# ─── ЗАПУСК ──────────────────────────────────────────────────────────────────

def main():
    app = Application.builder().token(BOT_TOKEN).build()

    conv = ConversationHandler(
        entry_points=[CommandHandler("new", cmd_new)],
        states={
            ASK_NAME:  [MessageHandler(filters.TEXT & ~filters.COMMAND, got_name)],
            ASK_PHONE: [MessageHandler(filters.TEXT & ~filters.COMMAND, got_phone)],
            ASK_BIKES: [CallbackQueryHandler(bike_callback, pattern=r"^(addbike_|removebike|bikesdone)")],
            ASK_DEPOSIT: [MessageHandler(filters.TEXT & ~filters.COMMAND, got_deposit)],
            ASK_DEPOSIT_PHOTO: [
                MessageHandler(filters.PHOTO, got_deposit_photo),
                CallbackQueryHandler(skip_photo_callback, pattern=r"^skip_photo$"),
            ],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
    )

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("list", cmd_list))
    app.add_handler(CommandHandler("find", cmd_find))
    app.add_handler(conv)
    app.add_handler(CallbackQueryHandler(close_rental, pattern=r"^done_\d+$"))
    app.add_handler(CallbackQueryHandler(hide_message, pattern=r"^hide_\d+$"))

    print("🚲 Бот запущен! Нажми Ctrl+C для остановки.")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
