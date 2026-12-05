# Clash Commander

Telegram bot to record Clash of Clans upgrade timers, list them, and send reminders.

**Important:** This bot does not log into Clash of Clans, collect loot, or start/finish upgrades. You enter each timer manually and perform game actions yourself. The official Clash of Clans API is read-only and does not provide an endpoint to execute upgrades.

## Requirements
- Python 3.11+
- A Telegram bot token from @BotFather
- A machine or worker that stays running for reminders

## Setup
1. Install dependencies: `pip install -r requirements.txt`
2. Set environment variables:
   - `BOT_TOKEN`: token from BotFather
   - `ALLOWED_USER_IDS`: your numeric Telegram user ID (recommended)
   - `DB_PATH`: optional SQLite database path
3. Run: `python bot.py`

The database is created automatically in `data/clash_commander.db`.

## Commands
- `/start`
- `/add مدفعية_النسر 15h`
- `/add بيت_الحيوانات 2d5h`
- `/list`
- `/delete 1`
- `/status`
- `/plan`
- `/help`

Duration format: `30m`, `15h`, `2d`, `1d6h`, `2d5h30m`.

## Hosting
The process must remain running continuously. A one-off GitHub Actions workflow is not a reliable always-on Telegram polling host. Use a persistent worker/server with persistent disk for the SQLite database. If you use a platform that sleeps or deletes local files, reminders and saved data may be lost.
