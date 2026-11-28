import asyncio
import os
import random
import sqlite3
from pathlib import Path

from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message, Update
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application

TOKEN = os.getenv("BOT_TOKEN")
BASE_URL = os.getenv("RENDER_EXTERNAL_URL", "").rstrip("/")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET")
PORT = int(os.getenv("PORT", "10000"))
DB_PATH = Path(os.getenv("DB_PATH", "holy_case.sqlite3"))

ITEMS = [
    "💎 Аметист", "🌙 Лунный осколок", "👑 Золотая корона",
    "✨ Звёздная пыль", "🦋 Кристальная бабочка", "💜 Фиолетовый кристалл"
]


def db():
    con = sqlite3.connect(DB_PATH)
    con.execute("PRAGMA journal_mode=WAL")
    return con


def init_db():
    con = db()
    con.execute("""CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY,
        coins INTEGER NOT NULL DEFAULT 250,
        opened INTEGER NOT NULL DEFAULT 0,
        last_bonus TEXT
    )""")
    con.execute("""CREATE TABLE IF NOT EXISTS inventory (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        item TEXT NOT NULL
    )""")
    con.commit()
    con.close()


def ensure_user(user_id: int):
    con = db()
    con.execute("INSERT OR IGNORE INTO users(user_id) VALUES (?)", (user_id,))
    con.commit()
    con.close()


def menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🎁 Открыть кейс — 50 демо-монет", callback_data="open")],
        [InlineKeyboardButton(text="🎒 Коллекция", callback_data="collection"),
         InlineKeyboardButton(text="👤 Профиль", callback_data="profile")],
        [InlineKeyboardButton(text="🎉 Ежедневный бонус", callback_data="bonus")]
    ])


def pick_item():
    return random.choice(ITEMS)


async def main():
    if not TOKEN:
        raise RuntimeError("Set BOT_TOKEN as an environment variable before starting.")
    if not BASE_URL:
        raise RuntimeError("RENDER_EXTERNAL_URL is missing. Deploy this as a Render Web Service.")
    if not WEBHOOK_SECRET:
        raise RuntimeError("Set WEBHOOK_SECRET as an environment variable before starting.")

    init_db()
    bot = Bot(TOKEN)
    dp = Dispatcher()

    @dp.message(CommandStart())
    async def start(message: Message):
        ensure_user(message.from_user.id)
        await message.answer(
            "💜 <b>HOLY CASE</b>\n<i>OPEN YOUR LUCK</i>\n\n"
            "Добро пожаловать! Здесь можно собирать виртуальные предметы "
            "в бесплатной демо-версии.\n\nСтартовый баланс: 250 демо-монет.",
            reply_markup=menu(), parse_mode="HTML"
        )

    @dp.callback_query(F.data == "open")
    async def open_case(call: CallbackQuery):
        ensure_user(call.from_user.id)
        con = db()
        row = con.execute("SELECT coins FROM users WHERE user_id=?", (call.from_user.id,)).fetchone()
        if row[0] < 50:
            con.close()
            await call.answer("Недостаточно демо-монет. Загляни за ежедневным бонусом!", show_alert=True)
            return
        item = pick_item()
        con.execute("UPDATE users SET coins=coins-50, opened=opened+1 WHERE user_id=?", (call.from_user.id,))
        con.execute("INSERT INTO inventory(user_id,item) VALUES (?,?)", (call.from_user.id, item))
        con.commit()
        balance = con.execute("SELECT coins FROM users WHERE user_id=?", (call.from_user.id,)).fetchone()[0]
        con.close()
        await call.message.answer(
            f"🎉 Выпал предмет: <b>{item}</b>\nОстаток: {balance} демо-монет.",
            parse_mode="HTML", reply_markup=menu()
        )
        await call.answer()

    @dp.callback_query(F.data == "collection")
    async def collection(call: CallbackQuery):
        ensure_user(call.from_user.id)
        con = db()
        rows = con.execute(
            "SELECT item, COUNT(*) FROM inventory WHERE user_id=? GROUP BY item ORDER BY COUNT(*) DESC",
            (call.from_user.id,)
        ).fetchall()
        con.close()
        body = "\n".join(f"{item} — {count}" for item, count in rows) if rows else "Пока пусто. Открой бесплатный кейс!"
        await call.message.answer("🎒 <b>Твоя коллекция</b>\n\n" + body, parse_mode="HTML", reply_markup=menu())
        await call.answer()

    @dp.callback_query(F.data == "profile")
    async def profile(call: CallbackQuery):
        ensure_user(call.from_user.id)
        con = db()
        coins, opened = con.execute(
            "SELECT coins, opened FROM users WHERE user_id=?", (call.from_user.id,)
        ).fetchone()
        con.close()
        await call.message.answer(
            f"👤 <b>Профиль HOLY CASE</b>\n\n🪙 Баланс: {coins} демо-монет\n📦 Открыто кейсов: {opened}",
            parse_mode="HTML", reply_markup=menu()
        )
        await call.answer()

    @dp.callback_query(F.data == "bonus")
    async def bonus(call: CallbackQuery):
        ensure_user(call.from_user.id)
        con = db()
        cur = con.execute("UPDATE users SET coins=coins+50 WHERE user_id=?", (call.from_user.id,))
        con.commit()
        coins = con.execute("SELECT coins FROM users WHERE user_id=?", (call.from_user.id,)).fetchone()[0]
        con.close()
        await call.message.answer(f"🎁 Начислено 50 демо-монет!\nБаланс: {coins}", reply_markup=menu())
        await call.answer("Бонус начислен!")

    app = web.Application()

    async def health(request):
        return web.Response(text="HOLY CASE bot is running")

    app.router.add_get("/", health)
    webhook_path = f"/telegram/{WEBHOOK_SECRET}"
    SimpleRequestHandler(dispatcher=dp, bot=bot, secret_token=WEBHOOK_SECRET).register(app, path=webhook_path)
    setup_application(app, dp, bot=bot)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, host="0.0.0.0", port=PORT)
    await site.start()
    print(f"HOLY CASE HTTP server listening on 0.0.0.0:{PORT}", flush=True)

    try:
        # Open the Render port before contacting Telegram, so Render can detect it.
        await bot.set_webhook(f"{BASE_URL}{webhook_path}", secret_token=WEBHOOK_SECRET)
        print("Telegram webhook registered successfully", flush=True)
        await asyncio.Event().wait()
    finally:
        await runner.cleanup()
        try:
            await bot.delete_webhook()
        finally:
            await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
