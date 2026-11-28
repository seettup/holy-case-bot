import asyncio
import os
import random
import sqlite3
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import Message, CallbackQuery
from aiogram.utils.keyboard import InlineKeyboardBuilder

TOKEN = os.getenv("BOT_TOKEN")
DB = "holy_case.sqlite3"

ITEMS = [
    ("Common", "🟦", 55),
    ("Rare", "🟪", 28),
    ("Epic", "🟨", 13),
    ("Legendary", "💎", 4),
]

def db():
    con = sqlite3.connect(DB)
    con.execute("""CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY, coins INTEGER NOT NULL DEFAULT 250,
        opened INTEGER NOT NULL DEFAULT 0)""")
    con.execute("""CREATE TABLE IF NOT EXISTS inventory (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, item TEXT)""")
    con.commit()
    return con

def ensure_user(uid):
    con = db()
    con.execute("INSERT OR IGNORE INTO users(user_id) VALUES (?)", (uid,))
    con.commit()
    con.close()

def menu():
    kb = InlineKeyboardBuilder()
    kb.button(text="🎁 Открыть бесплатный кейс", callback_data="open")
    kb.button(text="🎒 Моя коллекция", callback_data="collection")
    kb.button(text="👤 Профиль", callback_data="profile")
    kb.button(text="🎁 Ежедневный бонус", callback_data="bonus")
    kb.adjust(1)
    return kb.as_markup()

def pick_item():
    r = random.randint(1, 100)
    total = 0
    for name, emoji, weight in ITEMS:
        total += weight
        if r <= total:
            return f"{emoji} {name}"
    return "🟦 Common"

async def main():
    if not TOKEN:
        raise RuntimeError("Set BOT_TOKEN as an environment variable before starting.")
    bot = Bot(TOKEN)
    dp = Dispatcher()

    @dp.message(CommandStart())
    async def start(message: Message):
        ensure_user(message.from_user.id)
        await message.answer(
            "💜 <b>HOLY CASE</b>\n"
            "<i>OPEN YOUR LUCK</i>\n\n"
            "Добро пожаловать! Здесь можно собирать виртуальные предметы "
            "в бесплатной демо-версии.\n\n"
            "Стартовый баланс: 250 демо-монет.",
            reply_markup=menu(), parse_mode="HTML"
        )

    @dp.callback_query(F.data == "open")
    async def open_case(call: CallbackQuery):
        ensure_user(call.from_user.id)
        con = db()
        row = con.execute("SELECT coins FROM users WHERE user_id=?", (call.from_user.id,)).fetchone()
        if row[0] < 50:
            await call.answer("Недостаточно демо-монет. Загляни за ежедневным бонусом!", show_alert=True)
            con.close()
            return
        item = pick_item()
        con.execute("UPDATE users SET coins=coins-50, opened=opened+1 WHERE user_id=?", (call.from_user.id,))
        con.execute("INSERT INTO inventory(user_id,item) VALUES (?,?)", (call.from_user.id, item))
        con.commit()
        balance = con.execute("SELECT coins FROM users WHERE user_id=?", (call.from_user.id,)).fetchone()[0]
        con.close()
        await call.message.answer(
            f"🎉 Выпал предмет: <b>{item}</b>\n"
            f"Остаток: {balance} демо-монет.",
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
        text = "🎒 <b>Твоя коллекция</b>\n\n" + (
            "\n".join(f"{item} — {count}" for item, count in rows) if rows else "Пока пусто. Открой бесплатный кейс!"
        )
        await call.message.answer(text, parse_mode="HTML", reply_markup=menu())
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
            f"👤 <b>Профиль HOLY CASE</b>\n\n"
            f"🪙 Баланс: {coins} демо-монет\n"
            f"📦 Открыто кейсов: {opened}",
            parse_mode="HTML", reply_markup=menu()
        )
        await call.answer()

    @dp.callback_query(F.data == "bonus")
    async def bonus(call: CallbackQuery):
        ensure_user(call.from_user.id)
        # Demo bonus is intentionally simple; no real-money deposits or payouts.
        con = db()
        con.execute("UPDATE users SET coins=coins+50 WHERE user_id=?", (call.from_user.id,))
        con.commit()
        coins = con.execute("SELECT coins FROM users WHERE user_id=?", (call.from_user.id,)).fetchone()[0]
        con.close()
        await call.message.answer(
            f"🎁 Начислено 50 демо-монет!\nБаланс: {coins}",
            reply_markup=menu()
        )
        await call.answer("Бонус начислен!")

    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
