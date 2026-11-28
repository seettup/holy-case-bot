HOLY CASE — demo Telegram bot + Mini App

ВАЖНО:
- Это демоверсия с виртуальными монетами и заранее заданными наградами.
- Монеты и карточки не имеют денежной стоимости.
- Нет платежей, ставок, вывода денег, продажи/передачи предметов или настоящего NFT minting.
- База SQLite хранится в DB_PATH (по умолчанию /tmp/holy_case.sqlite3). На Render файлы в /tmp могут исчезнуть при перезапуске. Для постоянного хранения настройте Persistent Disk и DB_PATH на путь диска.

Файлы:
bot.py
requirements.txt
webapp/index.html

Render:
Build Command: pip install -r requirements.txt
Start Command: python bot.py
Environment:
BOT_TOKEN = токен из BotFather (не публикуйте)
WEBHOOK_SECRET = секретная строка
ADMIN_IDS = ваш Telegram numeric ID (без кавычек; несколько ID через запятую)
RENDER_EXTERNAL_URL = Render задаёт автоматически

После загрузки файлов нажмите Manual Deploy -> Deploy latest commit.
В Telegram откройте бота и отправьте /start.
