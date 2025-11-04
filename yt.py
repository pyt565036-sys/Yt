import os
import json
import logging
import asyncio
import tempfile
from typing import Dict, List, Optional
from telegram import Update, ReplyKeyboardMarkup
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)
from telegram.constants import ChatAction

# ---------------- CONFIG ----------------
BOT_TOKEN = "8424778105:AAF0fT_ywRQUByS0Sbfd-jS4_m4qpM0wwEE"  # <- yahan apna token daal dena
ADMIN_IDS: List[int] = [5436530930]  # replace with your real admin IDs

MAPPING_FILE = "mapping.json"
USERS_FILE = "users.json"
QR_FILE = "qr_code_id.txt"
LAST_MSG_FILE = "last_messages.json"

# ----------------------------------------
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)
logger = logging.getLogger(__name__)

# mapping: forwarded_message_id -> original_user_chat_id
mapping: Dict[str, int] = {}
users: List[int] = []
last_messages: Dict[str, int] = {}

# active_timers: user_chat_id -> {"task": Task, "timer_message_id": int}
active_timers: Dict[int, Dict[str, object]] = {}

# ---------------- UTILITIES ----------------
def load_json(filename: str) -> dict:
    if os.path.exists(filename):
        try:
            with open(filename, "r") as f:
                return json.load(f) or {}
        except Exception:
            return {}
    return {}

def save_json(filename: str, data):
    try:
        with open(filename, "w") as f:
            json.dump(data, f)
    except Exception as e:
        logger.warning(f"Failed to save {filename}: {e}")

def load_data():
    global mapping, users, last_messages
    try:
        raw_map = load_json(MAPPING_FILE)
        mapping = {k: int(v) for k, v in raw_map.items()} if isinstance(raw_map, dict) else {}
    except Exception:
        mapping = {}
    users = load_json(USERS_FILE) or []
    try:
        raw_last = load_json(LAST_MSG_FILE)
        last_messages = {k: int(v) for k, v in raw_last.items()} if isinstance(raw_last, dict) else {}
    except Exception:
        last_messages = {}

def save_mapping():
    save_json(MAPPING_FILE, mapping)

def save_users():
    save_json(USERS_FILE, users)

def save_last_messages():
    save_json(LAST_MSG_FILE, last_messages)

# ---------------- START COMMAND ----------------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message is None:
        return
    chat_id = update.effective_chat.id
    user_id = update.effective_user.id

    if user_id not in users:
        users.append(user_id)
        save_users()

    msg = await update.message.reply_text("🧠 Initializing secure connection...")
    steps = [
        "🔗 Connecting to server...",
        "⚙️ Connecting to portal...",
        "👨🏻‍💻 Connecting to admin...",
        "✅ Connection established!"
    ]
    for step in steps:
        await asyncio.sleep(0.25)
        try:
            await msg.edit_text(step)
        except Exception:
            pass

    await asyncio.sleep(0.8)
    try:
        await msg.delete()
    except Exception:
        pass

    if user_id in ADMIN_IDS:
        admin_text = (
            "🛠️ **Admin Control Panel**\n"
            "───────────────────────\n"
            "• `/broadcast <message>` → Send message to all users\n"
            "• `/saveqr` → Save your UPI QR once (send photo)\n"
            "• `/sendqr` → Reply to a user message to send saved QR\n"
            "• `/paid` → Reply to a forwarded user message to confirm and stop timer\n"
            "───────────────────────\n"
            "✅ Admin access verified."
        )
        await update.message.reply_text(admin_text, parse_mode="Markdown")
        return

    keyboard = ReplyKeyboardMarkup(
        [["📩 Report a Problem"]],
        resize_keyboard=True,
        one_time_keyboard=False
    )

    welcome = (
        "💫 **Welcome to the YouTube Premium Service Bot**\n"
        "──────────────────────────\n"
        "📧 **Just send your Gmail address Only**\n"
        "*(example: yourmail@gmail.com)*\n"
        "(the account where you want Premium activated)\n\n"
        "You’ll receive an **invitation email** — simply **accept it**, and your YouTube Premium "
        "will be **activated** within minutes.\n\n"
        "💳 **Payment is only ₹30** — after successful activation.\n"
        "──────────────────────────\n"
        "✅ Safe • Fast • Genuine Activation\n"
        "──────────────────────────"
    )
    await update.message.reply_text(welcome, parse_mode="Markdown", reply_markup=keyboard)
    await asyncio.sleep(0.7)
    await update.message.reply_text("💌 **Now send your mail address below 👇**", parse_mode="Markdown")

# ---------------- FORWARD USER MESSAGES TO ADMINS ----------------
async def handle_user_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user is None or update.effective_chat is None:
        return
    user = update.effective_user
    chat_id = update.effective_chat.id
    user_id = user.id

    # Don't forward admin messages
    if user_id in ADMIN_IDS:
        return

    # save last message id for report_problem
    last_messages[str(user_id)] = update.message.message_id
    save_last_messages()

    if user_id not in users:
        users.append(user_id)
        save_users()

    username = f"@{user.username}" if user.username else "—"
    display_name = user.full_name or username

    # Try to forward the incoming message to each admin and create mapping for replies
    for admin_id in ADMIN_IDS:
        try:
            forwarded = await context.bot.forward_message(
                chat_id=admin_id,
                from_chat_id=chat_id,
                message_id=update.message.message_id
            )
            # Save mapping so admin replies to forwarded message route back to user
            mapping[str(forwarded.message_id)] = chat_id
            save_mapping()

            # Also send a small info message (reply to forwarded) with username and id
            info_text = f"📨 Message from {username} (ID: `{chat_id}`)"
            await context.bot.send_message(chat_id=admin_id, text=info_text, reply_to_message_id=forwarded.message_id, parse_mode="Markdown")
        except Exception as e:
            logger.warning(f"Failed to forward message to admin {admin_id}: {e}")

    # Acknowledge user
    try:
        await update.message.reply_text("✅ Your message was sent to admin.")
    except Exception:
        pass

# ---------------- REPORT A PROBLEM ----------------
async def report_problem(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    chat_id = update.effective_chat.id
    user_id = user.id

    last_msg_id = last_messages.get(str(user_id))
    if not last_msg_id:
        await update.message.reply_text("⚠️ Please send your issue or message first, then tap '📩 Report a Problem'.")
        return

    username = f"@{user.username}" if user.username else "—"
    info = (
        f"📨 *Report from user*\n"
        f"👤 {username}\n"
        f"🆔 `{chat_id}`\n"
        f"📝 Message ID: `{last_msg_id}`"
    )

    for admin_id in ADMIN_IDS:
        try:
            # forward the user's last message for context
            fwd = await context.bot.forward_message(chat_id=admin_id, from_chat_id=chat_id, message_id=last_msg_id)
            mapping[str(fwd.message_id)] = chat_id
            save_mapping()
            await context.bot.send_message(chat_id=admin_id, text=info, parse_mode="Markdown")
        except Exception as e:
            logger.warning(f"Failed to send report to {admin_id}: {e}")

    await update.message.reply_text("✅ Your request has been sent to admin successfully.\nPlease wait Admin will contacs you shortly.")
    asyncio.create_task(check_admin_offline(context, chat_id, user_id))

async def check_admin_offline(context: ContextTypes.DEFAULT_TYPE, chat_id: int, user_id: int):
    await asyncio.sleep(300)
    try:
        await context.bot.send_message(
            chat_id=chat_id,
            text="⚠️ Admin is currently offline. Please wait — you’ll get a reply soon."
        )
    except Exception:
        pass

# ---------------- ADMIN REPLY (routes reply back to user) ----------------
async def handle_admin_reply(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user is None or update.effective_user.id not in ADMIN_IDS:
        return
    if not update.message.reply_to_message:
        return

    reply_to_id = str(update.message.reply_to_message.message_id)
    orig_chat_id = mapping.get(reply_to_id)
    # if not found, it might be that admin replied to the info message; check parent
    if not orig_chat_id and update.message.reply_to_message.reply_to_message:
        orig_chat_id = mapping.get(str(update.message.reply_to_message.reply_to_message.message_id))

    if not orig_chat_id:
        await update.message.reply_text("❌ User not found for this reply.")
        return

    msg = update.message
    try:
        # route different message types back to user
        if msg.text:
            await context.bot.send_message(chat_id=orig_chat_id, text=msg.text)
        elif msg.photo:
            # Send photo WITHOUT caption (user asked only photo)
            try:
                await context.bot.send_photo(chat_id=orig_chat_id, photo=msg.photo[-1].file_id)
            except Exception:
                file = await msg.photo[-1].get_file()
                with tempfile.NamedTemporaryFile(suffix=".jpg") as temp:
                    await file.download_to_drive(temp.name)
                    with open(temp.name, "rb") as f:
                        await context.bot.send_photo(chat_id=orig_chat_id, photo=f)
        elif msg.video:
            try:
                await context.bot.send_video(chat_id=orig_chat_id, video=msg.video.file_id, caption=msg.caption or "")
            except Exception:
                file = await msg.video.get_file()
                with tempfile.NamedTemporaryFile(suffix=".mp4") as temp:
                    await file.download_to_drive(temp.name)
                    with open(temp.name, "rb") as f:
                        await context.bot.send_video(chat_id=orig_chat_id, video=f, caption=msg.caption or "")
        elif msg.document:
            try:
                await context.bot.send_document(chat_id=orig_chat_id, document=msg.document.file_id, caption=msg.caption or "")
            except Exception:
                file = await msg.document.get_file()
                with tempfile.NamedTemporaryFile(suffix=".dat") as temp:
                    await file.download_to_drive(temp.name)
                    with open(temp.name, "rb") as f:
                        await context.bot.send_document(chat_id=orig_chat_id, document=f, caption=msg.caption or "")
        elif msg.audio:
            try:
                await context.bot.send_audio(chat_id=orig_chat_id, audio=msg.audio.file_id, caption=msg.caption or "")
            except Exception:
                file = await msg.audio.get_file()
                with tempfile.NamedTemporaryFile(suffix=".mp3") as temp:
                    await file.download_to_drive(temp.name)
                    with open(temp.name, "rb") as f:
                        await context.bot.send_audio(chat_id=orig_chat_id, audio=f, caption=msg.caption or "")
        elif msg.voice:
            try:
                await context.bot.send_voice(chat_id=orig_chat_id, voice=msg.voice.file_id)
            except Exception:
                file = await msg.voice.get_file()
                with tempfile.NamedTemporaryFile(suffix=".ogg") as temp:
                    await file.download_to_drive(temp.name)
                    with open(temp.name, "rb") as f:
                        await context.bot.send_voice(chat_id=orig_chat_id, voice=f)
        elif msg.sticker:
            await context.bot.send_sticker(chat_id=orig_chat_id, sticker=msg.sticker.file_id)
        elif msg.animation:
            try:
                await context.bot.send_animation(chat_id=orig_chat_id, animation=msg.animation.file_id, caption=msg.caption or "")
            except Exception:
                file = await msg.animation.get_file()
                with tempfile.NamedTemporaryFile(suffix=".gif") as temp:
                    await file.download_to_drive(temp.name)
                    with open(temp.name, "rb") as f:
                        await context.bot.send_animation(chat_id=orig_chat_id, animation=f, caption=msg.caption or "")
        else:
            # fallback: forward the message
            await context.bot.forward_message(chat_id=orig_chat_id, from_chat_id=msg.chat_id, message_id=msg.message_id)

        await update.message.reply_text("✅ Message sent to user successfully.")
    except Exception as e:
        logger.exception("Reply failed: %s", e)
        await update.message.reply_text("⚠️ Failed to send message to user.")

# ---------------- QR SAVE (admin sends a photo to save) ----------------
async def save_qr(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user is None or update.effective_user.id not in ADMIN_IDS:
        return
    await update.message.reply_text("📸 Please send your UPI QR code image now — I’ll save it.")
    context.user_data["awaiting_qr"] = True

async def handle_admin_qr(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user is None or update.effective_user.id not in ADMIN_IDS:
        return
    if not context.user_data.get("awaiting_qr"):
        return
    if not update.message.photo:
        await update.message.reply_text("⚠️ Please send a valid photo.")
        return
    file_id = update.message.photo[-1].file_id
    with open(QR_FILE, "w") as f:
        f.write(file_id)
    context.user_data["awaiting_qr"] = False
    await update.message.reply_text("✅ QR code saved successfully and ready to send via /sendqr!")

# ---------------- TIMER (separate message) ----------------
async def countdown_task(context: ContextTypes.DEFAULT_TYPE, user_chat_id: int, timer_message_id: int, duration_seconds: int = 600, step: int = 5):
    remaining = duration_seconds
    try:
        while remaining > 0:
            mins, secs = divmod(remaining, 60)
            text = f"⏳ Time left: {mins:02}:{secs:02}"
            try:
                await context.bot.edit_message_text(chat_id=user_chat_id, message_id=timer_message_id, text=text)
            except Exception:
                pass
            await asyncio.sleep(step)
            remaining -= step

        try:
            await context.bot.edit_message_text(chat_id=user_chat_id, message_id=timer_message_id, text="⚠️ Payment time expired.")
        except Exception:
            pass

        try:
            user_info = await context.bot.get_chat(user_chat_id)
            username = f"@{user_info.username}" if getattr(user_info, "username", None) else user_info.full_name or str(user_chat_id)
        except Exception:
            username = str(user_chat_id)

        for admin in ADMIN_IDS:
            try:
                await context.bot.send_message(chat_id=admin, text=f"⚠️ Payment window expired for {username} (ID: `{user_chat_id}`).", parse_mode="Markdown")
            except Exception:
                pass

    except asyncio.CancelledError:
        raise
    except Exception as e:
        logger.error(f"countdown_task error: {e}")
    finally:
        if user_chat_id in active_timers:
            try:
                del active_timers[user_chat_id]
            except Exception:
                pass

# ---------------- SEND QR (admin replies to a user message) ----------------
async def send_qr(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user is None or update.effective_user.id not in ADMIN_IDS:
        return

    if not os.path.exists(QR_FILE):
        await update.message.reply_text("⚠️ No QR found! Save one using /saveqr first.")
        return

    if not update.message.reply_to_message:
        await update.message.reply_text("❗ Reply to a user message to send QR.")
        return

    # find original user chat id from mapping (admin is replying to forwarded message)
    reply_to_id = str(update.message.reply_to_message.message_id)
    orig_chat_id = mapping.get(reply_to_id)
    if not orig_chat_id:
        parent = update.message.reply_to_message.reply_to_message
        if parent:
            orig_chat_id = mapping.get(str(parent.message_id))

    if not orig_chat_id:
        await update.message.reply_text("❌ User not found for this reply.")
        return

    # read saved QR file
    with open(QR_FILE, "r") as f:
        file_id = f.read().strip()

    # send QR photo to user (with caption - this is QR flow, keep caption)
    try:
        await context.bot.send_photo(
            chat_id=orig_chat_id,
            photo=file_id,
            caption="💳 *Here’s the payment QR code*\nPlease complete your payment within 10 minutes.",
            parse_mode="Markdown"
        )
    except Exception as e:
        logger.exception(f"Failed to send QR photo: {e}")
        await update.message.reply_text("⚠️ Failed to send QR to user.")
        return

    await update.message.reply_text("✅ QR sent successfully!")

    # send separate timer message right after
    try:
        timer_msg = await context.bot.send_message(chat_id=orig_chat_id, text="⏳ Time left: 10:00")
    except Exception as e:
        logger.exception(f"Failed to send timer message: {e}")
        return

    # start countdown in background (update every 1 second for smoother)
    task = asyncio.create_task(countdown_task(context, orig_chat_id, timer_msg.message_id, duration_seconds=600, step=1))
    active_timers[orig_chat_id] = {"task": task, "timer_message_id": timer_msg.message_id}

# ---------------- /paid (admin confirms payment; must be used as reply to user's forwarded message) ----------------
async def confirm_paid(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user is None or update.effective_user.id not in ADMIN_IDS:
        return

    if not update.message.reply_to_message:
        await update.message.reply_text("⚠️ Please reply to the forwarded user message (or the info reply) when using /paid.")
        return

    reply_to_id = str(update.message.reply_to_message.message_id)
    orig_chat_id = mapping.get(reply_to_id)
    # fallback if admin replied to the info message which was a reply_to forwarded
    if not orig_chat_id and update.message.reply_to_message.reply_to_message:
        orig_chat_id = mapping.get(str(update.message.reply_to_message.reply_to_message.message_id))

    if not orig_chat_id:
        await update.message.reply_text("❌ Original user not found for this reply.")
        return

    # stop timer if running
    entry = active_timers.get(orig_chat_id)
    if entry:
        task = entry.get("task")
        timer_message_id = entry.get("timer_message_id")
        # cancel the background task
        try:
            if task and not task.done():
                task.cancel()
        except Exception:
            pass

        # attempt to delete the timer message
        try:
            if timer_message_id:
                await context.bot.delete_message(chat_id=orig_chat_id, message_id=timer_message_id)
        except Exception:
            pass

        # cleanup dict
        try:
            del active_timers[orig_chat_id]
        except Exception:
            pass

        # notify user and admins
        try:
            await context.bot.send_message(chat_id=orig_chat_id, text="✅ Payment confirmed! Thank you.")
        except Exception:
            pass

      # include username if available
        try:
            user_info = await context.bot.get_chat(orig_chat_id)
            username = f"@{user_info.username}" if getattr(user_info, "username", None) else user_info.full_name or str(orig_chat_id)
        except Exception:
            username = str(orig_chat_id)

        for admin in ADMIN_IDS:
            try:
                await context.bot.send_message(chat_id=admin, text=f"✅ Payment confirmed for {username} (ID: `{orig_chat_id}`).", parse_mode="Markdown")
            except Exception:
                pass

        await update.message.reply_text("✅ Timer stopped and deleted; user notified.")
    else:
        await update.message.reply_text("ℹ️ No active timer found for this user.")

# ---------------- BROADCAST ----------------
async def broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user is None or update.effective_user.id not in ADMIN_IDS:
        return
    if not context.args:
        await update.message.reply_text("📢 Usage: /broadcast <message>")
        return
    text = " ".join(context.args)
    sent = 0
    await update.message.reply_text("🚀 Broadcasting message...")
    for user in users:
        try:
            await context.bot.send_message(chat_id=user, text=text)
            sent += 1
            await asyncio.sleep(0.05)
        except Exception:
            pass
    await update.message.reply_text(f"✅ Broadcast sent to {sent} users.")

# ---------------- MAIN ----------------
def main():
    load_data()
    app = ApplicationBuilder().token(BOT_TOKEN).build()

    # basic commands
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("saveqr", save_qr))
    app.add_handler(CommandHandler("sendqr", send_qr))
    app.add_handler(CommandHandler("paid", confirm_paid))
    app.add_handler(CommandHandler("broadcast", broadcast))

    # admin sends photo for saving (QR)
    app.add_handler(MessageHandler(filters.User(ADMIN_IDS) & filters.PHOTO, handle_admin_qr))

    # report problem button
    app.add_handler(MessageHandler(filters.ChatType.PRIVATE & filters.Regex("^📩 Report a Problem$"), report_problem))

    # forward user messages (any content) to admins
    app.add_handler(MessageHandler(filters.ChatType.PRIVATE & (~filters.User(ADMIN_IDS)), handle_user_message))

    # admin reply to forwarded messages -> send back to user (handles text/photo/video/document/etc)
    app.add_handler(MessageHandler(filters.ChatType.PRIVATE & filters.User(ADMIN_IDS), handle_admin_reply))

    logger.info("🤖 Bot is running...")
    app.run_polling()

if __name__ == "__main__":
    main()   