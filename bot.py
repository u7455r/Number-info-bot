
import os
import re
import uuid
import sqlite3
import asyncio
import tempfile
import subprocess
import threading
from pathlib import Path
from datetime import datetime

from flask import Flask
from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup
)
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, ContextTypes, filters
)

# ==========================================
# RAFIM VIDEO DOWNLOADER PRO
# ==========================================

BOT_TOKEN = os.getenv("BOT_TOKEN", "9295337157:AAHuUnTh9UNjmXyQuRiiV2R_iH09BVLhqqg").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "8298133943"))
DB_FILE = os.getenv("DB_FILE", "rafim_video.db")

FREE_JOIN_CHANNEL = ""
MAX_FILE_MB = 2000

if not BOT_TOKEN or not ADMIN_ID:
    raise RuntimeError("BOT_TOKEN and ADMIN_ID must be set!")

app_web = Flask(__name__)

@app_web.route("/")
def home():
    return "RAFIM VIDEO DOWNLOADER PRO is running!"

@app_web.route("/health")
def health():
    return "OK", 200


# ==========================================
# DATABASE
# ==========================================

def db():
    con = sqlite3.connect(DB_FILE, timeout=30)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    con = db()
    cur = con.cursor()

    cur.execute("""
    CREATE TABLE IF NOT EXISTS users(
        user_id INTEGER PRIMARY KEY,
        name TEXT,
        username TEXT,
        points INTEGER DEFAULT 10,
        joined TEXT,
        referred_by INTEGER DEFAULT 0,
        banned INTEGER DEFAULT 0
    )""")

    cur.execute("""
    CREATE TABLE IF NOT EXISTS downloads(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        platform TEXT,
        url TEXT,
        quality TEXT,
        points INTEGER,
        status TEXT,
        created TEXT
    )""")

    cur.execute("""
    CREATE TABLE IF NOT EXISTS settings(
        key TEXT PRIMARY KEY,
        value TEXT
    )""")

    cur.execute("""
    CREATE TABLE IF NOT EXISTS redeem_codes(
        code TEXT PRIMARY KEY,
        points INTEGER,
        uses INTEGER,
        used INTEGER DEFAULT 0
    )""")

    cur.execute("""
    CREATE TABLE IF NOT EXISTS redemptions(
        user_id INTEGER,
        code TEXT,
        UNIQUE(user_id, code)
    )""")

    cur.execute("""
    CREATE TABLE IF NOT EXISTS referrals(
        user_id INTEGER PRIMARY KEY,
        referrer INTEGER
    )""")

    cur.execute("""
    CREATE TABLE IF NOT EXISTS tickets(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        message TEXT,
        status TEXT DEFAULT 'OPEN',
        created TEXT
    )""")

    defaults = {
        "facebook": "5",
        "youtube": "10",
        "instagram": "5",
        "tiktok": "5",
        "pinterest": "3",
        "twitter": "5",
        "reddit": "5",
        "other": "5",
        "referral_reward": "5",
        "daily_bonus": "3",
        "force_channel": "",
        "default_message": "আপনার ভিডিও লিংক পাঠান।"
    }

    for key, value in defaults.items():
        cur.execute(
            "INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)",
            (key, value)
        )

    con.commit()
    con.close()


def setting(key):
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
        "SELECT * FROM users WHERE user_id=?", (uid,)
    ).fetchone()
    con.close()
    return row


def change_points(uid, amount):
    con = db()
    con.execute("""
        UPDATE users SET points=MAX(0,points+?)
        WHERE user_id=?
    """, (amount, uid))
    con.commit()
    con.close()


def register_user(user, referrer=0):
    con = db()
    cur = con.cursor()

    old = cur.execute(
        "SELECT user_id FROM users WHERE user_id=?",
        (user.id,)
    ).fetchone()

    if old:
        cur.execute(
            "UPDATE users SET name=?,username=? WHERE user_id=?",
            (user.first_name or "", user.username or "", user.id)
        )
        con.commit()
        con.close()
        return False

    cur.execute("""
        INSERT INTO users(user_id,name,username,points,joined,referred_by)
        VALUES(?,?,?,?,?,?)
    """, (
        user.id,
        user.first_name or "",
        user.username or "",
        10,
        datetime.now().isoformat(),
        referrer
    ))

    if referrer and referrer != user.id:
        ref = cur.execute(
            "SELECT user_id FROM users WHERE user_id=?",
            (referrer,)
        ).fetchone()

        if ref:
            reward = int(setting("referral_reward") or 5)
            cur.execute(
                "UPDATE users SET points=points+? WHERE user_id=?",
                (reward, referrer)
            )
            cur.execute(
                "INSERT OR IGNORE INTO referrals(user_id,referrer) VALUES(?,?)",
                (user.id, referrer)
            )

    con.commit()
    con.close()
    return True


# ==========================================
# USER INTERFACE
# ==========================================

PLATFORMS = {
    "facebook": ("📘 Facebook", "facebook"),
    "youtube": ("▶️ YouTube", "youtube"),
    "instagram": ("📸 Instagram", "instagram"),
    "tiktok": ("🎵 TikTok", "tiktok"),
    "pinterest": ("📌 Pinterest", "pinterest"),
    "twitter": ("𝕏 Twitter / X", "twitter"),
    "reddit": ("🟠 Reddit", "reddit"),
    "other": ("🌐 Other Platforms", "other")
}

def main_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📘 Facebook", callback_data="platform:facebook"),
            InlineKeyboardButton("▶️ YouTube", callback_data="platform:youtube")
        ],
        [
            InlineKeyboardButton("📸 Instagram", callback_data="platform:instagram"),
            InlineKeyboardButton("🎵 TikTok", callback_data="platform:tiktok")
        ],
        [
            InlineKeyboardButton("📌 Pinterest", callback_data="platform:pinterest"),
            InlineKeyboardButton("𝕏 Twitter", callback_data="platform:twitter")
        ],
        [
            InlineKeyboardButton("🟠 Reddit", callback_data="platform:reddit"),
            InlineKeyboardButton("🌐 Other", callback_data="platform:other")
        ],
        [
            InlineKeyboardButton("👤 My Account", callback_data="account"),
            InlineKeyboardButton("🎁 Referral", callback_data="referral")
        ],
        [
            InlineKeyboardButton("🎟 Redeem Code", callback_data="redeem"),
            InlineKeyboardButton("📜 History", callback_data="history")
        ],
        [
            InlineKeyboardButton("🎫 Support Ticket", callback_data="ticket"),
            InlineKeyboardButton("ℹ️ Help", callback_data="help")
        ]
    ])


def admin_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📊 Statistics", callback_data="admin:stats"),
            InlineKeyboardButton("👥 Users", callback_data="admin:users")
        ],
        [
            InlineKeyboardButton("➕ Add Points", callback_data="admin:addhelp"),
            InlineKeyboardButton("➖ Cut Points", callback_data="admin:cuthelp")
        ],
        [
            InlineKeyboardButton("💰 Point Settings", callback_data="admin:pointshelp"),
            InlineKeyboardButton("🎟 Create Redeem", callback_data="admin:redeemhelp")
        ],
        [
            InlineKeyboardButton("📢 Broadcast", callback_data="admin:broadcasthelp"),
            InlineKeyboardButton("🔒 Force Join", callback_data="admin:forcehelp")
        ],
        [
            InlineKeyboardButton("📝 Default Message", callback_data="admin:messagehelp"),
            InlineKeyboardButton("🎫 Tickets", callback_data="admin:tickets")
        ],
        [
            InlineKeyboardButton("📈 Download Stats", callback_data="admin:downloads"),
            InlineKeyboardButton("🔧 Maintenance Info", callback_data="admin:info")
        ]
    ])


# ==========================================
# FORCE JOIN
# ==========================================

async def joined(update, context):
    channel = setting("force_channel")
    if not channel:
        return True

    try:
        member = await context.bot.get_chat_member(
            chat_id=channel,
            user_id=update.effective_user.id
        )
        return member.status in ("member", "administrator", "creator")
    except Exception:
        return False


async def join_message(update, context):
    channel = setting("force_channel")
    if channel:
        await update.effective_message.reply_text(
            "⚠️ আগে আমাদের চ্যানেলে Join করুন।\n\n"
            f"Channel: {channel}\n\n"
            "Join করার পর /start দিন।"
        )


# ==========================================
# START / PROFILE
# ==========================================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    referrer = 0

    if context.args:
        try:
            referrer = int(context.args[0].replace("ref_", ""))
        except Exception:
            referrer = 0

    new_user = register_user(user, referrer)

    if new_user:
        try:
            await context.bot.send_message(
                ADMIN_ID,
                "🆕 নতুন ইউজার!\n\n"
                f"👤 নাম: {user.first_name}\n"
                f"🆔 ID: {user.id}\n"
                f"🔗 Username: @{user.username or 'নেই'}\n"
                f"🌐 Language: {user.language_code or 'Unknown'}"
            )
        except Exception:
            pass

    if not await joined(update, context):
        await join_message(update, context)
        return

    await update.message.reply_text(
        "🚀 RAFIM VIDEO DOWNLOADER PRO\n\n"
        "আপনার পছন্দের প্ল্যাটফর্ম নির্বাচন করুন।\n"
        "ভিডিও লিংক পাঠিয়ে উপলভ্য কোয়ালিটি বেছে নিন।",
        reply_markup=main_keyboard()
    )


async def profile(update, context):
    u = get_user(update.effective_user.id)
    if not u:
        return

    await update.message.reply_text(
        f"👤 ACCOUNT PROFILE\n\n"
        f"🆔 ID: {u['user_id']}\n"
        f"👤 Name: {u['name']}\n"
        f"💰 Points: {u['points']}\n"
        f"📅 Joined: {u['joined'][:10]}"
    )


# ==========================================
# DOWNLOAD SYSTEM
# ==========================================

waiting_platform = {}
waiting_url = {}
pending_download = {}
broadcast_waiting = set()
redeem_waiting = set()
ticket_waiting = set()


def quality_formats():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("360p", callback_data="quality:360"),
            InlineKeyboardButton("480p", callback_data="quality:480")
        ],
        [
            InlineKeyboardButton("720p HD", callback_data="quality:720"),
            InlineKeyboardButton("1080p", callback_data="quality:1080")
        ],
        [
            InlineKeyboardButton("🎵 Best Audio", callback_data="quality:audio")
        ],
        [
            InlineKeyboardButton("❌ Cancel", callback_data="cancel")
        ]
    ])


async def download_video(url, quality):
    with tempfile.TemporaryDirectory() as folder:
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
            "--max-filesize", f"{MAX_FILE_MB}M",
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
            stdout, stderr = await asyncio.wait_for(
                proc.communicate(), timeout=240
            )

            if proc.returncode != 0:
                return None, "ভিডিও ডাউনলোড করা যায়নি। লিংকটি পরীক্ষা করুন।"

            files = [
                p for p in Path(folder).glob("*")
                if p.is_file() and p.suffix not in (".part", ".ytdl")
            ]

            if not files:
                return None, "ডাউনলোড ফাইল পাওয়া যায়নি।"

            file_path = files[0]

            if file_path.stat().st_size > MAX_FILE_MB * 1024 * 1024:
                return None, "ফাইলটি Telegram পাঠানোর সীমার চেয়ে বড়।"

            # File must be copied before temporary folder is removed.
            import shutil
            persistent = Path(tempfile.gettempdir()) / (
                "rafim_" + uuid.uuid4().hex + file_path.suffix
            )
            shutil.copy2(file_path, persistent)
            return str(persistent), None

        except asyncio.TimeoutError:
            return None, "ডাউনলোডের সময় শেষ হয়েছে। আবার চেষ্টা করুন।"
        except Exception:
            return None, "ডাউনলোডে সমস্যা হয়েছে।"


def log_download(uid, platform, url, quality, points, status):
    con = db()
    con.execute("""
        INSERT INTO downloads(user_id,platform,url,quality,points,status,created)
        VALUES(?,?,?,?,?,?,?)
    """, (
        uid, platform, url, quality, points, status,
        datetime.now().isoformat()
    ))
    con.commit()
    con.close()


async def process_download(query, context, uid, quality):
    data = pending_download.get(uid)
    if not data:
        await query.edit_message_text("❌ লিংক পাওয়া যায়নি। আবার শুরু করুন।")
        return

    platform = data["platform"]
    url = data["url"]
    cost = int(setting(platform) or 5)

    u = get_user(uid)
    if not u or u["banned"]:
        await query.edit_message_text("⛔ আপনার অ্যাকাউন্ট বন্ধ করা হয়েছে।")
        return

    if u["points"] < cost:
        await query.edit_message_text(
            f"❌ পর্যাপ্ত পয়েন্ট নেই।\n"
            f"প্রয়োজন: {cost}\n"
            f"আপনার পয়েন্ট: {u['points']}"
        )
        return

    await query.edit_message_text(
        "⏳ আপনার ভিডিও প্রসেস করা হচ্ছে...\n"
        "দয়া করে অপেক্ষা করুন।"
    )

    path, error = await download_video(url, quality)

    if error:
        log_download(uid, platform, url, quality, cost, "FAILED")
        await query.edit_message_text("❌ " + error)
        return

    try:
        file = open(path, "rb")
        caption = (
            "✅ Download Successful!\n\n"
            f"🌐 Platform: {platform.title()}\n"
            f"🎞 Quality: {quality}\n"
            f"💰 Points Used: {cost}"
        )

        if quality == "audio":
            await context.bot.send_audio(
                chat_id=uid, audio=file, caption=caption
            )
        elif path.lower().endswith(".mp4"):
            await context.bot.send_video(
                chat_id=uid, video=file, caption=caption,
                supports_streaming=True
            )
        else:
            await context.bot.send_document(
                chat_id=uid, document=file, caption=caption
            )

        file.close()

        change_points(uid, -cost)
        log_download(uid, platform, url, quality, cost, "SUCCESS")

        try:
            await context.bot.send_message(
                ADMIN_ID,
                "📥 নতুন সফল ডাউনলোড!\n\n"
                f"👤 User ID: {uid}\n"
                f"🌐 Platform: {platform}\n"
                f"🔗 Link: {url}\n"
                f"🎞 Quality: {quality}\n"
                f"💰 Points: {cost}"
            )
        except Exception:
            pass

        await query.edit_message_text(
            f"✅ ডাউনলোড সম্পন্ন!\n"
            f"💰 ব্যবহৃত পয়েন্ট: {cost}\n"
            f"💎 অবশিষ্ট পয়েন্ট: {get_user(uid)['points']}"
        )

    except Exception as e:
        log_download(uid, platform, url, quality, cost, "FAILED")
        await query.edit_message_text(
            "❌ Telegram-এ ফাইল পাঠানো যায়নি। পয়েন্ট কাটা হয়নি।"
        )
    finally:
        try:
            os.remove(path)
        except Exception:
            pass

    pending_download.pop(uid, None)


# ==========================================
# BUTTON HANDLER
# ==========================================

async def buttons(update: Update, context):
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id
    data = q.data

    if data == "cancel":
        pending_download.pop(uid, None)
        waiting_platform.pop(uid, None)
        await q.edit_message_text("❌ বাতিল করা হয়েছে।")
        return

    if data.startswith("platform:"):
        if not await joined(update, context):
            await q.message.reply_text("⚠️ আগে Force Join সম্পন্ন করুন।")
            return

        platform = data.split(":")[1]
        waiting_platform[uid] = platform
        await q.message.reply_text(
            f"{PLATFORMS[platform][0]}\n\n"
            "এখন আপনার ভিডিওর URL পাঠান।"
        )
        return

    if data.startswith("quality:"):
        quality = data.split(":")[1]
        await process_download(q, context, uid, quality)
        return

    if data == "account":
        u = get_user(uid)
        await q.message.reply_text(
            f"👤 Your Account\n\n"
            f"🆔 ID: {uid}\n"
            f"💰 Points: {u['points']}\n"
            f"📅 Joined: {u['joined'][:10]}"
        )
        return

    if data == "referral":
        me = await context.bot.get_me()
        link = f"https://t.me/{me.username}?start=ref_{uid}"
        await q.message.reply_text(
            "🎁 আপনার Referral Link:\n\n"
            f"{link}\n\n"
            f"প্রতি সফল নতুন রেফারেলে "
            f"{setting('referral_reward')} পয়েন্ট পাবেন।"
        )
        return

    if data == "history":
        con = db()
        rows = con.execute("""
            SELECT platform,quality,status,created FROM downloads
            WHERE user_id=? ORDER BY id DESC LIMIT 10
        """, (uid,)).fetchall()
        con.close()

        if not rows:
            await q.message.reply_text("এখনো কোনো ডাউনলোড নেই।")
            return

        text = "📜 আপনার শেষ ১০টি ডাউনলোড:\n\n"
        for r in rows:
            text += (
                f"🌐 {r['platform']} | {r['quality']}\n"
                f"📌 {r['status']}\n\n"
            )
        await q.message.reply_text(text)
        return

    if data == "redeem":
        redeem_waiting.add(uid)
        await q.message.reply_text("🎟 আপনার Redeem Code পাঠান:")
        return

    if data == "ticket":
        ticket_waiting.add(uid)
        await q.message.reply_text(
            "🎫 আপনার সমস্যা লিখে পাঠান।"
        )
        return

    if data == "help":
        await q.message.reply_text(
            "ℹ️ ব্যবহার পদ্ধতি:\n\n"
            "1. প্ল্যাটফর্ম নির্বাচন করুন।\n"
            "2. ভিডিও লিংক পাঠান।\n"
            "3. কোয়ালিটি নির্বাচন করুন।\n"
            "4. সফল ডাউনলোডের পর পয়েন্ট কাটা হবে।\n\n"
            "শুধু অনুমতিপ্রাপ্ত ভিডিও ব্যবহার করুন।"
        )
        return

    # Admin callbacks
    if data.startswith("admin:"):
        if uid != ADMIN_ID:
            await q.message.reply_text("⛔ Access Denied")
            return

        action = data.split(":")[1]

        if action == "stats":
            con = db()
            users = con.execute(
                "SELECT COUNT(*) n FROM users"
            ).fetchone()["n"]
            downloads = con.execute(
                "SELECT COUNT(*) n FROM downloads WHERE status='SUCCESS'"
            ).fetchone()["n"]
            points = con.execute(
                "SELECT SUM(points) n FROM users"
            ).fetchone()["n"] or 0
            con.close()

            await q.message.reply_text(
                f"📊 BOT STATISTICS\n\n"
                f"👥 Users: {users}\n"
                f"📥 Successful Downloads: {downloads}\n"
                f"💰 Total User Points: {points}"
            )

        elif action == "users":
            con = db()
            count = con.execute(
                "SELECT COUNT(*) n FROM users"
            ).fetchone()["n"]
            con.close()
            await q.message.reply_text(
                f"👥 Total Users: {count}\n\n"
                "User ID দিয়ে পয়েন্ট দিতে:\n"
                "/addpoints USER_ID AMOUNT\n\n"
                "পয়েন্ট কাটতে:\n"
                "/cutpoints USER_ID AMOUNT\n\n"
                "ব্যান:\n/ban USER_ID\nUnban:\n/unban USER_ID"
            )

        elif action == "addhelp":
            await q.message.reply_text(
                "/addpoints USER_ID AMOUNT\n"
                "উদাহরণ: /addpoints 123456789 50"
            )

        elif action == "cuthelp":
            await q.message.reply_text(
                "/cutpoints USER_ID AMOUNT\n"
                "উদাহরণ: /cutpoints 123456789 10"
            )

        elif action == "pointshelp":
            await q.message.reply_text(
                "Platform Point Settings:\n\n"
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
                "/createredeem CODE POINTS USES\n"
                "উদাহরণ:\n"
                "/createredeem RAFIM100 100 50"
            )

        elif action == "broadcasthelp":
            await q.message.reply_text(
                "Broadcast শুরু করতে /broadcast লিখুন।\n"
                "তারপর একটি মেসেজ পাঠান।"
            )

        elif action == "forcehelp":
            await q.message.reply_text(
                "/setforce @yourchannel\n"
                "বন্ধ করতে: /setforce off\n\n"
                "বটকে চ্যানেলের Admin করতে হবে।"
            )

        elif action == "messagehelp":
            await q.message.reply_text(
                "/setmessage আপনার নতুন ডিফল্ট মেসেজ"
            )

        elif action == "downloads":
            con = db()
            rows = con.execute("""
                SELECT platform,COUNT(*) n
                FROM downloads WHERE status='SUCCESS'
                GROUP BY platform
            """).fetchall()
            con.close()

            text = "📈 PLATFORM DOWNLOAD STATS\n\n"
            for r in rows:
                text += f"{r['platform']}: {r['n']}\n"
            await q.message.reply_text(text)

        elif action == "tickets":
            con = db()
            rows = con.execute("""
                SELECT * FROM tickets
                WHERE status='OPEN' ORDER BY id DESC LIMIT 10
            """).fetchall()
            con.close()

            if not rows:
                await q.message.reply_text("কোনো Open Ticket নেই।")
            else:
                for r in rows:
                    await q.message.reply_text(
                        f"🎫 Ticket #{r['id']}\n"
                        f"User: {r['user_id']}\n"
                        f"Message: {r['message']}\n\n"
                        f"Reply: /reply {r['user_id']} আপনার উত্তর"
                    )

        elif action == "info":
            await q.message.reply_text(
                "🔧 Maintenance controls:\n"
                "এই সংস্করণে ডাউনলোড চালু আছে।\n"
                "সার্ভার বন্ধ করতে Render থেকে Service Suspend করুন।"
            )


# ==========================================
# TEXT MESSAGE HANDLER
# ==========================================

async def text_handler(update, context):
    user = update.effective_user
    uid = user.id
    text = update.message.text.strip()

    if uid == ADMIN_ID and uid in broadcast_waiting:
        broadcast_waiting.remove(uid)
        con = db()
        users = con.execute(
            "SELECT user_id FROM users WHERE banned=0"
        ).fetchall()
        con.close()

        success = 0
        for u in users:
            try:
                await context.bot.send_message(
                    u["user_id"], text
                )
                success += 1
            except Exception:
                pass

        await update.message.reply_text(
            f"📢 Broadcast Complete!\n"
            f"Successful: {success}\n"
            f"Total: {len(users)}"
        )
        return

    if uid in redeem_waiting:
        redeem_waiting.remove(uid)
        code = text.upper()

        con = db()
        row = con.execute(
            "SELECT * FROM redeem_codes WHERE code=?", (code,)
        ).fetchone()

        if not row or row["used"] >= row["uses"]:
            con.close()
            await update.message.reply_text(
                "❌ Invalid বা Expired Code"
            )
            return

        already = con.execute(
            "SELECT 1 FROM redemptions WHERE user_id=? AND code=?",
            (uid, code)
        ).fetchone()

        if already:
            con.close()
            await update.message.reply_text(
                "এই কোড আপনি আগেই ব্যবহার করেছেন।"
            )
            return

        con.execute(
            "UPDATE redeem_codes SET used=used+1 WHERE code=?",
            (code,)
        )
        con.execute(
            "UPDATE users SET points=points+? WHERE user_id=?",
            (row["points"], uid)
        )
        con.execute(
            "INSERT INTO redemptions(user_id,code) VALUES(?,?)",
            (uid, code)
        )
        con.commit()
        con.close()

        await update.message.reply_text(
            f"✅ Redeem Successful!\n"
            f"💰 Added Points: {row['points']}"
        )
        return

    if uid in ticket_waiting:
        ticket_waiting.remove(uid)
        con = db()
        cur = con.execute("""
            INSERT INTO tickets(user_id,message,created)
            VALUES(?,?,?)
        """, (uid, text, datetime.now().isoformat()))
        ticket_id = cur.lastrowid
        con.commit()
        con.close()

        await update.message.reply_text(
            f"✅ Ticket #{ticket_id} তৈরি হয়েছে।"
        )

        await context.bot.send_message(
            ADMIN_ID,
            f"🎫 NEW SUPPORT TICKET\n\n"
            f"Ticket: #{ticket_id}\n"
            f"User ID: {uid}\n"
            f"Message: {text}\n\n"
            f"Reply: /reply {uid} আপনার উত্তর"
        )
        return

    if uid in waiting_platform:
        platform = waiting_platform.pop(uid)

        if not re.match(r"^https?://", text, re.I):
            await update.message.reply_text(
                "❌ সঠিক URL পাঠান।"
            )
            return

        waiting_url[uid] = {
            "platform": platform,
            "url": text
        }

        pending_download[uid] = {
            "platform": platform,
            "url": text
        }

        await update.message.reply_text(
            "🎬 ভিডিও লিংক গ্রহণ করা হয়েছে!\n\n"
            "এখন উপলভ্য কোয়ালিটি নির্বাচন করুন:",
            reply_markup=quality_formats()
        )
        return

    await update.message.reply_text(
        "👇 মেনু থেকে একটি অপশন নির্বাচন করুন।",
        reply_markup=main_keyboard()
    )


# ==========================================
# ADMIN COMMANDS
# ==========================================

def admin_only(update):
    return update.effective_user.id == ADMIN_ID


async def admin(update, context):
    if not admin_only(update):
        return
    await update.message.reply_text(
        "👑 RAFIM ADMIN PANEL\n\n"
        "নিচের অপশন নির্বাচন করুন:",
        reply_markup=admin_keyboard()
    )


async def addpoints(update, context):
    if not admin_only(update):
        return
    try:
        uid, amount = map(int, context.args[:2])
        con = db()
        con.execute(
            "UPDATE users SET points=points+? WHERE user_id=?",
            (amount, uid)
        )
        con.commit()
        con.close()
        await update.message.reply_text("✅ Points Added")
        await context.bot.send_message(
            uid, f"🎁 Admin আপনাকে {amount} পয়েন্ট দিয়েছেন।"
        )
    except Exception:
        await update.message.reply_text(
            "ব্যবহার: /addpoints USER_ID AMOUNT"
        )


async def cutpoints(update, context):
    if not admin_only(update):
        return
    try:
        uid, amount = map(int, context.args[:2])
        change_points(uid, -abs(amount))
        await update.message.reply_text("✅ Points Updated")
    except Exception:
        await update.message.reply_text(
            "ব্যবহার: /cutpoints USER_ID AMOUNT"
        )


async def setpoints(update, context):
    if not admin_only(update):
        return
    try:
        platform = context.args[0].lower()
        amount = int(context.args[1])
        if platform not in PLATFORMS or amount < 0:
            raise ValueError()
        set_setting(platform, amount)
        await update.message.reply_text(
            f"✅ {platform} download cost = {amount} points"
        )
    except Exception:
        await update.message.reply_text(
            "ব্যবহার: /setpoints facebook 5"
        )


async def setreferral(update, context):
    if not admin_only(update):
        return
    try:
        amount = int(context.args[0])
        if amount < 0:
            raise ValueError()
        set_setting("referral_reward", amount)
        await update.message.reply_text(
            f"✅ Referral reward: {amount}"
        )
    except Exception:
        await update.message.reply_text(
            "ব্যবহার: /setreferral 5"
        )


async def createredeem(update, context):
    if not admin_only(update):
        return
    try:
        code = context.args[0].upper()
        points = int(context.args[1])
        uses = int(context.args[2])

        if points <= 0 or uses <= 0:
            raise ValueError()

        con = db()
        con.execute("""
            INSERT INTO redeem_codes(code,points,uses)
            VALUES(?,?,?)
        """, (code, points, uses))
        con.commit()
        con.close()

        await update.message.reply_text(
            f"✅ Redeem Created\n"
            f"Code: {code}\n"
            f"Points: {points}\n"
            f"Uses: {uses}"
        )
    except Exception:
        await update.message.reply_text(
            "ব্যবহার: /createredeem CODE POINTS USES"
        )


async def setforce(update, context):
    if not admin_only(update):
        return
    if not context.args:
        await update.message.reply_text(
            "ব্যবহার: /setforce @channel অথবা /setforce off"
        )
        return

    channel = context.args[0]
    if channel.lower() == "off":
        channel = ""

    set_setting("force_channel", channel)
    await update.message.reply_text(
        f"✅ Force Join: {channel or 'OFF'}"
    )


async def setmessage(update, context):
    if not admin_only(update):
        return
    message = " ".join(context.args)
    if not message:
        await update.message.reply_text(
            "ব্যবহার: /setmessage নতুন মেসেজ"
        )
        return
    set_setting("default_message", message)
    await update.message.reply_text("✅ Default Message Updated")


async def broadcast(update, context):
    if not admin_only(update):
        return
    broadcast_waiting.add(update.effective_user.id)
    await update.message.reply_text(
        "📢 Broadcast মেসেজ পাঠান।"
    )


async def ban(update, context):
    if not admin_only(update):
        return
    try:
        uid = int(context.args[0])
        con = db()
        con.execute(
            "UPDATE users SET banned=1 WHERE user_id=?", (uid,)
        )
        con.commit()
        con.close()
        await update.message.reply_text("⛔ User Banned")
    except Exception:
        await update.message.reply_text("ব্যবহার: /ban USER_ID")


async def unban(update, context):
    if not admin_only(update):
        return
    try:
        uid = int(context.args[0])
        con = db()
        con.execute(
            "UPDATE users SET banned=0 WHERE user_id=?", (uid,)
        )
        con.commit()
        con.close()
        await update.message.reply_text("✅ User Unbanned")
    except Exception:
        await update.message.reply_text("ব্যবহার: /unban USER_ID")


async def reply_user(update, context):
    if not admin_only(update):
        return
    try:
        uid = int(context.args[0])
        message = " ".join(context.args[1:])
        await context.bot.send_message(
            uid, "📩 Support Reply:\n\n" + message
        )
        await update.message.reply_text("✅ Reply Sent")
    except Exception:
        await update.message.reply_text(
            "ব্যবহার: /reply USER_ID MESSAGE"
        )


async def daily(update, context):
    uid = update.effective_user.id
    reward = int(setting("daily_bonus") or 3)
    key = "daily_" + str(uid)
    today = datetime.now().strftime("%Y-%m-%d")

    if setting(key) == today:
        await update.message.reply_text(
            "আজকের Daily Bonus নেওয়া হয়েছে।"
        )
        return

    set_setting(key, today)
    change_points(uid, reward)
    await update.message.reply_text(
        f"🎁 Daily Bonus: +{reward} Points"
    )


# ==========================================
# APPLICATION
# ==========================================

async def post_init(application):
    await application.bot.set_my_commands([
        ("start", "Start Bot"),
        ("admin", "Admin Panel"),
        ("profile", "My Account"),
        ("daily", "Daily Bonus"),
        ("help", "Help")
    ])


def main():
    init_db()

    # Flask health server
    port = int(os.environ.get("PORT", 10000))
    threading.Thread(
        target=lambda: app_web.run(
            host="0.0.0.0", port=port, use_reloader=False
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
    application.add_handler(CommandHandler("profile", profile))
    application.add_handler(CommandHandler("daily", daily))

    application.add_handler(CommandHandler("addpoints", addpoints))
    application.add_handler(CommandHandler("cutpoints", cutpoints))
    application.add_handler(CommandHandler("setpoints", setpoints))
    application.add_handler(CommandHandler("setreferral", setreferral))
    application.add_handler(CommandHandler("createredeem", createredeem))
    application.add_handler(CommandHandler("setforce", setforce))
    application.add_handler(CommandHandler("setmessage", setmessage))
    application.add_handler(CommandHandler("broadcast", broadcast))
    application.add_handler(CommandHandler("ban", ban))
    application.add_handler(CommandHandler("unban", unban))
    application.add_handler(CommandHandler("reply", reply_user))

    application.add_handler(CallbackQueryHandler(buttons))
    application.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler)
    )

    print("RAFIM VIDEO DOWNLOADER PRO started!")
    application.run_polling()


if __name__ == "__main__":
    main()
