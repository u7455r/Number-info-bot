
import os
import sqlite3
import logging
import threading
from datetime import datetime, date

from flask import Flask
from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup,
    KeyboardButton, ReplyKeyboardMarkup
)
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, ContextTypes, filters
)

# =====================================
# RAFIM CONTACT FINDER PRO
# =====================================

BOT_TOKEN = os.getenv("BOT_TOKEN", "9295337157:AAFuxfx32WxFSosD8E6bLi4X3u6kMAWRhoA")
ADMIN_ID = int(os.getenv("ADMIN_ID", "8298133943"))
ADMIN_USERNAME = "@rafimhossen"
DB_FILE = "rafim_contact.db"

logging.basicConfig(
    format="%(asctime)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
log = logging.getLogger(__name__)

app = Flask(__name__)

@app.route("/")
def home():
    return "RAFIM CONTACT FINDER PRO is Running!"

@app.route("/health")
def health():
    return {"status": "ok"}

def db():
    con = sqlite3.connect(DB_FILE)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    con = db()
    con.executescript("""
    CREATE TABLE IF NOT EXISTS users(
        id INTEGER PRIMARY KEY,
        username TEXT,
        first_name TEXT,
        points INTEGER DEFAULT 0,
        vip INTEGER DEFAULT 0,
        banned INTEGER DEFAULT 0,
        joined TEXT,
        referred_by INTEGER DEFAULT 0
    );

    CREATE TABLE IF NOT EXISTS contacts(
        user_id INTEGER PRIMARY KEY,
        phone TEXT,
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
    """)

    defaults = {
        "search_cost": "5",
        "vip_cost": "2",
        "daily_bonus": "3",
        "referral_bonus": "5",
        "payment_info": "Contact admin for payment instructions.",
        "maintenance": "0"
    }

    for k, v in defaults.items():
        con.execute(
            "INSERT OR IGNORE INTO settings VALUES(?,?)",
            (k, v)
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
        "INSERT OR REPLACE INTO settings VALUES(?,?)",
        (key, str(value))
    )
    con.commit()
    con.close()

def is_admin(uid):
    return uid == ADMIN_ID

def get_user(uid):
    con = db()
    user = con.execute(
        "SELECT * FROM users WHERE id=?", (uid,)
    ).fetchone()
    con.close()
    return user

def add_points(uid, amount):
    con = db()
    con.execute(
        "UPDATE users SET points=points+? WHERE id=?",
        (amount, uid)
    )
    con.commit()
    con.close()

def deduct_points(uid, amount):
    con = db()
    cur = con.execute(
        "UPDATE users SET points=points-? "
        "WHERE id=? AND points>=?",
        (amount, uid, amount)
    )
    con.commit()
    ok = cur.rowcount > 0
    con.close()
    return ok

def register_user(user, ref=0):
    con = db()
    existing = con.execute(
        "SELECT id FROM users WHERE id=?", (user.id,)
    ).fetchone()

    if not existing:
        con.execute("""
        INSERT INTO users(id,username,first_name,joined,referred_by)
        VALUES(?,?,?,?,?)
        """, (
            user.id, user.username or "",
            user.first_name or "",
            datetime.now().isoformat(), ref
        ))

        if ref and ref != user.id:
            con.execute(
                "UPDATE users SET points=points+? WHERE id=?",
                (int(setting("referral_bonus")), ref)
            )

    else:
        con.execute("""
        UPDATE users SET username=?, first_name=?
        WHERE id=?
        """, (user.username or "", user.first_name or "", user.id))

    con.commit()
    con.close()

def main_keyboard():
    return ReplyKeyboardMarkup([
        ["🔎 Find Contact", "📲 Share My Contact"],
        ["👤 My Account", "💎 Buy Points"],
        ["🎁 Daily Bonus", "🤝 Referral"],
        ["🎟 Redeem Code", "📜 History"],
        ["📞 Support", "ℹ️ Help"]
    ], resize_keyboard=True)

async def check_access(update):
    uid = update.effective_user.id

    if get_user(uid) and get_user(uid)["banned"]:
        await update.effective_message.reply_text(
            "⛔ Your account is restricted."
        )
        return False

    if setting("maintenance") == "1" and not is_admin(uid):
        await update.effective_message.reply_text(
            "🔧 Bot is under maintenance. Please try later."
        )
        return False

    con = db()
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
            if member.status not in ("member", "administrator", "creator"):
                missing.append(channel)
        except Exception:
            missing.append(channel)

    if missing:
        buttons = [
            [InlineKeyboardButton(
                "📢 Join " + ch,
                url="https://t.me/" + ch.lstrip("@")
            )]
            for ch in missing
        ]
        buttons.append([
            InlineKeyboardButton("✅ Joined - Check Again", callback_data="check_join")
        ])
        await update.effective_message.reply_text(
            "⚠️ Please join our required channels first.",
            reply_markup=InlineKeyboardMarkup(buttons)
        )
        return False

    return True

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    ref = 0

    if context.args:
        try:
            ref = int(context.args[0].replace("ref_", ""))
        except ValueError:
            ref = 0

    register_user(user, ref)

    if not await check_access(update):
        return

    u = get_user(user.id)
    text = (
        "👋 Welcome to RAFIM CONTACT FINDER PRO!\n\n"
        f"👤 Name: {user.full_name}\n"
        f"🆔 User ID: {user.id}\n"
        f"🔗 Username: @{user.username if user.username else 'Not set'}\n"
        f"💎 Points: {u['points']}\n"
        f"⭐ VIP: {'Active' if u['vip'] else 'Inactive'}\n\n"
        "🔐 Only contacts voluntarily shared by their owners "
        "are searchable."
    )

    await update.message.reply_text(
        text, reply_markup=main_keyboard()
    )

async def account(update, context):
    u = get_user(update.effective_user.id)
    if not u:
        return

    await update.message.reply_text(
        "👤 YOUR ACCOUNT\n\n"
        f"Name: {u['first_name']}\n"
        f"User ID: {u['id']}\n"
        f"Username: @{u['username'] or 'Not set'}\n"
        f"Points: {u['points']}\n"
        f"VIP: {'Active ⭐' if u['vip'] else 'Inactive'}\n"
        f"Joined: {u['joined']}"
    )

async def share_contact(update, context):
    user = update.effective_user
    contact = update.message.contact

    if contact.user_id != user.id:
        await update.message.reply_text(
            "❌ Please share your own Telegram contact."
        )
        return

    con = db()
    con.execute("""
    INSERT OR REPLACE INTO contacts(user_id,phone,consent,updated)
    VALUES(?,?,0,?)
    """, (user.id, contact.phone_number, datetime.now().isoformat()))
    con.commit()
    con.close()

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "✅ Yes, publish my contact",
                callback_data="consent_yes"
            )
        ],
        [
            InlineKeyboardButton(
                "❌ No, keep it private",
                callback_data="consent_no"
            )
        ]
    ])

    await update.message.reply_text(
        "🔐 You shared your own contact.\n\n"
        "Do you consent to making your phone number searchable "
        "by other registered users of this bot?",
        reply_markup=keyboard
    )

async def find_contact(update, context):
    if not await check_access(update):
        return

    if not context.args:
        await update.message.reply_text(
            "Usage: /find USER_ID or /find @username"
        )
        return

    target = context.args[0].strip()
    con = db()

    if target.startswith("@"):
        row = con.execute(
            "SELECT id FROM users WHERE lower(username)=lower(?)",
            (target[1:],)
        ).fetchone()
        target_id = row["id"] if row else None
    else:
        try:
            target_id = int(target)
        except ValueError:
            target_id = None

    if not target_id:
        con.close()
        await update.message.reply_text(
            "❌ User not found in this bot."
        )
        return

    contact = con.execute(
        "SELECT phone FROM contacts WHERE user_id=? AND consent=1",
        (target_id,)
    ).fetchone()
    con.close()

    if not contact:
        await update.message.reply_text(
            "❌ No publicly consented contact is available."
        )
        return

    user = get_user(update.effective_user.id)
    cost = int(setting("vip_cost" if user["vip"] else "search_cost"))

    if user["id"] == target_id:
        await update.message.reply_text(
            "This is your own contact. You don't need to pay."
        )
        return

    if not deduct_points(user["id"], cost):
        await update.message.reply_text(
            f"💎 Insufficient points.\nRequired: {cost}"
        )
        return

    con = db()
    con.execute(
        "INSERT INTO history(user_id,target,points,created) VALUES(?,?,?,?)",
        (user["id"], str(target_id), cost, datetime.now().isoformat())
    )
    con.commit()
    con.close()

    await update.message.reply_text(
        "✅ CONSENTED CONTACT FOUND\n\n"
        f"🆔 Telegram ID: {target_id}\n"
        f"📱 Shared Phone: {contact['phone']}\n"
        f"💎 Points used: {cost}"
    )

async def daily(update, context):
    uid = update.effective_user.id
    today = date.today().isoformat()
    con = db()

    row = con.execute(
        "SELECT created FROM history WHERE user_id=? AND target=?",
        (uid, "DAILY_" + today)
    ).fetchone()

    # Store daily claim in settings table using a unique key.
    key = f"daily_{uid}"
    last = con.execute(
        "SELECT value FROM settings WHERE key=?", (key,)
    ).fetchone()

    if last and last["value"] == today:
        con.close()
        await update.message.reply_text(
            "⏳ You have already claimed today's bonus."
        )
        return

    amount = int(setting("daily_bonus"))
    con.execute(
        "INSERT OR REPLACE INTO settings VALUES(?,?)",
        (key, today)
    )
    con.execute(
        "UPDATE users SET points=points+? WHERE id=?",
        (amount, uid)
    )
    con.commit()
    con.close()

    await update.message.reply_text(
        f"🎁 Daily Bonus: +{amount} points!"
    )

async def referral(update, context):
    uid = update.effective_user.id
    bot = await context.bot.get_me()
    link = f"https://t.me/{bot.username}?start=ref_{uid}"

    await update.message.reply_text(
        "🤝 INVITE FRIENDS\n\n"
        f"Your referral link:\n{link}\n\n"
        f"Reward: {setting('referral_bonus')} points per new user."
    )

async def redeem(update, context):
    if not context.args:
        await update.message.reply_text(
            "Usage: /redeem YOUR_CODE"
        )
        return

    code = context.args[0].upper()
    uid = update.effective_user.id
    con = db()
    row = con.execute(
        "SELECT * FROM redeem_codes WHERE code=?", (code,)
    ).fetchone()

    if not row or row["used_by"]:
        con.close()
        await update.message.reply_text(
            "❌ Invalid or already used code."
        )
        return

    con.execute(
        "UPDATE redeem_codes SET used_by=? WHERE code=?",
        (uid, code)
    )
    con.execute(
        "UPDATE users SET points=points+? WHERE id=?",
        (row["points"], uid)
    )
    con.commit()
    con.close()

    await update.message.reply_text(
        f"🎉 Redeemed successfully! +{row['points']} points."
    )

async def buy(update, context):
    await update.message.reply_text(
        "💎 BUY POINTS\n\n"
        + setting("payment_info")
        + "\n\nAfter payment use:\n"
        "/paid AMOUNT TRANSACTION_ID"
    )

async def paid(update, context):
    if len(context.args) < 2:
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
        await update.message.reply_text("❌ Invalid payment details.")
        return

    con = db()
    cur = con.execute("""
    INSERT INTO payments(user_id,amount,trx,created)
    VALUES(?,?,?,?)
    """, (update.effective_user.id, amount, trx, datetime.now().isoformat()))
    pid = cur.lastrowid
    con.commit()
    con.close()

    await update.message.reply_text(
        f"⏳ Payment submitted. Request ID: {pid}\n"
        "Admin will review it."
    )

    try:
        await context.bot.send_message(
            ADMIN_ID,
            f"💳 PAYMENT REQUEST #{pid}\n"
            f"User: {update.effective_user.id}\n"
            f"Amount: {amount}\nTransaction: {trx}\n\n"
            f"/approve {pid} POINTS\n/reject {pid}"
        )
    except Exception:
        log.exception("Could not notify admin")

async def history(update, context):
    con = db()
    rows = con.execute(
        "SELECT * FROM history WHERE user_id=? ORDER BY id DESC LIMIT 15",
        (update.effective_user.id,)
    ).fetchall()
    con.close()

    if not rows:
        await update.message.reply_text("No search history yet.")
        return

    text = "📜 YOUR HISTORY\n\n"
    for r in rows:
        text += (
            f"ID: {r['target']} | Cost: {r['points']}\n"
            f"{r['created']}\n\n"
        )
    await update.message.reply_text(text)

# =====================================
# ADMIN COMMANDS
# =====================================

async def panel(update, context):
    if not is_admin(update.effective_user.id):
        return

    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("📊 Statistics", callback_data="stats")],
        [InlineKeyboardButton("⚙️ Settings", callback_data="settings")],
        [InlineKeyboardButton("📢 Channels", callback_data="channels")],
        [InlineKeyboardButton("💳 Payment Info", callback_data="payment")],
        [InlineKeyboardButton("👥 User Management", callback_data="users")],
        [InlineKeyboardButton("🔧 Maintenance", callback_data="maintenance")]
    ])

    await update.message.reply_text(
        "👑 RAFIM ADMIN PANEL\n\n"
        "Commands:\n"
        "/addpoints USER_ID AMOUNT\n"
        "/cutpoints USER_ID AMOUNT\n"
        "/setcost POINTS\n"
        "/setvipcost POINTS\n"
        "/setbonus POINTS\n"
        "/setreferral POINTS\n"
        "/setpayment TEXT\n"
        "/addchannel @channel\n"
        "/delchannel @channel\n"
        "/grantvip USER_ID\n"
        "/removevip USER_ID\n"
        "/ban USER_ID\n"
        "/unban USER_ID\n"
        "/newcode CODE POINTS\n"
        "/broadcast MESSAGE\n"
        "/approve PAYMENT_ID POINTS\n"
        "/reject PAYMENT_ID\n"
        "/maintenance on/off",
        reply_markup=keyboard
    )

async def admin_command(update, context):
    if not is_admin(update.effective_user.id):
        return

    cmd = update.message.text.split()[0].lower()
    args = context.args

    try:
        if cmd in ["/addpoints", "/cutpoints"]:
            if len(args) != 2:
                raise ValueError
            uid, amount = int(args[0]), int(args[1])
            if amount <= 0:
                raise ValueError
            if not get_user(uid):
                await update.message.reply_text("User not found.")
                return
            add_points(uid, amount if cmd == "/addpoints" else -amount)
            await update.message.reply_text("✅ Points updated.")

        elif cmd in ["/setcost", "/setvipcost", "/setbonus", "/setreferral"]:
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
            await update.message.reply_text("✅ Payment information updated.")

        elif cmd in ["/addchannel", "/delchannel"]:
            if len(args) != 1:
                raise ValueError
            ch = args[0]
            con = db()
            if cmd == "/addchannel":
                con.execute("INSERT OR IGNORE INTO channels VALUES(?)", (ch,))
            else:
                con.execute("DELETE FROM channels WHERE username=?", (ch,))
            con.commit()
            con.close()
            await update.message.reply_text("✅ Channel list updated.")

        elif cmd in ["/grantvip", "/removevip", "/ban", "/unban"]:
            if len(args) != 1:
                raise ValueError
            uid = int(args[0])
            field, value = {
                "/grantvip": ("vip", 1),
                "/removevip": ("vip", 0),
                "/ban": ("banned", 1),
                "/unban": ("banned", 0)
            }[cmd]
            con = db()
            con.execute(f"UPDATE users SET {field}=? WHERE id=?", (value, uid))
            con.commit()
            con.close()
            await update.message.reply_text("✅ User updated.")

        elif cmd == "/newcode":
            if len(args) != 2 or int(args[1]) <= 0:
                raise ValueError
            con = db()
            con.execute(
                "INSERT INTO redeem_codes(code,points) VALUES(?,?)",
                (args[0].upper(), int(args[1]))
            )
            con.commit()
            con.close()
            await update.message.reply_text("🎟 Redeem code created.")

        elif cmd == "/approve":
            if len(args) != 2:
                raise ValueError
            pid, points = int(args[0]), int(args[1])
            if points <= 0:
                raise ValueError
            con = db()
            payment = con.execute(
                "SELECT * FROM payments WHERE id=? AND status='PENDING'",
                (pid,)
            ).fetchone()
            if not payment:
                con.close()
                await update.message.reply_text("Payment not found or already processed.")
                return
            con.execute(
                "UPDATE payments SET status='APPROVED' WHERE id=?", (pid,)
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
            await update.message.reply_text("Payment approved.")

        elif cmd == "/reject":
            if len(args) != 1:
                raise ValueError
            pid = int(args[0])
            con = db()
            payment = con.execute(
                "SELECT * FROM payments WHERE id=? AND status='PENDING'",
                (pid,)
            ).fetchone()
            if not payment:
                con.close()
                await update.message.reply_text("Payment not found.")
                return
            con.execute(
                "UPDATE payments SET status='REJECTED' WHERE id=?", (pid,)
            )
            con.commit()
            con.close()
            await context.bot.send_message(
                payment["user_id"], "❌ Payment request rejected."
            )
            await update.message.reply_text("Payment rejected.")

        elif cmd == "/broadcast":
            message = update.message.text.partition(" ")[2].strip()
            if not message:
                raise ValueError
            con = db()
            users = con.execute("SELECT id FROM users WHERE banned=0").fetchall()
            con.close()
            sent = 0
            failed = 0
            for u in users:
                try:
                    await context.bot.send_message(u["id"], message)
                    sent += 1
                except Exception:
                    failed += 1
            await update.message.reply_text(
                f"📢 Broadcast completed.\nSent: {sent}\nFailed: {failed}"
            )

        elif cmd == "/maintenance":
            if len(args) != 1 or args[0] not in ("on", "off"):
                raise ValueError
            set_setting("maintenance", "1" if args[0] == "on" else "0")
            await update.message.reply_text("Maintenance setting updated.")

    except (ValueError, sqlite3.IntegrityError):
        await update.message.reply_text(
            "❌ Invalid command format. Use /panel to see instructions."
        )

async def admin_callbacks(update, context):
    query = update.callback_query
    await query.answer()

    if query.data == "check_join":
        await query.edit_message_text(
            "Please send /start again to check your subscription."
        )
        return

    if query.data in ("consent_yes", "consent_no"):
        uid = query.from_user.id
        con = db()
        if query.data == "consent_yes":
            con.execute(
                "UPDATE contacts SET consent=1 WHERE user_id=?", (uid,)
            )
            message = "✅ Your contact is now searchable. You can revoke consent using /private."
        else:
            con.execute(
                "DELETE FROM contacts WHERE user_id=?", (uid,)
            )
            message = "🔒 Your contact was not published."
        con.commit()
        con.close()
        await query.edit_message_text(message)
        return

    if not is_admin(query.from_user.id):
        return

    if query.data == "stats":
        con = db()
        users = con.execute("SELECT COUNT(*) n FROM users").fetchone()["n"]
        points = con.execute("SELECT COALESCE(SUM(points),0) n FROM users").fetchone()["n"]
        vip = con.execute("SELECT COUNT(*) n FROM users WHERE vip=1").fetchone()["n"]
        searches = con.execute("SELECT COUNT(*) n FROM history").fetchone()["n"]
        con.close()
        await query.edit_message_text(
            f"📊 STATISTICS\nUsers: {users}\nVIP: {vip}\nPoints in circulation: {points}\nSearches: {searches}"
        )

    elif query.data == "settings":
        await query.edit_message_text(
            f"Search Cost: {setting('search_cost')}\n"
            f"VIP Search Cost: {setting('vip_cost')}\n"
            f"Daily Bonus: {setting('daily_bonus')}\n"
            f"Referral Bonus: {setting('referral_bonus')}\n"
            "Change them with admin commands."
        )

    elif query.data == "channels":
        con = db()
        rows = con.execute("SELECT username FROM channels").fetchall()
        con.close()
        channels = "\n".join(r["username"] for r in rows) or "None"
        await query.edit_message_text(
            f"📢 Required Channels:\n{channels}\n\n"
            "Use /addchannel @channel or /delchannel @channel"
        )

    elif query.data == "payment":
        await query.edit_message_text(
            "💳 Payment Info:\n" + setting("payment_info") +
            "\n\nChange with /setpayment YOUR_TEXT"
        )

    elif query.data == "users":
        await query.edit_message_text(
            "User commands:\n/addpoints ID AMOUNT\n/cutpoints ID AMOUNT\n"
            "/grantvip ID\n/removevip ID\n/ban ID\n/unban ID"
        )

    elif query.data == "maintenance":
        await query.edit_message_text(
            "Maintenance: " + setting("maintenance") +
            "\nUse /maintenance on or /maintenance off"
        )

async def private_contact(update, context):
    uid = update.effective_user.id
    con = db()
    con.execute("DELETE FROM contacts WHERE user_id=?", (uid,))
    con.commit()
    con.close()
    await update.message.reply_text(
        "🔒 Your contact has been removed from the searchable directory."
    )

async def messages(update, context):
    if not await check_access(update):
        return

    text = update.message.text or ""
    routes = {
        "👤 My Account": account,
        "💎 Buy Points": buy,
        "🎁 Daily Bonus": daily,
        "🤝 Referral": referral,
        "📜 History": history
    }

    if text == "🔎 Find Contact":
        await update.message.reply_text(
            "🔎 Search a consented contact:\n"
            "/find USER_ID\n/find @username"
        )
    elif text == "📲 Share My Contact":
        keyboard = ReplyKeyboardMarkup(
            [[KeyboardButton("📱 Share My Phone Number", request_contact=True)],
             ["⬅️ Back"]],
            resize_keyboard=True,
            one_time_keyboard=True
        )
        await update.message.reply_text(
            "Share your own number using the button below.",
            reply_markup=keyboard
        )
    elif text in routes:
        await routes[text](update, context)
    elif text == "📞 Support":
        await update.message.reply_text("Contact admin: @rafimhossen")
    elif text == "ℹ️ Help":
        await update.message.reply_text(
            "Use Find Contact to search for a contact that its owner "
            "has voluntarily shared. Use /private to revoke sharing."
        )
    elif text == "⬅️ Back":
        await update.message.reply_text(
            "Main Menu", reply_markup=main_keyboard()
        )

def run_flask():
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "10000")))

def main():
    if not BOT_TOKEN:
        raise RuntimeError("Set BOT_TOKEN in Render Environment Variables.")

    init_db()

    threading.Thread(target=run_flask, daemon=True).start()

    application = Application.builder().token(BOT_TOKEN).build()

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("panel", panel))
    application.add_handler(CommandHandler("find", find_contact))
    application.add_handler(CommandHandler("redeem", redeem))
    application.add_handler(CommandHandler("paid", paid))
    application.add_handler(CommandHandler("private", private_contact))
    application.add_handler(CommandHandler("approve", admin_command))
    application.add_handler(CommandHandler("reject", admin_command))
    application.add_handler(CommandHandler("addpoints", admin_command))
    application.add_handler(CommandHandler("cutpoints", admin_command))
    application.add_handler(CommandHandler("setcost", admin_command))
    application.add_handler(CommandHandler("setvipcost", admin_command))
    application.add_handler(CommandHandler("setbonus", admin_command))
    application.add_handler(CommandHandler("setreferral", admin_command))
    application.add_handler(CommandHandler("setpayment", admin_command))
    application.add_handler(CommandHandler("addchannel", admin_command))
    application.add_handler(CommandHandler("delchannel", admin_command))
    application.add_handler(CommandHandler("grantvip", admin_command))
    application.add_handler(CommandHandler("removevip", admin_command))
    application.add_handler(CommandHandler("ban", admin_command))
    application.add_handler(CommandHandler("unban", admin_command))
    application.add_handler(CommandHandler("newcode", admin_command))
    application.add_handler(CommandHandler("broadcast", admin_command))
    application.add_handler(CommandHandler("maintenance", admin_command))
    application.add_handler(CallbackQueryHandler(admin_callbacks))
    application.add_handler(MessageHandler(filters.CONTACT, share_contact))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, messages))

    log.info("RAFIM CONTACT FINDER PRO started")
    application.run_polling(drop_pending_updates=True)

if __name__ == "__main__":
    main()
