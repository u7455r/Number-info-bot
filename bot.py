
import os
import re
import sqlite3
import asyncio
import logging
import threading
from datetime import datetime, date
from flask import Flask, jsonify
from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup,
    KeyboardButton, ReplyKeyboardMarkup
)
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, ContextTypes, filters
)

# ==========================================
# RAFIM CONTACT FINDER PRO
# ==========================================

BOT_TOKEN = os.getenv("BOT_TOKEN", "9295337157:AAFuxfx32WxFSosD8E6bLi4X3u6kMAWRhoA").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "8298133943"))
ADMIN_USERNAME = "@rafimhossen"
DB_FILE = os.getenv("DB_FILE", "rafim_contact.db")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

web = Flask(__name__)

@web.route("/")
def home():
    return "RAFIM CONTACT FINDER PRO IS RUNNING!"

@web.route("/health")
def health():
    return jsonify({
        "status": "ok",
        "service": "RAFIM CONTACT FINDER PRO",
        "time": datetime.utcnow().isoformat()
    }), 200

# ==========================================
# DATABASE
# ==========================================

def connect():
    con = sqlite3.connect(DB_FILE, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    return con

def init_db():
    con = connect()
    con.executescript("""
    CREATE TABLE IF NOT EXISTS users(
        id INTEGER PRIMARY KEY,
        username TEXT DEFAULT '',
        first_name TEXT DEFAULT '',
        points INTEGER DEFAULT 0,
        vip INTEGER DEFAULT 0,
        banned INTEGER DEFAULT 0,
        joined TEXT,
        referred_by INTEGER DEFAULT 0
    );

    CREATE TABLE IF NOT EXISTS contacts(
        user_id INTEGER PRIMARY KEY,
        phone TEXT NOT NULL,
        consent INTEGER DEFAULT 0,
        updated TEXT
    );

    CREATE TABLE IF NOT EXISTS settings(
        key TEXT PRIMARY KEY,
        value TEXT
    );

    CREATE TABLE IF NOT EXISTS channels(
        username TEXT PRIMARY KEY
    );

    CREATE TABLE IF NOT EXISTS payments(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        amount INTEGER,
        trx TEXT,
        status TEXT DEFAULT 'PENDING',
        created TEXT
    );

    CREATE TABLE IF NOT EXISTS history(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        target TEXT,
        points INTEGER,
        created TEXT
    );

    CREATE TABLE IF NOT EXISTS redeem_codes(
        code TEXT PRIMARY KEY,
        points INTEGER,
        used_by INTEGER DEFAULT 0
    );

    CREATE TABLE IF NOT EXISTS daily_claims(
        user_id INTEGER,
        claim_date TEXT,
        PRIMARY KEY(user_id, claim_date)
    );
    """)

    defaults = {
        "search_cost": "5",
        "vip_cost": "2",
        "daily_bonus": "3",
        "referral_bonus": "5",
        "payment_info": "Contact @rafimhossen for payment instructions.",
        "maintenance": "0"
    }

    for key, value in defaults.items():
        con.execute(
            "INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)",
            (key, value)
        )

    con.commit()
    con.close()

def get_setting(key):
    con = connect()
    row = con.execute(
        "SELECT value FROM settings WHERE key=?", (key,)
    ).fetchone()
    con.close()
    return row["value"] if row else ""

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
    row = con.execute(
        "SELECT * FROM users WHERE id=?", (uid,)
    ).fetchone()
    con.close()
    return row

def register_user(user, ref=0):
    con = connect()
    old = con.execute(
        "SELECT id FROM users WHERE id=?", (user.id,)
    ).fetchone()

    if not old:
        valid_ref = 0
        if ref and ref != user.id:
            exists = con.execute(
                "SELECT id FROM users WHERE id=?", (ref,)
            ).fetchone()
            if exists:
                valid_ref = ref

        con.execute("""
            INSERT INTO users(
                id,username,first_name,joined,referred_by
            ) VALUES(?,?,?,?,?)
        """, (
            user.id, user.username or "",
            user.first_name or "",
            datetime.now().isoformat(), valid_ref
        ))

        if valid_ref:
            con.execute(
                "UPDATE users SET points=points+? WHERE id=?",
                (int(get_setting("referral_bonus")), valid_ref)
            )
    else:
        con.execute("""
            UPDATE users SET username=?,first_name=?
            WHERE id=?
        """, (
            user.username or "",
            user.first_name or "",
            user.id
        ))

    con.commit()
    con.close()

def change_points(uid, amount):
    con = connect()
    cur = con.execute(
        "UPDATE users SET points=points+? WHERE id=? AND points+?>=0",
        (amount, uid, amount)
    )
    con.commit()
    ok = cur.rowcount == 1
    con.close()
    return ok

def is_admin(uid):
    return uid == ADMIN_ID

# ==========================================
# KEYBOARDS
# ==========================================

def main_keyboard():
    return ReplyKeyboardMarkup([
        ["🔎 Find Contact", "📲 Share My Contact"],
        ["👤 My Account", "💎 Buy Points"],
        ["🎁 Daily Bonus", "🤝 Referral"],
        ["🎟 Redeem Code", "📜 History"],
        ["📞 Support", "ℹ️ Help"]
    ], resize_keyboard=True)

# ==========================================
# ACCESS CONTROL
# ==========================================

async def check_access(update):
    uid = update.effective_user.id
    user = get_user(uid)

    if user and user["banned"]:
        await update.effective_message.reply_text(
            "⛔ Your account has been restricted."
        )
        return False

    if get_setting("maintenance") == "1" and not is_admin(uid):
        await update.effective_message.reply_text(
            "🔧 Bot is under maintenance. Please try later."
        )
        return False

    con = connect()
    channels = con.execute(
        "SELECT username FROM channels"
    ).fetchall()
    con.close()

    missing = []

    for row in channels:
        channel = row["username"]
        try:
            member = await update.get_bot().get_chat_member(
                channel, uid
            )
            if member.status not in (
                "member", "administrator", "creator"
            ):
                missing.append(channel)
        except Exception:
            logger.exception("Channel membership check failed")
            missing.append(channel)

    if missing:
        buttons = []
        for ch in missing:
            buttons.append([
                InlineKeyboardButton(
                    "📢 Join " + ch,
                    url="https://t.me/" + ch.lstrip("@")
                )
            ])
        buttons.append([
            InlineKeyboardButton(
                "✅ Check Again", callback_data="check_join"
            )
        ])

        await update.effective_message.reply_text(
            "⚠️ প্রথমে আমাদের প্রয়োজনীয় Channel-গুলোতে Join করুন।",
            reply_markup=InlineKeyboardMarkup(buttons)
        )
        return False

    return True

# ==========================================
# START & ACCOUNT
# ==========================================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    ref = 0

    if context.args:
        value = context.args[0].replace("ref_", "")
        if value.isdigit():
            ref = int(value)

    register_user(user, ref)

    if not await check_access(update):
        return

    u = get_user(user.id)

    await update.message.reply_text(
        "🚀 RAFIM CONTACT FINDER PRO\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"👤 Name: {user.full_name}\n"
        f"🆔 User ID: {user.id}\n"
        f"🔗 Username: @{user.username or 'Not set'}\n"
        f"💎 Points: {u['points']}\n"
        f"⭐ VIP: {'Active' if u['vip'] else 'Inactive'}\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "🔐 Only voluntarily shared contacts can be searched.\n"
        "Welcome!",
        reply_markup=main_keyboard()
    )

async def account(update, context):
    u = get_user(update.effective_user.id)
    if not u:
        return

    await update.message.reply_text(
        "👤 MY ACCOUNT\n\n"
        f"Name: {u['first_name']}\n"
        f"ID: {u['id']}\n"
        f"Username: @{u['username'] or 'Not set'}\n"
        f"Points: {u['points']}\n"
        f"VIP: {'Active ⭐' if u['vip'] else 'Inactive'}\n"
        f"Joined: {u['joined']}"
    )

# ==========================================
# CONTACT CONSENT
# ==========================================

async def share_contact(update, context):
    user = update.effective_user
    contact = update.message.contact

    if not contact or contact.user_id != user.id:
        await update.message.reply_text(
            "❌ Please share your own Telegram contact."
        )
        return

    con = connect()
    con.execute("""
        INSERT OR REPLACE INTO contacts(
            user_id,phone,consent,updated
        ) VALUES(?,?,0,?)
    """, (
        user.id, contact.phone_number,
        datetime.now().isoformat()
    ))
    con.commit()
    con.close()

    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton(
            "✅ I CONSENT", callback_data="consent_yes"
        )],
        [InlineKeyboardButton(
            "❌ Keep Private", callback_data="consent_no"
        )]
    ])

    await update.message.reply_text(
        "🔐 Do you agree to let other bot users find your "
        "phone number using your Telegram ID or username?\n\n"
        "You can revoke permission anytime with /private.",
        reply_markup=keyboard
    )

async def private_contact(update, context):
    con = connect()
    con.execute(
        "DELETE FROM contacts WHERE user_id=?",
        (update.effective_user.id,)
    )
    con.commit()
    con.close()

    await update.message.reply_text(
        "🔒 Your contact has been removed from the searchable directory."
    )

async def find_contact(update, context):
    if not await check_access(update):
        return

    if not context.args:
        await update.message.reply_text(
            "Usage:\n/find USER_ID\n/find @username"
        )
        return

    target = context.args[0].strip()
    con = connect()

    if target.startswith("@"):
        username = target[1:].lower()
        row = con.execute(
            "SELECT id FROM users WHERE lower(username)=?",
            (username,)
        ).fetchone()
        target_id = row["id"] if row else None
    elif target.isdigit():
        target_id = int(target)
    else:
        target_id = None

    if not target_id:
        con.close()
        await update.message.reply_text(
            "❌ User not found in this bot."
        )
        return

    contact = con.execute("""
        SELECT phone FROM contacts
        WHERE user_id=? AND consent=1
    """, (target_id,)).fetchone()

    con.close()

    if not contact:
        await update.message.reply_text(
            "❌ This user has not made a phone number searchable."
        )
        return

    u = get_user(update.effective_user.id)

    if target_id == update.effective_user.id:
        await update.message.reply_text(
            "This is your own contact."
        )
        return

    cost = int(get_setting(
        "vip_cost" if u["vip"] else "search_cost"
    ))

    if not change_points(u["id"], -cost):
        await update.message.reply_text(
            f"💎 Insufficient points.\nRequired: {cost}"
        )
        return

    con = connect()
    con.execute("""
        INSERT INTO history(user_id,target,points,created)
        VALUES(?,?,?,?)
    """, (
        u["id"], str(target_id), cost,
        datetime.now().isoformat()
    ))
    con.commit()
    con.close()

    await update.message.reply_text(
        "✅ CONSENTED CONTACT FOUND\n\n"
        f"🆔 User ID: {target_id}\n"
        f"📱 Shared phone: {contact['phone']}\n"
        f"💎 Points used: {cost}"
    )

# ==========================================
# DAILY BONUS & REFERRAL
# ==========================================

async def daily(update, context):
    uid = update.effective_user.id
    today = date.today().isoformat()
    amount = int(get_setting("daily_bonus"))

    con = connect()
    try:
        con.execute(
            "INSERT INTO daily_claims(user_id,claim_date) VALUES(?,?)",
            (uid, today)
        )
        con.execute(
            "UPDATE users SET points=points+? WHERE id=?",
            (amount, uid)
        )
        con.commit()
        message = f"🎁 Daily Bonus: +{amount} points!"
    except sqlite3.IntegrityError:
        message = "⏳ Today's bonus has already been claimed."
    finally:
        con.close()

    await update.message.reply_text(message)

async def referral(update, context):
    bot = await context.bot.get_me()
    link = f"https://t.me/{bot.username}?start=ref_{update.effective_user.id}"

    await update.message.reply_text(
        "🤝 INVITE FRIENDS\n\n"
        f"Your link:\n{link}\n\n"
        f"Reward: {get_setting('referral_bonus')} points per new user."
    )

# ==========================================
# REDEEM
# ==========================================

async def redeem(update, context):
    if not context.args:
        await update.message.reply_text(
            "Usage: /redeem CODE"
        )
        return

    uid = update.effective_user.id
    code = context.args[0].upper()

    con = connect()
    row = con.execute(
        "SELECT * FROM redeem_codes WHERE code=?",
        (code,)
    ).fetchone()

    if not row or row["used_by"]:
        con.close()
        await update.message.reply_text(
            "❌ Invalid or already used code."
        )
        return

    con.execute(
        "UPDATE redeem_codes SET used_by=? WHERE code=? AND used_by=0",
        (uid, code)
    )
    con.execute(
        "UPDATE users SET points=points+? WHERE id=?",
        (row["points"], uid)
    )
    con.commit()
    con.close()

    await update.message.reply_text(
        f"🎉 Code redeemed! +{row['points']} points."
    )

# ==========================================
# PAYMENTS
# ==========================================

async def buy(update, context):
    await update.message.reply_text(
        "💎 BUY POINTS\n\n"
        + get_setting("payment_info")
        + "\n\nAfter payment send:\n"
        "/paid AMOUNT TRANSACTION_ID"
    )

async def paid(update, context):
    if len(context.args) != 2:
        await update.message.reply_text(
            "Usage: /paid AMOUNT TRANSACTION_ID"
        )
        return

    try:
        amount = int(context.args[0])
        trx = context.args[1].strip()
        if amount <= 0 or len(trx) > 100:
            raise ValueError
    except ValueError:
        await update.message.reply_text(
            "❌ Invalid payment information."
        )
        return

    con = connect()
    cur = con.execute("""
        INSERT INTO payments(user_id,amount,trx,created)
        VALUES(?,?,?,?)
    """, (
        update.effective_user.id, amount,
        trx, datetime.now().isoformat()
    ))
    pid = cur.lastrowid
    con.commit()
    con.close()

    await update.message.reply_text(
        f"⏳ Payment submitted.\nRequest ID: {pid}"
    )

    await context.bot.send_message(
        ADMIN_ID,
        f"💳 PAYMENT REQUEST #{pid}\n"
        f"User: {update.effective_user.id}\n"
        f"Amount: {amount}\n"
        f"Transaction: {trx}\n\n"
        f"Approve: /approve {pid} POINTS\n"
        f"Reject: /reject {pid}"
    )

async def history(update, context):
    con = connect()
    rows = con.execute("""
        SELECT * FROM history
        WHERE user_id=? ORDER BY id DESC LIMIT 15
    """, (update.effective_user.id,)).fetchall()
    con.close()

    if not rows:
        await update.message.reply_text("📜 No search history.")
        return

    result = "📜 SEARCH HISTORY\n\n"
    for r in rows:
        result += (
            f"Target: {r['target']}\n"
            f"Cost: {r['points']} points\n"
            f"Date: {r['created']}\n\n"
        )

    await update.message.reply_text(result)

# ==========================================
# ADMIN PANEL
# ==========================================

async def panel(update, context):
    if not is_admin(update.effective_user.id):
        return

    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("📊 Statistics", callback_data="stats")],
        [InlineKeyboardButton("⚙️ Settings", callback_data="settings")],
        [InlineKeyboardButton("📢 Channels", callback_data="channels")],
        [InlineKeyboardButton("💳 Payment", callback_data="payment")],
        [InlineKeyboardButton("👥 Users", callback_data="users")],
        [InlineKeyboardButton("🔧 Maintenance", callback_data="maintenance")]
    ])

    await update.message.reply_text(
        "👑 RAFIM ADMIN PANEL\n\n"
        "POINTS:\n/addpoints ID AMOUNT\n/cutpoints ID AMOUNT\n"
        "SETTINGS:\n/setcost NUMBER\n/setvipcost NUMBER\n"
        "/setbonus NUMBER\n/setreferral NUMBER\n"
        "VIP:\n/grantvip ID\n/removevip ID\n"
        "USER:\n/ban ID\n/unban ID\n"
        "CHANNEL:\n/addchannel @channel\n/delchannel @channel\n"
        "PAYMENT:\n/setpayment TEXT\n/approve ID POINTS\n/reject ID\n"
        "REDEEM:\n/newcode CODE POINTS\n"
        "OTHER:\n/broadcast MESSAGE\n/maintenance on/off",
        reply_markup=keyboard
    )

async def admin_command(update, context):
    if not is_admin(update.effective_user.id):
        return

    cmd = update.message.text.split()[0].lower()
    args = context.args

    try:
        if cmd in ("/addpoints", "/cutpoints"):
            if len(args) != 2:
                raise ValueError
            uid, amount = int(args[0]), int(args[1])
            if amount <= 0 or not get_user(uid):
                raise ValueError
            ok = change_points(
                uid, amount if cmd == "/addpoints" else -amount
            )
            if not ok:
                raise ValueError
            await update.message.reply_text("✅ Points updated.")

        elif cmd in (
            "/setcost", "/setvipcost", "/setbonus", "/setreferral"
        ):
            if len(args) != 1 or int(args[0]) < 0:
                raise ValueError
            key = {
                "/setcost": "search_cost",
                "/setvipcost": "vip_cost",
                "/setbonus": "daily_bonus",
                "/setreferral": "referral_bonus"
            }[cmd]
            set_setting(key, args[0])
            await update.message.reply_text("✅ Setting updated.")

        elif cmd == "/setpayment":
            value = update.message.text.partition(" ")[2].strip()
            if not value:
                raise ValueError
            set_setting("payment_info", value)
            await update.message.reply_text("✅ Payment info updated.")

        elif cmd in ("/addchannel", "/delchannel"):
            if len(args) != 1:
                raise ValueError
            ch = args[0]
            if not re.fullmatch(r"@[A-Za-z0-9_]{5,}", ch):
                raise ValueError
            con = connect()
            if cmd == "/addchannel":
                con.execute(
                    "INSERT OR IGNORE INTO channels VALUES(?)", (ch,)
                )
            else:
                con.execute(
                    "DELETE FROM channels WHERE username=?", (ch,)
                )
            con.commit()
            con.close()
            await update.message.reply_text("✅ Channel list updated.")

        elif cmd in ("/grantvip", "/removevip", "/ban", "/unban"):
            if len(args) != 1:
                raise ValueError
            uid = int(args[0])
            field, value = {
                "/grantvip": ("vip", 1),
                "/removevip": ("vip", 0),
                "/ban": ("banned", 1),
                "/unban": ("banned", 0)
            }[cmd]
            con = connect()
            cur = con.execute(
                f"UPDATE users SET {field}=? WHERE id=?",
                (value, uid)
            )
            con.commit()
            con.close()
            if cur.rowcount == 0:
                await update.message.reply_text("User not found.")
            else:
                await update.message.reply_text("✅ User updated.")

        elif cmd == "/newcode":
            if len(args) != 2 or int(args[1]) <= 0:
                raise ValueError
            con = connect()
            con.execute(
                "INSERT INTO redeem_codes(code,points) VALUES(?,?)",
                (args[0].upper(), int(args[1]))
            )
            con.commit()
            con.close()
            await update.message.reply_text("🎟 Code created.")

        elif cmd == "/approve":
            if len(args) != 2:
                raise ValueError
            pid, points = int(args[0]), int(args[1])
            if points <= 0:
                raise ValueError

            con = connect()
            payment = con.execute(
                "SELECT * FROM payments WHERE id=? AND status='PENDING'",
                (pid,)
            ).fetchone()

            if not payment:
                con.close()
                await update.message.reply_text(
                    "Payment not found or already processed."
                )
                return

            con.execute(
                "UPDATE payments SET status='APPROVED' WHERE id=?",
                (pid,)
            )
            con.execute(
                "UPDATE users SET points=points+? WHERE id=?",
                (points, payment["user_id"])
            )
            con.commit()
            con.close()

            await context.bot.send_message(
                payment["user_id"],
                f"✅ Payment approved! +{points} points."
            )
            await update.message.reply_text("✅ Payment approved.")

        elif cmd == "/reject":
            if len(args) != 1:
                raise ValueError
            pid = int(args[0])
            con = connect()
            payment = con.execute(
                "SELECT * FROM payments WHERE id=? AND status='PENDING'",
                (pid,)
            ).fetchone()

            if not payment:
                con.close()
                await update.message.reply_text("Payment not found.")
                return

            con.execute(
                "UPDATE payments SET status='REJECTED' WHERE id=?",
                (pid,)
            )
            con.commit()
            con.close()

            await context.bot.send_message(
                payment["user_id"],
                "❌ Your payment request was rejected."
            )
            await update.message.reply_text("Payment rejected.")

        elif cmd == "/broadcast":
            message = update.message.text.partition(" ")[2].strip()
            if not message:
                raise ValueError

            con = connect()
            users = con.execute(
                "SELECT id FROM users WHERE banned=0"
            ).fetchall()
            con.close()

            sent = failed = 0
            for user in users:
                try:
                    await context.bot.send_message(
                        user["id"], message
                    )
                    sent += 1
                except Exception:
                    failed += 1

            await update.message.reply_text(
                f"📢 Broadcast complete.\nSent: {sent}\nFailed: {failed}"
            )

        elif cmd == "/maintenance":
            if len(args) != 1 or args[0] not in ("on", "off"):
                raise ValueError
            set_setting(
                "maintenance", "1" if args[0] == "on" else "0"
            )
            await update.message.reply_text("✅ Maintenance updated.")

    except (ValueError, sqlite3.IntegrityError):
        await update.message.reply_text(
            "❌ Invalid format or duplicate code. Check /panel."
        )
    except Exception:
        logger.exception("Admin command failed")
        await update.message.reply_text("❌ Operation failed. Check logs.")

# ==========================================
# CALLBACKS
# ==========================================

async def callbacks(update, context):
    query = update.callback_query
    await query.answer()
    data = query.data
    uid = query.from_user.id

    if data == "check_join":
        await query.edit_message_text(
            "✅ Now send /start again to check membership."
        )
        return

    if data in ("consent_yes", "consent_no"):
        con = connect()

        if data == "consent_yes":
            con.execute(
                "UPDATE contacts SET consent=1 WHERE user_id=?",
                (uid,)
            )
            message = (
                "✅ Your contact is now searchable by bot users. "
                "Use /private anytime to revoke permission."
            )
        else:
            con.execute(
                "DELETE FROM contacts WHERE user_id=?", (uid,)
            )
            message = "🔒 Your contact remains private."

        con.commit()
        con.close()
        await query.edit_message_text(message)
        return

    if not is_admin(uid):
        return

    if data == "stats":
        con = connect()
        users = con.execute(
            "SELECT COUNT(*) n FROM users"
        ).fetchone()["n"]
        vip = con.execute(
            "SELECT COUNT(*) n FROM users WHERE vip=1"
        ).fetchone()["n"]
        points = con.execute(
            "SELECT COALESCE(SUM(points),0) n FROM users"
        ).fetchone()["n"]
        searches = con.execute(
            "SELECT COUNT(*) n FROM history"
        ).fetchone()["n"]
        con.close()

        await query.edit_message_text(
            f"📊 STATISTICS\n\nUsers: {users}\nVIP: {vip}\n"
            f"Points: {points}\nSearches: {searches}"
        )

    elif data == "settings":
        await query.edit_message_text(
            f"Search Cost: {get_setting('search_cost')}\n"
            f"VIP Cost: {get_setting('vip_cost')}\n"
            f"Daily Bonus: {get_setting('daily_bonus')}\n"
            f"Referral Bonus: {get_setting('referral_bonus')}"
        )

    elif data == "channels":
        con = connect()
        rows = con.execute(
            "SELECT username FROM channels"
        ).fetchall()
        con.close()
        names = "\n".join(r["username"] for r in rows) or "None"
        await query.edit_message_text(
            f"📢 Required Channels:\n{names}\n\n"
            "Use /addchannel @channel or /delchannel @channel"
        )

    elif data == "payment":
        await query.edit_message_text(
            "💳 Payment Info:\n" + get_setting("payment_info")
            + "\n\nChange using /setpayment TEXT"
        )

    elif data == "users":
        await query.edit_message_text(
            "👥 User Management\n"
            "/addpoints ID AMOUNT\n/cutpoints ID AMOUNT\n"
            "/grantvip ID\n/removevip ID\n/ban ID\n/unban ID"
        )

    elif data == "maintenance":
        await query.edit_message_text(
            "Maintenance: " + get_setting("maintenance")
            + "\n/maintenance on\n/maintenance off"
        )

# ==========================================
# TEXT MENU
# ==========================================

async def messages(update, context):
    if not await check_access(update):
        return

    text = update.message.text or ""

    if text == "🔎 Find Contact":
        await update.message.reply_text(
            "Search a contact shared with consent:\n"
            "/find USER_ID\n/find @username"
        )

    elif text == "📲 Share My Contact":
        keyboard = ReplyKeyboardMarkup(
            [[KeyboardButton(
                "📱 Share My Phone Number",
                request_contact=True
            )]],
            resize_keyboard=True,
            one_time_keyboard=True
        )
        await update.message.reply_text(
            "Share your own contact using this button.",
            reply_markup=keyboard
        )

    elif text == "👤 My Account":
        await account(update, context)

    elif text == "💎 Buy Points":
        await buy(update, context)

    elif text == "🎁 Daily Bonus":
        await daily(update, context)

    elif text == "🤝 Referral":
        await referral(update, context)

    elif text == "🎟 Redeem Code":
        await update.message.reply_text(
            "Use /redeem YOUR_CODE"
        )

    elif text == "📜 History":
        await history(update, context)

    elif text == "📞 Support":
        await update.message.reply_text(
            "📞 Support: @rafimhossen"
        )

    elif text == "ℹ️ Help":
        await update.message.reply_text(
            "Use this bot to search contacts that their owners "
            "have voluntarily shared. Use /private to remove "
            "your contact from the directory."
        )

# ==========================================
# ERROR HANDLER
# ==========================================

async def error_handler(update, context):
    logger.error(
        "Update error",
        exc_info=context.error
    )

# ==========================================
# START BOT
# ==========================================

def run_web():
    web.run(
        host="0.0.0.0",
        port=int(os.getenv("PORT", "10000")),
        debug=False,
        use_reloader=False
    )

def main():
    if not BOT_TOKEN:
        raise RuntimeError(
            "BOT_TOKEN is missing. Add it in Render Environment."
        )

    init_db()

    threading.Thread(
        target=run_web,
        daemon=True
    ).start()

    # Python 3.12 event-loop compatibility
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    application = (
        Application.builder()
        .token(BOT_TOKEN)
        .build()
    )

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("panel", panel))
    application.add_handler(CommandHandler("find", find_contact))
    application.add_handler(CommandHandler("private", private_contact))
    application.add_handler(CommandHandler("redeem", redeem))
    application.add_handler(CommandHandler("paid", paid))
    application.add_handler(CommandHandler("approve", admin_command))
    application.add_handler(CommandHandler("reject", admin_command))

    admin_commands = [
        "addpoints", "cutpoints", "setcost",
        "setvipcost", "setbonus", "setreferral",
        "setpayment", "addchannel", "delchannel",
        "grantvip", "removevip", "ban", "unban",
        "newcode", "broadcast", "maintenance"
    ]

    for command in admin_commands:
        application.add_handler(
            CommandHandler(command, admin_command)
        )

    application.add_handler(
        CallbackQueryHandler(callbacks)
    )

    application.add_handler(
        MessageHandler(filters.CONTACT, share_contact)
    )

    application.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            messages
        )
    )

    application.add_error_handler(error_handler)

    logger.info("RAFIM CONTACT FINDER PRO starting...")

    try:
        application.run_polling(
            drop_pending_updates=True,
            close_loop=False
        )
    finally:
        loop.close()

if __name__ == "__main__":
    main()
