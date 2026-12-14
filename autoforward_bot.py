# Auto-Forward Bot — ek channel ki post automatic dusre channel me
# pip install "python-telegram-bot==21.*"
# Run:  BOT_TOKEN=xxxx python autoforward_bot.py

import asyncio, io, json, os, urllib.request
from telegram import Update, ReplyKeyboardMarkup, MessageOriginChannel
from telegram.ext import Application, CommandHandler, MessageHandler, ContextTypes, filters

TOKEN = os.getenv("BOT_TOKEN")
DB = "links.json"
MODE = os.getenv("MODE", "copy")   # "copy" = bina 'Forwarded from' tag | "forward" = tag ke saath
# OWNER_ID = aapki Telegram user ID. Bot links ki backup file aapke chat me pin karke rakhta hai,
# aur restart ke baad wahi se wapas load karta hai — free hosting par bhi link nahi mitte.
OWNER_ID = int(os.getenv("OWNER_ID") or 0)
BACKUP_NAME = "links_backup.json"
# Supabase: links yahan permanently save hote hain (Render free hosting har restart par file mita deta hai).
SB_URL = (os.getenv("SUPABASE_URL") or "").rstrip("/")
SB_KEY = os.getenv("SUPABASE_KEY") or ""      # publishable/anon key
AF_SECRET = os.getenv("AF_SECRET") or ""      # bot ki apni chaabi; sirf isi se data padh/likh sakte hain
CACHE = None   # memory me links
SB_LOADED = False   # startup par Supabase se load hua ya nahi
SEEN = []      # (chat_id, message_id) jo already forward ho chuke — duplicate rokne ke liye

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
    global CACHE
    if CACHE is None:
        try:
            with open(DB) as f:
                CACHE = json.load(f)
        except Exception:
            CACHE = []
    uniq = {}
    for l in CACHE:                       # purane duplicate links hatao
        uniq.setdefault((l["from_id"], l["to_id"]), l)
    CACHE = list(uniq.values())
    have = {(l["from_id"], l["to_id"]) for l in CACHE}
    return CACHE + [l for l in env_links() if (l["from_id"], l["to_id"]) not in have]


def sb_rpc(fn, payload):
    """Supabase RPC call (blocking) — asyncio.to_thread se chalao."""
    req = urllib.request.Request(
        f"{SB_URL}/rest/v1/rpc/{fn}", data=json.dumps(payload).encode(), method="POST",
        headers={"apikey": SB_KEY, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        body = r.read()
    return json.loads(body) if body else None


def sb_on():
    return bool(SB_URL and SB_KEY and AF_SECRET)


async def save(bot, data):
    """File me likho + Supabase me save karo + OWNER ke chat me backup pin karo."""
    global CACHE, SB_LOADED
    if sb_on() and not SB_LOADED:
        # Startup par load fail hua tha: purane links mitne na paayen, pehle unhe mila lo.
        try:
            old = await asyncio.to_thread(sb_rpc, "af_load", {"p_key": AF_SECRET}) or []
            have = {(l["from_id"], l["to_id"]) for l in data}
            data = data + [l for l in old if (l["from_id"], l["to_id"]) not in have]
            SB_LOADED = True
        except Exception as e:
            print("Supabase load (save se pehle) fail — abhi sirf local save:", e)
    CACHE = [l for l in data if l["owner"] != 0]   # env wale links backup me nahi
    with open(DB, "w") as f:
        json.dump(CACHE, f, indent=2)
    if sb_on() and SB_LOADED:
        try:
            await asyncio.to_thread(sb_rpc, "af_save", {"p_key": AF_SECRET, "p_data": CACHE})
            print(f"Supabase me {len(CACHE)} link save hue.")
        except Exception as e:
            print("Supabase save fail:", e)
    if not OWNER_ID:
        return
    try:
        old = (await bot.get_chat(OWNER_ID)).pinned_message
        buf = io.BytesIO(json.dumps(CACHE, indent=2).encode())
        msg = await bot.send_document(OWNER_ID, buf, filename=BACKUP_NAME,
                                      caption="🔒 Links backup — ise delete/unpin mat karna.",
                                      disable_notification=True)
        await bot.pin_chat_message(OWNER_ID, msg.message_id, disable_notification=True)
        if old and old.document and old.document.file_name == BACKUP_NAME:
            await bot.delete_message(OWNER_ID, old.message_id)
    except Exception as e:
        print("Backup fail:", e)


async def restore(app):
    """Startup par Supabase (ya pinned backup) se links wapas lao."""
    global CACHE, SB_LOADED
    if sb_on():
        try:
            data = await asyncio.to_thread(sb_rpc, "af_load", {"p_key": AF_SECRET})
            if isinstance(data, list):
                CACHE = data
                SB_LOADED = True
                with open(DB, "w") as fh:
                    json.dump(CACHE, fh, indent=2)
                print(f"Supabase se {len(CACHE)} link load hue.")
                return
        except Exception as e:
            print("Supabase load fail:", e)
    else:
        print("SUPABASE_URL / SUPABASE_KEY / AF_SECRET set nahi — links restart par mit sakte hain.")
    if not OWNER_ID:
        print("OWNER_ID set nahi hai — backup off.")
        return
    try:
        pm = (await app.bot.get_chat(OWNER_ID)).pinned_message
        if pm and pm.document and pm.document.file_name == BACKUP_NAME:
            f = await app.bot.get_file(pm.document.file_id)
            CACHE = json.loads(bytes(await f.download_as_bytearray()))
            with open(DB, "w") as fh:
                json.dump(CACHE, fh, indent=2)
            print(f"Backup se {len(CACHE)} link load hue.")
        else:
            print("Koi backup nahi mila.")
    except Exception as e:
        print("Restore fail:", e)


async def start(u: Update, c: ContextTypes.DEFAULT_TYPE):
    print(f"/start from user_id={u.effective_user.id} (@{u.effective_user.username})")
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
    await save(c.bot, data)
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
        if any(l["from_id"] == c.user_data["from_id"] and l["to_id"] == chat.id for l in data):
            c.user_data.clear()
            return await u.message.reply_text("ℹ️ Ye link pehle se juda hua hai.", reply_markup=KB)
        data.append({
            "owner": u.effective_user.id,
            "from_id": c.user_data["from_id"], "from_title": c.user_data["from_title"],
            "to_id": chat.id, "to_title": chat.title,
        })
        await save(c.bot, data)
        await u.message.reply_text(
            f"✅ Channel was successfully added\n\n{c.user_data['from_title']} ➜ {chat.title}",
            reply_markup=KB)
        c.user_data.clear()


async def on_channel_post(u: Update, c: ContextTypes.DEFAULT_TYPE):
    post = u.channel_post
    key = (post.chat.id, post.message_id)
    if key in SEEN:          # Telegram ne same post dobara bheji (retry) — skip
        return
    SEEN.append(key)
    del SEEN[:-500]
    done = set()
    for l in load():
        if l["from_id"] != post.chat.id or l["to_id"] in done:
            continue
        done.add(l["to_id"])     # ek target me ek hi baar
        try:
            if MODE == "forward":
                await c.bot.forward_message(l["to_id"], post.chat.id, post.message_id)
            else:
                await c.bot.copy_message(l["to_id"], post.chat.id, post.message_id)
            print(f"Forwarded {key} -> {l['to_id']}")
        except Exception as e:
            print("Forward fail:", l["to_title"], e)


def main():
    app = Application.builder().token(TOKEN).post_init(restore).build()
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
