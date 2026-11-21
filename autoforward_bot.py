# Auto-Forward Bot — ek channel ki post automatic dusre channel me
# pip install "python-telegram-bot==21.*"
# Run:  BOT_TOKEN=xxxx python autoforward_bot.py

import json, os
from telegram import Update, ReplyKeyboardMarkup, MessageOriginChannel
from telegram.ext import Application, CommandHandler, MessageHandler, ContextTypes, filters

TOKEN = os.getenv("BOT_TOKEN")
DB = "links.json"
MODE = os.getenv("MODE", "copy")   # "copy" = bina 'Forwarded from' tag | "forward" = tag ke saath

KB = ReplyKeyboardMarkup([["My Channels", "Add Channel"]], resize_keyboard=True)


def env_links():
    """LINKS env var: "FROM_ID:TO_ID,FROM_ID:TO_ID" — free hosting par file delete ho jaati hai, isliye."""
    out = []
    for pair in os.getenv("LINKS", "").replace(" ", "").split(","):
        if ":" in pair:
            f, t = pair.split(":", 1)
            out.append({"owner": 0, "from_id": int(f), "from_title": f, "to_id": int(t), "to_title": t})
    return out


def load():
    try:
        with open(DB) as f:
            data = json.load(f)
    except Exception:
        data = []
    have = {(l["from_id"], l["to_id"]) for l in data}
    return data + [l for l in env_links() if (l["from_id"], l["to_id"]) not in have]


def save(data):
    with open(DB, "w") as f:
        json.dump(data, f, indent=2)


async def start(u: Update, c: ContextTypes.DEFAULT_TYPE):
    await u.message.reply_text(
        "Hey! Main ek channel se dusre channel me messages automatic forward karta hoon.",
        reply_markup=KB)


async def add_channel(u: Update, c: ContextTypes.DEFAULT_TYPE):
    c.user_data["step"] = "from"
    await u.message.reply_text(
        "1️⃣ Jis channel SE post forward karni hai, uski koi post yahan forward karo.\n\n"
        "(Bot ko us channel me admin banana mat bhoolna!)")


async def my_channels(u: Update, c: ContextTypes.DEFAULT_TYPE):
    uid = u.effective_user.id
    links = [l for l in load() if l["owner"] == uid]
    if not links:
        return await u.message.reply_text("Abhi koi active channel nahi hai!")
    lines = [f"{i+1}. {l['from_title']} ➜ {l['to_title']}" for i, l in enumerate(links)]
    await u.message.reply_text("\n".join(lines) + "\n\nHatane ke liye: /remove <number>")


async def remove(u: Update, c: ContextTypes.DEFAULT_TYPE):
    uid = u.effective_user.id
    data = load()
    mine = [l for l in data if l["owner"] == uid]
    try:
        target = mine[int(c.args[0]) - 1]
    except Exception:
        return await u.message.reply_text("Use: /remove 1")
    data.remove(target)
    save(data)
    await u.message.reply_text("🗑 Link hata diya.")


async def check_admins(c, chat_id, user_id):
    """Bot admin hona chahiye, aur user bhi us channel ka admin ho (taaki koi dusre ka channel na jod sake)."""
    try:
        bot_m = await c.bot.get_chat_member(chat_id, c.bot.id)
        if bot_m.status != "administrator":
            return "❌ Bot is channel me admin nahi hai."
        user_m = await c.bot.get_chat_member(chat_id, user_id)
        if user_m.status not in ("administrator", "creator"):
            return "❌ Aap is channel ke admin nahi ho."
    except Exception:
        return "❌ Bot is channel me admin nahi hai."
    return None


async def on_forward(u: Update, c: ContextTypes.DEFAULT_TYPE):
    step = c.user_data.get("step")
    origin = u.message.forward_origin
    if not step:
        return
    if not isinstance(origin, MessageOriginChannel):
        return await u.message.reply_text("Channel ki original post forward karo (copy nahi).")

    chat = origin.chat
    err = await check_admins(c, chat.id, u.effective_user.id)
    if err:
        return await u.message.reply_text(err)

    if step == "from":
        c.user_data.update(step="to", from_id=chat.id, from_title=chat.title)
        await u.message.reply_text(
            "2️⃣ Ab jis channel ME post bhejni hai, uski koi post yahan forward karo.\n\n"
            "(Bot ko wahan bhi admin banana mat bhoolna!)")
    elif step == "to":
        if chat.id == c.user_data["from_id"]:
            return await u.message.reply_text("Source aur target same nahi ho sakte.")
        data = load()
        data.append({
            "owner": u.effective_user.id,
            "from_id": c.user_data["from_id"], "from_title": c.user_data["from_title"],
            "to_id": chat.id, "to_title": chat.title,
        })
        save(data)
        await u.message.reply_text(
            "✅ Channel was successfully added\n\n"
            "Free hosting par restart ke baad bhi chale, iske liye Env Var me daalo:\n"
            f"<code>LINKS={c.user_data['from_id']}:{chat.id}</code>",
            parse_mode="HTML", reply_markup=KB)
        c.user_data.clear()


async def on_channel_post(u: Update, c: ContextTypes.DEFAULT_TYPE):
    post = u.channel_post
    for l in load():
        if l["from_id"] != post.chat.id:
            continue
        try:
            if MODE == "forward":
                await c.bot.forward_message(l["to_id"], post.chat.id, post.message_id)
            else:
                await c.bot.copy_message(l["to_id"], post.chat.id, post.message_id)
        except Exception as e:
            print("Forward fail:", l["to_title"], e)


def main():
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("remove", remove))
    app.add_handler(MessageHandler(filters.Regex("^Add Channel$"), add_channel))
    app.add_handler(MessageHandler(filters.Regex("^My Channels$"), my_channels))
    app.add_handler(MessageHandler(filters.ChatType.PRIVATE & filters.FORWARDED, on_forward))
    app.add_handler(MessageHandler(filters.UpdateType.CHANNEL_POST, on_channel_post))
    url = os.getenv("WEBHOOK_URL") or os.getenv("RENDER_EXTERNAL_URL")
    if url:  # Render / free web hosting: webhook mode (Telegram ki request se server jaag jata hai)
        app.run_webhook(listen="0.0.0.0", port=int(os.getenv("PORT", 10000)),
                        url_path="tg", webhook_url=url.rstrip("/") + "/tg",
                        allowed_updates=Update.ALL_TYPES)
    else:    # Termux / VPS / hosting panel: polling
        app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
