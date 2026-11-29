
import os
import re
import sqlite3
import asyncio
import tempfile
import shutil
import threading
from pathlib import Path
from datetime import datetime, date
from urllib.parse import urlparse

from flask import Flask
from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup,
    ReplyKeyboardMarkup
)
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, ContextTypes, filters
)

# =====================================================
# RAFIM VIDEO DOWNLOADER PRO
# =====================================================

BOT_TOKEN = "8963227766:AAHX3iEnz8IfzO7m66SvfpL5AbIoRt6VTRY"
ADMIN_ID = 8298133943

DB_FILE = "rafim_video.db"
MAX_FILE_MB = 45
DOWNLOAD_TIMEOUT = 300

if not BOT_TOKEN or BOT_TOKEN == "PASTE_YOUR_NEW_BOT_TOKEN_HERE":
    raise RuntimeError("Add your BotFather token in BOT_TOKEN.")

PLATFORMS = [
    "facebook", "youtube", "instagram", "tiktok",
    "pinterest", "twitter", "reddit", "other"
]

PLATFORM_LABELS = {
    "facebook": "📘 Facebook",
    "youtube": "▶️ YouTube",
    "instagram": "📸 Instagram",
    "tiktok": "🎵 TikTok",
    "pinterest": "📌 Pinterest",
    "twitter": "𝕏 Twitter",
    "reddit": "🟠 Reddit",
    "other": "🌐 Other"
}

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

TEXT = {
    "bn": {
        "choose": "একটি প্ল্যাটফর্ম নির্বাচন করুন।",
        "send_url": "এখন ভিডিওর লিংক পাঠান।",
        "quality": "ভিডিও কোয়ালিটি নির্বাচন করুন।",
        "processing": "⏳ ভিডিও ডাউনলোড ও প্রসেস হচ্ছে...",
        "success": "✅ ডাউনলোড সফল হয়েছে!",
        "failed": "❌ ডাউনলোড ব্যর্থ হয়েছে। পয়েন্ট কাটা হয়নি।",
        "no_points": "❌ আপনার পর্যাপ্ত পয়েন্ট নেই।",
        "bad_url": "সঠিক ভিডিও লিংক পাঠান।",
        "account": "👤 আমার অ্যাকাউন্ট",
        "referral": "🎁 রেফারেল",
        "redeem": "🎟 রিডিম কোড",
        "history": "📜 ডাউনলোড হিস্টোরি",
        "ticket": "🎫 সাপোর্ট",
        "settings": "⚙️ সেটিংস",
        "daily": "🎁 ডেইলি বোনাস",
        "admin": "👑 অ্যাডমিন প্যানেল",
        "language": "🌍 ভাষা নির্বাচন করুন",
        "ticket_prompt": "আপনার সমস্যাটি লিখুন।",
        "redeem_prompt": "আপনার Redeem Code পাঠান।",
        "cancelled": "❌ বাতিল করা হয়েছে।",
        "banned": "⛔ আপনার অ্যাকাউন্ট বন্ধ করা হয়েছে।"
    },
    "en": {
        "choose": "Choose a platform.",
        "send_url": "Now send your video URL.",
        "quality": "Choose video quality.",
        "processing": "⏳ Downloading and processing video...",
        "success": "✅ Download successful!",
        "failed": "❌ Download failed. No points were deducted.",
        "no_points": "❌ You don't have enough points.",
        "bad_url": "Please send a valid video URL.",
        "account": "👤 My Account",
        "referral": "🎁 Referral",
        "redeem": "🎟 Redeem Code",
        "history": "📜 Download History",
        "ticket": "🎫 Support",
        "settings": "⚙️ Settings",
        "daily": "🎁 Daily Bonus",
        "admin": "👑 Admin Panel",
        "language": "🌍 Select Language",
        "ticket_prompt": "Describe your problem.",
        "redeem_prompt": "Send your redeem code.",
        "cancelled": "❌ Cancelled.",
        "banned": "⛔ Your account is disabled."
    }
}

def tr(uid, key):
    u = get_user(uid)
    code = u["language"] if u else "en"
    return TEXT.get(code, TEXT["en"]).get(
        key, TEXT["en"].get(key, key)
    )


# =====================================================
# WEB SERVER
# =====================================================

web = Flask(__name__)

@web.route("/")
def home():
    return "RAFIM VIDEO DOWNLOADER PRO RUNNING"

@web.route("/health")
def health():
    return "OK", 200


# =====================================================
# DATABASE
# =====================================================

def db():
    con = sqlite3.connect(DB_FILE, timeout=30)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    con = db()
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

    for key, value in defaults.items():
        c.execute(
            "INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)",
            (key, str(value))
        )

    con.commit()
    con.close()


def get_setting(key):
    con = db()
    row = con.execute(
        "SELECT value FROM settings WHERE key=?", (key,)
    ).fetchone()
    con.close()
    return row["value"] if row else ""


def set_setting(key, value):
    con = db()
    con.execute(
        "INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)",
        (key, str(value))
    )
    con.commit()
    con.close()


def get_user(uid):
    con = db()
    row = con.execute(
        "SELECT * FROM users WHERE uid=?", (uid,)
    ).fetchone()
    con.close()
    return row


def register(user, referrer=0):
    con = db()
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

    valid = None
    if referrer:
        valid = con.execute(
            "SELECT uid FROM users WHERE uid=?", (referrer,)
        ).fetchone()

    if not valid:
        referrer = 0

    con.execute("""
    INSERT INTO users(uid,name,username,points,language,joined,referrer)
    VALUES(?,?,?,?,?,?,?)
    """, (
        user.id,
        user.first_name or "",
        user.username or "",
        10,
        "bn",
        datetime.now().isoformat(),
        referrer
    ))

    if referrer:
        reward = int(get_setting("referral") or 5)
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


def log_download(uid, platform, url, quality, cost, status):
    con = db()
    con.execute("""
    INSERT INTO downloads(uid,platform,url,quality,cost,status,created)
    VALUES(?,?,?,?,?,?,?)
    """, (
        uid, platform, url, quality, cost, status,
        datetime.now().isoformat()
    ))
    con.commit()
    con.close()


def deduct_points(uid, amount):
    con = db()
    cur = con.execute("""
    UPDATE users SET points=points-?
    WHERE uid=? AND points>=?
    """, (amount, uid, amount))
    success = cur.rowcount == 1
    con.commit()
    con.close()
    return success


# =====================================================
# KEYBOARDS
# =====================================================

def main_keyboard(uid):
    return ReplyKeyboardMarkup([
        [PLATFORM_LABELS["facebook"], PLATFORM_LABELS["youtube"]],
        [PLATFORM_LABELS["instagram"], PLATFORM_LABELS["tiktok"]],
        [PLATFORM_LABELS["pinterest"], PLATFORM_LABELS["twitter"]],
        [PLATFORM_LABELS["reddit"], PLATFORM_LABELS["other"]],
        [tr(uid, "account"), tr(uid, "referral")],
        [tr(uid, "redeem"), tr(uid, "history")],
        [tr(uid, "ticket"), tr(uid, "daily")],
        [tr(uid, "settings"), tr(uid, "admin")]
    ], resize_keyboard=True, is_persistent=True)


def quality_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("144p", callback_data="q:144"),
            InlineKeyboardButton("240p", callback_data="q:240"),
            InlineKeyboardButton("360p", callback_data="q:360")
        ],
        [
            InlineKeyboardButton("480p", callback_data="q:480"),
            InlineKeyboardButton("720p HD", callback_data="q:720"),
            InlineKeyboardButton("1080p", callback_data="q:1080")
        ],
        [
            InlineKeyboardButton("2K", callback_data="q:1440"),
            InlineKeyboardButton("4K", callback_data="q:2160")
        ],
        [InlineKeyboardButton("🎵 Audio / MP3", callback_data="q:audio")],
        [InlineKeyboardButton("❌ Cancel", callback_data="q:cancel")]
    ])


def language_keyboard():
    items = list(LANGUAGES.items())
    rows = []
    for i in range(0, len(items), 2):
        row = [
            InlineKeyboardButton(
                items[i][1], callback_data="lang:" + items[i][0]
            )
        ]
        if i + 1 < len(items):
            row.append(
                InlineKeyboardButton(
                    items[i+1][1], callback_data="lang:" + items[i+1][0]
                )
            )
        rows.append(row)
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
        ],
        [
            InlineKeyboardButton("🛠 Maintenance", callback_data="a:maintenance")
        ]
    ])


# =====================================================
# STATE
# =====================================================

pending = {}
redeem_waiting = set()
ticket_waiting = set()
broadcast_waiting = set()
download_locks = {}


def user_lock(uid):
    if uid not in download_locks:
        download_locks[uid] = asyncio.Lock()
    return download_locks[uid]


def detect_platform(url):
    host = urlparse(url).netloc.lower()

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


# =====================================================
# FORCE JOIN
# =====================================================

async def check_join(update, context):
    channel = get_setting("force")
    if not channel:
        return True

    try:
        member = await context.bot.get_chat_member(
            channel, update.effective_user.id
        )
        return member.status in (
            "member", "administrator", "creator"
        )
    except Exception:
        return False


# =====================================================
# START
# =====================================================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    referrer = 0

    if context.args and context.args[0].startswith("ref_"):
        try:
            referrer = int(context.args[0][4:])
        except ValueError:
            referrer = 0

    new_user = register(user, referrer)

    if new_user:
        try:
            await context.bot.send_message(
                ADMIN_ID,
                "🆕 NEW USER\n"
                f"Name: {user.first_name}\n"
                f"ID: {user.id}\n"
                f"Username: @{user.username or 'None'}"
            )
        except Exception:
            pass

    if not await check_join(update, context):
        channel = get_setting("force")
        await update.message.reply_text(
            f"⚠️ Please join first: {channel}",
            reply_markup=main_keyboard(user.id)
        )
        return

    await update.message.reply_text(
        "🚀 RAFIM VIDEO DOWNLOADER PRO\n\n"
        + tr(user.id, "choose"),
        reply_markup=main_keyboard(user.id)
    )


# =====================================================
# VIDEO DOWNLOADER WITH AUDIO MERGING
# =====================================================

async def download_file(url, quality):
    folder = tempfile.mkdtemp(prefix="rafim_")
    output = str(Path(folder) / "%(id)s.%(ext)s")

    if quality == "audio":
        fmt = "bestaudio/best"
        extra = [
            "-x",
            "--audio-format", "mp3"
        ]
    else:
        height = int(quality)
        fmt = (
            f"bv*[height<={height}]+ba/"
            f"b[height<={height}]/b"
        )
        extra = [
            "--merge-output-format", "mp4"
        ]

    cmd = [
        "yt-dlp",
        "--no-playlist",
        "--no-warnings",
        "--restrict-filenames",
        "--max-filesize", str(MAX_FILE_MB) + "M",
        "--socket-timeout", "30",
        "--retries", "3",
        "--fragment-retries", "3",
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
            proc.communicate(),
            timeout=DOWNLOAD_TIMEOUT
        )

        if proc.returncode != 0:
            shutil.rmtree(folder, ignore_errors=True)
            return None, stderr.decode(errors="ignore")[-1500:]

        files = [
            p for p in Path(folder).glob("*")
            if p.is_file()
            and p.suffix not in (".part", ".ytdl")
        ]

        if not files:
            shutil.rmtree(folder, ignore_errors=True)
            return None, "No output file found"

        file_path = max(files, key=lambda p: p.stat().st_size)

        if file_path.stat().st_size > MAX_FILE_MB * 1024 * 1024:
            shutil.rmtree(folder, ignore_errors=True)
            return None, "File exceeds the upload limit"

        return str(file_path), folder

    except asyncio.TimeoutError:
        shutil.rmtree(folder, ignore_errors=True)
        return None, "Download timed out"

    except Exception as e:
        shutil.rmtree(folder, ignore_errors=True)
        return None, str(e)


async def process_download(q, context, uid, quality):
    async with user_lock(uid):
        data = pending.get(uid)

        if not data:
            await q.message.reply_text(
                "No pending URL. Select a platform again.",
                reply_markup=main_keyboard(uid)
            )
            return

        u = get_user(uid)
        if not u or u["banned"]:
            await q.message.reply_text(tr(uid, "banned"))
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
            log_download(
                uid, platform, url, quality, cost, "FAILED"
            )
            pending.pop(uid, None)
            await q.message.reply_text(
                tr(uid, "failed"),
                reply_markup=main_keyboard(uid)
            )
            return

        uploaded = False

        try:
            caption = (
                "🚀 RAFIM VIDEO DOWNLOADER PRO\n"
                f"Platform: {platform}\n"
                f"Quality: {quality}\n"
                f"Cost: {cost} points"
            )

            with open(path, "rb") as f:
                if quality == "audio":
                    await context.bot.send_audio(
                        chat_id=uid,
                        audio=f,
                        caption=caption
                    )
                    uploaded = True

                elif path.lower().endswith(".mp4"):
                    try:
                        await context.bot.send_video(
                            chat_id=uid,
                            video=f,
                            caption=caption,
                            supports_streaming=True
                        )
                        uploaded = True
                    except Exception:
                        f.seek(0)
                        await context.bot.send_document(
                            chat_id=uid,
                            document=f,
                            caption=caption
                        )
                        uploaded = True
                else:
                    await context.bot.send_document(
                        chat_id=uid,
                        document=f,
                        caption=caption
                    )
                    uploaded = True

            if uploaded:
                if not deduct_points(uid, cost):
                    await context.bot.send_message(
                        uid,
                        "⚠️ Upload succeeded, but points could not be deducted. Contact support."
                    )
                    log_download(
                        uid, platform, url, quality, cost,
                        "UPLOADED_NOT_CHARGED"
                    )
                else:
                    log_download(
                        uid, platform, url, quality, cost, "SUCCESS"
                    )

                balance = get_user(uid)["points"]

                await context.bot.send_message(
                    uid,
                    f"{tr(uid, 'success')}\n"
                    f"💎 Remaining points: {balance}",
                    reply_markup=main_keyboard(uid)
                )

                try:
                    await context.bot.send_message(
                        ADMIN_ID,
                        "📥 DOWNLOAD REPORT\n\n"
                        f"User: {uid}\n"
                        f"Platform: {platform}\n"
                        f"URL: {url}\n"
                        f"Quality: {quality}\n"
                        f"Cost: {cost}\n"
                        f"Status: SUCCESS"
                    )
                except Exception:
                    pass

        except Exception as e:
            log_download(
                uid, platform, url, quality, cost, "FAILED"
            )
            await context.bot.send_message(
                uid,
                tr(uid, "failed"),
                reply_markup=main_keyboard(uid)
            )

        finally:
            shutil.rmtree(folder, ignore_errors=True)
            pending.pop(uid, None)


# =====================================================
# ADMIN COMMANDS
# =====================================================

def is_admin(uid):
    return uid == ADMIN_ID


async def admin(update, context):
    if not is_admin(update.effective_user.id):
        return

    await update.message.reply_text(
        "👑 RAFIM VIDEO DOWNLOADER PRO\nADMIN PANEL",
        reply_markup=admin_keyboard()
    )


async def addpoints(update, context):
    if not is_admin(update.effective_user.id):
        return
    try:
        uid, amount = map(int, context.args[:2])
        if amount <= 0 or not get_user(uid):
            raise ValueError()
        con = db()
        con.execute(
            "UPDATE users SET points=points+? WHERE uid=?",
            (amount, uid)
        )
        con.commit()
        con.close()
        await update.message.reply_text("✅ Points added.")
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
        if amount <= 0 or not get_user(uid):
            raise ValueError()
        con = db()
        con.execute(
            "UPDATE users SET points=MAX(0,points-?) WHERE uid=?",
            (amount, uid)
        )
        con.commit()
        con.close()
        await update.message.reply_text("✅ Points updated.")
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
            f"✅ {platform}: {amount} points"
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
        await update.message.reply_text("✅ Referral reward updated.")
    except Exception:
        await update.message.reply_text("/setreferral 5")


async def setdaily(update, context):
    if not is_admin(update.effective_user.id):
        return
    try:
        amount = int(context.args[0])
        if amount < 0:
            raise ValueError()
        set_setting("daily", amount)
        await update.message.reply_text("✅ Daily bonus updated.")
    except Exception:
        await update.message.reply_text("/setdaily 3")


async def createredeem(update, context):
    if not is_admin(update.effective_user.id):
        return
    try:
        code = context.args[0].upper()
        points = int(context.args[1])
        uses = int(context.args[2])
        if points <= 0 or uses <= 0:
            raise ValueError()

        con = db()
        con.execute(
            "INSERT INTO redeem(code,points,uses) VALUES(?,?,?)",
            (code, points, uses)
        )
        con.commit()
        con.close()
        await update.message.reply_text("✅ Redeem created.")
    except Exception:
        await update.message.reply_text(
            "/createredeem CODE POINTS USES"
        )


async def setforce(update, context):
    if not is_admin(update.effective_user.id):
        return
    if not context.args:
        await update.message.reply_text(
            "/setforce @channel\n/setforce off"
        )
        return

    value = context.args[0]
    set_setting(
        "force", "" if value.lower() == "off" else value
    )
    await update.message.reply_text("✅ Force join setting updated.")


async def ban(update, context):
    if not is_admin(update.effective_user.id):
        return
    try:
        uid = int(context.args[0])
        con = db()
        con.execute(
            "UPDATE users SET banned=1 WHERE uid=?", (uid,)
        )
        con.commit()
        con.close()
        await update.message.reply_text("✅ User banned.")
    except Exception:
        await update.message.reply_text("/ban USER_ID")


async def unban(update, context):
    if not is_admin(update.effective_user.id):
        return
    try:
        uid = int(context.args[0])
        con = db()
        con.execute(
            "UPDATE users SET banned=0 WHERE uid=?", (uid,)
        )
        con.commit()
        con.close()
        await update.message.reply_text("✅ User unbanned.")
    except Exception:
        await update.message.reply_text("/unban USER_ID")


async def reply_user(update, context):
    if not is_admin(update.effective_user.id):
        return
    try:
        uid = int(context.args[0])
        message = " ".join(context.args[1:])
        if not message:
            raise ValueError()
        await context.bot.send_message(
            uid, "📩 Support Reply:\n\n" + message
        )
        await update.message.reply_text("✅ Reply sent.")
    except Exception:
        await update.message.reply_text(
            "/reply USER_ID MESSAGE"
        )


async def maintenance(update, context):
    if not is_admin(update.effective_user.id):
        return
    value = context.args[0].lower() if context.args else ""
    if value not in ("on", "off"):
        await update.message.reply_text("/maintenance on OR off")
        return
    set_setting("maintenance", value)
    await update.message.reply_text(
        "Maintenance: " + value.upper()
    )


async def broadcast(update, context):
    if not is_admin(update.effective_user.id):
        return
    broadcast_waiting.add(update.effective_user.id)
    await update.message.reply_text(
        "Send the broadcast message now."
    )


# =====================================================
# USER TEXT HANDLER
# =====================================================

async def text_handler(update, context):
    uid = update.effective_user.id
    message = update.message
    text = message.text.strip()

    if not get_user(uid):
        register(update.effective_user)

    user = get_user(uid)

    if user["banned"]:
        await message.reply_text(tr(uid, "banned"))
        return

    if (
        get_setting("maintenance") == "on"
        and not is_admin(uid)
    ):
        await message.reply_text(
            "🛠 Bot is under maintenance. Please try later."
        )
        return

    if uid in broadcast_waiting and is_admin(uid):
        broadcast_waiting.discard(uid)
        con = db()
        users = con.execute(
            "SELECT uid FROM users WHERE banned=0"
        ).fetchall()
        con.close()

        sent = 0
        for row in users:
            try:
                await context.bot.send_message(row["uid"], text)
                sent += 1
                await asyncio.sleep(0.05)
            except Exception:
                pass

        await message.reply_text(
            f"📢 Broadcast complete: {sent}/{len(users)}"
        )
        return

    if uid in redeem_waiting:
        redeem_waiting.discard(uid)
        code = text.upper()
        con = db()

        row = con.execute(
            "SELECT * FROM redeem WHERE code=?", (code,)
        ).fetchone()

        if not row or row["used"] >= row["uses"]:
            con.close()
            await message.reply_text("❌ Invalid or expired code.")
            return

        already = con.execute(
            "SELECT 1 FROM redeemed WHERE uid=? AND code=?",
            (uid, code)
        ).fetchone()

        if already:
            con.close()
            await message.reply_text("You already used this code.")
            return

        con.execute(
            "UPDATE redeem SET used=used+1 WHERE code=? AND used<?",
            (code, row["uses"])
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

        await message.reply_text(
            f"✅ Redeem successful! +{row['points']} points."
        )
        return

    if uid in ticket_waiting:
        ticket_waiting.discard(uid)
        con = db()
        cur = con.execute(
            "INSERT INTO tickets(uid,message,created) VALUES(?,?,?)",
            (uid, text, datetime.now().isoformat())
        )
        ticket_id = cur.lastrowid
        con.commit()
        con.close()

        await message.reply_text(
            f"✅ Ticket #{ticket_id} submitted.",
            reply_markup=main_keyboard(uid)
        )
        try:
            await context.bot.send_message(
                ADMIN_ID,
                f"🎫 TICKET #{ticket_id}\n"
                f"User: {uid}\n{text}\n"
                f"Reply: /reply {uid} YOUR_MESSAGE"
            )
        except Exception:
            pass
        return

    if text == tr(uid, "settings"):
        await message.reply_text(
            tr(uid, "language"),
            reply_markup=language_keyboard()
        )
        return

    if text == tr(uid, "account"):
        u = get_user(uid)
        await message.reply_text(
            f"👤 MY ACCOUNT\n\n"
            f"Name: {u['name']}\n"
            f"ID: {uid}\n"
            f"Points: {u['points']}\n"
            f"Language: {LANGUAGES.get(u['language'], 'English')}",
            reply_markup=main_keyboard(uid)
        )
        return

    if text == tr(uid, "referral"):
        me = await context.bot.get_me()
        link = f"https://t.me/{me.username}?start=ref_{uid}"
        await message.reply_text(
            f"🎁 YOUR REFERRAL LINK\n{link}\n"
            f"Reward: {get_setting('referral')} points"
        )
        return

    if text == tr(uid, "redeem"):
        redeem_waiting.add(uid)
        await message.reply_text(tr(uid, "redeem_prompt"))
        return

    if text == tr(uid, "ticket"):
        ticket_waiting.add(uid)
        await message.reply_text(tr(uid, "ticket_prompt"))
        return

    if text == tr(uid, "daily"):
        con = db()
        row = con.execute(
            "SELECT last_daily FROM users WHERE uid=?", (uid,)
        ).fetchone()
        today = date.today().isoformat()

        if row["last_daily"] == today:
            con.close()
            await message.reply_text(
                "You have already claimed today's bonus."
            )
            return

        reward = int(get_setting("daily") or 3)
        cur = con.execute("""
        UPDATE users SET points=points+?,last_daily=?
        WHERE uid=? AND last_daily!=?
        """, (reward, today, uid, today))

        con.commit()
        con.close()

        if cur.rowcount:
            await message.reply_text(
                f"🎁 Daily bonus: +{reward} points"
            )
        else:
            await message.reply_text("Already claimed.")
        return

    if text == tr(uid, "history"):
        con = db()
        rows = con.execute("""
        SELECT platform,quality,status,created
        FROM downloads WHERE uid=?
        ORDER BY id DESC LIMIT 10
        """, (uid,)).fetchall()
        con.close()

        output = "📜 DOWNLOAD HISTORY\n\n"
        if rows:
            for r in rows:
                output += (
                    f"{r['platform']} | {r['quality']} | "
                    f"{r['status']}\n"
                )
        else:
            output += "No downloads yet."

        await message.reply_text(output)
        return

    if text == tr(uid, "admin"):
        if is_admin(uid):
            await admin(update, context)
        else:
            await message.reply_text("⛔ Admin only.")
        return

    if is_admin(uid) and text.startswith("/"):
        return

    # Platform selection
    selected = None
    for key, label in PLATFORM_LABELS.items():
        if text == label:
            selected = key
            break

    if selected:
        pending[uid] = {
            "stage": "url",
            "platform": selected
        }
        await message.reply_text(tr(uid, "send_url"))
        return

    # URL input
    state = pending.get(uid)
    if state and state.get("stage") == "url":
        parsed = urlparse(text)

        if (
            parsed.scheme not in ("http", "https")
            or not parsed.netloc
        ):
            await message.reply_text(tr(uid, "bad_url"))
            return

        detected = detect_platform(text)
        expected = state["platform"]

        if expected != "other" and detected != expected:
            await message.reply_text(
                "⚠️ The link does not match the selected platform."
            )
            return

        pending[uid] = {
            "stage": "quality",
            "platform": detected,
            "url": text
        }

        await message.reply_text(
            tr(uid, "quality"),
            reply_markup=quality_keyboard()
        )
        return

    await message.reply_text(
        tr(uid, "choose"),
        reply_markup=main_keyboard(uid)
    )


# =====================================================
# CALLBACK HANDLER
# =====================================================

async def callback_handler(update, context):
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id
    data = q.data

    if data.startswith("lang:"):
        code = data.split(":", 1)[1]
        if code not in LANGUAGES:
            return

        con = db()
        con.execute(
            "UPDATE users SET language=? WHERE uid=?",
            (code, uid)
        )
        con.commit()
        con.close()

        await q.message.reply_text(
            "✅ Language saved.",
            reply_markup=main_keyboard(uid)
        )
        return

    if data.startswith("q:"):
        quality = data.split(":", 1)[1]

        if quality == "cancel":
            pending.pop(uid, None)
            await q.message.reply_text(
                tr(uid, "cancelled"),
                reply_markup=main_keyboard(uid)
            )
            return

        if quality != "audio":
            try:
                if int(quality) not in (
                    144, 240, 360, 480, 720,
                    1080, 1440, 2160
                ):
                    return
            except ValueError:
                return

        await process_download(q, context, uid, quality)
        return

    if data.startswith("a:"):
        if not is_admin(uid):
            return

        action = data.split(":", 1)[1]
        con = db()

        if action == "stats":
            users = con.execute(
                "SELECT COUNT(*) n FROM users"
            ).fetchone()["n"]
            downloads = con.execute(
                "SELECT COUNT(*) n FROM downloads WHERE status='SUCCESS'"
            ).fetchone()["n"]
            points = con.execute(
                "SELECT COALESCE(SUM(points),0) n FROM users"
            ).fetchone()["n"]

            await q.message.reply_text(
                f"📊 STATISTICS\nUsers: {users}\n"
                f"Successful downloads: {downloads}\n"
                f"Total points: {points}"
            )

        elif action == "users":
            count = con.execute(
                "SELECT COUNT(*) n FROM users"
            ).fetchone()["n"]
            await q.message.reply_text(
                f"👥 Total users: {count}\n"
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
                "/setreferral 5\n"
                "/setdaily 3"
            )

        elif action == "redeemhelp":
            await q.message.reply_text(
                "/createredeem CODE POINTS USES"
            )

        elif action == "broadcast":
            broadcast_waiting.add(uid)
            await q.message.reply_text(
                "Send the broadcast message now."
            )

        elif action == "force":
            await q.message.reply_text(
                "/setforce @channel\n/setforce off"
            )

        elif action == "downloads":
            rows = con.execute("""
            SELECT platform,COUNT(*) n
            FROM downloads WHERE status='SUCCESS'
            GROUP BY platform
            """).fetchall()

            result = "📈 DOWNLOAD STATISTICS\n\n"
            for r in rows:
                result += f"{r['platform']}: {r['n']}\n"

            await q.message.reply_text(result)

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
                        f"🎫 Ticket #{r['id']}\n"
                        f"User: {r['uid']}\n"
                        f"{r['message']}\n"
                        f"/reply {r['uid']} MESSAGE"
                    )

        elif action == "maintenance":
            current = get_setting("maintenance")
            new_value = "off" if current == "on" else "on"
            set_setting("maintenance", new_value)
            await q.message.reply_text(
                "Maintenance is now " + new_value.upper()
            )

        con.close()


# =====================================================
# COMMANDS
# =====================================================

async def profile_command(update, context):
    uid = update.effective_user.id
    u = get_user(uid)

    if not u:
        await update.message.reply_text("Send /start first.")
        return

    await update.message.reply_text(
        f"👤 ID: {uid}\n"
        f"Name: {u['name']}\n"
        f"Points: {u['points']}",
        reply_markup=main_keyboard(uid)
    )


async def post_init(application):
    await application.bot.set_my_commands([
        ("start", "Start bot"),
        ("admin", "Admin panel"),
        ("profile", "My profile"),
        ("addpoints", "Admin: add points"),
        ("cutpoints", "Admin: cut points"),
        ("setpoints", "Admin: set platform cost"),
        ("setreferral", "Admin: referral reward"),
        ("setdaily", "Admin: daily bonus"),
        ("createredeem", "Admin: create redeem"),
        ("setforce", "Admin: force join"),
        ("broadcast", "Admin: broadcast"),
        ("ban", "Admin: ban user"),
        ("unban", "Admin: unban user"),
        ("reply", "Admin: reply to support"),
        ("maintenance", "Admin: maintenance")
    ])


# =====================================================
# MAIN
# =====================================================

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

    app = (
        Application.builder()
        .token(BOT_TOKEN)
        .post_init(post_init)
        .build()
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin))
    app.add_handler(CommandHandler("profile", profile_command))
    app.add_handler(CommandHandler("addpoints", addpoints))
    app.add_handler(CommandHandler("cutpoints", cutpoints))
    app.add_handler(CommandHandler("setpoints", setpoints))
    app.add_handler(CommandHandler("setreferral", setreferral))
    app.add_handler(CommandHandler("setdaily", setdaily))
    app.add_handler(CommandHandler("createredeem", createredeem))
    app.add_handler(CommandHandler("setforce", setforce))
    app.add_handler(CommandHandler("broadcast", broadcast))
    app.add_handler(CommandHandler("ban", ban))
    app.add_handler(CommandHandler("unban", unban))
    app.add_handler(CommandHandler("reply", reply_user))
    app.add_handler(CommandHandler("maintenance", maintenance))

    app.add_handler(CallbackQueryHandler(callback_handler))
    app.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler)
    )

    print("RAFIM VIDEO DOWNLOADER PRO STARTED")
    app.run_polling()


if __name__ == "__main__":
    main()
