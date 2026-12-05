import logging
import os
import re
import sqlite3
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from telegram import Update
from telegram.ext import (
    Application, CommandHandler, ContextTypes
)

TOKEN = os.getenv("BOT_TOKEN", "").strip()
DB_PATH = os.getenv("DB_PATH", "data/clash_commander.db")
TZ = ZoneInfo("Asia/Riyadh")
ALLOWED_USER_IDS = {
    int(x.strip()) for x in os.getenv("ALLOWED_USER_IDS", "").split(",")
    if x.strip().isdigit()
}

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    level=logging.INFO,
)
log = logging.getLogger("clash-commander")


def connect():
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with connect() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS upgrades (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                finish_at TEXT NOT NULL,
                notified INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
        """)


def authorized(user_id: int) -> bool:
    # If no allow-list is configured, the bot is open to anyone who finds it.
    # Set ALLOWED_USER_IDS to your Telegram numeric user ID for private use.
    return not ALLOWED_USER_IDS or user_id in ALLOWED_USER_IDS


async def guard(update: Update) -> bool:
    user = update.effective_user
    if user is None or not authorized(user.id):
        if update.effective_message:
            await update.effective_message.reply_text(
                "هذا البوت خاص. اطلب من مالكه إضافتك."
            )
        return False
    return True


def parse_duration(value: str) -> timedelta:
    """
    Accepted examples: 15m, 2h, 2d, 1d6h, 2d5h30m.
    """
    value = value.lower().replace(" ", "")
    matches = re.findall(r"(\d+)([dhm])", value)
    if not matches or "".join(n + u for n, u in matches) != value:
        raise ValueError("صيغة المدة غير صحيحة.")
    total = timedelta()
    for number, unit in matches:
        n = int(number)
        total += {"d": timedelta(days=n),
                  "h": timedelta(hours=n),
                  "m": timedelta(minutes=n)}[unit]
    if total <= timedelta(0) or total > timedelta(days=365):
        raise ValueError("المدة يجب أن تكون أكبر من صفر وأقل من سنة.")
    return total


def schedule_existing(app: Application):
    now = datetime.now(TZ)
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM upgrades WHERE notified=0"
        ).fetchall()
    for row in rows:
        finish = datetime.fromisoformat(row["finish_at"]).astimezone(TZ)
        delay = max(1, (finish - now).total_seconds())
        app.job_queue.run_once(
            notify_upgrade,
            when=delay,
            data={"upgrade_id": row["id"], "user_id": row["user_id"],
                  "name": row["name"]},
            name=f"upgrade-{row['id']}",
        )


async def notify_upgrade(context: ContextTypes.DEFAULT_TYPE):
    data = context.job.data
    with connect() as conn:
        row = conn.execute(
            "SELECT notified FROM upgrades WHERE id=?",
            (data["upgrade_id"],)
        ).fetchone()
        if row is None or row["notified"]:
            return
        conn.execute(
            "UPDATE upgrades SET notified=1 WHERE id=?",
            (data["upgrade_id"],)
        )
    try:
        await context.bot.send_message(
            chat_id=data["user_id"],
            text=f"⏰ انتهت المدة المسجلة لترقية: {data['name']}\n"
                 "افتح اللعبة وتحقق من الترقية بنفسك."
        )
    except Exception:
        log.exception("Could not send upgrade notification")


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await guard(update):
        return
    await update.effective_message.reply_text(
        "🏰 CLASH COMMANDER\n\n"
        "مساعد لمتابعة ترقيات قريتك وإرسال تنبيهات.\n"
        "لا يدخل اللعبة ولا ينفذ الترقيات تلقائياً.\n\n"
        "الأوامر:\n"
        "/add اسم_الترقية المدة  — مثال: /add مدفعية_النسر 15h\n"
        "/list — الترقيات المسجلة\n"
        "/delete رقم — حذف ترقية\n"
        "/status — حالة البوت\n"
        "/plan — إرشادات ترتيب التطوير\n"
        "/help — المساعدة"
    )


async def add_upgrade(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await guard(update):
        return
    if len(context.args) < 2:
        await update.effective_message.reply_text(
            "استخدم:\n/add اسم_الترقية المدة\n"
            "مثال: /add مدفعية_النسر 15h\n"
            "أمثلة المدة: 30m أو 15h أو 2d5h"
        )
        return
    duration_text = context.args[-1]
    name = " ".join(context.args[:-1]).replace("_", " ").strip()
    if not name:
        await update.effective_message.reply_text("اكتب اسم الترقية.")
        return
    try:
        duration = parse_duration(duration_text)
    except ValueError as exc:
        await update.effective_message.reply_text(
            f"{exc}\nمثال صحيح: /add مدفعية_النسر 2d5h"
        )
        return

    finish = datetime.now(TZ) + duration
    with connect() as conn:
        cur = conn.execute(
            """INSERT INTO upgrades
               (user_id, name, finish_at, notified, created_at)
               VALUES (?, ?, ?, 0, ?)""",
            (update.effective_user.id, name, finish.isoformat(),
             datetime.now(TZ).isoformat())
        )
        upgrade_id = cur.lastrowid

    context.application.job_queue.run_once(
        notify_upgrade,
        when=duration.total_seconds(),
        data={"upgrade_id": upgrade_id,
              "user_id": update.effective_user.id, "name": name},
        name=f"upgrade-{upgrade_id}",
    )
    await update.effective_message.reply_text(
        f"✅ تمت إضافة الترقية رقم {upgrade_id}\n"
        f"🏗️ {name}\n"
        f"⏰ تنتهي تقريباً: {finish.strftime('%Y-%m-%d %H:%M')} "
        "(توقيت السعودية)"
    )


async def list_upgrades(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await guard(update):
        return
    with connect() as conn:
        rows = conn.execute(
            """SELECT id, name, finish_at, notified FROM upgrades
               WHERE user_id=? ORDER BY finish_at""",
            (update.effective_user.id,)
        ).fetchall()
    if not rows:
        await update.effective_message.reply_text(
            "لا توجد ترقيات مسجلة.\nأضف واحدة باستخدام /add"
        )
        return
    now = datetime.now(TZ)
    lines = ["🏰 ترقياتك المسجلة:"]
    for row in rows:
        finish = datetime.fromisoformat(row["finish_at"]).astimezone(TZ)
        if row["notified"]:
            state = "انتهى التنبيه"
        elif finish <= now:
            state = "موعدها مرّ؛ تحقق منها داخل اللعبة"
        else:
            remaining = finish - now
            hours = int(remaining.total_seconds() // 3600)
            minutes = int((remaining.total_seconds() % 3600) // 60)
            state = f"متبقي {hours}س {minutes}د"
        lines.append(f"#{row['id']} — {row['name']}\n{state}")
    await update.effective_message.reply_text("\n\n".join(lines))


async def delete_upgrade(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await guard(update):
        return
    if len(context.args) != 1 or not context.args[0].isdigit():
        await update.effective_message.reply_text("استخدم: /delete رقم")
        return
    upgrade_id = int(context.args[0])
    with connect() as conn:
        cur = conn.execute(
            "DELETE FROM upgrades WHERE id=? AND user_id=?",
            (upgrade_id, update.effective_user.id)
        )
    for job in context.application.job_queue.get_jobs_by_name(
        f"upgrade-{upgrade_id}"
    ):
        job.schedule_removal()
    await update.effective_message.reply_text(
        "🗑️ تم حذف الترقية." if cur.rowcount else "لم أجد هذه الترقية."
    )


async def status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await guard(update):
        return
    with connect() as conn:
        total = conn.execute(
            "SELECT COUNT(*) FROM upgrades WHERE user_id=? AND notified=0",
            (update.effective_user.id,)
        ).fetchone()[0]
    await update.effective_message.reply_text(
        "🟢 CLASH COMMANDER يعمل.\n"
        f"🔨 الترقيات التي تنتظر التنبيه: {total}\n"
        "🌍 التوقيت: السعودية\n"
        "📌 التذكيرات تعتمد على المدد التي تدخلها أنت."
    )


async def plan(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await guard(update):
        return
    await update.effective_message.reply_text(
        "📋 خطة متابعة التطوير:\n"
        "1. سجّل كل ترقية ووقتها باستخدام /add.\n"
        "2. راجع القائمة باستخدام /list.\n"
        "3. عند وصول التنبيه، افتح اللعبة وتحقق بنفسك.\n\n"
        "أستطيع ترتيب الأولويات إذا أرسلت مستويات مبانيك "
        "والجنود وأسلوب الهجوم الذي تستخدمه."
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await start(update, context)


def main():
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN is missing. Set it as an environment secret.")
    init_db()
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("add", add_upgrade))
    app.add_handler(CommandHandler("list", list_upgrades))
    app.add_handler(CommandHandler("delete", delete_upgrade))
    app.add_handler(CommandHandler("status", status))
    app.add_handler(CommandHandler("plan", plan))
    app.add_handler(CommandHandler("help", help_command))
    schedule_existing(app)
    log.info("Clash Commander started")
    app.run_polling()


if __name__ == "__main__":
    main()
