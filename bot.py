import os, json, hmac, hashlib, sqlite3, time
from urllib.parse import parse_qsl
from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import Message, ReplyKeyboardMarkup, KeyboardButton, WebAppInfo

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "")
BASE_URL = os.getenv("RENDER_EXTERNAL_URL", "").rstrip("/")
ADMIN_IDS = {int(x.strip()) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip().isdigit()}
PORT = int(os.getenv("PORT", "10000"))
DB_PATH = os.getenv("DB_PATH", "/tmp/holy_case.sqlite3")
WEB_DIR = os.path.join(os.path.dirname(__file__), "webapp")

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN is missing")

bot = Bot(BOT_TOKEN)
dp = Dispatcher()
app = web.Application()
app.router.add_get("/", lambda r: web.FileResponse(os.path.join(WEB_DIR, "index.html")))
app.router.add_get("/health", lambda r: web.json_response({"ok": True}))
app.router.add_post("/telegram/webhook", lambda r: handle_webhook(r))
app.router.add_get("/api/state", state)
app.router.add_post("/api/open", open_case)
app.router.add_post("/api/bonus", bonus)
app.router.add_post("/api/upgrade", upgrade_items)
app.router.add_get("/api/admin/stats", admin_stats)
app.router.add_post("/api/admin/gift", admin_add_gift)
app.router.add_post("/api/admin/case", admin_add_case)
app.router.add_post("/api/admin/case/toggle", admin_toggle_case)

def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users(
          user_id INTEGER PRIMARY KEY, username TEXT DEFAULT '', balance INTEGER DEFAULT 250,
          last_bonus INTEGER DEFAULT 0, created_at INTEGER DEFAULT (strftime('%s','now'))
        );
        CREATE TABLE IF NOT EXISTS gifts(
          id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, emoji TEXT NOT NULL DEFAULT '🎁',
          rarity TEXT NOT NULL DEFAULT 'Обычный', active INTEGER DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS cases(
          id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, price INTEGER NOT NULL,
          gift_id INTEGER NOT NULL, active INTEGER DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS inventory(
          id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, gift_id INTEGER NOT NULL,
          created_at INTEGER DEFAULT (strftime('%s','now'))
        );
        CREATE TABLE IF NOT EXISTS history(
          id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, action TEXT NOT NULL,
          detail TEXT NOT NULL, created_at INTEGER DEFAULT (strftime('%s','now'))
        );
        """)
        if c.execute("SELECT COUNT(*) FROM gifts").fetchone()[0] == 0:
            c.executemany("INSERT INTO gifts(name,emoji,rarity) VALUES(?,?,?)", [
                ("Бумажная птица","🕊️","Обычный"),
                ("Домашний торт","🍰","Редкий"),
                ("Желейный кролик","🐰","Эпический"),
            ])
        if c.execute("SELECT COUNT(*) FROM cases").fetchone()[0] == 0:
            c.executemany("INSERT INTO cases(name,price,gift_id) VALUES(?,?,?)", [
                ("Стартовый кейс",50,1),("Сладкий кейс",100,2),("Коллекционный кейс",150,3)
            ])

def verify_init_data(init_data):
    if not init_data:
        return None
    vals = dict(parse_qsl(init_data, keep_blank_values=True))
    their_hash = vals.pop("hash", None)
    if not their_hash:
        return None
    check = "\n".join(f"{k}={v}" for k,v in sorted(vals.items()))
    secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    expected = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, their_hash):
        return None
    try:
        auth_date = int(vals.get("auth_date", "0"))
        if time.time() - auth_date > 86400:
            return None
        return json.loads(vals["user"])
    except Exception:
        return None

def get_user(request):
    user = verify_init_data(request.headers.get("X-Telegram-Init-Data", ""))
    if not user:
        raise web.HTTPUnauthorized(text="Открой приложение через Telegram")
    uid = int(user["id"])
    username = user.get("username", "")
    with db() as c:
        c.execute("INSERT OR IGNORE INTO users(user_id,username) VALUES(?,?)",(uid,username))
        c.execute("UPDATE users SET username=? WHERE user_id=?",(username,uid))
    return uid

def user_state(uid):
    with db() as c:
        u = c.execute("SELECT * FROM users WHERE user_id=?",(uid,)).fetchone()
        cases = c.execute("""SELECT cases.id,cases.name,cases.price,gifts.name gift_name,
          gifts.emoji,gifts.rarity FROM cases JOIN gifts ON gifts.id=cases.gift_id
          WHERE cases.active=1 AND gifts.active=1 ORDER BY cases.id""").fetchall()
        inv = c.execute("""SELECT inventory.id,gifts.name,gifts.emoji,gifts.rarity
          FROM inventory JOIN gifts ON gifts.id=inventory.gift_id
          WHERE inventory.user_id=? ORDER BY inventory.id DESC""",(uid,)).fetchall()
        hist = c.execute("SELECT action,detail,created_at FROM history WHERE user_id=? ORDER BY id DESC LIMIT 8",(uid,)).fetchall()
    return {"balance":u["balance"],"username":u["username"],"cases":[dict(x) for x in cases],
            "inventory":[dict(x) for x in inv],"history":[dict(x) for x in hist],
            "is_admin":uid in ADMIN_IDS}

async def state(request):
    uid=get_user(request)
    return web.json_response(user_state(uid))

async def open_case(request):
    uid=get_user(request)
    data=await request.json()
    cid=int(data.get("case_id",0))
    with db() as c:
        case=c.execute("""SELECT cases.*,gifts.name gift_name,gifts.emoji,gifts.rarity
          FROM cases JOIN gifts ON gifts.id=cases.gift_id
          WHERE cases.id=? AND cases.active=1 AND gifts.active=1""",(cid,)).fetchone()
        user=c.execute("SELECT balance FROM users WHERE user_id=?",(uid,)).fetchone()
        if not case:
            raise web.HTTPBadRequest(text="Кейс недоступен")
        if user["balance"] < case["price"]:
            raise web.HTTPBadRequest(text="Не хватает виртуальных монет")
        c.execute("UPDATE users SET balance=balance-? WHERE user_id=?",(case["price"],uid))
        c.execute("INSERT INTO inventory(user_id,gift_id) VALUES(?,?)",(uid,case["gift_id"]))
        c.execute("INSERT INTO history(user_id,action,detail) VALUES(?,?,?)",(uid,"Кейс",case["name"]+" → "+case["gift_name"]))
    return web.json_response({"ok":True,"reward":{"name":case["gift_name"],"emoji":case["emoji"],"rarity":case["rarity"]},"state":user_state(uid)})


async def upgrade_items(request):
    uid=get_user(request)
    with db() as c:
        rows=c.execute("SELECT id FROM inventory WHERE user_id=? AND gift_id=1 ORDER BY id LIMIT 3",(uid,)).fetchall()
        if len(rows)<3:
            raise web.HTTPBadRequest(text="Нужно собрать 3 бумажные птицы")
        ids=[r["id"] for r in rows]
        c.executemany("DELETE FROM inventory WHERE id=? AND user_id=?",[(i,uid) for i in ids])
        c.execute("INSERT INTO inventory(user_id,gift_id) VALUES(?,2)",(uid,))
        c.execute("INSERT INTO history(user_id,action,detail) VALUES(?,?,?)",(uid,"Апгрейд","3 бумажные птицы → Домашний торт"))
    return web.json_response({"ok":True,"state":user_state(uid)})

async def bonus(request):
    uid=get_user(request)
    now=int(time.time())
    with db() as c:
        u=c.execute("SELECT last_bonus FROM users WHERE user_id=?",(uid,)).fetchone()
        if now-u["last_bonus"] < 86400:
            raise web.HTTPBadRequest(text="Бонус уже получен. Попробуй завтра.")
        c.execute("UPDATE users SET balance=balance+50,last_bonus=? WHERE user_id=?",(now,uid))
        c.execute("INSERT INTO history(user_id,action,detail) VALUES(?,?,?)",(uid,"Бонус","+50 виртуальных монет"))
    return web.json_response({"ok":True,"state":user_state(uid)})

def admin_uid(request):
    uid=get_user(request)
    if uid not in ADMIN_IDS:
        raise web.HTTPForbidden(text="Нет доступа")
    return uid

async def admin_stats(request):
    admin_uid(request)
    with db() as c:
        users=c.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        items=c.execute("SELECT COUNT(*) FROM inventory").fetchone()[0]
        balance=c.execute("SELECT COALESCE(SUM(balance),0) FROM users").fetchone()[0]
        gifts=[dict(x) for x in c.execute("SELECT * FROM gifts ORDER BY id DESC")]
        cases=[dict(x) for x in c.execute("SELECT * FROM cases ORDER BY id DESC")]
        top=[dict(x) for x in c.execute("SELECT user_id,username,balance FROM users ORDER BY balance DESC LIMIT 10")]
    return web.json_response({"users":users,"items":items,"virtual_balance":balance,"gifts":gifts,"cases":cases,"top":top})

async def admin_add_gift(request):
    admin_uid(request); d=await request.json()
    name=str(d.get("name","")).strip()[:50]; emoji=str(d.get("emoji","🎁"))[:8]; rarity=str(d.get("rarity","Обычный"))[:30]
    if not name: raise web.HTTPBadRequest(text="Укажи название")
    with db() as c: c.execute("INSERT INTO gifts(name,emoji,rarity) VALUES(?,?,?)",(name,emoji,rarity))
    return web.json_response({"ok":True})

async def admin_add_case(request):
    admin_uid(request); d=await request.json()
    name=str(d.get("name","")).strip()[:50]; price=max(1,min(100000,int(d.get("price",50)))); gift_id=int(d.get("gift_id",0))
    with db() as c:
        if not c.execute("SELECT id FROM gifts WHERE id=? AND active=1",(gift_id,)).fetchone(): raise web.HTTPBadRequest(text="Подарок не найден")
        c.execute("INSERT INTO cases(name,price,gift_id) VALUES(?,?,?)",(name,price,gift_id))
    return web.json_response({"ok":True})

async def admin_toggle_case(request):
    admin_uid(request); d=await request.json(); cid=int(d.get("case_id",0))
    with db() as c:
        c.execute("UPDATE cases SET active=CASE active WHEN 1 THEN 0 ELSE 1 END WHERE id=?",(cid,))
    return web.json_response({"ok":True})

async def handle_webhook(request):
    if WEBHOOK_SECRET and request.headers.get("X-Telegram-Bot-Api-Secret-Token") != WEBHOOK_SECRET:
        raise web.HTTPUnauthorized()
    update=await request.json()
    from aiogram.types import Update
    await dp.feed_update(bot,Update.model_validate(update))
    return web.Response(text="ok")

@dp.message(CommandStart())
async def start(message: Message):
    if BASE_URL:
        kb=ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="Открыть HOLY CASE 🎁",web_app=WebAppInfo(url=BASE_URL))]],resize_keyboard=True)
        await message.answer("Добро пожаловать в HOLY CASE!\nЭто демо с виртуальными монетами и коллекционными карточками.",reply_markup=kb)
    else:
        await message.answer("Бот запущен. Добавь RENDER_EXTERNAL_URL в настройках Render.")

async def on_startup(app):
    init_db()
    if BASE_URL:
        await bot.set_webhook(BASE_URL+"/telegram/webhook",secret_token=WEBHOOK_SECRET or None)
        try:
            await bot.set_chat_menu_button(menu_button={"type":"web_app","text":"HOLY CASE","web_app":{"url":BASE_URL}})
        except Exception:
            pass

async def on_cleanup(app):
    await bot.delete_webhook()
    await bot.session.close()

app.on_startup.append(on_startup)
app.on_cleanup.append(on_cleanup)

if __name__ == "__main__":
    web.run_app(app,host="0.0.0.0",port=PORT)
