import os
import sys
import asyncio
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, filters, ContextTypes
from telegram.constants import ParseMode
from arcaina_bot import ArcainaBot
from dotenv import load_dotenv

load_dotenv()

# Configuration
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "YOUR_TELEGRAM_BOT_TOKEN")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "YOUR_GEMINI_API_KEY")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
DEBUG_USER_ID = os.getenv("DEBUG_USER_ID") # Telegram User ID for backups

# Initialize Bot Logic with Backup Callback
def trigger_backup(filepath, message=None):
    # This needs to be run in the event loop since it's an async operation
    if DEBUG_USER_ID and app:
        prefix = "[[ ARCAINA ADMINISTRATOR LOG ]]\n"
        log_msg = f"{prefix}{message}" if message else f"{prefix}Database update detected."
        asyncio.create_task(app.bot.send_document(
            chat_id=DEBUG_USER_ID, 
            document=open(filepath, 'rb'), 
            caption=log_msg
        ))

def trigger_admin_alert(message):
    if DEBUG_USER_ID and app:
        prefix = "[[ ⚠️ ADMINISTRATOR ALERT ]]\n"
        log_msg = f"{prefix}{message}"
        asyncio.create_task(app.bot.send_message(
            chat_id=DEBUG_USER_ID, 
            text=log_msg
        ))

is_debug_mode = "--debug" in sys.argv
bot_logic = ArcainaBot(api_key=GEMINI_API_KEY, groq_api_key=GROQ_API_KEY, backup_callback=trigger_backup, debug_mode=is_debug_mode, alert_callback=trigger_admin_alert)
app = None # Placeholder for global application object

async def morning_patrol_job(application):
    print("[INFO] Morning Patrol Job started.", flush=True)
    while True:
        try:
            now = bot_logic.get_current_time()
            scold_msg = bot_logic.check_missed_login_proactive(now)
            
            if scold_msg and DEBUG_USER_ID:
                print(f"[INFO] Sending proactive scold to {DEBUG_USER_ID}", flush=True)
                scold_msg = scold_msg.replace("**", "*") # Adaptation to Telegram MD
                
                image_path = bot_logic.generated_image_path
                bot_logic.generated_image_path = None # Reset
                
                if image_path and os.path.exists(image_path):
                    with open(image_path, 'rb') as img_f:
                        await application.bot.send_photo(
                            chat_id=DEBUG_USER_ID,
                            photo=img_f,
                            caption=scold_msg[:1000],
                            parse_mode=ParseMode.MARKDOWN
                        )
                    os.remove(image_path)
                else:
                    await application.bot.send_message(
                        chat_id=DEBUG_USER_ID,
                        text=scold_msg,
                        parse_mode=ParseMode.MARKDOWN
                    )
        except Exception as e:
            print(f"[ERROR] Morning Patrol Exception: {e}", flush=True)
            
        await asyncio.sleep(1800) # Check every 30 minutes

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_msg = update.message.text or ""
    has_image = False
    
    # Check if message is a photo
    if update.message.photo:
        has_image = True
        user_msg = update.message.caption or "Login Photo"
        
        if DEBUG_USER_ID:
            try:
                await context.bot.send_photo(
                    chat_id=DEBUG_USER_ID,
                    photo=update.message.photo[-1].file_id,
                    caption=f"📸 [LOG] Gambar Absensi dari Master\nCaption: {user_msg}"
                )
            except Exception as e:
                print(f"[ERROR] Error meneruskan foto ke DEBUG: {e}", flush=True)

    print(f"[DEBUG] Pesan masuk dari {update.effective_user.first_name} (ID: {update.effective_user.id}): {user_msg} (Image: {has_image})", flush=True)

    # Process via Arcaina Logic
    try:
        # Check if it's a general AI chat (not a suspected command)
        is_command = user_msg.strip().lower() in ["status open", "arcaina rest", "arcaina quest", "arcaina command"]
        
        # Selalu berikan respon awal (placeholder) agar user tidak bingung saat menunggu Gemini API
        placeholder = await update.message.reply_text("⏳ *Arcaina sedang memproses transmisi...*", parse_mode=ParseMode.MARKDOWN)

        response_text = bot_logic.process_message(user_msg, has_image=has_image)
        # Adapt GPT's bold syntax to Telegram MarkdownV1 syntax
        response_text = response_text.replace("**", "*")
        
        image_path_to_send = bot_logic.generated_image_path
        bot_logic.generated_image_path = None  # Reset state after taking
        
        print(f"[DEBUG] Respon Arcaina: {response_text[:50]}...", flush=True)
        
        try:
            caption_text = response_text if len(response_text) <= 1000 else ""
            
            if placeholder:
                if image_path_to_send and os.path.exists(image_path_to_send):
                    await placeholder.delete()
                    with open(image_path_to_send, 'rb') as img_f:
                        await update.message.reply_photo(photo=img_f, caption=caption_text, parse_mode=ParseMode.MARKDOWN)
                    if not caption_text:
                        await update.message.reply_text(response_text, parse_mode=ParseMode.MARKDOWN)
                else:
                    await placeholder.edit_text(response_text, parse_mode=ParseMode.MARKDOWN)
            else:
                if image_path_to_send and os.path.exists(image_path_to_send):
                    with open(image_path_to_send, 'rb') as img_f:
                        await update.message.reply_photo(photo=img_f, caption=caption_text, parse_mode=ParseMode.MARKDOWN)
                    if not caption_text:
                        await update.message.reply_text(response_text, parse_mode=ParseMode.MARKDOWN)
                else:
                    await update.message.reply_text(response_text, parse_mode=ParseMode.MARKDOWN)
        except Exception as parse_error:
            print(f"[WARNING] Markdown parse/photo error: {parse_error}. Falling back to plain text.")
            if placeholder:
                if image_path_to_send and os.path.exists(image_path_to_send):
                    # We might fail again here if the placeholder was already deleted, but let's try safely:
                    try: await placeholder.delete() 
                    except: pass
                    with open(image_path_to_send, 'rb') as img_f:
                        await update.message.reply_photo(photo=img_f, caption=caption_text)
                    if not caption_text:
                        await update.message.reply_text(response_text)
                else:
                    try: await placeholder.edit_text(response_text)
                    except: await update.message.reply_text(response_text)
            else:
                if image_path_to_send and os.path.exists(image_path_to_send):
                    with open(image_path_to_send, 'rb') as img_f:
                        await update.message.reply_photo(photo=img_f, caption=caption_text)
                    if not caption_text:
                        await update.message.reply_text(response_text)
                else:
                    await update.message.reply_text(response_text)
        finally:
            if image_path_to_send and os.path.exists(image_path_to_send):
                try:
                    os.remove(image_path_to_send)
                    print(f"[DEBUG] Deleted status image: {image_path_to_send}")
                except OSError as e:
                    print(f"[WARNING] Tidak bisa menghapus gambar status: {e}")
            
    except Exception as e:
        print(f"[ERROR] Error saat memproses pesan: {e}", flush=True)
        error_msg = "[+] Arcaina Ask Mode Error\nMaf Master, terjadi kesalahan internal."
        if 'placeholder' in locals() and placeholder:
            await placeholder.edit_text(error_msg)
        else:
            await update.message.reply_text(error_msg)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    welcome_text = (
        "Master, Saya adalah Arcaina. Asisten yang diciptakan untuk mengukur level Anda di dunia nyata.\n\n"
        "Berikut adalah command yang bisa Anda gunakan:\n"
        "• Status Open - Melihat status Anda\n"
        "• Arcaina Rest - Menandai besok sebagai hari libur\n"
        "• Arcaina Quest - Melihat quest harian\n"
        "• Arcaina Command - Melihat daftar command\n\n"
        "Kirimkan foto antara jam 4-6 pagi untuk melakukan login harian."
    )
    await update.message.reply_text(welcome_text)

if __name__ == '__main__':
    print("Arcaina Telegram Bot is starting...", flush=True)
    
    async def post_init(application):
        asyncio.create_task(morning_patrol_job(application))

    app = ApplicationBuilder().token(TELEGRAM_TOKEN).post_init(post_init).build()
    
    # Handlers
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.TEXT | filters.PHOTO, handle_message))
    
    app.run_polling()
