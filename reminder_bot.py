# reminder_bot.py
import logging
from datetime import datetime, timedelta
import pytz
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, ContextTypes

# ========== CONFIG ==========
TOKEN = "8539516013:AAGZ6VJHapZNimDsYEgQHc5pS4QipZEqYvo"
GROUP_CHAT_IDS = [
    # -1002755306218,  # optional broadcast groups
]
TZ = pytz.timezone("Asia/Jakarta")

# ========== LOG ==========
logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")

# ========== GLOBALS ==========
app = None                  # akan diisi di main()
scheduler = BackgroundScheduler(timezone=TZ)
reminders = {}              # job_id -> description

# ======== HELPERS ========
def _make_job_id(chat_id: int, suffix: str) -> str:
    return f"{chat_id}_{suffix}"

def _broadcast_text(text: str):
    """Buat tugas kirim broadcast ke GROUP_CHAT_IDS (dipanggil via app.create_task)."""
    for gid in GROUP_CHAT_IDS:
        try:
            app.create_task(app.bot.send_message(chat_id=gid, text=f"📢 [Broadcast] {text}"))
        except Exception as e:
            logging.error("Broadcast gagal ke %s: %s", gid, e)

# ======== HANDLERS ========
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Halo! Saya bot pengingat 🤖\n\n"
        "Perintah tersedia:\n"
        "/grupid -> lihat ID chat/grup ini\n"
        "/ingat HH:MM pesan -> pengingat sekali (hari ini/besok)\n"
        "/harian HH:MM pesan -> setiap Senin–Jumat\n"
        "/ingat_hari <hari> HH:MM pesan -> setiap hari tertentu\n"
        "/list -> lihat pengingat aktif\n"
        "/hapus <job_id> -> hapus pengingat\n"
    )

async def grupid(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(f"ID chat ini: `{update.effective_chat.id}`", parse_mode="Markdown")

async def ingat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/ingat HH:MM pesan  -> sekali (hari ini atau besok jika sudah lewat)"""
    try:
        if len(context.args) < 2:
            await update.message.reply_text("⚠️ Format salah. Contoh: /ingat 08:30 minum air")
            return
        time_str = context.args[0]
        pesan = " ".join(context.args[1:])
        jam, menit = map(int, time_str.split(":"))

        chat_id = update.effective_chat.id
        now = datetime.now(TZ)
        target = now.replace(hour=jam, minute=menit, second=0, microsecond=0)
        if target <= now:
            target += timedelta(days=1)

        job_id = _make_job_id(chat_id, f"once_{int(target.timestamp())}")

        # closure job function (scheduler thread => gunakan app.create_task untuk men-schedule coroutine)
        def job_func(c_id=chat_id, p=pesan):
            app.create_task(app.bot.send_message(chat_id=c_id, text=f"🔔 Pengingat: {p}"))
            _broadcast_text(p)

        scheduler.add_job(func=job_func, trigger="date", run_date=target, id=job_id, replace_existing=True)
        reminders[job_id] = f"Once {target.strftime('%Y-%m-%d %H:%M')} - {pesan}"
        await update.message.reply_text(f"✅ Pengingat diset pada {target.strftime('%Y-%m-%d %H:%M')}\nID: {job_id}")

    except Exception as e:
        await update.message.reply_text(f"❌ Terjadi kesalahan: {e}")

async def harian(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/harian HH:MM pesan -> setiap Mon-Fri"""
    try:
        if len(context.args) < 2:
            await update.message.reply_text("⚠️ Format salah. Contoh: /harian 08:00 briefing pagi")
            return
        time_str = context.args[0]
        pesan = " ".join(context.args[1:])
        jam, menit = map(int, time_str.split(":"))
        chat_id = update.effective_chat.id
        job_id = _make_job_id(chat_id, f"daily_{time_str.replace(':','')}")

        def job_func(c_id=chat_id, p=pesan):
            app.create_task(app.bot.send_message(chat_id=c_id, text=f"🔔 Pengingat harian: {p}"))
            _broadcast_text(p)

        trigger = CronTrigger(day_of_week="mon-fri", hour=jam, minute=menit, timezone=TZ)
        scheduler.add_job(func=job_func, trigger=trigger, id=job_id, replace_existing=True)
        reminders[job_id] = f"Mon-Fri {time_str} - {pesan}"
        await update.message.reply_text(f"✅ Pengingat harian (Senin–Jumat) diset pukul {time_str}\nID: {job_id}")

    except Exception as e:
        await update.message.reply_text(f"❌ Terjadi kesalahan: {e}")

async def ingat_hari(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/ingat_hari <hari> HH:MM pesan  -> setiap hari tertentu"""
    try:
        if len(context.args) < 3:
            await update.message.reply_text("⚠️ Format salah. Contoh: /ingat_hari senin 09:00 rapat")
            return
        hari_input = context.args[0].lower()
        time_str = context.args[1]
        pesan = " ".join(context.args[2:])
        hari_map = {
            "senin": "mon", "selasa": "tue", "rabu": "wed",
            "kamis": "thu", "jumat": "fri", "sabtu": "sat", "minggu": "sun"
        }
        if hari_input not in hari_map:
            await update.message.reply_text("⚠️ Hari tidak valid. Gunakan senin/selasa/.../minggu")
            return
        day_code = hari_map[hari_input]
        jam, menit = map(int, time_str.split(":"))
        chat_id = update.effective_chat.id
        job_id = _make_job_id(chat_id, f"{day_code}_{time_str.replace(':','')}")

        def job_func(c_id=chat_id, p=pesan, h=hari_input.capitalize()):
            app.create_task(app.bot.send_message(chat_id=c_id, text=f"🔔 Pengingat ({h}): {p}"))
            _broadcast_text(p)

        trigger = CronTrigger(day_of_week=day_code, hour=jam, minute=menit, timezone=TZ)
        scheduler.add_job(func=job_func, trigger=trigger, id=job_id, replace_existing=True)
        reminders[job_id] = f"{hari_input.capitalize()} {time_str} - {pesan}"
        await update.message.reply_text(f"✅ Pengingat diset setiap {hari_input.capitalize()} jam {time_str}\nID: {job_id}")

    except Exception as e:
        await update.message.reply_text(f"❌ Terjadi kesalahan: {e}")

async def list_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not reminders:
        await update.message.reply_text("📭 Tidak ada pengingat aktif.")
        return
    text = "📋 Daftar pengingat aktif:\n\n"
    for jid, desc in reminders.items():
        text += f"{desc}\nID: {jid}\n\n"
    await update.message.reply_text(text)

async def hapus(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("⚠️ Gunakan: /hapus <job_id>")
        return
    job_id = context.args[0]
    job = scheduler.get_job(job_id)
    if job:
        scheduler.remove_job(job_id)
        reminders.pop(job_id, None)
        await update.message.reply_text(f"✅ Pengingat {job_id} dihapus.")
    else:
        await update.message.reply_text("⚠️ ID tidak ditemukan.")

# ======== MAIN =========
def main():
    global app
    app = ApplicationBuilder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("grupid", grupid))
    app.add_handler(CommandHandler("ingat", ingat))
    app.add_handler(CommandHandler("harian", harian))
    app.add_handler(CommandHandler("ingat_hari", ingat_hari))
    app.add_handler(CommandHandler("list", list_cmd))
    app.add_handler(CommandHandler("hapus", hapus))

    # Mulai scheduler *setelah* app diciptakan (scheduler sudah dibuat di global)
    if not scheduler.running:
        scheduler.start()

    print("🤖 Bot pengingat berjalan... Tekan Ctrl+C untuk berhenti.")
    app.run_polling()

if __name__ == "__main__":
    main()
