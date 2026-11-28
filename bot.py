
import os
import re
import uuid
import sqlite3
import asyncio
import tempfile
import threading
import shutil
from datetime import datetime, date
from pathlib import Path

from flask import Flask
from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup,
    ReplyKeyboardMarkup
)
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, ContextTypes, filters
)

# ==================================================
# RAFIM VIDEO DOWNLOADER PRO
# ==================================================

BOT_TOKEN = "9295337157:AAHuUnTh9UNjmXyQuRiiV2R_iH09BVLhqqg"
ADMIN_ID = 8298133943

DB_FILE = "rafim_video.db"
MAX_FILE_MB = 45
DOWNLOAD_TIMEOUT = 240

if BOT_TOKEN == "PUT_YOUR_NEW_BOT_TOKEN_HERE":
    raise RuntimeError("Please add your BotFather token in BOT_TOKEN.")

web = Flask(__name__)

@web.route("/")
def home():
    return "RAFIM VIDEO DOWNLOADER PRO RUNNING"

@web.route("/health")
def health():
    return "OK", 200


# ==================================================
# DATABASE
# ==================================================

def connect():
    con = sqlite3.connect(DB_FILE, timeout=30)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    con = connect()
    c = con.cursor()

    c.execute("""
    CREATE TABLE IF NOT EXISTS users(
        uid INTEGER PRIMARY KEY,
        name TEXT,
        username TEXT,
        points INTEGER DEFAULT 10,
        language TEXT DEFAULT 'bn',
        joined TEXT,
        referrer INTEGER DEFAULT 0,
        banned INTEGER DEFAULT 0,
        last_daily TEXT DEFAULT ''
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS downloads(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        uid INTEGER,
        platform TEXT,
        url TEXT,
        quality TEXT,
        cost INTEGER,
        status TEXT,
        created TEXT
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS settings(
        key TEXT PRIMARY KEY,
        value TEXT
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS redeem(
        code TEXT PRIMARY KEY,
        points INTEGER,
        uses INTEGER,
        used INTEGER DEFAULT 0
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS redeemed(
        uid INTEGER,
        code TEXT,
        UNIQUE(uid,code)
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS tickets(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        uid INTEGER,
        message TEXT,
        status TEXT DEFAULT 'OPEN',
        created TEXT
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS referrals(
        uid INTEGER PRIMARY KEY,
        referrer INTEGER
    )
    """)

    defaults = {
        "facebook": 5,
        "youtube": 10,
        "instagram": 5,
        "tiktok": 5,
        "pinterest": 3,
        "twitter": 5,
        "reddit": 5,
        "other": 5,
        "referral": 5,
        "daily": 3,
        "force": "",
        "maintenance": "off"
    }

    for k, v in defaults.items():
        c.execute(
            "INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)",
            (k, str(v))
        )

    con.commit()
    con.close()


def get_setting(key):
    con = connect()
    r = con.execute(
        "SELECT value FROM settings WHERE key=?", (key,)
    ).fetchone()
    con.close()
    return r["value"] if r else ""


def set_setting(key, value):
    con = connect()
    con.execute(
        "INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)",
        (key, str(value))
    )
    con.commit()
    con.close()


def get_user(uid):
    con = connect()
    r = con.execute(
        "SELECT * FROM users WHERE uid=?", (uid,)
    ).fetchone()
    con.close()
    return r


def add_points(uid, amount):
    con = connect()
    con.execute(
        "UPDATE users SET points=MAX(0,points+?) WHERE uid=?",
        (amount, uid)
    )
    con.commit()
    con.close()


def register(user, referrer=0):
    con = connect()
    old = con.execute(
        "SELECT uid FROM users WHERE uid=?", (user.id,)
    ).fetchone()

    if old:
        con.execute(
            "UPDATE users SET name=?,username=? WHERE uid=?",
            (user.first_name or "", user.username or "", user.id)
        )
        con.commit()
        con.close()
        return False

    if referrer == user.id:
        referrer = 0

    valid_ref = con.execute(
        "SELECT uid FROM users WHERE uid=?", (referrer,)
    ).fetchone() if referrer else None

    if not valid_ref:
        referrer = 0

    con.execute("""
    INSERT INTO users(uid,name,username,points,joined,referrer)
    VALUES(?,?,?,?,?,?)
    """, (
        user.id, user.first_name or "",
        user.username or "", 10,
        datetime.now().isoformat(), referrer
    ))

    if referrer:
        reward = int(get_setting("referral"))
        con.execute(
            "UPDATE users SET points=points+? WHERE uid=?",
            (reward, referrer)
        )
        con.execute(
            "INSERT OR IGNORE INTO referrals(uid,referrer) VALUES(?,?)",
            (user.id, referrer)
        )

    con.commit()
    con.close()
    return True


# ==================================================
# LANGUAGES
# ==================================================

LANGUAGES = {
    "bn": "🇧🇩 বাংলা",
    "en": "🇬🇧 English",
    "hi": "🇮🇳 हिन्दी",
    "ar": "🇸🇦 العربية",
    "ur": "🇵🇰 اردو",
    "ru": "🇷🇺 Русский",
    "fr": "🇫🇷 Français",
    "es": "🇪🇸 Español",
    "zh": "🇨🇳 中文",
    "ja": "🇯🇵 日本語"
}

WORDS = {
    "bn": {
        "home": "প্রধান মেনু",
        "facebook": "📘 Facebook",
        "youtube": "▶️ YouTube",
        "instagram": "📸 Instagram",
        "tiktok": "🎵 TikTok",
        "pinterest": "📌 Pinterest",
        "twitter": "𝕏 Twitter",
        "reddit": "🟠 Reddit",
        "other": "🌐 অন্যান্য",
        "account": "👤 আমার অ্যাকাউন্ট",
        "referral": "🎁 রেফারেল",
        "redeem": "🎟 রিডিম কোড",
        "history": "📜 হিস্টোরি",
        "ticket": "🎫 সাপোর্ট টিকিট",
        "settings": "⚙️ সেটিংস",
        "daily": "🎁 ডেইলি বোনাস",
        "admin": "👑 অ্যাডমিন প্যানেল",
        "choose": "একটি প্ল্যাটফর্ম নির্বাচন করুন।",
        "send_url": "এখন ভিডিওর লিংক পাঠান।",
        "bad_url": "সঠিক ভিডিও URL পাঠান।",
        "quality": "ভিডিওর কোয়ালিটি নির্বাচন করুন।",
        "processing": "⏳ ভিডিও প্রসেস হচ্ছে...",
        "success": "✅ ডাউনলোড সফল!",
        "failed": "❌ ডাউনলোড ব্যর্থ হয়েছে। পয়েন্ট কাটা হয়নি।",
        "no_points": "❌ আপনার পর্যাপ্ত পয়েন্ট নেই।",
        "account_info": "👤 আপনার অ্যাকাউন্ট",
        "language": "🌍 ভাষা নির্বাচন করুন",
        "ticket_prompt": "আপনার সমস্যাটি লিখুন।",
        "redeem_prompt": "আপনার Redeem Code পাঠান।"
    },
    "en": {
        "home": "Main Menu",
        "facebook": "📘 Facebook",
        "youtube": "▶️ YouTube",
        "instagram": "📸 Instagram",
        "tiktok": "🎵 TikTok",
        "pinterest": "📌 Pinterest",
        "twitter": "𝕏 Twitter",
        "reddit": "🟠 Reddit",
        "other": "🌐 Other Platforms",
        "account": "👤 My Account",
        "referral": "🎁 Referral",
        "redeem": "🎟 Redeem Code",
        "history": "📜 History",
        "ticket": "🎫 Support Ticket",
        "settings": "⚙️ Settings",
        "daily": "🎁 Daily Bonus",
        "admin": "👑 Admin Panel",
        "choose": "Choose a platform.",
        "send_url": "Send your video URL.",
        "bad_url": "Please send a valid video URL.",
        "quality": "Choose video quality.",
        "processing": "⏳ Processing video...",
        "success": "✅ Download successful!",
        "failed": "❌ Download failed. No points were deducted.",
        "no_points": "❌ Insufficient points.",
        "account_info": "👤 Your Account",
        "language": "🌍 Select Language",
        "ticket_prompt": "Describe your problem.",
        "redeem_prompt": "Send your redeem code."
    }
}

def lang(uid):
    u = get_user(uid)
    return u["language"] if u and u["language"] in WORDS else "en"


def tr(uid, key):
    code = lang(uid)
    return WORDS.get(code, WORDS["en"]).get(
        key, WORDS["en"].get(key, key)
    )


def save_language(uid, code):
    if code not in LANGUAGES:
        return
    con = connect()
    con.execute(
        "UPDATE users SET language=? WHERE uid=?",
        (code, uid)
    )
    con.commit()
    con.close()


# ==================================================
# KEYBOARD
# ==================================================

def main_keyboard(uid):
    return ReplyKeyboardMarkup([
        [tr(uid, "facebook"), tr(uid, "youtube")],
        [tr(uid, "instagram"), tr(uid, "tiktok")],
        [tr(uid, "pinterest"), tr(uid, "twitter")],
        [tr(uid, "reddit"), tr(uid, "other")],
        [tr(uid, "account"), tr(uid, "referral")],
        [tr(uid, "redeem"), tr(uid, "history")],
        [tr(uid, "ticket"), tr(uid, "daily")],
        [tr(uid, "settings"), tr(uid, "admin")]
    ], resize_keyboard=True, is_persistent=True)


def language_keyboard():
    rows = []
    items = list(LANGUAGES.items())
    for i in range(0, len(items), 2):
        rows.append([
            InlineKeyboardButton(
                items[i][1], callback_data="lang:" + items[i][0]
            )
        ] if i + 1 >= len(items) else [
            InlineKeyboardButton(
                items[i][1], callback_data="lang:" + items[i][0]
            ),
            InlineKeyboardButton(
                items[i+1][1], callback_data="lang:" + items[i+1][0]
            )
        ])
    return InlineKeyboardMarkup(rows)


def admin_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📊 Statistics", callback_data="a:stats"),
            InlineKeyboardButton("👥 Users", callback_data="a:users")
        ],
        [
            InlineKeyboardButton("➕ Add Points", callback_data="a:add"),
            InlineKeyboardButton("➖ Cut Points", callback_data="a:cut")
        ],
        [
            InlineKeyboardButton("💰 Point Settings", callback_data="a:pointhelp"),
            InlineKeyboardButton("🎟 Redeem Help", callback_data="a:redeemhelp")
        ],
        [
            InlineKeyboardButton("📢 Broadcast", callback_data="a:broadcast"),
            InlineKeyboardButton("🔒 Force Join", callback_data="a:force")
        ],
        [
            InlineKeyboardButton("📈 Download Stats", callback_data="a:downloads"),
            InlineKeyboardButton("🎫 Tickets", callback_data="a:tickets")
        ]
    ])


PLATFORMS = {
    "facebook": "facebook",
    "youtube": "youtube",
    "instagram": "instagram",
    "tiktok": "tiktok",
    "pinterest": "pinterest",
    "twitter": "twitter",
    "reddit": "reddit",
    "other": "other"
}

# Per-user pending states are kept separately.
pending = {}
redeem_waiting = set()
ticket_waiting = set()
broadcast_waiting = set()


# ==================================================
# FORCE JOIN
# ==================================================

async def check_join(update, context):
    channel = get_setting("force")
    if not channel:
        return True
    try:
        m = await context.bot.get_chat_member(
            channel, update.effective_user.id
        )
        return m.status in ("member", "administrator", "creator")
    except Exception:
        return False


# ==================================================
# START
# ==================================================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    ref = 0

    if context.args:
        arg = context.args[0]
        if arg.startswith("ref_"):
            try:
                ref = int(arg[4:])
            except ValueError:
                ref = 0

    is_new = register(user, ref)

    if is_new:
        try:
            await context.bot.send_message(
                ADMIN_ID,
                "🆕 NEW USER\n"
                f"Name: {user.first_name}\n"
                f"ID: {user.id}\n"
                f"Username: @{user.username or 'None'}\n"
                f"Language: {user.language_code or 'Unknown'}"
            )
        except Exception:
            pass

    if not await check_join(update, context):
        channel = get_setting("force")
        await update.message.reply_text(
            f"⚠️ Please join our channel first: {channel}",
            reply_markup=main_keyboard(user.id)
        )
        return

    await update.message.reply_text(
        "🚀 RAFIM VIDEO DOWNLOADER PRO\n\n"
        + tr(user.id, "choose"),
        reply_markup=main_keyboard(user.id)
    )


# ==================================================
# DOWNLOAD
# ==================================================

def detect_platform(url):
    host = url.lower()
    if "facebook.com" in host or "fb.watch" in host:
        return "facebook"
    if "youtube.com" in host or "youtu.be" in host:
        return "youtube"
    if "instagram.com" in host:
        return "instagram"
    if "tiktok.com" in host:
        return "tiktok"
    if "pinterest." in host or "pin.it" in host:
        return "pinterest"
    if "twitter.com" in host or "x.com" in host:
        return "twitter"
    if "reddit.com" in host or "redd.it" in host:
        return "reddit"
    return "other"


def quality_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("360p", callback_data="q:360"),
            InlineKeyboardButton("480p", callback_data="q:480")
        ],
        [
            InlineKeyboardButton("720p HD", callback_data="q:720"),
            InlineKeyboardButton("1080p", callback_data="q:1080")
        ],
        [
            InlineKeyboardButton("🎵 Audio", callback_data="q:audio")
        ],
        [InlineKeyboardButton("❌ Cancel", callback_data="q:cancel")]
    ])


async def download_file(url, quality):
    folder = tempfile.mkdtemp(prefix="rafim_")
    output = str(Path(folder) / "%(id)s.%(ext)s")

    if quality == "audio":
        fmt = "bestaudio/best"
        extra = ["-x", "--audio-format", "mp3"]
    else:
        height = int(quality)
        fmt = (
            f"best[height<={height}][ext=mp4]/"
            f"best[height<={height}]/best"
        )
        extra = []

    cmd = [
        "yt-dlp",
        "--no-playlist",
        "--no-warnings",
        "--restrict-filenames",
        "--max-filesize", str(MAX_FILE_MB) + "M",
        "-f", fmt,
        "-o", output,
        *extra,
        url
    ]

    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )
        _, stderr = await asyncio.wait_for(
            proc.communicate(), timeout=DOWNLOAD_TIMEOUT
        )

        if proc.returncode != 0:
            shutil.rmtree(folder, ignore_errors=True)
            return None, stderr.decode(errors="ignore")[-1000:]

        files = [
            p for p in Path(folder).glob("*")
            if p.is_file() and p.suffix not in (".part", ".ytdl")
        ]

        if not files:
            shutil.rmtree(folder, ignore_errors=True)
            return None, "No output file"

        file_path = files[0]

        if file_path.stat().st_size > MAX_FILE_MB * 1024 * 1024:
            shutil.rmtree(folder, ignore_errors=True)
            return None, "File exceeds configured limit"

        return str(file_path), folder

    except Exception as e:
        shutil.rmtree(folder, ignore_errors=True)
        return None, str(e)


def log_download(uid, platform, url, quality, cost, status):
    con = connect()
    con.execute("""
    INSERT INTO downloads(uid,platform,url,quality,cost,status,created)
    VALUES(?,?,?,?,?,?,?)
    """, (
        uid, platform, url, quality, cost, status,
        datetime.now().isoformat()
    ))
    con.commit()
    con.close()


async def handle_download(q, context, uid, quality):
    data = pending.get(uid)
    if not data:
        await q.message.reply_text(
            "No pending URL. Start again.",
            reply_markup=main_keyboard(uid)
        )
        return

    u = get_user(uid)
    if not u or u["banned"]:
        await q.message.reply_text("⛔ Account disabled.")
        return

    platform = data["platform"]
    url = data["url"]
    cost = int(get_setting(platform) or 5)

    if u["points"] < cost:
        await q.message.reply_text(
            tr(uid, "no_points"),
            reply_markup=main_keyboard(uid)
        )
        return

    await q.edit_message_text(tr(uid, "processing"))

    path, folder = await download_file(url, quality)

    if not path:
        log_download(uid, platform, url, quality, cost, "FAILED")
        await q.message.reply_text(
            tr(uid, "failed"),
            reply_markup=main_keyboard(uid)
        )
        pending.pop(uid, None)
        return

    try:
        with open(path, "rb") as f:
            caption = (
                "✅ RAFIM VIDEO DOWNLOADER PRO\n"
                f"Platform: {platform}\n"
                f"Quality: {quality}\n"
                f"Points: {cost}"
            )

            if quality == "audio":
                await context.bot.send_audio(
                    uid, audio=f, caption=caption
                )
            elif path.lower().endswith(".mp4"):
                await context.bot.send_video(
                    uid, video=f, caption=caption,
                    supports_streaming=True
                )
            else:
                await context.bot.send_document(
                    uid, document=f, caption=caption
                )

        # Deduct only after Telegram accepted the upload.
        con = connect()
        con.execute("""
        UPDATE users SET points=points-?
        WHERE uid=? AND points>=?
        """, (cost, uid, cost))
        con.commit()
        con.close()

        log_download(uid, platform, url, quality, cost, "SUCCESS")

        try:
            await context.bot.send_message(
                ADMIN_ID,
                "📥 SUCCESSFUL DOWNLOAD\n\n"
                f"User: {uid}\n"
                f"Platform: {platform}\n"
                f"Link: {url}\n"
                f"Quality: {quality}\n"
                f"Points: {cost}"
            )
        except Exception:
            pass

        u = get_user(uid)
        await q.message.reply_text(
            f"✅ Download Successful!\n"
            f"💰 Used: {cost}\n"
            f"💎 Balance: {u['points']}",
            reply_markup=main_keyboard(uid)
        )

    except Exception:
        log_download(uid, platform, url, quality, cost, "FAILED")
        await q.message.reply_text(
            tr(uid, "failed"),
            reply_markup=main_keyboard(uid)
        )
    finally:
        shutil.rmtree(folder, ignore_errors=True)
        pending.pop(uid, None)


# ==================================================
# ADMIN COMMANDS
# ==================================================

def is_admin(uid):
    return uid == ADMIN_ID


async def admin(update, context):
    if not is_admin(update.effective_user.id):
        return
    await update.message.reply_text(
        "👑 RAFIM ADMIN PANEL",
        reply_markup=admin_keyboard()
    )


async def addpoints(update, context):
    if not is_admin(update.effective_user.id):
        return
    try:
        uid, amount = map(int, context.args[:2])
        if amount <= 0:
            raise ValueError()
        add_points(uid, amount)
        await update.message.reply_text("✅ Points Added")
        await context.bot.send_message(
            uid, f"🎁 Admin added {amount} points."
        )
    except Exception:
        await update.message.reply_text(
            "/addpoints USER_ID AMOUNT"
        )


async def cutpoints(update, context):
    if not is_admin(update.effective_user.id):
        return
    try:
        uid, amount = map(int, context.args[:2])
        if amount <= 0:
            raise ValueError()
        add_points(uid, -amount)
        await update.message.reply_text("✅ Points Updated")
    except Exception:
        await update.message.reply_text(
            "/cutpoints USER_ID AMOUNT"
        )


async def setpoints(update, context):
    if not is_admin(update.effective_user.id):
        return
    try:
        platform = context.args[0].lower()
        amount = int(context.args[1])
        if platform not in PLATFORMS or amount < 0:
            raise ValueError()
        set_setting(platform, amount)
        await update.message.reply_text(
            f"✅ {platform} = {amount} points"
        )
    except Exception:
        await update.message.reply_text(
            "/setpoints facebook 5"
        )


async def setreferral(update, context):
    if not is_admin(update.effective_user.id):
        return
    try:
        amount = int(context.args[0])
        if amount < 0:
            raise ValueError()
        set_setting("referral", amount)
        await update.message.reply_text("✅ Referral updated")
    except Exception:
        await update.message.reply_text("/setreferral 5")


async def createredeem(update, context):
    if not is_admin(update.effective_user.id):
        return
    try:
        code = context.args[0].upper()
        points = int(context.args[1])
        uses = int(context.args[2])
        if points <= 0 or uses <= 0:
            raise ValueError()

        con = connect()
        con.execute(
            "INSERT INTO redeem(code,points,uses) VALUES(?,?,?)",
            (code, points, uses)
        )
        con.commit()
        con.close()
        await update.message.reply_text("✅ Redeem code created")
    except Exception:
        await update.message.reply_text(
            "/createredeem CODE POINTS USES"
        )


async def setforce(update, context):
    if not is_admin(update.effective_user.id):
        return
    if not context.args:
        await update.message.reply_text("/setforce @channel or off")
        return
    channel = context.args[0]
    set_setting("force", "" if channel.lower() == "off" else channel)
    await update.message.reply_text("✅ Force Join Updated")


async def broadcast(update, context):
    if not is_admin(update.effective_user.id):
        return
    broadcast_waiting.add(update.effective_user.id)
    await update.message.reply_text("Send broadcast message now.")


async def ban(update, context):
    if not is_admin(update.effective_user.id):
        return
    try:
        uid = int(context.args[0])
        con = connect()
        con.execute("UPDATE users SET banned=1 WHERE uid=?", (uid,))
        con.commit()
        con.close()
        await update.message.reply_text("User banned.")
    except Exception:
        await update.message.reply_text("/ban USER_ID")


async def unban(update, context):
    if not is_admin(update.effective_user.id):
        return
    try:
        uid = int(context.args[0])
        con = connect()
        con.execute("UPDATE users SET banned=0 WHERE uid=?", (uid,))
        con.commit()
        con.close()
        await update.message.reply_text("User unbanned.")
    except Exception:
        await update.message.reply_text("/unban USER_ID")


async def reply_user(update, context):
    if not is_admin(update.effective_user.id):
        return
    try:
        uid = int(context.args[0])
        message = " ".join(context.args[1:])
        await context.bot.send_message(
            uid, "📩 Support Reply:\n\n" + message
        )
        await update.message.reply_text("Reply sent.")
    except Exception:
        await update.message.reply_text("/reply USER_ID MESSAGE")


# ==================================================
# USER TEXT HANDLER
# ==================================================

async def text_handler(update, context):
    uid = update.effective_user.id
    text = update.message.text.strip()

    if not get_user(uid):
        register(update.effective_user)

    if get_user(uid)["banned"]:
        await update.message.reply_text("⛔ Account disabled.")
        return

    if uid in broadcast_waiting and is_admin(uid):
        broadcast_waiting.discard(uid)
        con = connect()
        users = con.execute(
            "SELECT uid FROM users WHERE banned=0"
        ).fetchall()
        con.close()

        ok = 0
        for row in users:
            try:
                await context.bot.send_message(row["uid"], text)
                ok += 1
            except Exception:
                pass

        await update.message.reply_text(
            f"Broadcast finished: {ok}/{len(users)}"
        )
        return

    if uid in redeem_waiting:
        redeem_waiting.discard(uid)
        code = text.upper()
        con = connect()
        row = con.execute(
            "SELECT * FROM redeem WHERE code=?", (code,)
        ).fetchone()

        if not row or row["used"] >= row["uses"]:
            con.close()
            await update.message.reply_text("❌ Invalid or expired code.")
            return

        old = con.execute(
            "SELECT 1 FROM redeemed WHERE uid=? AND code=?",
            (uid, code)
        ).fetchone()

        if old:
            con.close()
            await update.message.reply_text("Already redeemed.")
            return

        con.execute(
            "UPDATE redeem SET used=used+1 WHERE code=?", (code,)
        )
        con.execute(
            "UPDATE users SET points=points+? WHERE uid=?",
            (row["points"], uid)
        )
        con.execute(
            "INSERT INTO redeemed(uid,code) VALUES(?,?)",
            (uid, code)
        )
        con.commit()
        con.close()
        await update.message.reply_text("✅ Redeem successful!")
        return

    if uid in ticket_waiting:
        ticket_waiting.discard(uid)
        con = connect()
        cur = con.execute(
            "INSERT INTO tickets(uid,message,created) VALUES(?,?,?)",
            (uid, text, datetime.now().isoformat())
        )
        tid = cur.lastrowid
        con.commit()
        con.close()

        await update.message.reply_text(
            f"✅ Ticket #{tid} created.",
            reply_markup=main_keyboard(uid)
        )
        await context.bot.send_message(
            ADMIN_ID,
            f"🎫 TICKET #{tid}\nUser: {uid}\n{text}\n"
            f"Reply: /reply {uid} message"
        )
        return

    # Language-independent buttons.
    for code, name in LANGUAGES.items():
        if text == name:
            save_language(uid, code)
            await update.message.reply_text(
                "✅ Language saved.",
                reply_markup=main_keyboard(uid)
            )
            return

    # Platform keyboard.
    for platform in PLATFORMS:
        if text == tr(uid, platform):
            pending[uid] = {"stage": "url", "platform": platform}
            await update.message.reply_text(tr(uid, "send_url"))
            return

    if text == tr(uid, "settings"):
        await update.message.reply_text(
            tr(uid, "language"),
            reply_markup=language_keyboard()
        )
        return

    if text == tr(uid, "account"):
        u = get_user(uid)
        await update.message.reply_text(
            f"{tr(uid,'account_info')}\n\n"
            f"ID: {uid}\n"
            f"Name: {u['name']}\n"
            f"Points: {u['points']}\n"
            f"Language: {LANGUAGES.get(u['language'],'English')}",
            reply_markup=main_keyboard(uid)
        )
        return

    if text == tr(uid, "referral"):
        me = await context.bot.get_me()
        link = f"https://t.me/{me.username}?start=ref_{uid}"
        await update.message.reply_text(
            f"🎁 Referral Link:\n{link}\n"
            f"Reward: {get_setting('referral')} points"
        )
        return

    if text == tr(uid, "redeem"):
        redeem_waiting.add(uid)
        await update.message.reply_text(tr(uid, "redeem_prompt"))
        return

    if text == tr(uid, "ticket"):
        ticket_waiting.add(uid)
        await update.message.reply_text(tr(uid, "ticket_prompt"))
        return

    if text == tr(uid, "daily"):
        con = connect()
        row = con.execute(
            "SELECT last_daily FROM users WHERE uid=?", (uid,)
        ).fetchone()
        today = date.today().isoformat()

        if row["last_daily"] == today:
            con.close()
            await update.message.reply_text("Daily bonus already claimed.")
            return

        reward = int(get_setting("daily"))
        con.execute(
            "UPDATE users SET points=points+?,last_daily=? WHERE uid=?",
            (reward, today, uid)
        )
        con.commit()
        con.close()
        await update.message.reply_text(
            f"🎁 Daily bonus: +{reward} points"
        )
        return

    if text == tr(uid, "history"):
        con = connect()
        rows = con.execute("""
        SELECT platform,quality,status,created FROM downloads
        WHERE uid=? ORDER BY id DESC LIMIT 10
        """, (uid,)).fetchall()
        con.close()

        msg = "📜 Download History\n\n"
        if rows:
            for r in rows:
                msg += (
                    f"{r['platform']} | {r['quality']} | "
                    f"{r['status']}\n"
                )
        else:
            msg += "No downloads yet."
        await update.message.reply_text(msg)
        return

    if text == tr(uid, "admin"):
        if is_admin(uid):
            await admin(update, context)
        else:
            await update.message.reply_text("⛔ Admin only.")
        return

    # URL stage.
    state = pending.get(uid)
    if state and state.get("stage") == "url":
        if not re.match(r"^https?://", text, re.I):
            await update.message.reply_text(tr(uid, "bad_url"))
            return

        host_platform = detect_platform(text)
        expected = state["platform"]

        if expected != "other" and host_platform != expected:
            await update.message.reply_text(
                "⚠️ The URL does not match the selected platform."
            )
            return

        pending[uid] = {
            "stage": "quality",
            "platform": host_platform,
            "url": text
        }

        await update.message.reply_text(
            tr(uid, "quality"),
            reply_markup=quality_keyboard()
        )
        return

    await update.message.reply_text(
        tr(uid, "choose"),
        reply_markup=main_keyboard(uid)
    )


# ==================================================
# CALLBACKS
# ==================================================

async def callback_handler(update, context):
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id
    data = q.data

    if data.startswith("lang:"):
        save_language(uid, data.split(":")[1])
        await q.message.reply_text(
            "✅ Language changed.",
            reply_markup=main_keyboard(uid)
        )
        return

    if data.startswith("q:"):
        quality = data.split(":")[1]
        if quality == "cancel":
            pending.pop(uid, None)
            await q.message.reply_text(
                "❌ Cancelled.",
                reply_markup=main_keyboard(uid)
            )
            return
        await handle_download(q, context, uid, quality)
        return

    if data.startswith("a:"):
        if not is_admin(uid):
            return

        action = data.split(":")[1]
        con = connect()

        if action == "stats":
            users = con.execute(
                "SELECT COUNT(*) n FROM users"
            ).fetchone()["n"]
            downloads = con.execute(
                "SELECT COUNT(*) n FROM downloads WHERE status='SUCCESS'"
            ).fetchone()["n"]
            points = con.execute(
                "SELECT SUM(points) n FROM users"
            ).fetchone()["n"] or 0
            await q.message.reply_text(
                f"📊 STATISTICS\nUsers: {users}\n"
                f"Downloads: {downloads}\nPoints: {points}"
            )

        elif action == "users":
            n = con.execute(
                "SELECT COUNT(*) n FROM users"
            ).fetchone()["n"]
            await q.message.reply_text(
                f"Total users: {n}\n"
                "/addpoints ID AMOUNT\n"
                "/cutpoints ID AMOUNT\n"
                "/ban ID\n/unban ID"
            )

        elif action == "add":
            await q.message.reply_text(
                "/addpoints USER_ID AMOUNT"
            )

        elif action == "cut":
            await q.message.reply_text(
                "/cutpoints USER_ID AMOUNT"
            )

        elif action == "pointhelp":
            await q.message.reply_text(
                "/setpoints facebook 5\n"
                "/setpoints youtube 10\n"
                "/setpoints instagram 5\n"
                "/setpoints tiktok 5\n"
                "/setpoints pinterest 3\n"
                "/setpoints twitter 5\n"
                "/setpoints reddit 5\n"
                "/setpoints other 5\n"
                "/setreferral 5"
            )

        elif action == "redeemhelp":
            await q.message.reply_text(
                "/createredeem CODE POINTS USES"
            )

        elif action == "broadcast":
            broadcast_waiting.add(uid)
            await q.message.reply_text("Send broadcast message.")

        elif action == "force":
            await q.message.reply_text(
                "/setforce @channel\n/setforce off"
            )

        elif action == "downloads":
            rows = con.execute("""
            SELECT platform,COUNT(*) n FROM downloads
            WHERE status='SUCCESS' GROUP BY platform
            """).fetchall()
            msg = "📈 DOWNLOAD STATISTICS\n\n"
            for r in rows:
                msg += f"{r['platform']}: {r['n']}\n"
            await q.message.reply_text(msg)

        elif action == "tickets":
            rows = con.execute("""
            SELECT * FROM tickets WHERE status='OPEN'
            ORDER BY id DESC LIMIT 10
            """).fetchall()
            if not rows:
                await q.message.reply_text("No open tickets.")
            else:
                for r in rows:
                    await q.message.reply_text(
                        f"Ticket #{r['id']}\nUser: {r['uid']}\n"
                        f"{r['message']}\n"
                        f"/reply {r['uid']} your message"
                    )

        con.close()


# ==================================================
# APPLICATION
# ==================================================

async def post_init(application):
    await application.bot.set_my_commands([
        ("start", "Start bot"),
        ("admin", "Admin panel"),
        ("profile", "My profile"),
        ("daily", "Daily bonus"),
        ("addpoints", "Admin add points"),
        ("cutpoints", "Admin cut points"),
        ("setpoints", "Admin platform point settings"),
        ("createredeem", "Admin create redeem code"),
        ("setforce", "Admin force join"),
        ("broadcast", "Admin broadcast"),
        ("ban", "Admin ban user"),
        ("unban", "Admin unban user"),
        ("reply", "Admin reply to ticket")
    ])


async def profile_command(update, context):
    uid = update.effective_user.id
    u = get_user(uid)
    if not u:
        await update.message.reply_text("Send /start first.")
        return
    await update.message.reply_text(
        f"ID: {uid}\nName: {u['name']}\nPoints: {u['points']}",
        reply_markup=main_keyboard(uid)
    )


def main():
    init_db()

    threading.Thread(
        target=lambda: web.run(
            host="0.0.0.0",
            port=int(os.environ.get("PORT", "10000")),
            use_reloader=False
        ),
        daemon=True
    ).start()

    application = (
        Application.builder()
        .token(BOT_TOKEN)
        .post_init(post_init)
        .build()
    )

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("admin", admin))
    application.add_handler(CommandHandler("profile", profile_command))
    application.add_handler(CommandHandler("addpoints", addpoints))
    application.add_handler(CommandHandler("cutpoints", cutpoints))
    application.add_handler(CommandHandler("setpoints", setpoints))
    application.add_handler(CommandHandler("setreferral", setreferral))
    application.add_handler(CommandHandler("createredeem", createredeem))
    application.add_handler(CommandHandler("setforce", setforce))
    application.add_handler(CommandHandler("broadcast", broadcast))
    application.add_handler(CommandHandler("ban", ban))
    application.add_handler(CommandHandler("unban", unban))
    application.add_handler(CommandHandler("reply", reply_user))

    application.add_handler(CallbackQueryHandler(callback_handler))
    application.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler)
    )

    print("RAFIM VIDEO DOWNLOADER PRO started")
    application.run_polling()


if __name__ == "__main__":
    main()
