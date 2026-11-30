"""
سیستم چندین ربات تلگرامی با پنل شیشه‌ای تعاملی و دستورات Nobati
"""
import asyncio
from contextvars import ContextVar
import html
import os
import sys
import time
import random
import math
import socket
import traceback
import re
import json
import tempfile
import zipfile
from pathlib import Path
from datetime import datetime, timedelta, timezone

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, CopyTextButton
from telegram.constants import ParseMode
from telegram.error import BadRequest, RetryAfter, TimedOut, NetworkError
try:
                                                                            
                                                             
    from telegram.error import FloodWait
except ImportError:
    FloodWait = RetryAfter
from telegram.ext import Application, ContextTypes, MessageHandler, filters, CallbackQueryHandler
import aiosqlite

                                                                               
                                                                                  

MAIN_BOT_TOKEN = os.getenv("MAIN_BOT_TOKEN", os.getenv("BOT_TOKEN", "")).strip()                                                      
MAIN_ADMIN_ID = 8801803105
DEFAULT_COMMAND_PREFIX = "!"
DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
DB_PATH = os.path.join(DATA_DIR, "bots.db")
START_TIME = time.time()
BACKUP_INTERVAL_SECONDS = 3600
BACKUP_RETENTION_SECONDS = 3600
BACKUP_PREFIX = "full_backup_"
backup_task = None
backup_current_path = None
TELETHON_SESSION_PATH = os.path.join(DATA_DIR, "owner_user.session")
TELETHON_API_ID = os.getenv("TELETHON_API_ID", "").strip()
TELETHON_API_HASH = os.getenv("TELETHON_API_HASH", "").strip()
owner_user_client = None

socket.setdefaulttimeout(60)

                                                                       
                                                                                
                                                    
MIN_CONFIGURED_SEND_INTERVAL = 0.1
MIN_GROUP_SEND_INTERVAL = 0.1
MAX_CONFIGURED_SEND_INTERVAL = 86400.0
MAX_TELEGRAM_TEXT_UNITS = 4096
_chat_send_locks = {}
_chat_send_deadlines = {}
_chat_send_limiter_loop = None
_oversized_queue_warnings = set()
_CURRENT_COMMAND_REPLY_CONTEXT = ContextVar("current_command_reply_context", default=None)


SMALL_CAPS_MAP = str.maketrans({
    "a": "ᴀ", "b": "ʙ", "c": "ᴄ", "d": "ᴅ", "e": "ᴇ", "f": "ꜰ",
    "g": "ɢ", "h": "ʜ", "i": "ɪ", "j": "ᴊ", "k": "ᴋ", "l": "ʟ",
    "m": "ᴍ", "n": "ɴ", "o": "ᴏ", "p": "ᴘ", "q": "ǫ", "r": "ʀ",
    "s": "ꜱ", "t": "ᴛ", "u": "ᴜ", "v": "ᴠ", "w": "ᴡ", "x": "x",
    "y": "ʏ", "z": "ᴢ",
    "A": "ᴀ", "B": "ʙ", "C": "ᴄ", "D": "ᴅ", "E": "ᴇ", "F": "ꜰ",
    "G": "ɢ", "H": "ʜ", "I": "ɪ", "J": "ᴊ", "K": "ᴋ", "L": "ʟ",
    "M": "ᴍ", "N": "ɴ", "O": "ᴏ", "P": "ᴘ", "Q": "ǫ", "R": "ʀ",
    "S": "ꜱ", "T": "ᴛ", "U": "ᴜ", "V": "ᴠ", "W": "ᴡ", "X": "x",
    "Y": "ʏ", "Z": "ᴢ",
})

def small_caps(text: str) -> str:
    """Decorative small-cap text that needs no Telegram Markdown parsing."""
    return str(text).translate(SMALL_CAPS_MAP)

def _box_title(text: str, width: int = 29) -> str:
    """Center a title inside the fixed-width Unicode box."""
    title = str(text)[:width]
    left = max(0, (width - len(title)) // 2)
    right = max(0, width - len(title) - left)
    return (" " * left) + title + (" " * right)

_PROTECTED_REPLY_TOKEN_RE = re.compile(
    r"![A-Za-z][A-Za-z0-9_]*|https?://\S+|@[A-Za-z0-9_]{3,}|<[^>\n]+>|`[^`\n]*`|\b\d{5,}:[A-Za-z0-9_-]{20,}\b"
)


def _small_caps_preserving_literals(text: str) -> str:
    """Style English prose while keeping copyable commands, IDs and links intact."""
    protected = []

    def hold(match):
        protected.append(match.group(0))
        return f"\uFFF0{len(protected) - 1}\uFFF1"

    converted = small_caps(_PROTECTED_REPLY_TOKEN_RE.sub(hold, str(text)))
    for index, literal in enumerate(protected):
        converted = converted.replace(f"\uFFF0{index}\uFFF1", literal)
    return converted


def format_bot_reply(text: str) -> str:
    """Give command replies a consistent plain-text frame without breaking commands."""
    if not isinstance(text, str) or not text.strip():
        return text

                                                                                   
    if text.startswith("╭─────────────────────────────╮"):
        return "\n".join(_small_caps_preserving_literals(line) for line in text.splitlines())

    styled_lines = []
    for line in text.splitlines() or [text]:
        if not line.strip():
            styled_lines.append("")
        else:
            styled_lines.append("╰┈➤ " + _small_caps_preserving_literals(line))
    body = "\n".join(styled_lines)

                                                                               
                                                 
    if len(body) > 3600:
        return _small_caps_preserving_literals(text)

    title = _box_title("ʙᴏᴛ ʀᴇꜱᴘᴏɴꜱᴇ")
    framed = f"╭─────────────────────────────╮\n│{title}│\n╰─────────────────────────────╯\n{body}"
    return framed if len(framed) < 4000 else _small_caps_preserving_literals(text)


def _is_telegram_parse_error(error):
    """Recognize Telegram entity/Markdown errors so one plain-text retry can recover."""
    if not isinstance(error, BadRequest):
        return False
    lowered = str(error).lower()
    return any(part in lowered for part in (
        "can't parse entities", "cannot parse entities", "can't find end of the entity",
        "unsupported start tag", "unexpected end tag", "entity is too long",
    ))


async def _try_nobatai_like_ack(message):
    """React 👍 to a command instead of replying while this bot's BANKAI is active."""
    command_context = _CURRENT_COMMAND_REPLY_CONTEXT.get()
    if not command_context or not command_context.get("is_command"):
        return False
    chat = getattr(message, "chat", None)
    if not chat or getattr(chat, "type", None) not in ("group", "supergroup"):
        return False
    bot_id = command_context.get("bot_id")
    bot = command_context.get("bot")
    if not bot_id or bot is None:
        return False
    try:
        if not await get_fosh_status(chat.id, int(bot_id)):
            return False
        setter = getattr(bot, "set_message_reaction", None)
        if not callable(setter):
            return False
        from telegram import ReactionTypeEmoji
        await setter(
            chat_id=chat.id,
            message_id=message.message_id,
            reaction=[ReactionTypeEmoji(emoji="👍")],
            is_big=False,
        )
        return True
    except asyncio.CancelledError:
        raise
    except Exception as error:
        print(
            f"⚠️ Like reaction acknowledgement unavailable; falling back to reply "
            f"(bot_id={bot_id}, chat_id={getattr(chat, 'id', '?')}): "
            f"{type(error).__name__}: {error}"
        )
        return False


async def reply_styled(message, text, *args, **kwargs):
    """Send styled replies and retry explicit parse-mode failures as plain text."""
    if await _try_nobatai_like_ack(message):
        return None
    if isinstance(text, str) and kwargs.get("parse_mode") is None:
        text = format_bot_reply(text)
        kwargs["parse_mode"] = None
    try:
        return await message.reply_text(text, *args, **kwargs)
    except BadRequest as error:
        if not _is_telegram_parse_error(error) or not isinstance(text, str) or kwargs.get("parse_mode") is None:
            raise
        retry_kwargs = dict(kwargs)
        retry_kwargs["parse_mode"] = None
        return await message.reply_text(text, *args, **retry_kwargs)


async def edit_styled(message, text, *args, **kwargs):
    """Apply response style and retry explicit parse-mode failures as plain text."""
    if isinstance(text, str) and kwargs.get("parse_mode") is None:
        text = format_bot_reply(text)
        kwargs["parse_mode"] = None
    try:
        return await message.edit_text(text, *args, **kwargs)
    except BadRequest as error:
        if not _is_telegram_parse_error(error) or not isinstance(text, str) or kwargs.get("parse_mode") is None:
            raise
        retry_kwargs = dict(kwargs)
        retry_kwargs["parse_mode"] = None
        return await message.edit_text(text, *args, **retry_kwargs)


def validate_configuration():
    missing = []
    if not MAIN_BOT_TOKEN:
        missing.append("MAIN_BOT_TOKEN")
    if MAIN_ADMIN_ID <= 0:
        missing.append("MAIN_ADMIN_ID")
    if missing:
        raise RuntimeError("Missing required configs: " + ", ".join(missing))

def get_uptime():
    uptime_seconds = int(time.time() - START_TIME)
    days = uptime_seconds // 86400
    hours = (uptime_seconds % 86400) // 3600
    minutes = (uptime_seconds % 3600) // 60
    return f"{days}d {hours}h {minutes}m"

COMMANDS_DESC = {
    'ping': {"short": 'Check bot status'},
    'help': {"short": 'Show the command list'},
    'panel': {"short": 'Open the glass command panel'},
    'mybot': {"short": 'List all bot IDs in this remote'},
    'token': {"short": 'Add a bot to this remote'},
    'deltoken': {"short": 'Remove a bot'},
    'delreactiontarget': {"short": 'Remove a user from automatic reactions'},
    'clearreactiontargets': {"short": 'Clear all automatic-reaction targets'},
    'cleartoken': {"short": 'Remove all registered bots'},
    'admin': {"short": 'Add an admin'},
    'listadmin': {"short": 'List admins'},
    'deladmin': {"short": 'Remove an admin'},
    'clearadmin': {"short": 'Remove all admins'},
    'addfosh': {"short": 'Add a message to the queue'},
    'addfoshtext': {"short": 'Add multiline text as one message'},
    'delfosh': {"short": 'Remove a queued message'},
    'listfosh': {"short": 'Show the message queue'},
    'clearfosh': {"short": 'Clear the message queue'},
    'gpid': {"short": 'Show the group ID'},
    'setgp': {"short": 'Set the target group'},
    'settime': {"short": 'Set the sending interval'},
    'setid': {"short": 'Tag a user'},
    'delid': {"short": 'Remove a user tag'},
    'clearid': {"short": 'Clear all user tags'},
    'symbol': {"short": 'Change the tag symbol'},
    'bankai': {"short": 'Start queued sending'},
    'satk': {"short": 'Stop queued sending'},
    'status': {"short": 'Show system status'},
    'info': {"short": 'Show mention statistics'},
    'lockreply': {"short": 'Set the reply target'},
    'setreply': {"short": 'Enable automatic replies'},
    'clearreply': {"short": 'Disable automatic replies'},
    'clearlockreply': {"short": 'Clear the reply lock'},
    'setname': {"short": 'Change the bot name'},
    'setbio': {"short": 'Change the bot bio'},
    'setshort': {"short": 'Change the short description'},
    'setphoto': {"short": 'Change the profile photo'},
    'clearphoto': {"short": 'Remove the profile photo'},
    'nobation': {"short": 'Enable round-robin sending'},
    'nobatioff': {"short": 'Disable round-robin sending'},
    'nobatitime': {"short": 'Set or show the round-robin interval'},
    'setreaction': {"short": 'Set auto-reactions for this user across this remote scope'},
    'delreaction': {"short": 'Remove this remote reaction settings'},
    'clearreaction': {"short": 'Remove this remote reaction settings'},
    'delreactionuser': {"short": 'Clear reactions from one user’s messages'},
}

def _fancy_command(name: str) -> str:
    """Convert ASCII command labels to mathematical bold Unicode for Telegram buttons."""
    normal = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
    bold = "𝗔𝗕𝗖𝗗𝗘𝗙𝗚𝗛𝗜𝗝𝗞𝗟𝗠𝗡𝗢𝗣𝗤𝗥𝗦𝗧𝗨𝗩𝗪𝗫𝗬𝗭𝗮𝗯𝗰𝗱𝗲𝗳𝗴𝗵𝗶𝗷𝗸𝗹𝗺𝗻𝗼𝗽𝗾𝗿𝘀𝘁𝘂𝘃𝘄𝘅𝘆𝘇𝟬𝟭𝟮𝟯𝟰𝟱𝟲𝟕𝟴𝟵"
    return name.translate(str.maketrans(normal, bold))


COMMAND_GROUPS = [
    ("GENERAL", ["ping", "help", "panel", "mybot"]),
    ("BOT MANAGEMENT", ["token", "deltoken", "cleartoken"]),
    ("ADMIN MANAGEMENT", ["admin", "listadmin", "deladmin", "clearadmin"]),
    ("REACTIONS", ["setreaction", "delreaction", "clearreaction", "delreactionuser", "delreactiontarget", "clearreactiontargets"]),
    ("MESSAGE QUEUE & GROUP", ["addfosh", "addfoshtext", "delfosh", "listfosh", "clearfosh", "gpid", "setgp", "settime"]),
    ("USER TAGS", ["setid", "delid", "clearid", "symbol"]),
    ("SENDING & STATUS", ["bankai", "satk", "nobation", "nobatioff", "nobatitime", "status", "info"]),
    ("AUTO REPLY", ["lockreply", "clearlockreply", "setreply", "clearreply"]),
    ("PROFILE", ["setname", "setbio", "setshort", "setphoto", "clearphoto"]),
]

HIDDEN_HELP_COMMANDS = {"remot", "backup"}
COMMAND_ORDER = [
    command for _, commands in COMMAND_GROUPS
    for command in commands if command not in HIDDEN_HELP_COMMANDS
]


def _command_text(command: str) -> str:
    """Return the exact user-facing spelling for a command."""
    return f"!{command}"


HELP_PANEL_INVISIBLE_TEXT = "\u2063"  # Telegram requires non-empty message text; this renders invisibly.


def get_command_list_text() -> str:
    """Return visually blank text; all command groups live in one glass keyboard."""
    return HELP_PANEL_INVISIBLE_TEXT


def get_command_keyboard(collapsed_groups=None) -> InlineKeyboardMarkup:
    """Build one static help panel: copyable command buttons grouped by inert headers."""
    keyboard = []
    for group_index, (group_name, commands) in enumerate(COMMAND_GROUPS):
        commands = [command for command in commands if command not in HIDDEN_HELP_COMMANDS]
        if not commands:
            continue
        # These heading buttons are separators only. They have no copy_text action.
        keyboard.append([InlineKeyboardButton(
            f"━━ {group_name} ━━",
            callback_data=f"help:section:{group_index}",
        )])
        row = []
        for command in commands:
            row.append(InlineKeyboardButton(
                _command_text(command),
                copy_text=CopyTextButton(text=_command_text(command)),
            ))
            if len(row) == 4:
                keyboard.append(row)
                row = []
        if row:
            keyboard.append(row)
    return InlineKeyboardMarkup(keyboard)


def get_glass_panel(include_remote_admin_limits: bool = False) -> InlineKeyboardMarkup:
    """Compatibility wrapper for the single-message glass command panel."""
    return get_command_keyboard()


def get_simple_panel() -> InlineKeyboardMarkup:
    """Compatibility wrapper; help and panel share the same glass keyboard."""
    return get_command_keyboard()


async def init_db():
    os.makedirs(DATA_DIR, exist_ok=True)
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        # WAL prevents readers (panels/snapshots) from blocking concurrent senders.
        await db.execute("PRAGMA journal_mode=WAL")
        await db.execute("PRAGMA synchronous=NORMAL")
        await db.execute("PRAGMA busy_timeout=30000")
        await db.execute("""CREATE TABLE IF NOT EXISTS bots (
            bot_id INTEGER PRIMARY KEY, token TEXT UNIQUE NOT NULL, username TEXT,
            is_active INTEGER DEFAULT 1, command_prefix TEXT DEFAULT '!'
        )""")
        await db.execute("""CREATE TABLE IF NOT EXISTS admins (
            admin_id INTEGER, bot_id INTEGER,
            PRIMARY KEY (admin_id, bot_id),
            FOREIGN KEY (bot_id) REFERENCES bots(bot_id)
        )""")
        await db.execute("""CREATE TABLE IF NOT EXISTS group_settings (
            group_id INTEGER, bot_id INTEGER, target_group_id INTEGER,
            send_interval REAL DEFAULT 1.0, tag_symbol TEXT DEFAULT '𒀽',
            reply_target_msg_id INTEGER DEFAULT NULL,
            reply_target_user_id INTEGER DEFAULT NULL,
            reply_target_chat_id INTEGER DEFAULT NULL,
            round_robin_enabled INTEGER DEFAULT 0,
            round_robin_interval REAL DEFAULT 1.0,
            PRIMARY KEY (group_id, bot_id),
            FOREIGN KEY (bot_id) REFERENCES bots(bot_id)
        )""")
        await db.execute("""CREATE TABLE IF NOT EXISTS tag_ids (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, bot_id INTEGER, group_id INTEGER,
            FOREIGN KEY (bot_id) REFERENCES bots(bot_id)
        )""")
        await db.execute("""CREATE TABLE IF NOT EXISTS mention_counts (
            user_id INTEGER, bot_id INTEGER, group_id INTEGER, count INTEGER DEFAULT 0,
            PRIMARY KEY (user_id, bot_id, group_id),
            FOREIGN KEY (bot_id) REFERENCES bots(bot_id)
        )""")
        await db.execute("""CREATE TABLE IF NOT EXISTS queued_messages (
            msg_id INTEGER PRIMARY KEY AUTOINCREMENT, group_id INTEGER, bot_id INTEGER,
            content TEXT, order_index INTEGER, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            reply_to_msg_id INTEGER DEFAULT NULL,
            FOREIGN KEY (bot_id) REFERENCES bots(bot_id)
        )""")
        await db.execute("""CREATE TABLE IF NOT EXISTS auto_reply_settings (
            bot_id INTEGER PRIMARY KEY, is_enabled INTEGER DEFAULT 0,
            scope_type TEXT DEFAULT 'group', scope_group_id INTEGER,
            FOREIGN KEY (bot_id) REFERENCES bots(bot_id)
        )""")
        await db.execute("""CREATE TABLE IF NOT EXISTS remote_owners (
            bot_id INTEGER PRIMARY KEY, owner_id INTEGER NOT NULL,
            expires_at TEXT DEFAULT NULL, max_bots INTEGER DEFAULT 1,
            admin_limit INTEGER DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (bot_id) REFERENCES bots(bot_id)
        )""")
                                                                                      
        cur = await db.execute("PRAGMA table_info(remote_owners)")
        remote_owner_columns = [row[1] for row in await cur.fetchall()]
        if "admin_limit" not in remote_owner_columns:
            await db.execute(
                "ALTER TABLE remote_owners ADD COLUMN admin_limit INTEGER DEFAULT 1"
            )
        await db.execute("CREATE TABLE IF NOT EXISTS app_schema_migrations (name TEXT PRIMARY KEY, applied_at TEXT DEFAULT CURRENT_TIMESTAMP)")
        cur = await db.execute("SELECT 1 FROM app_schema_migrations WHERE name = ? LIMIT 1", ("remote_admin_limit_default_1_v1",))
        if await cur.fetchone() is None:
                                                                                                     
            await db.execute("UPDATE remote_owners SET admin_limit = 1 WHERE admin_limit IS NULL OR admin_limit = 5")
            await db.execute("INSERT INTO app_schema_migrations (name) VALUES (?)", ("remote_admin_limit_default_1_v1",))
        await db.execute("""CREATE TABLE IF NOT EXISTS remote_bot_links (
            bot_id INTEGER PRIMARY KEY,
            root_bot_id INTEGER NOT NULL,
            owner_id INTEGER NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (bot_id) REFERENCES bots(bot_id)
        )""")
        await db.execute("""
            INSERT OR IGNORE INTO remote_bot_links (bot_id, root_bot_id, owner_id)
            SELECT bot_id, bot_id, owner_id FROM remote_owners
        """)
        await db.execute("""CREATE TABLE IF NOT EXISTS remote_creation_sessions (
            admin_id INTEGER PRIMARY KEY, target_user_id INTEGER DEFAULT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
                                                                                           
        await db.execute("""CREATE TABLE IF NOT EXISTS reaction_settings (
            root_bot_id INTEGER PRIMARY KEY, owner_id INTEGER NOT NULL,
            emojis_json TEXT NOT NULL, updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
        await db.execute("""CREATE TABLE IF NOT EXISTS reaction_targets (
            root_bot_id INTEGER NOT NULL, owner_id INTEGER NOT NULL,
            chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (root_bot_id, chat_id, user_id)
        )""")
        await db.execute("""CREATE TABLE IF NOT EXISTS reaction_user_settings (
            root_bot_id INTEGER NOT NULL, owner_id INTEGER NOT NULL,
            chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
            emojis_json TEXT NOT NULL, updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (root_bot_id, chat_id, user_id)
        )""")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_reaction_user_settings_lookup ON reaction_user_settings(root_bot_id, chat_id, user_id)")
        await db.execute("""CREATE TABLE IF NOT EXISTS auto_reply_users (
            user_id INTEGER, bot_id INTEGER,
            PRIMARY KEY (user_id, bot_id),
            FOREIGN KEY (bot_id) REFERENCES bots(bot_id)
        )""")
        await db.execute("""CREATE TABLE IF NOT EXISTS auto_reply_texts (
            text_id INTEGER PRIMARY KEY AUTOINCREMENT, content TEXT, bot_id INTEGER,
            FOREIGN KEY (bot_id) REFERENCES bots(bot_id)
        )""")
        await db.execute("""CREATE TABLE IF NOT EXISTS reply_message_cache (
            cache_id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id INTEGER NOT NULL, bot_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
            message_id INTEGER NOT NULL, text TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(chat_id, bot_id, message_id),
            FOREIGN KEY (bot_id) REFERENCES bots(bot_id)
        )""")
        await db.execute(
            "CREATE INDEX IF NOT EXISTS idx_reply_cache_lookup "
            "ON reply_message_cache (chat_id, bot_id, user_id, created_at DESC)"
        )
        await db.execute("""CREATE TABLE IF NOT EXISTS fosh_status (
            group_id INTEGER, bot_id INTEGER, is_sending INTEGER DEFAULT 0,
            PRIMARY KEY (group_id, bot_id)
        )""")
        cur = await db.execute("PRAGMA table_info(round_robin_state)")
        rr_columns = [row[1] for row in await cur.fetchall()]
        if rr_columns and "scope_root_id" not in rr_columns:
            # Preserve old round-robin state before creating the newer scoped table.
            # This avoids deleting user data on startup after a source upgrade.
            await db.execute(
                "ALTER TABLE round_robin_state RENAME TO round_robin_state_legacy"
            )

        await db.execute("""CREATE TABLE IF NOT EXISTS round_robin_state (
            group_id INTEGER,
            scope_root_id INTEGER,
            last_bot_id INTEGER,
            last_send_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (group_id, scope_root_id)
        )""")

        # Complete a previously interrupted migration and retain the legacy table
        # as a recovery copy. INSERT OR IGNORE makes this safe on every restart.
        cur = await db.execute("PRAGMA table_info(round_robin_state_legacy)")
        legacy_rr_columns = [row[1] for row in await cur.fetchall()]
        if {"group_id", "last_bot_id"}.issubset(set(legacy_rr_columns)):
            legacy_time = (
                "legacy.last_send_time"
                if "last_send_time" in legacy_rr_columns
                else "CURRENT_TIMESTAMP"
            )
            await db.execute(
                f"""INSERT OR IGNORE INTO round_robin_state
                    (group_id, scope_root_id, last_bot_id, last_send_time)
                    SELECT legacy.group_id,
                           COALESCE(
                               (SELECT links.root_bot_id
                                FROM remote_bot_links AS links
                                WHERE links.bot_id = legacy.last_bot_id
                                LIMIT 1),
                               legacy.last_bot_id
                           ),
                           legacy.last_bot_id,
                           {legacy_time}
                    FROM round_robin_state_legacy AS legacy
                    WHERE legacy.group_id IS NOT NULL
                      AND legacy.last_bot_id IS NOT NULL"""
            )
        try:
            await db.execute("ALTER TABLE queued_messages ADD COLUMN reply_to_msg_id INTEGER DEFAULT NULL")
        except:
            pass
        try:
            await db.execute("ALTER TABLE group_settings ADD COLUMN reply_target_msg_id INTEGER DEFAULT NULL")
        except:
            pass
        try:
            await db.execute("ALTER TABLE group_settings ADD COLUMN reply_target_user_id INTEGER DEFAULT NULL")
        except:
            pass
        try:
            await db.execute("ALTER TABLE group_settings ADD COLUMN reply_target_chat_id INTEGER DEFAULT NULL")
        except:
            pass
        try:
            await db.execute("ALTER TABLE group_settings ADD COLUMN round_robin_enabled INTEGER DEFAULT 0")
        except:
            pass
        try:
            await db.execute("ALTER TABLE group_settings ADD COLUMN round_robin_interval REAL DEFAULT 1.0")
        except:
            pass
                                                     
        await db.execute(
            "CREATE INDEX IF NOT EXISTS idx_queue_group_bot_order "
            "ON queued_messages (group_id, bot_id, order_index)"
        )
        await db.execute(
            "CREATE INDEX IF NOT EXISTS idx_fosh_status_group_state "
            "ON fosh_status (group_id, is_sending, bot_id)"
        )
        await db.execute(
            "CREATE INDEX IF NOT EXISTS idx_group_settings_group_bot "
            "ON group_settings (group_id, bot_id)"
        )
        await db.execute("CREATE INDEX IF NOT EXISTS idx_remote_links_root_bot ON remote_bot_links(root_bot_id, bot_id)")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_admins_bot_admin ON admins(bot_id, admin_id)")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_bots_active_id ON bots(is_active, bot_id)")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_remote_owners_owner ON remote_owners(owner_id, bot_id)")
        await db.commit()

async def add_bot(token, username=None):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        cur = await db.execute(
            "INSERT OR IGNORE INTO bots (token, username) VALUES (?, ?)",
            (token, username)
        )
        await db.commit()
        if cur.lastrowid:
            return cur.lastrowid

        cur = await db.execute(
            "SELECT bot_id FROM bots WHERE token = ? LIMIT 1",
            (token,)
        )
        row = await cur.fetchone()
        return row[0] if row else None

async def get_bot_by_token(token):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        cur = await db.execute("SELECT * FROM bots WHERE token = ?", (token,))
        row = await cur.fetchone()
        if row:
            cols = [d[0] for d in cur.description]
            return dict(zip(cols, row))
        return None

async def get_remote_scope(bot_id):
    """Return the isolated owner/root scope for a remote bot."""
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        cur = await db.execute(
            "SELECT bot_id, root_bot_id, owner_id FROM remote_bot_links WHERE bot_id = ? LIMIT 1",
            (bot_id,)
        )
        row = await cur.fetchone()
        if row:
            return {"bot_id": row[0], "root_bot_id": row[1], "owner_id": row[2]}
        cur = await db.execute(
            "SELECT bot_id, owner_id FROM remote_owners WHERE bot_id = ? LIMIT 1",
            (bot_id,)
        )
        row = await cur.fetchone()
        if row:
            return {"bot_id": row[0], "root_bot_id": row[0], "owner_id": row[1]}
        return None


async def link_remote_bot(bot_id, root_bot_id, owner_id):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        await db.execute(
            "INSERT OR REPLACE INTO remote_bot_links (bot_id, root_bot_id, owner_id) VALUES (?, ?, ?)",
            (bot_id, root_bot_id, owner_id)
        )
        await db.commit()


async def get_remote_root_id(bot_id):
    """Return the root namespace for a bot. Main Bot is its own namespace."""
    scope = await get_remote_scope(bot_id)
    return scope["root_bot_id"] if scope else bot_id


async def count_remote_bots(root_bot_id):
    """Count child bots only; the remote manager/root is not in the quota."""
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        cur = await db.execute(
            """SELECT COUNT(*)
               FROM remote_bot_links
               WHERE root_bot_id = ? AND bot_id != ?""",
            (root_bot_id, root_bot_id)
        )
        row = await cur.fetchone()
        return int(row[0] or 0)


async def get_remote_bot_ids(root_bot_id, include_root=True):
    """Return every bot in a remote namespace.

    The root bot is included explicitly because older databases may not have
    a self-link in remote_bot_links. This keeps namespace-wide settings such
    as !settime consistent for the root and every child remote.
    """
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        if include_root:
            cur = await db.execute(
                """SELECT bot_id FROM remote_bot_links WHERE root_bot_id = ?
                   UNION SELECT ? AS bot_id ORDER BY bot_id""",
                (root_bot_id, root_bot_id)
            )
        else:
            cur = await db.execute(
                "SELECT bot_id FROM remote_bot_links WHERE root_bot_id = ? AND bot_id != ? ORDER BY bot_id",
                (root_bot_id, root_bot_id)
            )
        return [row[0] for row in await cur.fetchall()]


async def get_all_bots():
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        cur = await db.execute(
            """SELECT b.*
               FROM bots b
               WHERE b.is_active = 1
                 AND (
                     b.token = ?
                     OR NOT EXISTS (
                         SELECT 1
                         FROM remote_bot_links l
                         WHERE l.bot_id = b.bot_id
                     )
                     OR EXISTS (
                         SELECT 1
                         FROM remote_bot_links l
                         JOIN bots root ON root.bot_id = l.root_bot_id
                         WHERE l.bot_id = b.bot_id
                           AND root.is_active = 1
                     )
                 )""",
            (MAIN_BOT_TOKEN,)
        )
        rows = await cur.fetchall()
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, row)) for row in rows]


async def set_remote_scope_active(root_bot_id, is_active):
    """Synchronize lifecycle state for a remote root and all of its children."""
    state = 1 if is_active else 0
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        await db.execute(
            """UPDATE bots
               SET is_active = ?
               WHERE bot_id IN (
                   SELECT bot_id
                   FROM remote_bot_links
                   WHERE root_bot_id = ?
               )""",
            (state, root_bot_id)
        )
        await db.execute(
            """UPDATE bots
               SET is_active = ?
               WHERE bot_id = ?
                 AND token != ?""",
            (state, root_bot_id, MAIN_BOT_TOKEN)
        )
        if not state:
            # Do not resurrect a stale sender after this remote is re-enabled.
            await db.execute(
                """UPDATE fosh_status SET is_sending = 0
                   WHERE bot_id IN (SELECT bot_id FROM remote_bot_links WHERE root_bot_id = ?)
                      OR bot_id = ?""",
                (int(root_bot_id), int(root_bot_id)),
            )
        await db.commit()


async def get_remote_scope_state(root_bot_id):
    """Return whether the root is active; missing roots are treated as inactive."""
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        cur = await db.execute(
            "SELECT is_active FROM bots WHERE bot_id = ? LIMIT 1",
            (root_bot_id,)
        )
        row = await cur.fetchone()
        return bool(row and row[0])

async def delete_bot_by_token(token):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        cur = await db.execute("SELECT bot_id FROM bots WHERE token = ? LIMIT 1", (token,))
        row = await cur.fetchone()
        if row:
            await db.execute("DELETE FROM remote_bot_links WHERE bot_id = ?", (row[0],))
            await db.execute("DELETE FROM remote_owners WHERE bot_id = ?", (row[0],))
        await db.execute("DELETE FROM bots WHERE token = ?", (token,))
        await db.commit()

async def clear_all_tokens_except_main(main_token):
    """Remove all remote scopes and their dependent rows, preserving Main Bot state."""
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        cur = await db.execute("SELECT bot_id FROM bots WHERE token = ? LIMIT 1", (main_token,))
        main_row = await cur.fetchone()
        main_id = int(main_row[0]) if main_row else -1
        cur = await db.execute("SELECT bot_id FROM bots WHERE token != ?", (main_token,))
        child_ids = [int(row[0]) for row in await cur.fetchall()]
        cur = await db.execute("SELECT bot_id FROM remote_owners WHERE bot_id != ?", (main_id,))
        remote_roots = {int(row[0]) for row in await cur.fetchall()}
        cur = await db.execute("SELECT DISTINCT root_bot_id FROM remote_bot_links WHERE root_bot_id != ?", (main_id,))
        remote_roots.update(int(row[0]) for row in await cur.fetchall())

        if child_ids:
            ph = ",".join("?" for _ in child_ids)
            for table, column in (
                ("admins", "bot_id"), ("group_settings", "bot_id"), ("tag_ids", "bot_id"),
                ("mention_counts", "bot_id"), ("queued_messages", "bot_id"),
                ("auto_reply_settings", "bot_id"), ("auto_reply_users", "bot_id"),
                ("auto_reply_texts", "bot_id"), ("fosh_status", "bot_id"),
            ):
                await db.execute(f"DELETE FROM {table} WHERE {column} IN ({ph})", child_ids)
            await db.execute(f"DELETE FROM reply_message_cache WHERE bot_id IN ({ph})", child_ids)
            await db.execute(f"DELETE FROM round_robin_state WHERE last_bot_id IN ({ph})", child_ids)

        if remote_roots:
            roots = sorted(remote_roots)
            ph = ",".join("?" for _ in roots)
            for table in ("reaction_settings", "reaction_targets"):
                await db.execute(f"DELETE FROM {table} WHERE root_bot_id IN ({ph})", roots)
            await db.execute(f"DELETE FROM round_robin_state WHERE scope_root_id IN ({ph})", roots)
            await db.execute(f"DELETE FROM remote_creation_sessions WHERE admin_id IN (SELECT owner_id FROM remote_owners WHERE bot_id IN ({ph}))", roots)

        await db.execute("DELETE FROM remote_bot_links WHERE bot_id != ? OR root_bot_id != ?", (main_id, main_id))
        await db.execute("DELETE FROM remote_owners WHERE bot_id != ?", (main_id,))
        await db.execute("DELETE FROM bots WHERE token != ?", (main_token,))
        await db.execute("UPDATE bots SET command_prefix = '!' WHERE command_prefix IS NOT NULL")
        await db.commit()

async def update_bot_prefix(bot_id, prefix):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        await db.execute("UPDATE bots SET command_prefix = ? WHERE bot_id = ?", (prefix, bot_id))
        await db.commit()

async def get_bot_prefix(bot_id):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        cur = await db.execute("SELECT command_prefix FROM bots WHERE bot_id = ?", (bot_id,))
        row = await cur.fetchone()
        return row[0] if row else "!"

async def add_admin(admin_id, bot_id):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        await db.execute("INSERT OR IGNORE INTO admins (admin_id, bot_id) VALUES (?, ?)", (admin_id, bot_id))
        await db.commit()

async def get_global_admins():
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        cur = await db.execute("SELECT DISTINCT admin_id FROM admins")
        return [row[0] for row in await cur.fetchall()]

async def add_global_admin(admin_id):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        await db.execute(
            "INSERT OR IGNORE INTO admins (admin_id, bot_id) "
            "SELECT ?, bot_id FROM bots WHERE is_active = 1",
            (admin_id,),
        )
        await db.commit()

async def delete_global_admin(admin_id):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        await db.execute("DELETE FROM admins WHERE admin_id = ?", (admin_id,))
        await db.commit()

async def clear_global_admins():
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        await db.execute("DELETE FROM admins")
        await db.commit()

async def get_group_settings(group_id, bot_id):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        cur = await db.execute("SELECT * FROM group_settings WHERE group_id = ? AND bot_id = ?", (group_id, bot_id))
        row = await cur.fetchone()
        if row:
            cols = [d[0] for d in cur.description]
            return dict(zip(cols, row))
        return None

async def create_or_update_group_settings(group_id, bot_id, **kwargs):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        existing = await get_group_settings(group_id, bot_id)
        if existing:
            set_clause = ", ".join([f"{k} = ?" for k in kwargs])
            values = list(kwargs.values()) + [group_id, bot_id]
            await db.execute(f"UPDATE group_settings SET {set_clause} WHERE group_id = ? AND bot_id = ?", values)
        else:
            cols = ", ".join(["group_id", "bot_id"] + list(kwargs.keys()))
            phs = ", ".join(["?"] * (2 + len(kwargs)))
            vals = [group_id, bot_id] + list(kwargs.values())
            await db.execute(f"INSERT INTO group_settings ({cols}) VALUES ({phs})", vals)
        await db.commit()

async def add_tag_id(user_id, bot_id, group_id):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        await db.execute("INSERT INTO tag_ids (user_id, bot_id, group_id) VALUES (?, ?, ?)", (user_id, bot_id, group_id))
        await db.commit()

async def get_tag_ids(bot_id, group_id):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        cur = await db.execute("SELECT user_id FROM tag_ids WHERE bot_id = ? AND group_id = ?", (bot_id, group_id))
        return [row[0] for row in await cur.fetchall()]

async def increment_mention_counts(user_ids, bot_id, group_id):
    if not user_ids:
        return
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        for user_id in user_ids:
            await db.execute(
                "INSERT INTO mention_counts (user_id, bot_id, group_id, count) VALUES (?, ?, ?, 1) "
                "ON CONFLICT(user_id, bot_id, group_id) DO UPDATE SET count = count + 1",
                (user_id, bot_id, group_id)
            )
        await db.commit()

async def get_mention_counts(bot_id, group_id):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        cur = await db.execute(
            "SELECT user_id, count FROM mention_counts WHERE bot_id = ? AND group_id = ? ORDER BY count DESC, user_id ASC",
            (bot_id, group_id)
        )
        return await cur.fetchall()

async def delete_tag_id(user_id, bot_id, group_id):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        await db.execute("DELETE FROM tag_ids WHERE user_id = ? AND bot_id = ? AND group_id = ?", (user_id, bot_id, group_id))
        await db.execute("DELETE FROM mention_counts WHERE user_id = ? AND bot_id = ? AND group_id = ?", (user_id, bot_id, group_id))
        await db.commit()

async def clear_tag_ids(bot_id, group_id):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        await db.execute("DELETE FROM tag_ids WHERE bot_id = ? AND group_id = ?", (bot_id, group_id))
        await db.execute("DELETE FROM mention_counts WHERE bot_id = ? AND group_id = ?", (bot_id, group_id))
        await db.commit()

async def add_queued_message(content, group_id, bot_id, reply_to_msg_id=None):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        cur = await db.execute("SELECT COALESCE(MAX(order_index), 0) + 1 FROM queued_messages WHERE group_id = ? AND bot_id = ?", (group_id, bot_id))
        row = await cur.fetchone()
        order_idx = row[0] if row else 1
        cur = await db.execute(
            "INSERT INTO queued_messages (content, group_id, bot_id, order_index, reply_to_msg_id) VALUES (?, ?, ?, ?, ?)",
            (content, group_id, bot_id, order_idx, reply_to_msg_id)
        )
        await db.commit()
        return cur.lastrowid

async def get_queued_messages(group_id, bot_id):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        cur = await db.execute("SELECT * FROM queued_messages WHERE group_id = ? AND bot_id = ? ORDER BY order_index", (group_id, bot_id))
        rows = await cur.fetchall()
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, row)) for row in rows]

async def delete_queued_message_by_index(order_index, group_id, bot_id):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        await db.execute("DELETE FROM queued_messages WHERE order_index = ? AND group_id = ? AND bot_id = ?", (order_index, group_id, bot_id))
        await db.commit()


async def cache_reply_text_message(chat_id, bot_id, user_id, message_id, text):
    """Cache recent normal text messages for deleted lock-target recovery."""
    text = (text or "").strip()
    if not text or not user_id or not message_id:
        return
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        await db.execute(
            "INSERT OR IGNORE INTO reply_message_cache "
            "(chat_id, bot_id, user_id, message_id, text) VALUES (?, ?, ?, ?, ?)",
            (chat_id, bot_id, user_id, message_id, text)
        )
        await db.execute(
            "DELETE FROM reply_message_cache WHERE chat_id = ? AND bot_id = ? "
            "AND cache_id NOT IN (SELECT cache_id FROM reply_message_cache "
            "WHERE chat_id = ? AND bot_id = ? ORDER BY cache_id DESC LIMIT 500)",
            (chat_id, bot_id, chat_id, bot_id)
        )
        await db.commit()

async def get_cached_reply_candidates(chat_id, bot_id, user_id, exclude_message_id=None):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        query = (
            "SELECT message_id, text FROM reply_message_cache "
            "WHERE chat_id = ? AND bot_id = ? AND user_id = ?"
        )
        params = [chat_id, bot_id, user_id]
        if exclude_message_id is not None:
            query += " AND message_id != ?"
            params.append(exclude_message_id)
        query += " ORDER BY cache_id DESC LIMIT 50"
        cur = await db.execute(query, tuple(params))
        return await cur.fetchall()

async def delete_cached_reply_message(chat_id, bot_id, message_id):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        await db.execute(
            "DELETE FROM reply_message_cache WHERE chat_id = ? AND bot_id = ? AND message_id = ?",
            (chat_id, bot_id, message_id)
        )
        await db.commit()

async def clear_queued_messages(group_id, bot_id):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        await db.execute("DELETE FROM queued_messages WHERE group_id = ? AND bot_id = ?", (group_id, bot_id))
        await db.commit()

async def set_fosh_status(group_id, bot_id, is_sending):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        await db.execute("INSERT OR REPLACE INTO fosh_status (group_id, bot_id, is_sending) VALUES (?, ?, ?)", (group_id, bot_id, is_sending))
        await db.commit()

async def get_fosh_status(group_id, bot_id):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        cur = await db.execute("SELECT is_sending FROM fosh_status WHERE group_id = ? AND bot_id = ?", (group_id, bot_id))
        row = await cur.fetchone()
        return row[0] if row else 0


async def _load_fosh_cycle_data(group_id, bot_id):
    """Fetch sender state, queued messages and tags using one SQLite connection."""
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        cur = await db.execute(
            "SELECT is_sending FROM fosh_status WHERE group_id=? AND bot_id=? LIMIT 1",
            (int(group_id), int(bot_id)),
        )
        status_row = await cur.fetchone()
        cur = await db.execute(
            "SELECT * FROM group_settings WHERE group_id=? AND bot_id=? LIMIT 1",
            (int(group_id), int(bot_id)),
        )
        setting_row = await cur.fetchone()
        settings = dict(zip((d[0] for d in cur.description), setting_row)) if setting_row else None
        cur = await db.execute(
            "SELECT * FROM queued_messages WHERE group_id=? AND bot_id=? ORDER BY order_index",
            (int(group_id), int(bot_id)),
        )
        queue_rows = await cur.fetchall()
        queue_cols = [d[0] for d in cur.description]
        messages = [dict(zip(queue_cols, row)) for row in queue_rows]
        cur = await db.execute(
            "SELECT user_id FROM tag_ids WHERE bot_id=? AND group_id=?",
            (int(bot_id), int(group_id)),
        )
        tag_user_ids = [int(row[0]) for row in await cur.fetchall()]
        return bool(status_row and status_row[0]), settings, messages, tag_user_ids


async def _load_fosh_live_settings(group_id, bot_id):
    """Read the current sender status and settings in one query per queued item."""
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        cur = await db.execute(
            """SELECT gs.*, COALESCE(fs.is_sending, 0) AS _is_sending
               FROM group_settings gs
               LEFT JOIN fosh_status fs
                 ON fs.group_id=gs.group_id AND fs.bot_id=gs.bot_id
               WHERE gs.group_id=? AND gs.bot_id=? LIMIT 1""",
            (int(group_id), int(bot_id)),
        )
        row = await cur.fetchone()
        if row:
            values = dict(zip((d[0] for d in cur.description), row))
            running = bool(values.pop("_is_sending", 0))
            return running, values
        cur = await db.execute(
            "SELECT is_sending FROM fosh_status WHERE group_id=? AND bot_id=? LIMIT 1",
            (int(group_id), int(bot_id)),
        )
        status_row = await cur.fetchone()
        return bool(status_row and status_row[0]), None

async def get_round_robin_enabled(group_id, bot_id):
    settings = await get_group_settings(group_id, bot_id)
    return settings.get('round_robin_enabled', 0) if settings else 0

async def set_round_robin_enabled(group_id, bot_id, enabled):
    await create_or_update_group_settings(group_id, bot_id, round_robin_enabled=1 if enabled else 0)

async def get_active_bots_in_group(group_id, bot_id):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        current_scope = await get_remote_scope(bot_id)
        if current_scope:
            cur = await db.execute("""
                SELECT DISTINCT gs.bot_id, b.token, b.username
                FROM group_settings gs
                JOIN bots b ON gs.bot_id = b.bot_id
                JOIN remote_bot_links l ON l.bot_id = b.bot_id
                WHERE gs.group_id = ? AND b.is_active = 1
                  AND l.root_bot_id = ?
                ORDER BY gs.bot_id
            """, (group_id, current_scope["root_bot_id"]))
        else:
            cur = await db.execute("""
                SELECT DISTINCT gs.bot_id, b.token, b.username
                FROM group_settings gs
                JOIN bots b ON gs.bot_id = b.bot_id
                WHERE gs.group_id = ? AND b.is_active = 1
                ORDER BY gs.bot_id
            """, (group_id,))
        rows = await cur.fetchall()
        return [{'bot_id': row[0], 'token': row[1], 'username': row[2]} for row in rows]

async def get_round_robin_state(group_id, bot_id):
    scope_root_id = await get_remote_root_id(bot_id)
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        cur = await db.execute(
            """SELECT last_bot_id, last_send_time
               FROM round_robin_state
               WHERE group_id = ? AND scope_root_id = ?""",
            (group_id, scope_root_id)
        )
        row = await cur.fetchone()
        if row:
            return {'last_bot_id': row[0], 'last_send_time': row[1]}
        return None


async def update_round_robin_state(group_id, bot_id):
    """Persist a millisecond-resolution, timezone-aware round-robin timestamp."""
    scope_root_id = await get_remote_root_id(bot_id)
    last_send_time = datetime.now().astimezone().isoformat(timespec="milliseconds")
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        await db.execute(
            """INSERT OR REPLACE INTO round_robin_state
               (group_id, scope_root_id, last_bot_id, last_send_time)
               VALUES (?, ?, ?, ?)""",
            (group_id, scope_root_id, bot_id, last_send_time)
        )
        await db.commit()


async def get_next_bot_in_round_robin(group_id, current_bot_id):
    bots = await get_active_bots_in_group(group_id, current_bot_id)
    bot_ids = sorted({int(b['bot_id']) for b in bots})
    if len(bot_ids) < 2:
        return None
    try:
        current_index = bot_ids.index(int(current_bot_id))
    except ValueError:
        current_index = -1
    return bot_ids[(current_index + 1) % len(bot_ids)]


async def _get_round_robin_participant_ids(group_id, bot_id):
    """Only include bots that are actively sending with Round Robin enabled and have queued text."""
    scope = await get_remote_scope(bot_id)
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        common = """
            SELECT DISTINCT gs.bot_id
            FROM group_settings gs
            JOIN bots b ON b.bot_id = gs.bot_id AND b.is_active = 1
            JOIN fosh_status fs
              ON fs.bot_id = gs.bot_id AND fs.group_id = gs.group_id AND fs.is_sending = 1
            WHERE gs.group_id = ?
              AND COALESCE(gs.round_robin_enabled, 0) = 1
              AND EXISTS (
                  SELECT 1 FROM queued_messages q
                  WHERE q.group_id = gs.group_id AND q.bot_id = gs.bot_id
                    AND q.content IS NOT NULL AND TRIM(q.content) != ''
              )
        """
        params = [group_id]
        if scope:
            common += " AND EXISTS (SELECT 1 FROM remote_bot_links l WHERE l.bot_id = gs.bot_id AND l.root_bot_id = ?)"
            params.append(scope['root_bot_id'])
        common += " ORDER BY gs.bot_id"
        cur = await db.execute(common, tuple(params))
        return [int(row[0]) for row in await cur.fetchall()]


async def wait_for_round_robin_turn(group_id, bot_id, interval):
    """Wait for this bot's actual turn; do not advance state until its send attempt finishes.

    Old database timestamps have second resolution and no timezone. Both are handled
    here so an existing DB remains compatible instead of breaking the sender loop.
    """
    while True:
        if not await get_fosh_status(group_id, bot_id):
            return False

        participants = await _get_round_robin_participant_ids(group_id, bot_id)
                                                                                
                                                                               
        try:
            participants = [
                participant_id for participant_id in participants
                if _is_fosh_task_running(participant_id, group_id)
            ]
        except NameError:
            pass
        if int(bot_id) not in participants:
                                                                               
                                                                               
            return True
        if len(participants) < 2:
            return True

        state = await get_round_robin_state(group_id, bot_id)
        now = datetime.now().astimezone()
        elapsed = float('inf')
        expected_bot_id = participants[0]
        if state:
            last_bot_id = int(state['last_bot_id'])
            raw_last_time = str(state.get('last_send_time') or '')
            try:
                last_time = datetime.fromisoformat(raw_last_time.replace('Z', '+00:00'))
                if last_time.tzinfo is None:
                                                                                             
                    last_time = last_time.replace(tzinfo=timezone.utc)
                elapsed = max(0.0, (now - last_time).total_seconds())
            except (TypeError, ValueError, OverflowError):
                                                                                      
                elapsed = float('inf')
            if last_bot_id in participants:
                last_idx = participants.index(last_bot_id)
                expected_bot_id = participants[(last_idx + 1) % len(participants)]

                                                                                 
                                                                                  
        if int(bot_id) == expected_bot_id and elapsed >= float(interval):
            return True

        if int(bot_id) == expected_bot_id:
            wait_for = max(0.05, min(0.25, float(interval) - elapsed))
        else:
            wait_for = 0.15
        await asyncio.sleep(wait_for)

async def set_auto_reply_setting(bot_id, is_enabled, scope_type='group', scope_group_id=None):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        await db.execute("INSERT OR REPLACE INTO auto_reply_settings (bot_id, is_enabled, scope_type, scope_group_id) VALUES (?, ?, ?, ?)", (bot_id, is_enabled, scope_type, scope_group_id))
        await db.commit()

async def get_auto_reply_setting(bot_id):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        cur = await db.execute("SELECT * FROM auto_reply_settings WHERE bot_id = ?", (bot_id,))
        row = await cur.fetchone()
        if row:
            cols = [d[0] for d in cur.description]
            return dict(zip(cols, row))
        return None

async def add_auto_reply_user(user_id, bot_id):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        await db.execute("INSERT OR IGNORE INTO auto_reply_users (user_id, bot_id) VALUES (?, ?)", (user_id, bot_id))
        await db.commit()

async def get_auto_reply_users(bot_id):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        cur = await db.execute("SELECT user_id FROM auto_reply_users WHERE bot_id = ?", (bot_id,))
        return [row[0] for row in await cur.fetchall()]

async def delete_auto_reply_user(user_id, bot_id):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        await db.execute("DELETE FROM auto_reply_users WHERE user_id = ? AND bot_id = ?", (user_id, bot_id))
        await db.commit()

async def clear_auto_reply_users(bot_id):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        await db.execute("DELETE FROM auto_reply_users WHERE bot_id = ?", (bot_id,))
        await db.commit()

async def add_auto_reply_text(content, bot_id):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        cur = await db.execute("INSERT INTO auto_reply_texts (content, bot_id) VALUES (?, ?)", (content, bot_id))
        await db.commit()
        return cur.lastrowid

async def get_auto_reply_texts(bot_id):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        cur = await db.execute("SELECT * FROM auto_reply_texts WHERE bot_id = ? ORDER BY text_id", (bot_id,))
        rows = await cur.fetchall()
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, row)) for row in rows]

async def delete_auto_reply_text(text_id, bot_id):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        await db.execute("DELETE FROM auto_reply_texts WHERE text_id = ? AND bot_id = ?", (text_id, bot_id))
        await db.commit()

async def clear_auto_reply_texts(bot_id):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        await db.execute("DELETE FROM auto_reply_texts WHERE bot_id = ?", (bot_id,))
        await db.commit()

async def should_auto_reply(bot_id, user_id, chat_id):
    setting = await get_auto_reply_setting(bot_id)
    if not setting or not setting.get('is_enabled'):
        return False
    users = await get_auto_reply_users(bot_id)
    if user_id not in users:
        return False
    scope_type = setting.get('scope_type', 'group')
    scope_group_id = setting.get('scope_group_id')
    if scope_type == 'all':
        return True
    elif scope_type == 'group':
        return chat_id == scope_group_id
    return False

async def get_auto_reply_fosh_text(bot_id, group_id):
    """Pick one non-empty message previously added with !addfosh in this group."""
    messages = await get_queued_messages(group_id, bot_id)
    valid = [m['content'] for m in messages if m.get('content') and m['content'].strip()]
    if not valid:
        return ""
    return random.choice(valid)


def extract_flood_wait_time(error_message):
    """Best-effort parser for Telegram's textual retry interval."""
    match = re.search(r'Retry in\s+(\d+)\s+seconds', error_message, re.IGNORECASE)
    return int(match.group(1)) if match else None

def _retry_after_seconds(value, default=5.0):
    """Normalize RetryAfter values across python-telegram-bot versions."""
    try:
        if hasattr(value, "total_seconds"):
            value = value.total_seconds()
        seconds = float(value)
        if seconds < 0:
            return float(default)
        return seconds
    except (TypeError, ValueError, OverflowError):
        return float(default)


async def _sleep_before_retry(seconds):
    """Respect the server-provided wait without confusing timedelta with seconds."""
    seconds = _retry_after_seconds(seconds, default=3.0)
    if seconds:
        print(f"⏳ Telegram requested a retry wait of {seconds:.1f}s; sender remains active")
        await asyncio.sleep(seconds)

def _effective_send_interval(value):
    """Normalize the configured BANKAI cadence (minimum one second)."""
    try:
        interval = float(value)
    except (TypeError, ValueError, OverflowError):
        interval = MIN_CONFIGURED_SEND_INTERVAL
    if not math.isfinite(interval):
        interval = MIN_CONFIGURED_SEND_INTERVAL
    return max(MIN_CONFIGURED_SEND_INTERVAL, min(interval, MAX_CONFIGURED_SEND_INTERVAL))


def _utf16_units(value):
    """Telegram message/entity offsets use UTF-16 code units; be conservative."""
    return len(str(value).encode("utf-16-le")) // 2


def _compose_fosh_html_text(content, tag_user_ids, tag_symbol_raw):
    """Compose safe HTML while keeping the rendered message within Telegram's limit."""
    content = str(content)
    content_units = _utf16_units(content)
    if content_units > MAX_TELEGRAM_TEXT_UNITS:
        return None

                                                                                  
                                                                                    
    symbol_raw = str(tag_symbol_raw or "𒀽")
    symbol_units = _utf16_units(symbol_raw)
    mentions = []
    used_units = content_units
    if tag_user_ids and symbol_units:
        for user_id in tag_user_ids:
            extra = symbol_units + (1 if mentions else 0) + (1 if not mentions else 0)
                                                                                       
            if used_units + extra > MAX_TELEGRAM_TEXT_UNITS:
                break
            mentions.append(f'<a href="tg://user?id={int(user_id)}">{html.escape(symbol_raw)}</a>')
            used_units += extra

    body = html.escape(content)
    return body + (("\n" if body else "") + " ".join(mentions) if mentions else "")


async def _wait_for_outbound_chat_slot(bot, chat_id):
    """Serialize same-bot sends to a chat across tasks and event-loop restarts."""
    global _chat_send_limiter_loop
    loop = asyncio.get_running_loop()
    if _chat_send_limiter_loop is not loop:
                                                                                    
                                                                                   
        _chat_send_locks.clear()
        _chat_send_deadlines.clear()
        _chat_send_limiter_loop = loop

    bot_key = str(getattr(bot, "token", None) or id(bot))
    try:
        chat_key = int(chat_id)
    except (TypeError, ValueError):
        chat_key = str(chat_id)
    key = (bot_key, chat_key)
    lock = _chat_send_locks.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _chat_send_locks[key] = lock

    async with lock:
        now = time.monotonic()
        deadline = _chat_send_deadlines.get(key, 0.0)
        if deadline > now:
            await asyncio.sleep(deadline - now)
        _chat_send_deadlines[key] = time.monotonic() + MIN_GROUP_SEND_INTERVAL


async def _send_message_with_retry(bot, *, chat_id, text, parse_mode=None, reply_to_message_id=None):
    """Send with rate-limit compliance and bounded transient-network retries.

    BadRequest is returned to the caller immediately. FloodWait/RetryAfter use
    Telegram's required wait; intermittent network timeouts are retried a few
    times so a failed request cannot hold the whole queue forever.
    """
    network_attempts = 0
    while True:
        try:
            await _wait_for_outbound_chat_slot(bot, chat_id)
            kwargs = {"chat_id": chat_id, "text": text}
            if parse_mode is not None:
                kwargs["parse_mode"] = parse_mode
            if reply_to_message_id is not None:
                kwargs["reply_to_message_id"] = reply_to_message_id
            return await bot.send_message(**kwargs)
        except asyncio.CancelledError:
            raise
        except FloodWait as e:
            await _sleep_before_retry(getattr(e, "retry_after", 60))
        except RetryAfter as e:
            await _sleep_before_retry(getattr(e, "retry_after", 60))
        except (TimedOut, NetworkError):
            network_attempts += 1
            if network_attempts >= 4:
                raise
            await _sleep_before_retry(min(2 ** (network_attempts - 1), 4))
        except BadRequest:
            raise
        except Exception as e:
            error_str = str(e)
            lowered = error_str.lower()
            wait_time = extract_flood_wait_time(error_str)
            if wait_time is not None or "flood" in lowered or "too many requests" in lowered:
                await _sleep_before_retry(wait_time if wait_time is not None else 60)
                continue
            raise

async def _reply_target_missing(error):
    lowered = str(error).lower()
    return any(phrase in lowered for phrase in (
        "message to reply to not found",
        "message to reply not found",
        "message to be replied not found",
        "replied message not found",
        "message can't be replied",
        "message cannot be replied",
        "message identifier is not specified",
        "message_id_invalid",
        "message not found",
        "reply message not found",
    ))

async def _clear_reply_lock(group_id, bot_id):
    await create_or_update_group_settings(
        group_id, bot_id,
        reply_target_msg_id=None,
        reply_target_user_id=None,
        reply_target_chat_id=None,
    )

async def _send_with_reply_target_fallback(bot, *, group_id, bot_id, target_group, text, settings):
    """Send BANKAI text with a self-healing reply target.

    If the locked message was deleted or otherwise became unreplyable, the
    function immediately tries cached text messages from the same user. When
    none is usable, it clears the lock and sends normally so BANKAI continues.
    """
    reply_id = settings.get('reply_target_msg_id')
    reply_user_id = settings.get('reply_target_user_id')
    reply_chat_id = settings.get('reply_target_chat_id') or group_id

    def normal_send():
        return _send_message_with_retry(
            bot, chat_id=target_group, text=text, parse_mode=ParseMode.HTML
        )

    if not reply_id:
        return await normal_send()

    if int(reply_chat_id) != int(target_group):
        await _clear_reply_lock(group_id, bot_id)
        return await normal_send()

                                            
    try:
        return await _send_message_with_retry(
            bot,
            chat_id=target_group,
            text=text,
            parse_mode=ParseMode.HTML,
            reply_to_message_id=int(reply_id),
        )
    except asyncio.CancelledError:
        raise
    except Exception as e:
                                                                          
                                                                                 
                                                                        
        if not await _reply_target_missing(e):
            raise

    if reply_user_id:
        candidates = await get_cached_reply_candidates(
            int(reply_chat_id), bot_id, int(reply_user_id), exclude_message_id=int(reply_id)
        )
        for candidate_id, _candidate_text in candidates:
            try:
                sent = await _send_message_with_retry(
                    bot,
                    chat_id=target_group,
                    text=text,
                    parse_mode=ParseMode.HTML,
                    reply_to_message_id=int(candidate_id),
                )
                await create_or_update_group_settings(
                    group_id, bot_id,
                    reply_target_msg_id=int(candidate_id),
                    reply_target_user_id=int(reply_user_id),
                    reply_target_chat_id=int(reply_chat_id),
                )
                print(
                    f"↩️ LOCK REPLY target moved: {reply_id} -> {candidate_id} "
                    f"(user {reply_user_id})"
                )
                return sent
            except asyncio.CancelledError:
                raise
            except Exception as candidate_error:
                if await _reply_target_missing(candidate_error):
                    await delete_cached_reply_message(
                        int(reply_chat_id), bot_id, int(candidate_id)
                    )
                    continue
                raise

                                                                             
                                                             
    await _clear_reply_lock(group_id, bot_id)
    print(
        f"🔓 LOCK REPLY cleared after target deletion; BANKAI continues without reply "
        f"(bot {bot_id}, group {group_id})"
    )
    return await normal_send()

async def send_fosh_messages(bot, group_id, bot_id, context):
    """Reliable per-bot queue sender with isolated failures and stable timing."""
    print(f"🔄 send_fosh_messages started for group {group_id} (bot_id: {bot_id})")
    while True:
        try:
            is_running, settings, messages, tag_user_ids = await _load_fosh_cycle_data(group_id, bot_id)
            if not is_running:
                return
            if not settings:
                await create_or_update_group_settings(
                    group_id, bot_id,
                    target_group_id=group_id,
                    send_interval=1.0,
                    tag_symbol='𒀽'
                )
                is_running, settings, messages, tag_user_ids = await _load_fosh_cycle_data(group_id, bot_id)
                if not is_running:
                    return
                if not settings:
                    await asyncio.sleep(0.5)
                    continue

            messages = [m for m in messages if m.get('content') and str(m['content']).strip()]
            if not messages:
                                                                                         
                await asyncio.sleep(0.5)
                continue

                                                                                      
                                                                                       
                                                                                  
            valid_messages = []
            for queued_item in messages:
                if _utf16_units(queued_item.get('content', '')) <= MAX_TELEGRAM_TEXT_UNITS:
                    valid_messages.append(queued_item)
                    continue
                warning_key = (int(bot_id), int(group_id), int(queued_item.get('msg_id') or 0))
                if warning_key not in _oversized_queue_warnings:
                    _oversized_queue_warnings.add(warning_key)
                    print(
                        f"⚠️ Queue item {queued_item.get('msg_id', '?')} in group {group_id}, "
                        f"bot {bot_id} exceeds Telegram's text limit; shorten it and "
                        "re-add it to the queue."
                    )
            messages = valid_messages
            if not messages:
                await asyncio.sleep(1.0)
                continue

                                                                                       
                                                                            
            messages = random.sample(messages, k=len(messages))
            tag_symbol_raw = settings.get('tag_symbol', '𒀽')

            interval = _effective_send_interval(settings.get('send_interval', 1.0))
            round_robin_interval = _effective_send_interval(settings.get('round_robin_interval', 1.0))
            round_robin_enabled = bool(settings.get('round_robin_enabled', 0))
            next_send_at = time.monotonic()

            for msg in messages:
                is_running, fresh_settings = await _load_fosh_live_settings(group_id, bot_id)
                if not is_running:
                    return
                if fresh_settings:
                    settings = fresh_settings
                    interval = _effective_send_interval(settings.get('send_interval', 1.0))
                    round_robin_interval = _effective_send_interval(settings.get('round_robin_interval', 1.0))
                    was_round_robin_enabled = round_robin_enabled
                    round_robin_enabled = bool(settings.get('round_robin_enabled', 0))
                    if was_round_robin_enabled and not round_robin_enabled:
                                                                                    
                                                                                          
                        next_send_at = time.monotonic()
                    target_group = settings.get('target_group_id') or group_id
                else:
                    target_group = group_id

                if round_robin_enabled:
                    allowed = await wait_for_round_robin_turn(group_id, bot_id, round_robin_interval)
                    if not allowed:
                        return
                else:
                    delay = next_send_at - time.monotonic()
                    if delay > 0:
                        await asyncio.sleep(delay)

                full_text = _compose_fosh_html_text(
                    msg['content'], tag_user_ids, tag_symbol_raw
                )
                if full_text is None:
                    warning_key = (int(bot_id), int(group_id), int(msg.get('msg_id') or 0))
                    if warning_key not in _oversized_queue_warnings:
                        _oversized_queue_warnings.add(warning_key)
                        print(
                            f"⚠️ Queue item {msg.get('msg_id', '?')} in group {group_id}, "
                            f"bot {bot_id} exceeds Telegram's text limit; shorten it and "
                            "re-add it to the queue."
                        )
                                                                                   
                    continue

                sent = False
                try:
                    await _send_with_reply_target_fallback(
                        bot,
                        group_id=group_id,
                        bot_id=bot_id,
                        target_group=target_group,
                        text=full_text,
                        settings=settings,
                    )
                    sent = True
                    print(f"✅ ارسال شد به گروه {target_group} (bot {bot_id}, msg {msg.get('msg_id', '?')})")
                except asyncio.CancelledError:
                    raise
                except BadRequest as e:
                                                                                       
                    print(
                        f"⚠️ Telegram rejected message for bot {bot_id}, group {target_group}; "
                        f"item skipped for this cycle: {type(e).__name__}: {e}"
                    )
                except (TimedOut, NetworkError) as e:
                    print(f"⚠️ Temporary network send error (bot {bot_id}): {e}")
                except Exception as e:
                                                                                        
                                                                                      
                    print(f"❌ Send failed (bot {bot_id}, group {target_group}): {type(e).__name__}: {e}")

                if sent and tag_user_ids:
                    try:
                        await increment_mention_counts(tag_user_ids, bot_id, group_id)
                    except Exception as e:
                        print(f"⚠️ Mention counter update failed (bot {bot_id}): {e}")

                                                                                     
                                                                         
                if round_robin_enabled:
                    try:
                        await update_round_robin_state(group_id, bot_id)
                    except Exception as e:
                        print(f"⚠️ Round Robin state update failed (bot {bot_id}): {e}")
                else:
                                                                                           
                    now = time.monotonic()
                    next_send_at = max(next_send_at + interval, now)
                    delay = next_send_at - now
                    if delay > 0:
                        await asyncio.sleep(delay)

        except asyncio.CancelledError:
            print(f"⏹️ FOSH task cancelled (bot {bot_id}, group {group_id})")
            raise
        except Exception as e:
            print(f"❌ FOSH loop error (bot {bot_id}, group {group_id}): {type(e).__name__}: {e}")
            traceback.print_exc()
            await asyncio.sleep(1)

async def run_fosh_forever(bot, group_id, bot_id, context):
    print(f"🌟 run_fosh_forever شروع شد برای گروه {group_id} (bot_id: {bot_id})")
    while await get_fosh_status(group_id, bot_id):
        try:
            await send_fosh_messages(bot, group_id, bot_id, context)
        except asyncio.CancelledError:
            print("⏹️ run_fosh_forever cancelled")
            break
        except Exception as e:
            print(f"🔁 خطای غیرمنتظره در run_fosh_forever: {e}; ادامه خودکار...")
            await asyncio.sleep(2)
    print(f"⏹️ run_fosh_forever برای گروه {group_id} (bot {bot_id}) پایان یافت")

def get_bot_id(context):
    return context.application.bot_data.get('bot_id', 0)

async def get_prefix(context):
    bot_id = get_bot_id(context)
    if 'prefix' not in context.application.bot_data:
        prefix = await get_bot_prefix(bot_id)
        context.application.bot_data['prefix'] = prefix
    return context.application.bot_data['prefix']

async def _is_remote_subscription_expired(root_bot_id):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        cur = await db.execute("SELECT expires_at FROM remote_owners WHERE bot_id=? LIMIT 1", (int(root_bot_id),))
        row = await cur.fetchone()
    if not row or not row[0]:
        return False
    try:
        expiry = datetime.fromisoformat(str(row[0]).replace("Z", "+00:00"))
        if expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=timezone.utc)
        return expiry <= datetime.now(timezone.utc)
    except (TypeError, ValueError, OverflowError):
        print(f"⚠️ Invalid remote expiry value for root {root_bot_id}; treating as non-expired")
        return False


async def check_admin(update, context):
    """Strict per-bot authorization.

    Main Bot: ONLY MAIN_ADMIN_ID.
    Remote Bot: its registered owner or an admin explicitly registered
    for that exact remote scope. Main Owner receives no implicit remote access.
    """
    user = update.effective_user
    if not user:
        return False

    user_id = user.id
    bot = context.bot
    bot_id = get_bot_id(context)

    if getattr(user, "is_bot", False):
        return False

    if getattr(bot, "token", None) == MAIN_BOT_TOKEN:
        return user_id == MAIN_ADMIN_ID


    scope = await get_remote_scope(bot_id)
    if scope and await _is_remote_subscription_expired(int(scope["root_bot_id"])):
        return False
    if scope and user_id == int(scope["owner_id"]):
        return True

    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        if scope:
                                                                                 
                                                                               
                                                                              
            root_id = int(scope["root_bot_id"])
            cur = await db.execute(
                """SELECT 1 FROM admins
                   WHERE admin_id = ?
                     AND bot_id IN (
                         SELECT bot_id FROM remote_bot_links WHERE root_bot_id = ?
                         UNION SELECT ?
                     )
                   LIMIT 1""",
                (user_id, root_id, root_id),
            )
        else:
            cur = await db.execute(
                "SELECT 1 FROM admins WHERE bot_id = ? AND admin_id = ? LIMIT 1",
                (bot_id, user_id),
            )
        return await cur.fetchone() is not None


def _project_root():
    return Path(__file__).resolve().parent



LEGACY_REMOTE_STATE_TABLES = (
    "bots",
    "admins",
    "group_settings",
    "tag_ids",
    "mention_counts",
    "queued_messages",
    "auto_reply_settings",
    "remote_owners",
    "remote_bot_links",
    "remote_creation_sessions",
    "auto_reply_users",
    "auto_reply_texts",
    "fosh_status",
    "round_robin_state",
)

REMOTE_STATE_TABLES_V3 = (
    "bots",
    "admins",
    "group_settings",
    "tag_ids",
    "mention_counts",
    "queued_messages",
    "auto_reply_settings",
    "remote_owners",
    "remote_bot_links",
    "remote_creation_sessions",
    "auto_reply_users",
    "auto_reply_texts",
    "fosh_status",
    "round_robin_state",
)

REMOTE_STATE_TABLES_V4 = REMOTE_STATE_TABLES_V3 + ("reaction_settings",)
REMOTE_STATE_TABLES_V5 = REMOTE_STATE_TABLES_V4 + (
)
REMOTE_STATE_TABLES = REMOTE_STATE_TABLES_V5 + ("reaction_user_settings",)


async def _get_remote_bot_ids_from_db(db):
    cur = await db.execute(
        """
        SELECT DISTINCT b.bot_id
        FROM bots b
        LEFT JOIN remote_bot_links l ON l.bot_id = b.bot_id
        LEFT JOIN remote_owners o ON o.bot_id = b.bot_id
        WHERE b.token != ?
          AND (l.bot_id IS NOT NULL OR o.bot_id IS NOT NULL)
        ORDER BY b.bot_id
        """,
        (MAIN_BOT_TOKEN,),
    )
    return [int(row[0]) for row in await cur.fetchall()]


async def _export_remote_state_snapshot():
    """Export all persisted state belonging to non-main remote bots.

    No Python/source files, project files, or the SQLite file itself are
    included. The snapshot is JSON and is limited to DB state belonging to
    remote bots plus all their operational records.
    """
    global backup_current_path

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = Path(
        tempfile.mktemp(
            prefix=f"remote_state_{stamp}_",
            suffix=".json",
            dir=str(_project_root().parent),
        )
    )

    snapshot = {
        "backup_type": "telegram_bot_manager_remote_state_snapshot",
        "format_version": 6,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "scope": "remote_bots_only",
        "main_bot_excluded": True,
        "source_excluded": True,
        "tables": {},
    }

    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        remote_ids = await _get_remote_bot_ids_from_db(db)
        id_set = set(remote_ids)

        if remote_ids:
            ph = ",".join("?" for _ in remote_ids)

            queries = {
                "bots": (
                    f"""
                    SELECT bot_id, token, username, is_active, command_prefix
                    FROM bots
                    WHERE bot_id IN ({ph})
                    ORDER BY bot_id
                    """,
                    remote_ids,
                ),
                "admins": (
                    f"""
                    SELECT admin_id, bot_id
                    FROM admins
                    WHERE bot_id IN ({ph})
                    ORDER BY bot_id, admin_id
                    """,
                    remote_ids,
                ),
                "group_settings": (
                    f"""
                    SELECT group_id, bot_id, target_group_id, send_interval,
                           tag_symbol, reply_target_msg_id, reply_target_user_id,
                           reply_target_chat_id, round_robin_enabled, round_robin_interval
                    FROM group_settings
                    WHERE bot_id IN ({ph})
                    ORDER BY bot_id, group_id
                    """,
                    remote_ids,
                ),
                "tag_ids": (
                    f"""
                    SELECT id, user_id, bot_id, group_id
                    FROM tag_ids
                    WHERE bot_id IN ({ph})
                    ORDER BY bot_id, group_id, id
                    """,
                    remote_ids,
                ),
                "mention_counts": (
                    f"""
                    SELECT user_id, bot_id, group_id, count
                    FROM mention_counts
                    WHERE bot_id IN ({ph})
                    ORDER BY bot_id, group_id, user_id
                    """,
                    remote_ids,
                ),
                "queued_messages": (
                    f"""
                    SELECT msg_id, group_id, bot_id, content, order_index,
                           created_at, reply_to_msg_id
                    FROM queued_messages
                    WHERE bot_id IN ({ph})
                    ORDER BY bot_id, group_id, order_index, msg_id
                    """,
                    remote_ids,
                ),
                "auto_reply_settings": (
                    f"""
                    SELECT bot_id, is_enabled, scope_type, scope_group_id
                    FROM auto_reply_settings
                    WHERE bot_id IN ({ph})
                    ORDER BY bot_id
                    """,
                    remote_ids,
                ),
                "remote_owners": (
                    f"""
                    SELECT bot_id, owner_id, expires_at, max_bots, admin_limit, created_at
                    FROM remote_owners
                    WHERE bot_id IN ({ph})
                    ORDER BY bot_id
                    """,
                    remote_ids,
                ),
                "remote_bot_links": (
                    f"""
                    SELECT bot_id, root_bot_id, owner_id, created_at
                    FROM remote_bot_links
                    WHERE bot_id IN ({ph})
                    ORDER BY bot_id
                    """,
                    remote_ids,
                ),
                "auto_reply_users": (
                    f"""
                    SELECT user_id, bot_id
                    FROM auto_reply_users
                    WHERE bot_id IN ({ph})
                    ORDER BY bot_id, user_id
                    """,
                    remote_ids,
                ),
                "auto_reply_texts": (
                    f"""
                    SELECT text_id, content, bot_id
                    FROM auto_reply_texts
                    WHERE bot_id IN ({ph})
                    ORDER BY bot_id, text_id
                    """,
                    remote_ids,
                ),
                "fosh_status": (
                    f"""
                    SELECT group_id, bot_id, is_sending
                    FROM fosh_status
                    WHERE bot_id IN ({ph})
                    ORDER BY bot_id, group_id
                    """,
                    remote_ids,
                ),
                "round_robin_state": (
                    f"""
                    SELECT group_id, scope_root_id, last_bot_id, last_send_time
                    FROM round_robin_state
                    WHERE scope_root_id IN ({ph})
                    ORDER BY scope_root_id, group_id
                    """,
                    remote_ids,
                ),
            }

            for table, (query, params) in queries.items():
                cur = await db.execute(query, params)
                rows = await cur.fetchall()
                cols = [d[0] for d in cur.description]
                snapshot["tables"][table] = [
                    dict(zip(cols, row)) for row in rows
                ]
        account_scope_ids = list(remote_ids)
        main_bot_cur = await db.execute(
            "SELECT bot_id FROM bots WHERE token = ? LIMIT 1", (MAIN_BOT_TOKEN,)
        )
        main_bot_row = await main_bot_cur.fetchone()
        if main_bot_row:
            account_scope_ids.append(int(main_bot_row[0]))
        account_scope_ids = sorted(set(account_scope_ids))

        # All new reaction settings are keyed by remote root, not by individual bot.
        if account_scope_ids:
            account_ph = ",".join("?" for _ in account_scope_ids)
            for table, query in {
                "reaction_targets": f"SELECT root_bot_id, owner_id, chat_id, user_id, created_at FROM reaction_targets WHERE root_bot_id IN ({account_ph}) ORDER BY root_bot_id, chat_id, user_id",
            }.items():
                cur = await db.execute(query, account_scope_ids)
                rows = await cur.fetchall()
                cols = [d[0] for d in cur.description]
                snapshot["tables"][table] = [dict(zip(cols, row)) for row in rows]
        else:
            snapshot["tables"]["reaction_targets"] = []

        # Preserve how much subscription time was left at snapshot creation,
        # rather than restoring an already-stale absolute expiry timestamp.
        snapshot_now = datetime.now(timezone.utc)
        for remote_row in snapshot["tables"].get("remote_owners", []):
            expiry = remote_row.get("expires_at")
            remaining = None
            if expiry:
                try:
                    parsed = datetime.fromisoformat(str(expiry).replace("Z", "+00:00"))
                    if parsed.tzinfo is None:
                        parsed = parsed.replace(tzinfo=timezone.utc)
                    remaining = max(0, int((parsed - snapshot_now).total_seconds()))
                except (TypeError, ValueError, OverflowError):
                    remaining = None
            remote_row["subscription_remaining_seconds"] = remaining

        owner_ids = {
            int(row["owner_id"])
            for row in snapshot["tables"].get("remote_owners", [])
            if row.get("owner_id") is not None
        }
        if owner_ids:
            ph = ",".join("?" for _ in owner_ids)
            cur = await db.execute(
                f"""
                SELECT admin_id, target_user_id, created_at
                FROM remote_creation_sessions
                WHERE admin_id IN ({ph})
                ORDER BY admin_id
                """,
                list(owner_ids),
            )
            rows = await cur.fetchall()
            cols = [d[0] for d in cur.description]
            snapshot["tables"]["remote_creation_sessions"] = [
                dict(zip(cols, row)) for row in rows
            ]
        else:
            snapshot["tables"]["remote_creation_sessions"] = []

        for table in REMOTE_STATE_TABLES:
            snapshot["tables"].setdefault(table, [])

    snapshot["counts"] = {
        table: len(rows)
        for table, rows in snapshot["tables"].items()
    }
    snapshot["remote_bot_ids"] = remote_ids

    payload = json.dumps(snapshot, ensure_ascii=False, indent=2)
    temp_path = path.with_suffix(path.suffix + ".tmp")
    temp_path.write_text(payload, encoding="utf-8")
    temp_path.replace(path)
    # Verify the exact bytes before they are sent as a backup.
    json.loads(path.read_text(encoding="utf-8"))
    backup_current_path = str(path)
    return path, snapshot


async def _send_full_backup(reason="scheduled"):
    """Send ONLY the remote-state snapshot to Main Admin."""
    global backup_current_path

    if backup_current_path:
        try:
            Path(backup_current_path).unlink(missing_ok=True)
        except Exception as e:
            print(f"⚠️ Previous remote snapshot cleanup failed: {e}")
        backup_current_path = None

    path, snapshot = await _export_remote_state_snapshot()

    try:
        with path.open("rb") as fh:
            await bot_manager.applications[MAIN_BOT_TOKEN].bot.send_document(
                chat_id=MAIN_ADMIN_ID,
                document=fh,
                filename=path.name,
                caption=(
                    "🗄️ Snapshot کامل وضعیت ریموت‌ها\n"
                    "📌 بدون سورس و فایل‌های پروژه\n"
                    f"🤖 ریموت‌ها: {len(snapshot['remote_bot_ids'])}\n"
                    f"💬 فحش‌ها/صف: {snapshot['counts'].get('queued_messages', 0)}\n"
                    f"👑 ادمین‌ها: {snapshot['counts'].get('admins', 0)}\n"
                    f"🎯 تنظیمات گروه: {snapshot['counts'].get('group_settings', 0)}\n"
                    f"🏷️ تگ‌ها: {snapshot['counts'].get('tag_ids', 0)}\n"
                    f"🤖 Auto Reply: {snapshot['counts'].get('auto_reply_users', 0)} کاربر / "
                    f"{snapshot['counts'].get('auto_reply_texts', 0)} متن\n"
                    f"▶️ FOSH State: {snapshot['counts'].get('fosh_status', 0)}\n"
                    f"🔄 Round Robin: {snapshot['counts'].get('round_robin_state', 0)}\n"
                        f"⏱️ {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
                ),
            )
        print(f"✅ Remote state snapshot sent to Main Admin: {path}")
    except Exception:
        try:
            path.unlink(missing_ok=True)
        finally:
            backup_current_path = None
        raise
    return path


async def _stop_remote_runtime_bots(tokens):
    """Stop only restored remote bots. Main Bot remains online."""
    for token in list(tokens):
        if not token or token == MAIN_BOT_TOKEN:
            continue

        app = bot_manager.applications.get(token)
        if app is None:
            continue

        bot_id = app.bot_data.get("bot_id")
        if bot_id is not None:
            for key in [k for k in list(_fosh_tasks) if k[0] == int(bot_id)]:
                try:
                    await _stop_fosh_task(*key)
                except Exception:
                    pass

        try:
            await bot_manager.stop_application(app)
        except Exception as e:
            print(f"⚠️ Remote stop failed for {token}: {e}")

        bot_manager.applications.pop(token, None)


async def _restore_remote_state_snapshot(snapshot):
    """Replace current remote state with the snapshot and restart those bots."""
    if snapshot.get("backup_type") != "telegram_bot_manager_remote_state_snapshot":
        raise ValueError("این فایل Snapshot ریموت معتبر نیست.")

    snapshot_version = int(snapshot.get("format_version", 0))
    if snapshot_version not in (2, 3, 4, 5, 6):
        raise ValueError("نسخه Snapshot پشتیبانی نمی‌شود.")

    if snapshot.get("main_bot_excluded") is not True:
        raise ValueError("Snapshot امن نیست: Main Bot باید خارج از Snapshot باشد.")

    tables = snapshot.get("tables")
    if not isinstance(tables, dict):
        raise ValueError("ساختار Snapshot خراب است.")

    if snapshot_version >= 6:
        required_tables = REMOTE_STATE_TABLES
    elif snapshot_version == 5:
        required_tables = REMOTE_STATE_TABLES_V5
    elif snapshot_version == 4:
        required_tables = REMOTE_STATE_TABLES_V4
    elif snapshot_version == 3:
        required_tables = REMOTE_STATE_TABLES_V3
    else:
        required_tables = LEGACY_REMOTE_STATE_TABLES
    for table in required_tables:
        if table not in tables or not isinstance(tables[table], list):
            raise ValueError(f"بخش {table} در Snapshot وجود ندارد.")
                                                                                
                                                                      
    tables.setdefault("reaction_settings", [])
    tables.setdefault("reaction_targets", [])
    tables.setdefault("reaction_user_settings", [])

    bots = tables["bots"]
    restored_ids = {int(row["bot_id"]) for row in bots}
    if not bots:
        restored_ids = set()

    for row in bots:
        if not row.get("token") or str(row["token"]) == MAIN_BOT_TOKEN:
            raise ValueError("Snapshot شامل Token نامعتبر یا Main Bot است.")

    current_tokens = []
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        current_ids = await _get_remote_bot_ids_from_db(db)
        if current_ids:
            ph = ",".join("?" for _ in current_ids)
            cur = await db.execute(
                f"SELECT token FROM bots WHERE bot_id IN ({ph})",
                current_ids,
            )
            current_tokens = [row[0] for row in await cur.fetchall()]

    await _stop_remote_runtime_bots(current_tokens)

    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        await db.execute("PRAGMA foreign_keys = OFF")
        await db.execute("DELETE FROM reaction_settings")
        await db.execute("DELETE FROM reaction_targets")
        await db.execute("DELETE FROM reaction_user_settings")

        current_ids = await _get_remote_bot_ids_from_db(db)
        if current_ids:
            ph = ",".join("?" for _ in current_ids)

            delete_map = {
                "admins": "bot_id",
                "group_settings": "bot_id",
                "tag_ids": "bot_id",
                "mention_counts": "bot_id",
                "queued_messages": "bot_id",
                "auto_reply_settings": "bot_id",
                "remote_bot_links": "bot_id",
                "auto_reply_users": "bot_id",
                "auto_reply_texts": "bot_id",
                "fosh_status": "bot_id",
                "bots": "bot_id",
            }

            for table, col in delete_map.items():
                await db.execute(
                    f"DELETE FROM {table} WHERE {col} IN ({ph})",
                    current_ids,
                )

            await db.execute(
                f"DELETE FROM round_robin_state WHERE scope_root_id IN ({ph})",
                current_ids,
            )

            cur = await db.execute(
                f"""
                SELECT DISTINCT owner_id
                FROM remote_owners
                WHERE bot_id IN ({ph})
                """,
                current_ids,
            )
            old_owner_ids = [int(row[0]) for row in await cur.fetchall()]
            if old_owner_ids:
                oph = ",".join("?" for _ in old_owner_ids)
                await db.execute(
                    f"DELETE FROM remote_creation_sessions "
                    f"WHERE admin_id IN ({oph})",
                    old_owner_ids,
                )

            await db.execute(
                f"DELETE FROM remote_owners WHERE bot_id IN ({ph})",
                current_ids,
            )

        for row in tables["bots"]:
            await db.execute(
                """
                INSERT OR REPLACE INTO bots
                (bot_id, token, username, is_active, command_prefix)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    int(row["bot_id"]),
                    str(row["token"]),
                    row.get("username"),
                    int(row.get("is_active", 1)),
                    row.get("command_prefix") or "!",
                ),
            )

        for row in tables["remote_owners"]:
            await db.execute(
                """
                INSERT OR REPLACE INTO remote_owners
                (bot_id, owner_id, expires_at, max_bots, admin_limit, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    int(row["bot_id"]),
                    int(row["owner_id"]),
                    (
                        (datetime.now(timezone.utc) + timedelta(seconds=max(0, int(row["subscription_remaining_seconds"]))))
                        .replace(tzinfo=None).strftime("%Y-%m-%d %H:%M:%S")
                        if row.get("subscription_remaining_seconds") is not None
                        else row.get("expires_at")
                    ),
                    row.get("max_bots", 1),
                    row.get("admin_limit", 1),
                    row.get("created_at"),
                ),
            )

        for row in tables["remote_bot_links"]:
            await db.execute(
                """
                INSERT OR REPLACE INTO remote_bot_links
                (bot_id, root_bot_id, owner_id, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (
                    int(row["bot_id"]),
                    int(row["root_bot_id"]),
                    int(row["owner_id"]),
                    row.get("created_at"),
                ),
            )

        for row in tables.get("reaction_settings", []):
            await db.execute(
                """INSERT OR REPLACE INTO reaction_settings
                   (root_bot_id, owner_id, emojis_json, updated_at)
                   VALUES (?, ?, ?, ?)""",
                (
                    int(row["root_bot_id"]),
                    int(row["owner_id"]),
                    str(row["emojis_json"]),
                    row.get("updated_at"),
                ),
            )

        for row in tables.get("reaction_user_settings", []):
            await db.execute(
                """INSERT OR REPLACE INTO reaction_user_settings
                   (root_bot_id, owner_id, chat_id, user_id, emojis_json, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (int(row["root_bot_id"]), int(row["owner_id"]), int(row["chat_id"]),
                 int(row["user_id"]), str(row.get("emojis_json") or "[]"), row.get("updated_at")),
            )


        for row in tables["admins"]:
            await db.execute(
                """
                INSERT OR IGNORE INTO admins (admin_id, bot_id)
                VALUES (?, ?)
                """,
                (int(row["admin_id"]), int(row["bot_id"])),
            )

        for row in tables["group_settings"]:
            await db.execute(
                """
                INSERT OR REPLACE INTO group_settings
                (group_id, bot_id, target_group_id, send_interval,
                 tag_symbol, reply_target_msg_id, reply_target_user_id,
                 reply_target_chat_id, round_robin_enabled, round_robin_interval)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(row["group_id"]),
                    int(row["bot_id"]),
                    row.get("target_group_id"),
                    float(row.get("send_interval") or 1.0),
                    row.get("tag_symbol") or "𒀽",
                    row.get("reply_target_msg_id"),
                    row.get("reply_target_user_id"),
                    row.get("reply_target_chat_id"),
                    int(row.get("round_robin_enabled", 0) or 0),
                    float(row.get("round_robin_interval") or 1.0),
                ),
            )

        for row in tables["tag_ids"]:
            await db.execute(
                """
                INSERT OR REPLACE INTO tag_ids
                (id, user_id, bot_id, group_id)
                VALUES (?, ?, ?, ?)
                """,
                (
                    int(row["id"]),
                    int(row["user_id"]),
                    int(row["bot_id"]),
                    int(row["group_id"]),
                ),
            )

        for row in tables["mention_counts"]:
            await db.execute(
                """
                INSERT OR REPLACE INTO mention_counts
                (user_id, bot_id, group_id, count)
                VALUES (?, ?, ?, ?)
                """,
                (
                    int(row["user_id"]),
                    int(row["bot_id"]),
                    int(row["group_id"]),
                    int(row["count"] or 0),
                ),
            )

        for row in tables["queued_messages"]:
            await db.execute(
                """
                INSERT OR REPLACE INTO queued_messages
                (msg_id, group_id, bot_id, content, order_index,
                 created_at, reply_to_msg_id)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(row["msg_id"]),
                    int(row["group_id"]),
                    int(row["bot_id"]),
                    row.get("content", ""),
                    int(row.get("order_index") or 0),
                    row.get("created_at"),
                    row.get("reply_to_msg_id"),
                ),
            )

        for row in tables["auto_reply_settings"]:
            await db.execute(
                """
                INSERT OR REPLACE INTO auto_reply_settings
                (bot_id, is_enabled, scope_type, scope_group_id)
                VALUES (?, ?, ?, ?)
                """,
                (
                    int(row["bot_id"]),
                    int(row.get("is_enabled", 0)),
                    row.get("scope_type", "group"),
                    row.get("scope_group_id"),
                ),
            )

        for row in tables["auto_reply_users"]:
            await db.execute(
                """
                INSERT OR IGNORE INTO auto_reply_users
                (user_id, bot_id)
                VALUES (?, ?)
                """,
                (int(row["user_id"]), int(row["bot_id"])),
            )

        for row in tables["auto_reply_texts"]:
            await db.execute(
                """
                INSERT OR REPLACE INTO auto_reply_texts
                (text_id, content, bot_id)
                VALUES (?, ?, ?)
                """,
                (
                    int(row["text_id"]),
                    row.get("content", ""),
                    int(row["bot_id"]),
                ),
            )

        for row in tables["fosh_status"]:
            await db.execute(
                """
                INSERT OR REPLACE INTO fosh_status
                (group_id, bot_id, is_sending)
                VALUES (?, ?, ?)
                """,
                (
                    int(row["group_id"]),
                    int(row["bot_id"]),
                    int(row.get("is_sending", 0)),
                ),
            )

        for row in tables["round_robin_state"]:
            await db.execute(
                """
                INSERT OR REPLACE INTO round_robin_state
                (group_id, scope_root_id, last_bot_id, last_send_time)
                VALUES (?, ?, ?, ?)
                """,
                (
                    int(row["group_id"]),
                    int(row["scope_root_id"]),
                    int(row["last_bot_id"]),
                    row.get("last_send_time"),
                ),
            )

        for row in tables["remote_creation_sessions"]:
            await db.execute(
                """
                INSERT OR REPLACE INTO remote_creation_sessions
                (admin_id, target_user_id, created_at)
                VALUES (?, ?, ?)
                """,
                (
                    int(row["admin_id"]),
                    row.get("target_user_id"),
                    row.get("created_at"),
                ),
            )

        await db.commit()

    started = 0
    failed = []

    expired_roots = set()
    for row in bots:
        if not int(row.get("is_active", 1)):
            continue

        bid = int(row["bot_id"])
        scope = await get_remote_scope(bid)
        if scope:
            root_id = int(scope["root_bot_id"])
            if root_id not in expired_roots and await _is_remote_subscription_expired(root_id):
                expired_roots.add(root_id)
                await set_remote_scope_active(root_id, False)
                print(f"⏭️ Snapshot restore skipped expired remote root={root_id}")
            if root_id in expired_roots:
                continue

        token = str(row["token"])
        if token == MAIN_BOT_TOKEN:
            continue

        try:
            ok = await bot_manager.add_bot(token, int(row["bot_id"]))
            if ok:
                started += 1
            else:
                failed.append(int(row["bot_id"]))
        except Exception as e:
            print(
                f"❌ Restored remote start failed "
                f"(bot_id={row['bot_id']}): {type(e).__name__}: {e}"
            )
            failed.append(int(row["bot_id"]))

    for row in tables["fosh_status"]:
        if not int(row.get("is_sending", 0)):
            continue

        bid = int(row["bot_id"])
        gid = int(row["group_id"])

        app = next(
            (
                a for a in bot_manager.applications.values()
                if int(a.bot_data.get("bot_id", -1)) == bid
            ),
            None,
        )

        if app is None:
            continue

        try:
            await _start_fosh_task(bid, gid, app)
        except Exception as e:
            print(
                f"⚠️ FOSH restore failed for bot={bid}, group={gid}: "
                f"{type(e).__name__}: {e}"
            )

    return {
        "remote_bots": len(bots),
        "admins": len(tables["admins"]),
        "queued_messages": len(tables["queued_messages"]),
        "group_settings": len(tables["group_settings"]),
        "tag_ids": len(tables["tag_ids"]),
        "fosh_states": len(tables["fosh_status"]),
        "started": started,
        "failed": failed,
    }


async def backup_scheduler():
    """Periodic Remote State Snapshot backup.

    The scheduler intentionally sends the same remote-state-only snapshot as
    manual !backup. No source/project files are included.
    """
    while True:
        try:
            interval = globals().get(
                "BACKUP_INTERVAL_SECONDS",
                globals().get("BACKUP_RETENTION_SECONDS", 3600),
            )
            interval = max(int(interval or 3600), 300)

            await asyncio.sleep(interval)

            try:
                await _send_full_backup("scheduled")
            except asyncio.CancelledError:
                raise
            except Exception as e:
                print(
                    f"❌ Scheduled remote snapshot failed: "
                    f"{type(e).__name__}: {e}"
                )
        except asyncio.CancelledError:
            return
        except Exception as e:
            print(
                f"❌ Backup scheduler error: "
                f"{type(e).__name__}: {e}"
            )
            await asyncio.sleep(300)


async def h_backup(update, context, args=""):
    """Main-admin-only remote state snapshot backup/restore."""
    if getattr(context.bot, "token", None) != MAIN_BOT_TOKEN or not is_main_private(update):
        return

    reply = update.effective_message.reply_to_message

    if reply and reply.document:
        await reply_styled(update.effective_message, 
            "⏳ در حال خواندن Snapshot ریموت‌ها..."
        )

        source = Path(
            tempfile.mktemp(
                prefix="remote_snapshot_restore_",
                suffix=".json",
                dir=str(_project_root().parent),
            )
        )

        try:
            tg_file = await reply.document.get_file()
            await tg_file.download_to_drive(custom_path=str(source))

            try:
                snapshot = json.loads(source.read_text(encoding="utf-8"))
            except Exception as e:
                raise ValueError(
                    f"فایل Snapshot معتبر نیست: {type(e).__name__}"
                )

            if snapshot.get("backup_type") != "telegram_bot_manager_remote_state_snapshot":
                raise ValueError(
                    "این فایل Snapshot جدید ریموت‌ها نیست."
                )

            tables = snapshot.get("tables") or {}
            await reply_styled(update.effective_message, 
                "✅ Snapshot معتبر است.\n\n"
                f"🤖 ریموت‌ها: {len(tables.get('bots', []))}\n"
                f"👑 ادمین‌ها: {len(tables.get('admins', []))}\n"
                f"💬 فحش‌ها/صف: {len(tables.get('queued_messages', []))}\n"
                f"📍 تنظیمات گروه و مقصد: {len(tables.get('group_settings', []))}\n"
                f"🏷️ تگ‌ها: {len(tables.get('tag_ids', []))}\n"
                f"▶️ وضعیت FOSH: {len(tables.get('fosh_status', []))}\n"
                f"🔄 Round Robin: {len(tables.get('round_robin_state', []))}\n"
                f"🎭 تنظیمات واکنش: {len(tables.get('reaction_settings', []))}\n"
                "🔄 همین وضعیت جایگزین می‌شود؛ سورس و Main Bot دست‌نخورده می‌مانند. فایل‌های ورود اکانت داخل Snapshot نیستند."
            )

            result = await _restore_remote_state_snapshot(snapshot)

            await reply_styled(update.effective_message, 
                "✅ Snapshot ریموت‌ها کامل Restore شد.\n\n"
                f"🤖 ریموت‌های ذخیره‌شده: {result['remote_bots']}\n"
                f"👑 ادمین‌ها: {result['admins']}\n"
                f"💬 فحش‌ها/صف: {result['queued_messages']}\n"
                f"📍 تنظیمات گروه: {result['group_settings']}\n"
                f"🏷️ تگ‌ها: {result['tag_ids']}\n"
                f"▶️ FOSH State: {result['fosh_states']}\n"
                f"🚀 ریموت‌های اجراشده: {result['started']}\n"
                f"⚠️ ریموت‌های اجرا نشده: {len(result['failed'])}\n"
                f"🎭 تنظیمات واکنش بازیابی‌شده: {len(tables.get('reaction_settings', []))}\n"
                "✅ Main Bot و سورس تغییر نکردند."
            )

        except Exception as e:
            print(f"❌ Remote state restore failed: {type(e).__name__}: {e}")
            try:
                await reply_styled(update.effective_message, 
                    f"❌ بازیابی انجام نشد: {type(e).__name__}: {str(e)[:800]}"
                )
            except Exception:
                pass
        finally:
            try:
                source.unlink(missing_ok=True)
            except Exception:
                pass
        return

    try:
        await _send_full_backup("manual")
        await reply_styled(update.effective_message, 
            "✅ Snapshot کامل وضعیت ریموت‌ها به پیوی Owner اصلی ارسال شد.\n"
            "📌 بدون سورس و فایل‌های پروژه."
        )
    except Exception as e:
        await reply_styled(update.effective_message, 
            f"❌ ساخت Snapshot انجام نشد: {type(e).__name__}: {str(e)[:700]}"
        )



                                                                               
                                                                             
                                                                                
user_command_claims = {}

async def _owned_remote_root(update, context):
    """Return scope root for its Owner or Main Owner when explicitly toggled as admin."""
    user = update.effective_user
    if not user or getattr(user, "is_bot", False):
        return None
    if getattr(context.bot, "token", None) == MAIN_BOT_TOKEN:
        return get_bot_id(context) if int(user.id) == int(MAIN_ADMIN_ID) else None
    scope = await get_remote_scope(get_bot_id(context))
    if not scope:
        return None
    try:
        root_id = int(scope["root_bot_id"])
        owner_id = int(scope["owner_id"])
        if owner_id == int(user.id):
            return root_id
        # Main Owner has no implicit rights in other remotes. The main panel
        # must explicitly grant an admin row for this exact scope first.
        if int(user.id) != int(MAIN_ADMIN_ID):
            return None
        scoped_ids = sorted(set(await get_remote_bot_ids(root_id, include_root=True) + [root_id]))
        if not scoped_ids:
            return None
        placeholders = ",".join("?" for _ in scoped_ids)
        async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
            cur = await db.execute(
                f"SELECT 1 FROM admins WHERE admin_id=? AND bot_id IN ({placeholders}) LIMIT 1",
                (int(MAIN_ADMIN_ID), *scoped_ids),
            )
            return root_id if await cur.fetchone() else None
    except (TypeError, ValueError, KeyError):
        return None


def _claim_user_command(root_bot_id, chat_id, message_id, command):
    """Deduplicate one group command delivered to several sibling remote bots."""
    now = time.monotonic()
    for key, stamp in list(user_command_claims.items()):
        if now - stamp > 300:
            user_command_claims.pop(key, None)
    key = (int(root_bot_id), int(chat_id), int(message_id), str(command))
    if key in user_command_claims:
        return False
    user_command_claims[key] = now
    return True


async def _get_saved_reaction_emojis(root_bot_id, owner_id, chat_id=None, user_id=None):
    """Get scope-wide target emojis, falling back to existing chat-specific/legacy settings."""
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        db.row_factory = aiosqlite.Row
        if chat_id is not None and user_id is not None:
            # Prefer the remote-wide setting; fall back to a legacy chat-specific
            # pool so existing configurations continue to work.
            cur = await db.execute(
                """SELECT owner_id, emojis_json FROM reaction_user_settings
                   WHERE root_bot_id=? AND chat_id IN (?, 0) AND user_id=?
                   ORDER BY CASE WHEN chat_id=0 THEN 0 ELSE 1 END LIMIT 1""",
                (int(root_bot_id), int(chat_id), int(user_id)),
            )
            row = await cur.fetchone()
            if row and int(row["owner_id"]) == int(owner_id):
                try:
                    values = json.loads(row["emojis_json"] or "[]")
                except (TypeError, ValueError, json.JSONDecodeError):
                    values = []
                if isinstance(values, list):
                    cleaned = [str(value) for value in values if isinstance(value, str) and value.strip()]
                    if cleaned:
                        return cleaned

        cur = await db.execute(
            "SELECT owner_id, emojis_json FROM reaction_settings WHERE root_bot_id = ? LIMIT 1",
            (int(root_bot_id),),
        )
        row = await cur.fetchone()
    if not row or int(row["owner_id"]) != int(owner_id):
        return []
    try:
        values = json.loads(row["emojis_json"])
    except (TypeError, ValueError, json.JSONDecodeError):
        return []
    if not isinstance(values, list):
        return []
    return [str(value) for value in values if isinstance(value, str) and value.strip()]


async def _save_reaction_emojis(root_bot_id, owner_id, emojis, chat_id=None, user_id=None):
    emojis_json = json.dumps(list(emojis), ensure_ascii=False)
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        if chat_id is not None and user_id is not None:
            await db.execute(
                """INSERT OR REPLACE INTO reaction_user_settings
                   (root_bot_id, owner_id, chat_id, user_id, emojis_json, updated_at)
                   VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)""",
                (int(root_bot_id), int(owner_id), int(chat_id), int(user_id), emojis_json),
            )
        else:
            # Backward-compatible remote default, used only when no target is supplied.
            await db.execute(
                """INSERT OR REPLACE INTO reaction_settings
                   (root_bot_id, owner_id, emojis_json, updated_at)
                   VALUES (?, ?, ?, CURRENT_TIMESTAMP)""",
                (int(root_bot_id), int(owner_id), emojis_json),
            )
        await db.commit()


async def _get_active_bots_for_root(root_bot_id):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        cur = await db.execute(
            """SELECT DISTINCT b.bot_id, b.token, b.username
               FROM bots b
               LEFT JOIN remote_bot_links l ON l.bot_id = b.bot_id
               WHERE (l.root_bot_id = ? OR b.bot_id = ?)
                 AND b.is_active = 1
               ORDER BY b.bot_id""",
            (int(root_bot_id), int(root_bot_id)),
        )
        return await cur.fetchall()


async def _get_active_bot_clients_for_root(root_bot_id, context):
    """Resolve only loaded Bot API clients belonging to this exact remote root."""
    bot_rows = await _get_active_bots_for_root(root_bot_id)
    applications = getattr(bot_manager, "applications", {}) if bot_manager else {}
    clients = []
    for bot_id, token, username in bot_rows:
        app = applications.get(token)
        bot = getattr(app, "bot", None) if app is not None else None
        if bot is None and getattr(context.bot, "token", None) == token:
            bot = context.bot
        if bot is not None and callable(getattr(bot, "set_message_reaction", None)):
            clients.append((int(bot_id), username, bot))
    return clients


async def _canonical_scope_owner_id(root_bot_id, fallback_user_id):
    """Settings remain keyed to the real remote owner even when Main Owner is delegated admin."""
    scope = await get_remote_scope(int(root_bot_id))
    return int(scope["owner_id"]) if scope else int(fallback_user_id)


async def _save_reaction_target(table, root_bot_id, owner_id, chat_id, user_id):
    if table != "reaction_targets":
        raise ValueError("invalid reaction target table")
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        await db.execute(
            f"INSERT OR REPLACE INTO {table} (root_bot_id, owner_id, chat_id, user_id) VALUES (?, ?, ?, ?)",
            (int(root_bot_id), int(owner_id), int(chat_id), int(user_id)),
        )
        await db.commit()


async def _delete_reaction_target(table, root_bot_id, chat_id, user_id):
    if table != "reaction_targets":
        raise ValueError("invalid reaction target table")
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        await db.execute(
            f"DELETE FROM {table} WHERE root_bot_id = ? AND user_id = ?",
            (int(root_bot_id), int(user_id)),
        )
        await db.commit()


async def _get_reaction_targets(table, root_bot_id, chat_id, owner_id):
    if table != "reaction_targets":
        raise ValueError("invalid reaction target table")
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        cur = await db.execute(
            f"SELECT user_id FROM {table} WHERE root_bot_id = ? AND chat_id = ? AND owner_id = ? ORDER BY user_id",
            (int(root_bot_id), int(chat_id), int(owner_id)),
        )
        return [int(row[0]) for row in await cur.fetchall()]








async def _get_active_bot_clients_global(context):
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        cur = await db.execute(
            "SELECT bot_id, token, username FROM bots WHERE is_active=1 AND token != ? ORDER BY bot_id",
            (MAIN_BOT_TOKEN,),
        )
        rows = await cur.fetchall()
    applications = getattr(bot_manager, "applications", {}) if bot_manager else {}
    clients = []
    for bot_id, token, username in rows:
        app = applications.get(token)
        bot = getattr(app, "bot", None) if app else None
        if bot is None and getattr(context.bot, "token", None) == token:
            bot = context.bot
        if bot is not None and callable(getattr(bot, "set_message_reaction", None)):
            clients.append((int(bot_id), username, bot))
    return clients


async def _apply_standard_reactions(root_bot_id, chat_id, message_id, owner_id, context, target_user_id=None):
    """Apply one random ordinary reaction from this target's pool with every active remote bot."""
    emojis = await _get_saved_reaction_emojis(
        root_bot_id, owner_id, chat_id=chat_id, user_id=target_user_id
    )
    if not emojis:
        return {"success": 0, "failed": 0, "total": 0}
    clients = await _get_active_bot_clients_for_root(root_bot_id, context)
    if not clients:
        return {"success": 0, "failed": 0, "total": 0}
    try:
        from telegram import ReactionTypeEmoji
    except ImportError:
        return {"success": 0, "failed": len(clients), "total": len(clients)}

    # Each bot has its own one-reaction slot. Assign independently; if there are
    # enough emojis, avoid duplicate choices across the remote for this message.
    if len(emojis) >= len(clients):
        assignments = random.sample(emojis, k=len(clients))
    else:
        assignments = [random.choice(emojis) for _ in clients]

    success = failed = 0
    for (bot_id, username, bot), emoji in zip(clients, assignments):
        try:
            await bot.set_message_reaction(
                chat_id=int(chat_id), message_id=int(message_id),
                reaction=[ReactionTypeEmoji(emoji=emoji)], is_big=False,
            )
            success += 1
        except asyncio.CancelledError:
            raise
        except Exception as error:
            failed += 1
            label = f"@{username}" if username else str(bot_id)
            print(
                f"⚠️ ordinary reaction failed (bot={label}, bot_id={bot_id}, "
                f"chat_id={chat_id}, message_id={message_id}, emoji={emoji}): "
                f"{type(error).__name__}: {error}"
            )
        await asyncio.sleep(random.uniform(0.06, 0.12))
    return {"success": success, "failed": failed, "total": len(clients)}




async def _maybe_react_to_incoming_message(update, context, message):
    """Persistent ordinary-reaction listener, scoped to the current remote."""
    chat = update.effective_chat
    user = update.effective_user
    if not chat or chat.type not in ("group", "supergroup") or not user or getattr(user, "is_bot", False):
        return
    if not (message.text or message.caption or message.photo or message.video or message.animation
            or message.sticker or message.document or message.audio or message.voice or message.video_note
            or message.contact or message.location or message.venue or message.poll or message.dice or message.game):
        return
    current_scope = await get_remote_scope(get_bot_id(context))
    if not current_scope:
        return
    root_id = int(current_scope["root_bot_id"])
    root_scope = await get_remote_scope(root_id)
    owner_id = int(root_scope["owner_id"] if root_scope else current_scope["owner_id"])
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        cur = await db.execute(
            "SELECT 1 FROM reaction_targets WHERE root_bot_id=? AND owner_id=? AND chat_id IN (?, 0) AND user_id=? LIMIT 1",
            (root_id, owner_id, int(chat.id), int(user.id)),
        )
        normal_target = await cur.fetchone() is not None
    if normal_target and _claim_user_command(root_id, chat.id, message.message_id, "auto_standard_reaction"):
        result = await _apply_standard_reactions(
            root_id, chat.id, message.message_id, owner_id, context,
            target_user_id=int(user.id),
        )
        if not result["total"]:
            print(
                f"⚠️ auto reaction has no active bot clients or emoji pool "
                f"(root={root_id}, chat={chat.id}, target={user.id})"
            )
        elif not result["success"]:
            print(
                f"⚠️ auto reaction failed on every bot "
                f"(root={root_id}, chat={chat.id}, target={user.id}, "
                f"failed={result['failed']}/{result['total']})"
            )




async def _resolve_target_user(message, args):
    if message.reply_to_message and message.reply_to_message.from_user:
        target_user = message.reply_to_message.from_user
        if not getattr(target_user, "is_bot", False):
            return int(target_user.id)
        return None
    raw = (args or "").strip()
    return int(raw) if raw.isdigit() and int(raw) > 0 else None


async def h_setreaction(update, context, args=""):
    """Set a remote-scope-wide emoji pool for the selected user."""
    message = update.effective_message
    chat = update.effective_chat
    user = update.effective_user
    root_id = await _owned_remote_root(update, context)
    if root_id is None or user is None:
        await reply_styled(message, "⛔ فقط Owner همان ریموت می‌تواند از !setreaction استفاده کند.", parse_mode=None)
        return
    if not chat or chat.type not in ("group", "supergroup"):
        await reply_styled(message, "!setreaction را داخل همان گروه مقصد اجرا کنید.", parse_mode=None)
        return
    if not _claim_user_command(root_id, chat.id, message.message_id, "setreaction"):
        return

    config_owner_id = await _canonical_scope_owner_id(root_id, user.id)
    target_id = None
    if message.reply_to_message and message.reply_to_message.from_user:
        target_user = message.reply_to_message.from_user
        target_id = None if getattr(target_user, "is_bot", False) else int(target_user.id)
        emoji_tokens = (args or "").split()
    else:
        parts = (args or "").split()
        numeric = [part for part in parts if part.isdigit()]
        target_id = int(numeric[-1]) if numeric else None
        emoji_tokens = [part for part in parts if not part.isdigit()]

    if not target_id:
        await reply_styled(
            message,
            "روی پیام کاربر موردنظر ریپلای کنید و بفرستید: !setreaction 😄 😘 ❤️\n"
            "یا شناسهٔ کاربر را وارد کنید: !setreaction 😄 😘 [User ID]",
            parse_mode=None,
        )
        return

    emojis = []
    for emoji in emoji_tokens:
        if not any(ord(ch) > 127 for ch in emoji):
            await reply_styled(message, f"{emoji} ایموجی معتبر نیست؛ فقط ایموجی‌ها را ارسال کنید.", parse_mode=None)
            return
        if emoji not in emojis:
            emojis.append(emoji)

    if emojis:
        await _save_reaction_emojis(
            root_id, config_owner_id, emojis, chat_id=0, user_id=target_id
        )
    else:
        emojis = await _get_saved_reaction_emojis(
            root_id, config_owner_id, chat_id=chat.id, user_id=target_id
        )

    if not emojis:
        await reply_styled(
            message,
            "برای این کاربر ایموجی ثبت نشده است. روی پیام او ریپلای کنید و بنویسید: !setreaction 😄 😘 ❤️",
            parse_mode=None,
        )
        return

    await _save_reaction_target("reaction_targets", root_id, config_owner_id, 0, target_id)
    if message.reply_to_message:
        await _apply_standard_reactions(
            root_id, chat.id, message.reply_to_message.message_id,
            config_owner_id, context, target_user_id=target_id,
        )
    await reply_styled(message, "✅ در همهٔ گروه‌هایی که ریموت خودت حضور دارد ثبت شد.", parse_mode=None)









async def h_delreactiontarget(update, context, args=""):
    message, chat, user = update.effective_message, update.effective_chat, update.effective_user
    root_id = await _owned_remote_root(update, context)
    target_id = await _resolve_target_user(message, args)
    if root_id is None or not user or not chat or not target_id:
        await reply_styled(message, "استفاده: !delreactiontarget [User ID] یا ریپلای روی پیام کاربر.", parse_mode=None); return
    if not _claim_user_command(root_id, chat.id, message.message_id, "delreactiontarget"):
        return
    await _delete_reaction_target("reaction_targets", root_id, chat.id, target_id)
    await reply_styled(message, "✅ حذف شد.", parse_mode=None)


async def h_clearreactiontargets(update, context, args=""):
    message, chat, user = update.effective_message, update.effective_chat, update.effective_user
    root_id = await _owned_remote_root(update, context)
    if root_id is None or not user or not chat:
        await reply_styled(message, "⛔ فقط Owner همین ریموت مجاز است.", parse_mode=None); return
    if not _claim_user_command(root_id, chat.id, message.message_id, "clearreactiontargets"):
        return
    config_owner_id = await _canonical_scope_owner_id(root_id, user.id)
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        cur = await db.execute("DELETE FROM reaction_targets WHERE root_bot_id=? AND owner_id=?", (root_id, config_owner_id))
        removed = cur.rowcount
        await db.commit()
    await reply_styled(message, "✅ پاک شد.", parse_mode=None)




async def h_delreaction(update, context, args=""):
    """Remove only the reactions placed by active bots in this remote on one replied-to message."""
    message = update.effective_message
    chat = update.effective_chat
    user = update.effective_user
    root_id = await _owned_remote_root(update, context)
    if root_id is None or user is None:
        await reply_styled(message, "⛔ فقط Owner همان ریموت مجاز است.", parse_mode=None)
        return
    if not chat or chat.type not in ("group", "supergroup"):
        await reply_styled(message, "این دستور را داخل گروه و با ریپلای روی پیام هدف اجرا کنید.", parse_mode=None)
        return

    target = getattr(message, "reply_to_message", None)
    if target is None:
        await reply_styled(message, "روی پیامی که باید ری‌اکشن بات‌های ریموت از آن حذف شود ریپلای کنید.", parse_mode=None)
        return
    if not _claim_user_command(root_id, chat.id, message.message_id, "delreaction"):
        return

    clients = await _get_active_bot_clients_for_root(root_id, context)
    if not clients:
        await reply_styled(message, "هیچ بات فعال و بارگذاری‌شده‌ای از همین ریموت برای حذف ری‌اکشن در دسترس نیست.", parse_mode=None)
        return

    succeeded = []
    failed = []
    for bot_id, username, bot in clients:
        label = f"@{username}" if username else str(bot_id)
        try:
            # An empty reaction list removes the reaction belonging to this bot.
            await bot.set_message_reaction(
                chat_id=int(chat.id),
                message_id=int(target.message_id),
                reaction=[],
                is_big=False,
            )
            succeeded.append(label)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            failed.append(label)
            print(
                f"⚠️ reaction clear failed (bot={label}, bot_id={bot_id}, "
                f"chat_id={chat.id}, message_id={target.message_id}): "
                f"{type(error).__name__}: {error}"
            )
        await asyncio.sleep(0.08)

    await reply_styled(
        message,
        "✅ پاک شد." if succeeded else "❌ انجام نشد.",
        parse_mode=None,
    )


async def h_delreactionuser(update, context, args=""):
    """Remove reactions made by one participant across this group (Bot API 10.0+)."""
    message = update.effective_message
    chat = update.effective_chat
    user = update.effective_user
    root_id = await _owned_remote_root(update, context)
    if root_id is None or user is None:
        await reply_styled(message, "⛔ فقط Owner همان ریموت مجاز است.", parse_mode=None)
        return
    if not chat or chat.type not in ("group", "supergroup"):
        await reply_styled(message, "این دستور فقط در گروه و سوپرگروه قابل اجراست.", parse_mode=None)
        return

    raw_user_id = (args or "").strip().split()[0] if (args or "").strip() else ""
    if raw_user_id:
        if not raw_user_id.isdigit() or int(raw_user_id) <= 0:
            await reply_styled(message, "استفاده: !delreactionuser [User ID] یا ریپلای روی پیام کاربر.", parse_mode=None)
            return
        target_user_id = int(raw_user_id)
    else:
        reply_target = getattr(message, "reply_to_message", None)
        target_user = getattr(reply_target, "from_user", None) if reply_target else None
        if not target_user or getattr(target_user, "is_bot", False):
            await reply_styled(message, "یک User ID بدهید یا روی پیام همان کاربر ریپلای کنید.", parse_mode=None)
            return
        target_user_id = int(target_user.id)

    if not _claim_user_command(root_id, chat.id, message.message_id, "delreactionuser"):
        return

    clients = await _get_active_bot_clients_for_root(root_id, context)
    if not clients:
        await reply_styled(message, "هیچ بات فعال و بارگذاری‌شده‌ای از همین ریموت در دسترس نیست.", parse_mode=None)
        return

    errors = []
    for bot_id, username, bot in clients:
        label = f"@{username}" if username else str(bot_id)
        remover = getattr(bot, "delete_all_message_reactions", None)
        if not callable(remover):
            errors.append(f"{label}: نسخهٔ کتابخانه قدیمی است")
            continue
        try:
            await remover(chat_id=int(chat.id), user_id=int(target_user_id))
            await reply_styled(message, "✅ انجام شد.", parse_mode=None)
            return
        except asyncio.CancelledError:
            raise
        except Exception as error:
            errors.append(f"{label}: {type(error).__name__}: {error}")
            print(
                f"⚠️ participant reaction removal failed (bot={label}, bot_id={bot_id}, "
                f"chat_id={chat.id}, user_id={target_user_id}): "
                f"{type(error).__name__}: {error}"
            )

    await reply_styled(message, "❌ انجام نشد.", parse_mode=None)



def _reply_target_text_error(lowered):
    """Return True for common Telegram errors meaning a reply target vanished."""
    return any(term in lowered for term in (
        "message to reply to not found",
        "replied message not found",
        "message to be replied not found",
        "message can't be replied",
        "message cannot be replied",
        "message identifier is not specified",
        "message_id_invalid",
        "message not found",
    ))

async def _get_owner_user_client():
    global owner_user_client
    if not TELETHON_API_ID or not TELETHON_API_HASH:
        raise RuntimeError("TELETHON_API_ID و TELETHON_API_HASH تنظیم نشده‌اند.")
    try:
        from telethon import TelegramClient
    except ImportError as error:
        raise RuntimeError("Telethon نصب نیست؛ آن را نصب کنید.") from error
    if owner_user_client is None:
        owner_user_client = TelegramClient(TELETHON_SESSION_PATH, int(TELETHON_API_ID), TELETHON_API_HASH)
    if not owner_user_client.is_connected():
        await owner_user_client.connect()
    if not await owner_user_client.is_user_authorized():
        raise RuntimeError("Session آماده نیست؛ ابتدا !session را در پیوی Main Bot اجرا کنید.")
    try:
        os.chmod(TELETHON_SESSION_PATH, 0o600)
    except OSError:
        pass
    return owner_user_client


async def _report_add_here(context, report):
    try:
        await context.bot.send_message(chat_id=MAIN_ADMIN_ID, text=report)
    except Exception as error:
        print(f"Main Bot report failed: {type(error).__name__}: {error}")


async def _run_add_here(update, context):
    """Invite every eligible registered remote bot using the owner's authorized session.

    Invites are sequential and stop on Telegram FloodWait/rate-limit responses.
    No privacy, membership, or group-permission restriction is bypassed.
    """
    try:
        from telethon.tl.functions.channels import InviteToChannelRequest
        from telethon.tl.functions.messages import AddChatUserRequest
        from telethon.errors import (
            UserNotParticipantError,
            UserAlreadyParticipantError,
            FloodWaitError,
        )
    except ImportError:
        await _report_add_here(context, "❌ Telethon نصب نیست.")
        return

    client = await _get_owner_user_client()
    chat = update.effective_chat
    if not chat or chat.type not in ("group", "supergroup"):
        await _report_add_here(context, "❌ دستور add here فقط داخل گروه قابل اجراست.")
        return

    try:
        entity = await client.get_entity(int(chat.id))
    except Exception as error:
        await _report_add_here(
            context,
            f"❌ Session به گروه دسترسی ندارد: {type(error).__name__}: {str(error)[:160]}",
        )
        return

    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        cur = await db.execute(
            "SELECT bot_id, username FROM bots WHERE is_active=1 AND token != ? ORDER BY bot_id",
            (MAIN_BOT_TOKEN,),
        )
        candidates = await cur.fetchall()

    if not candidates:
        await _report_add_here(context, "ℹ️ هیچ ربات ریموت فعالی ثبت نشده است.")
        return

    added = []
    already = []
    skipped = []
    failed = []
    stopped_by_limit = None

    for candidate_id, username in candidates:
        if not username:
            skipped.append(f"ID {candidate_id}: نام کاربری ثبت نشده")
            continue

        try:
            bot_entity = await client.get_entity("@" + username.lstrip("@"))
            try:
                await client.get_permissions(entity, bot_entity)
                already.append(f"@{username} (ID: {candidate_id})")
                continue
            except UserNotParticipantError:
                pass

            if getattr(entity, "broadcast", False) or getattr(entity, "megagroup", False):
                await client(InviteToChannelRequest(entity, [bot_entity]))
            else:
                await client(AddChatUserRequest(entity, bot_entity, fwd_limit=0))

            added.append(f"@{username} (ID: {candidate_id})")
            # A modest pause avoids hammering Telegram; FloodWait is always respected.
            await asyncio.sleep(1)

        except UserAlreadyParticipantError:
            already.append(f"@{username} (ID: {candidate_id})")
        except FloodWaitError as error:
            wait_seconds = int(getattr(error, "seconds", 0) or 0)
            stopped_by_limit = (
                f"محدودیت سرعت تلگرام؛ عملیات متوقف شد "
                f"(FloodWait: {wait_seconds} ثانیه)"
            )
            break
        except Exception as error:
            detail = f"{type(error).__name__}: {str(error)[:140]}"
            failed.append(f"@{username} (ID: {candidate_id}) — {detail}")

    group_name = getattr(chat, "title", None) or str(chat.id)
    report_lines = [
        f"📋 گزارش add here برای گروه: {group_name}",
        f"✅ اضافه‌شده: {len(added)}",
        f"↪️ از قبل عضو بودند: {len(already)}",
        f"⚠️ ردشده/ناموفق: {len(skipped) + len(failed)}",
    ]
    if stopped_by_limit:
        report_lines.append(f"⏸ {stopped_by_limit}")
    if added:
        report_lines.append("\\nربات‌های اضافه‌شده:\\n" + "\\n".join(added[:40]))
    if already:
        report_lines.append("\\nاز قبل عضو بودند:\\n" + "\\n".join(already[:20]))
    if skipped or failed:
        details = skipped + failed
        report_lines.append("\\nموارد ردشده یا ناموفق:\\n" + "\\n".join(details[:30]))
    if len(added) > 40 or len(already) > 20 or len(skipped) + len(failed) > 30:
        report_lines.append("… جزئیات بیشتر به‌دلیل محدودیت طول پیام نمایش داده نشد.")
    await _report_add_here(context, "\\n".join(report_lines))


async def handle_message(update, context):
    """Commands use text; Auto Reply is triggered by any normal message type."""
    message = update.effective_message
    if not message or not update.effective_user:
        return
    if getattr(update.effective_user, "is_bot", False):
        return

    bot_id = get_bot_id(context)
    user_id = update.effective_user.id
    chat_id = update.effective_chat.id if update.effective_chat else None
    text = message.text or ""
    command_source = text.lstrip()

                                                                                  
                                                                                      

    if (
        command_source.strip().lower() == "!remot"
        and getattr(context.bot, "token", None) == MAIN_BOT_TOKEN
        and is_main_private(update)
    ):
        return

    if (getattr(context.bot, "token", None) == MAIN_BOT_TOKEN and is_main_private(update)
            and command_source.strip().lower() in ("!session", "/session")):
        if not TELETHON_API_ID or not TELETHON_API_HASH:
            await reply_styled(message, "ابتدا TELETHON_API_ID و TELETHON_API_HASH را در محیط اجرا تنظیم کنید.", parse_mode=None)
        else:
            remote_sessions[MAIN_ADMIN_ID] = {"step": "telethon_phone"}
            await reply_styled(message, "شماره تلفن اکانت را با کد کشور ارسال کنید. برای لغو /cancel", parse_mode=None)
        return
    if command_source.strip().lower() == "add here":
        if getattr(context.bot, "token", None) == MAIN_BOT_TOKEN and user_id == MAIN_ADMIN_ID:
            try:
                await message.delete()
            except Exception:
                pass
            try:
                await _run_add_here(update, context)
            except Exception as error:
                await _report_add_here(context, f"❌ add here ناموفق بود: {type(error).__name__}: {str(error)[:250]}")
        return

    prefix = (await get_prefix(context) or "!").strip() or "!"
    accepted_prefixes = {prefix, "!"}
    is_custom_command = bool(command_source) and any(command_source.startswith(p) for p in accepted_prefixes)
    is_telegram_command = bool(command_source) and command_source.startswith("/")

                                                                                   
    if text and not is_custom_command and not is_telegram_command and chat_id is not None:
        try:
            await cache_reply_text_message(
                chat_id, bot_id, user_id, message.message_id, text
            )
        except Exception as e:
            print(f"⚠️ Reply text cache error (bot {bot_id}): {e}")

                                                                                    
    if is_telegram_command and command_source.startswith("/start") and (
        getattr(context.bot, "token", None) == MAIN_BOT_TOKEN
        and update.effective_chat
        and update.effective_chat.type == "private"
        and update.effective_user
        and update.effective_user.id == MAIN_ADMIN_ID
    ):
        return

    if command_source.startswith("/start") and (
        getattr(context.bot, "token", None) == MAIN_BOT_TOKEN
        or getattr(context.application, "bot_data", {}).get("is_main_bot")
    ):
        return

    if command_source.strip().lower() in ("my bot", "!my bot", "!mybot", "/mybot"):
        if await check_admin(update, context):
            scope = await get_remote_scope(bot_id)
            root_id = int(scope["root_bot_id"]) if scope else int(bot_id)
            if _claim_user_command(root_id, chat_id or 0, message.message_id, "my_bot"):
                ids = sorted(set(await get_remote_bot_ids(root_id, include_root=True) + [root_id]))
                async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
                    placeholders = ",".join("?" for _ in ids)
                    cur = await db.execute(
                        f"SELECT bot_id, username, token FROM bots WHERE bot_id IN ({placeholders}) ORDER BY bot_id",
                        tuple(ids),
                    )
                    rows = await cur.fetchall()
                lines = []
                for row in rows:
                    token_id = str(row[2] or "").split(":", 1)[0]
                    lines.append(f"{token_id if token_id.isdigit() else row[0]} — @{row[1] or 'بدون username'}")
                await reply_styled(message, "🤖 آیدی ربات‌های این ریموت:\n" + ("\n".join(lines) if lines else "رباتی پیدا نشد."), parse_mode=None)
        return

    if not is_custom_command and not is_telegram_command:
                                                                            
                                                                         
        has_user_content = bool(
            text
            or message.caption
            or message.photo
            or message.video
            or message.animation
            or message.sticker
            or message.document
            or message.audio
            or message.voice
            or message.video_note
            or message.contact
            or message.location
            or message.venue
            or message.poll
            or message.dice
            or message.game
        )
        if not has_user_content:
            return
        # Reactions run only on incoming user messages and never enqueue messages or start BANKAI.
        try:
            # The optional legacy hook may not exist in older deployments.
            # Never let its absence prevent the persistent target-reaction handler.
            legacy_reaction_hook = globals().get("_maybe_global_main_owner_reaction")
            if callable(legacy_reaction_hook):
                await legacy_reaction_hook(update, context, message)
            await _maybe_react_to_incoming_message(update, context, message)
        except asyncio.CancelledError:
            raise
        except Exception as reaction_error:
            print(f"⚠️ persistent reaction handler failed (bot_id={bot_id}): {type(reaction_error).__name__}: {reaction_error}")
        if chat_id is not None and await should_auto_reply(bot_id, user_id, chat_id):
            reply_text = await get_auto_reply_fosh_text(bot_id, chat_id)
            if reply_text:
                try:
                                                                               
                                                                                 
                    await _send_message_with_retry(
                        context.bot,
                        chat_id=chat_id,
                        text=reply_text,
                        reply_to_message_id=message.message_id,
                    )
                except BadRequest as e:
                    lowered = str(e).lower()
                    if _reply_target_text_error(lowered):
                                                                                 
                                                                                
                                                                
                        try:
                            await _send_message_with_retry(
                                context.bot,
                                chat_id=chat_id,
                                text=reply_text,
                            )
                        except Exception as fallback_error:
                            print(f"❌ Auto Reply fallback error (bot {bot_id}): {fallback_error}")
                    else:
                        print(f"❌ Auto Reply error (bot {bot_id}): {e}")
                except (FloodWait, RetryAfter, TimedOut, NetworkError) as e:
                    print(f"❌ Auto Reply transient error (bot {bot_id}): {e}")
                except Exception as e:
                    print(f"❌ Auto Reply error (bot {bot_id}): {e}")
        return

    if not await check_admin(update, context):
        if is_custom_command or is_telegram_command:
            cmd_preview = command_source[:80].replace("\n", " ")
            print(f"🔒 Ignored unauthorized command (bot_id={bot_id}, user_id={user_id}, chat_id={chat_id}): {cmd_preview}")
        return

    log_preview = command_source[:160]
    print(f"📩 Received command/message: {log_preview} from {user_id} (bot_id={bot_id}, chat_id={chat_id})")

    if is_telegram_command:
        command_text = command_source[1:].strip()
    else:
        used_prefix = "!" if command_source.startswith("!") else prefix
        command_text = command_source[len(used_prefix):].strip()

    parts = command_text.split(None, 1)
    command = parts[0].lower() if parts else ""
    command = command.split("@", 1)[0]
    args = parts[1] if len(parts) > 1 else ""

    handlers = {
        "ping": h_ping,
        "help": h_help,
        "panel": h_panel,
        "token": h_token,
        "deltoken": h_deltoken,
        "delreactiontarget": h_delreactiontarget,
        "clearreactiontargets": h_clearreactiontargets,
        "cleartoken": h_cleartoken,
        "admin": h_admin,
        "listadmin": h_listadmin,
        "deladmin": h_deladmin,
        "clearadmin": h_clearadmin,
        "addfosh": h_addfosh,
        "addfoshtext": h_addfoshtext,
        "delfosh": h_delfosh,
        "listfosh": h_listfosh,
        "clearfosh": h_clearfosh,
        "gpid": h_gpid,
        "setgp": h_setgp,
        "settime": h_settime,
        "setid": h_setid,
        "delid": h_delid,
        "clearid": h_clearid,
        "symbol": h_symbol,
        "bankai": h_bankai,
        "satk": h_satk,
        "status": h_status,
        "info": h_info,
        "lockreply": h_lockreply,
        "clearlockreply": h_clearlockreply,
        "setreply": h_setreply,
        "clearreply": h_clearreply,
        "setname": h_setname,
        "setbio": h_setbio,
        "setshort": h_setshort,
        "setphoto": h_setphoto,
        "clearphoto": h_clearphoto,
        "nobation": h_nobation,
        "nobatioff": h_nobatioff,
        "nobatitime": h_nobatitime,
        "setreaction": h_setreaction,
        "delreaction": h_delreaction,
        "clearreaction": h_delreaction,
        "delreactionuser": h_delreactionuser,
        "backup": h_backup,
    }

    handler = handlers.get(command)
    reply_context_token = _CURRENT_COMMAND_REPLY_CONTEXT.set({
        "bot_id": int(bot_id),
        "bot": context.bot,
        "is_command": True,
    })
    try:
        if handler:
            try:
                await handler(update, context, args)
            except Exception as e:
                print(f"Error in handler {command}: {e}")
                await reply_styled(message, f"❌ Error: {str(e)}")
        else:
            await reply_styled(message,
                "╭─────────────────────────────╮\n"
                f"│{_box_title('✗ ᴜɴᴋɴᴏᴡɴ ᴄᴏᴍᴍᴀɴᴅ')}│\n"
                "╰─────────────────────────────╯\n"
                "╰┈➤ ᴜꜱᴇ !help ᴏʀ !panel"
            )
    finally:
        _CURRENT_COMMAND_REPLY_CONTEXT.reset(reply_context_token)


remote_sessions = {}
remote_creation_locks = {}

def is_main_private(update):
    return (
        update.effective_chat is not None
        and update.effective_chat.type == "private"
        and update.effective_user is not None
        and update.effective_user.id == MAIN_ADMIN_ID
    )

def main_remote_panel():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("➕ ساخت ریموت جدید", callback_data="main_create_remote")],
        [InlineKeyboardButton("📋 مدیریت ریموت‌ها", callback_data="main_list_remotes")],
    ])


async def _get_remote(bot_id):
    """Load a remote by either the internal DB id or the real Telegram bot id.

    Older UI/messages exposed Telegram's bot id while callback_data uses the
    internal database id. Accepting both prevents a remote from appearing
    "missing" just because the two identifiers differ.
    """
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """SELECT b.bot_id, b.username, b.token, b.is_active,
                      ro.owner_id, ro.expires_at, ro.max_bots, ro.admin_limit,
                      CAST(substr(b.token, 1, instr(b.token, ':') - 1) AS INTEGER) AS telegram_bot_id
               FROM bots b
               INNER JOIN remote_owners ro ON ro.bot_id = b.bot_id
               WHERE (b.bot_id = ?
                      OR CAST(substr(b.token, 1, instr(b.token, ':') - 1) AS INTEGER) = ?)
                 AND b.token != ?
               LIMIT 1""",
            (bot_id, bot_id, MAIN_BOT_TOKEN)
        )
        return await cur.fetchone()


async def _get_remote_children(root_bot_id):
    """Return child bots in a remote namespace for the Main Bot manager."""
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """SELECT b.bot_id, b.username, b.is_active,
                      CAST(substr(b.token, 1, instr(b.token, ':') - 1) AS INTEGER) AS telegram_bot_id
               FROM bots b
               INNER JOIN remote_bot_links l ON l.bot_id = b.bot_id
               WHERE l.root_bot_id = ? AND b.bot_id != ?
               ORDER BY b.bot_id""",
            (root_bot_id, root_bot_id)
        )
        return await cur.fetchall()


async def _remote_list_markup():
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """SELECT b.bot_id, b.username, b.is_active, ro.owner_id,
                      ro.expires_at, ro.max_bots, ro.admin_limit,
                      CAST(substr(b.token, 1, instr(b.token, ':') - 1) AS INTEGER) AS telegram_bot_id
               FROM bots b
               INNER JOIN remote_owners ro ON ro.bot_id = b.bot_id
               WHERE b.token != ?
               ORDER BY b.bot_id DESC""",
            (MAIN_BOT_TOKEN,)
        )
        remotes = await cur.fetchall()

    buttons = []
    for r in remotes:
        current_count = await count_remote_bots(int(r["bot_id"]))
        max_count = int(r["max_bots"] or 1)
        buttons.append([
            InlineKeyboardButton(
                f"⚙️ @{r['username'] or 'remote'} | {current_count}/{max_count} bots",
                callback_data=f"main_manage_{r['bot_id']}"
            )
        ])
    buttons.append([InlineKeyboardButton("➕ ساخت ریموت جدید", callback_data="main_create_remote")])
    buttons.append([InlineKeyboardButton("🔄 بروزرسانی", callback_data="main_list_remotes")])
    return remotes, InlineKeyboardMarkup(buttons)

async def _build_main_remote_panel():
    try:
        remotes, markup = await _remote_list_markup()
    except Exception as e:
        print(f"❌ !remot panel DB error: {type(e).__name__}: {e}")
        return (
            "❌ خطا در خواندن لیست ریموت‌ها.",
            InlineKeyboardMarkup([
                [InlineKeyboardButton("🔄 تلاش مجدد", callback_data="main_list_remotes")],
                [InlineKeyboardButton("➕ ساخت ریموت جدید", callback_data="main_create_remote")],
            ])
        )

    if not remotes:
        return "🛠️ پنل مدیریت Main Bot\n\n❌ هنوز هیچ ریموتی ساخته نشده است.", markup

    lines = ["🛠️ پنل مدیریت Main Bot", "", "📋 ریموت‌های موجود:", ""]
    for r in remotes:
        lines.extend([
            f"🤖 @{r['username'] or 'بدون username'}",
            f"👤 Owner: {r['owner_id'] or '-'}",
            f"🆔 DB Bot ID: {r['bot_id']}",
            f"🤖 Telegram Bot ID: {r['telegram_bot_id'] or '-'}",
            f"📅 اعتبار: {r['expires_at'] or 'نامحدود'}",
            f"🔢 سقف ربات‌های فرعی: {r['max_bots'] or 1}",
            f"👑 سقف ادمین‌های اضافه: {r['admin_limit'] if r['admin_limit'] is not None else 1}",
            f"📡 وضعیت: {'🟢 فعال' if r['is_active'] else '🔴 غیرفعال'}",
            "",
        ])
    return "\n".join(lines), markup

async def main_start(update, context):
    if not is_main_private(update):
        return
    msg = update.effective_message
    if not msg or not re.fullmatch(r"\s*!remot\s*", msg.text or ""):
        return

    text, markup = await _build_main_remote_panel()
    try:
        await reply_styled(msg, text, reply_markup=markup, parse_mode=None)
    except Exception as e:
        print(f"❌ !remot send error: {type(e).__name__}: {e}")
        try:
            await reply_styled(msg, "❌ پنل ریموت باز نشد؛ دوباره !remot را بفرستید.")
        except Exception:
            pass


async def _main_admin_has_remote_access(root_bot_id):
    scoped_ids = sorted(set(await get_remote_bot_ids(int(root_bot_id), include_root=True) + [int(root_bot_id)]))
    if not scoped_ids:
        return False
    placeholders = ",".join("?" for _ in scoped_ids)
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        cur = await db.execute(
            f"SELECT 1 FROM admins WHERE admin_id=? AND bot_id IN ({placeholders}) LIMIT 1",
            (int(MAIN_ADMIN_ID), *scoped_ids),
        )
        return await cur.fetchone() is not None


async def main_remote_callback(update, context):
    query = update.callback_query
    user_id = int(update.effective_user.id) if update.effective_user else 0

    if not is_main_private(update):
        await query.answer("You are not authorized.", show_alert=True)
        return True

    data = query.data or ""
    await query.answer()

    if data == "main_create_remote":
        remote_sessions[MAIN_ADMIN_ID] = {"step": "user_id"}
        await reply_styled(query.message, 
            "👤 آیدی عددی صاحب ریموت را ارسال کنید:\n\n"
            "⚠️ Main Admin از قبل ریموت اصلیِ دائمی و نامحدود را دارد.\n"
            "برای لغو: /cancel"
        )
        return True

    if data == "main_list_remotes":
        text, markup = await _build_main_remote_panel()
        try:
            await edit_styled(query.message, text, reply_markup=markup, parse_mode=None)
        except Exception:
            try:
                await reply_styled(query.message, text, reply_markup=markup, parse_mode=None)
            except Exception:
                pass
        return True

    if data.startswith("main_manage_"):
        try:
            bot_id = int(data.rsplit("_", 1)[1])
        except ValueError:
            await reply_styled(query.message, "❌ Bot ID نامعتبر است.")
            return True

        r = await _get_remote(bot_id)
        if not r:
            await reply_styled(query.message, "❌ ریموت پیدا نشد.")
            return True

        children = await _get_remote_children(r['bot_id'])
        child_lines = []
        for child in children:
            state = "🟢" if child['is_active'] else "🔴"
            child_lines.append(
                f"{state} @{child['username'] or 'بدون username'} — TG ID: `{child['telegram_bot_id']}`"
            )
        children_text = "\n".join(child_lines) if child_lines else "❌ هنوز ربات فرعی ثبت نشده است."

        main_admin_access = await _main_admin_has_remote_access(int(r['bot_id']))
        admin_toggle_label = "🚫 لغو ادمینی Owner اصلی" if main_admin_access else "👑 ادمین شدن Owner اصلی در این ریموت"
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton(admin_toggle_label, callback_data=f"main_admin_access_{r['bot_id']}")],
            [InlineKeyboardButton("📅 تنظیم اعتبار", callback_data=f"main_settime_{r['bot_id']}")],
            [InlineKeyboardButton("🔢 تنظیم تعداد ربات", callback_data=f"main_setmax_{r['bot_id']}")],
            [InlineKeyboardButton(
                "⛔ غیرفعال کردن" if r['is_active'] else "🟢 فعال کردن",
                callback_data=f"main_toggle_{r['bot_id']}"
            )],
            [InlineKeyboardButton("🔄 بروزرسانی ریموت", callback_data=f"main_manage_{r['bot_id']}")],
            [InlineKeyboardButton("📦 انتقال همه ربات‌ها به Owner اصلی", callback_data=f"main_transfer_{r['bot_id']}")],
            [InlineKeyboardButton("🗑 حذف ریموت", callback_data=f"main_delete_{r['bot_id']}")],
            [InlineKeyboardButton("🔙 برگشت", callback_data="main_list_remotes")],
        ])

        text = (
            f"⚙️ مدیریت ریموت\n\n"
            f"🤖 @{r['username'] or 'بدون username'}\n"
            f"🆔 DB Bot ID: {r['bot_id']}\n"
            f"🤖 Telegram Bot ID: {r['telegram_bot_id']}\n"
            f"👤 Owner ID: {r['owner_id'] or '-'}\n"
            f"📅 اعتبار: {r['expires_at'] or 'نامحدود'}\n"
            f"🔢 حداکثر ربات‌های فرعی: {r['max_bots'] or 1}\n"
            f"👑 سقف ادمین‌های اضافه: {r['admin_limit'] if r['admin_limit'] is not None else 1}\n"
            f"📊 ربات‌های فرعی فعلی: {len(children)}\n"
            f"📡 وضعیت: {'🟢 فعال' if r['is_active'] else '🔴 غیرفعال'}\n\n"
            f"ربات‌های فرعی:\n{children_text}"
        )

        await edit_styled(query.message, 
            text,
            reply_markup=markup,
            parse_mode=None
        )
        return True

    if data.startswith("main_settime_"):
        bot_id = int(data.rsplit("_", 1)[1])
        remote = await _get_remote(bot_id)
        if not remote:
            await reply_styled(query.message, "❌ ریموت پیدا نشد.")
            return True
        bot_id = remote["bot_id"]
        remote_sessions[MAIN_ADMIN_ID] = {"step": "set_time", "bot_id": bot_id}
        await reply_styled(query.message, 
            "📅 چند روز اعتبار می‌خواهی؟\n"
            "مثال: `30`\n\n"
            "برای اعتبار نامحدود: `0`"
        )
        return True

    if data.startswith("main_setmax_"):
        bot_id = int(data.rsplit("_", 1)[1])
        remote = await _get_remote(bot_id)
        if not remote:
            await reply_styled(query.message, "❌ ریموت پیدا نشد.")
            return True
        bot_id = remote["bot_id"]
        remote_sessions[MAIN_ADMIN_ID] = {"step": "set_max", "bot_id": bot_id}
        await reply_styled(query.message, 
            "🔢 حداکثر چند ربات فرعی برای این Owner مجاز باشد؟\n"
            "مثال: `5`"
        )
        return True

    if data.startswith("main_admin_access_"):
        if getattr(context.bot, "token", None) != MAIN_BOT_TOKEN or user_id != MAIN_ADMIN_ID:
            await reply_styled(query.message, "⛔ فقط Owner اصلی می‌تواند این دسترسی را تغییر دهد.", parse_mode=None)
            return True
        try:
            remote_id = int(data.rsplit("_", 1)[1])
        except ValueError:
            await reply_styled(query.message, "Invalid remote ID.", parse_mode=None)
            return True
        remote = await _get_remote(remote_id)
        if not remote:
            await reply_styled(query.message, "Remote not found.", parse_mode=None)
            return True
        if int(remote["owner_id"]) == int(MAIN_ADMIN_ID):
            await reply_styled(query.message, "Owner اصلی در ریموت خودش از قبل دسترسی کامل دارد.", parse_mode=None)
            return True
        scoped_ids = sorted(set(await get_remote_bot_ids(remote_id, include_root=True) + [remote_id]))
        placeholders = ",".join("?" for _ in scoped_ids)
        enabled = await _main_admin_has_remote_access(remote_id)
        async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
            if enabled:
                await db.execute(
                    f"DELETE FROM admins WHERE admin_id=? AND bot_id IN ({placeholders})",
                    (int(MAIN_ADMIN_ID), *scoped_ids),
                )
                status = "لغو شد؛ Owner اصلی دیگر در این ریموت ادمین نیست."
                label = "👑 ادمین شدن Owner اصلی در این ریموت"
            else:
                await db.executemany(
                    "INSERT OR IGNORE INTO admins (admin_id, bot_id) VALUES (?, ?)",
                    [(int(MAIN_ADMIN_ID), int(scoped_id)) for scoped_id in scoped_ids],
                )
                status = "فعال شد؛ Owner اصلی فقط در همین ریموت ادمین است."
                label = "🚫 لغو ادمینی Owner اصلی"
            await db.commit()
        old_markup = getattr(query.message, "reply_markup", None)
        rows = []
        if old_markup:
            for button_row in old_markup.inline_keyboard:
                kept = [button for button in button_row if not str(getattr(button, "callback_data", "")).startswith("main_admin_access_")]
                if kept:
                    rows.append(kept)
        rows.insert(0, [InlineKeyboardButton(label, callback_data=f"main_admin_access_{remote_id}")])
        await query.message.edit_reply_markup(reply_markup=InlineKeyboardMarkup(rows))
        await reply_styled(query.message, status, parse_mode=None)
        return True

    if data.startswith("main_toggle_"):
        bot_id = int(data.rsplit("_", 1)[1])
        r = await _get_remote(bot_id)
        if not r:
            await reply_styled(query.message, "❌ ریموت پیدا نشد.")
            return True
        bot_id = r["bot_id"]

        new_state = 0 if r["is_active"] else 1

        await set_remote_scope_active(bot_id, new_state)
        scope_ids = await get_remote_bot_ids(bot_id, include_root=True)
        for scoped_id in scope_ids:
            async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
                cur = await db.execute(
                    "SELECT token FROM bots WHERE bot_id = ? LIMIT 1",
                    (scoped_id,)
                )
                row = await cur.fetchone()
            if not row:
                continue
            if new_state:
                await bot_manager.add_bot(row[0], scoped_id)
            else:
                app_obj = bot_manager.applications.get(row[0])
                if app_obj is not None:
                    await bot_manager.stop_application(app_obj)
                    bot_manager.applications.pop(row[0], None)

        text, markup = await _build_main_remote_panel()
        try:
            await edit_styled(query.message, text, reply_markup=markup, parse_mode=None)
        except Exception:
            await reply_styled(query.message, text, reply_markup=markup, parse_mode=None)
        return True

    if data.startswith("main_transfer_"):
        try:
            source_root = int(data.rsplit("_", 1)[1])
        except ValueError:
            await reply_styled(query.message, "شناسه ریموت نامعتبر است.", parse_mode=None)
            return True
        source = await _get_remote(source_root)
        if not source or int(source["owner_id"]) == MAIN_ADMIN_ID:
            await reply_styled(query.message, "ریموت پیدا نشد یا از قبل متعلق به Owner اصلی است.", parse_mode=None)
            return True
        main_row = await get_bot_by_token(MAIN_BOT_TOKEN)
        if not main_row:
            await reply_styled(query.message, "شناسه Main Bot در دیتابیس پیدا نشد.", parse_mode=None)
            return True
        main_root = int(main_row["bot_id"])
        ids = sorted(set(await get_remote_bot_ids(source_root, include_root=True)))
        if not ids:
            await reply_styled(query.message, "هیچ رباتی برای انتقال وجود ندارد.", parse_mode=None)
            return True
        async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
            await db.execute(
                "UPDATE remote_bot_links SET root_bot_id=?, owner_id=? WHERE root_bot_id=?",
                (main_root, MAIN_ADMIN_ID, source_root),
            )
            await db.execute(
                "INSERT OR REPLACE INTO remote_bot_links (bot_id, root_bot_id, owner_id) VALUES (?, ?, ?)",
                (source_root, main_root, MAIN_ADMIN_ID),
            )
            await db.execute("DELETE FROM remote_owners WHERE bot_id=?", (source_root,))
            await db.execute("INSERT OR IGNORE INTO admins (admin_id, bot_id) VALUES (?, ?)", (MAIN_ADMIN_ID, source_root))
            await db.commit()
        remote_creation_locks.pop(source_root, None)
        await reply_styled(query.message, f"✅ {len(ids)} ربات به ریموت Owner اصلی منتقل شدند و ریموت مبدأ از فهرست حذف شد.", parse_mode=None)
        text, markup = await _build_main_remote_panel()
        try:
            await edit_styled(query.message, text, reply_markup=markup, parse_mode=None)
        except Exception:
            pass
        return True

    if data.startswith("main_delete_"):
        bot_id = int(data.rsplit("_", 1)[1])
        r = await _get_remote(bot_id)
        if not r:
            await reply_styled(query.message, "❌ ریموت پیدا نشد.")
            return True
        bot_id = r["bot_id"]

        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("✅ بله، حذف شود", callback_data=f"main_confirm_delete_{bot_id}")],
            [InlineKeyboardButton("❌ لغو", callback_data=f"main_manage_{bot_id}")],
        ])
        await reply_styled(query.message, 
            f"⚠️ حذف @{r['username'] or 'remote'}؟\n"
            "این کار ریموت را از سیستم حذف می‌کند.",
            reply_markup=markup
        )
        return True

    if data.startswith("main_confirm_delete_"):
        bot_id = int(data.rsplit("_", 1)[1])
        r = await _get_remote(bot_id)
        if not r:
            await reply_styled(query.message, "❌ ریموت پیدا نشد.")
            return True
        bot_id = r["bot_id"]

        scope_ids = await get_remote_bot_ids(bot_id, include_root=True)
        for scoped_id in scope_ids:
            async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
                cur = await db.execute(
                    "SELECT token FROM bots WHERE bot_id = ? LIMIT 1",
                    (scoped_id,)
                )
                row = await cur.fetchone()
            if row:
                try:
                    await bot_manager.remove_bot(row[0])
                except Exception as e:
                    print(f"Remote remove warning ({scoped_id}): {e}")
                await delete_bot_by_token(row[0])

        remote_creation_locks.pop(bot_id, None)
        text, markup = await _build_main_remote_panel()
        try:
            await edit_styled(query.message, text, reply_markup=markup, parse_mode=None)
        except Exception:
            await reply_styled(query.message, text, reply_markup=markup, parse_mode=None)
        return True

    return False


async def handle_main_remote_input(update, context):
    if not is_main_private(update):
        return False

    msg = update.effective_message
    if not msg or not msg.text:
        return False

    value = msg.text.strip()

                                                                             
                                                                                

    if value.lower() == "/cancel":
        remote_sessions.pop(MAIN_ADMIN_ID, None)
        await reply_styled(msg, "❌ عملیات لغو شد.")
        return True

                                                                            
                                                                         
    session = remote_sessions.get(MAIN_ADMIN_ID)
    if not session:
        return False
    if session["step"] not in ("telethon_phone", "telethon_code", "telethon_password") and (value.startswith("!") or value.startswith("/")):
        return False

    if session["step"] in ("telethon_phone", "telethon_code", "telethon_password"):
        try:
            from telethon import TelegramClient
            from telethon.errors import SessionPasswordNeededError
            global owner_user_client
            if owner_user_client is None:
                owner_user_client = TelegramClient(TELETHON_SESSION_PATH, int(TELETHON_API_ID), TELETHON_API_HASH)
            if not owner_user_client.is_connected():
                await owner_user_client.connect()
            if session["step"] == "telethon_phone":
                phone = value.replace(" ", "")
                sent = await owner_user_client.send_code_request(phone)
                session.update({"step": "telethon_code", "phone": phone, "phone_code_hash": sent.phone_code_hash})
                await reply_styled(msg, "کد ورود ارسال شد؛ آن را ارسال کنید. پیام حاوی کد پس از دریافت حذف می‌شود.", parse_mode=None)
            elif session["step"] == "telethon_code":
                try:
                    await owner_user_client.sign_in(phone=session["phone"], code=value, phone_code_hash=session["phone_code_hash"])
                    remote_sessions.pop(MAIN_ADMIN_ID, None)
                    await reply_styled(msg, "✅ Session ساخته و ذخیره شد.", parse_mode=None)
                except SessionPasswordNeededError:
                    session["step"] = "telethon_password"
                    await reply_styled(msg, "رمز تأیید دومرحله‌ای (2FA) را ارسال کنید.", parse_mode=None)
            else:
                await owner_user_client.sign_in(password=value)
                remote_sessions.pop(MAIN_ADMIN_ID, None)
                await reply_styled(msg, "✅ Session ساخته و ذخیره شد.", parse_mode=None)
        except Exception as error:
            await reply_styled(msg, f"❌ ورود ناموفق بود: {type(error).__name__}: {str(error)[:200]}", parse_mode=None)
        finally:
            try:
                await msg.delete()
            except Exception:
                pass
        return True

    if session["step"] == "set_admin_limit":
        if not value.isdigit() or not 0 <= int(value) <= 10000:
            await reply_styled(msg, "❌ عدد باید بین 0 تا 10000 باشد.", parse_mode=None)
            return True

        admin_limit = int(value)
        remote_bot_id = int(session["bot_id"])
        async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
            cur = await db.execute(
                "SELECT owner_id FROM remote_owners WHERE bot_id = ? LIMIT 1",
                (remote_bot_id,)
            )
            remote = await cur.fetchone()
            if not remote:
                remote_sessions.pop(MAIN_ADMIN_ID, None)
                await reply_styled(msg, "❌ ریموت پیدا نشد.", parse_mode=None)
                return True
            if int(remote[0]) == MAIN_ADMIN_ID:
                remote_sessions.pop(MAIN_ADMIN_ID, None)
                await reply_styled(msg, "The main-owner remote is exempt from the additional-admin limit.", parse_mode=None)
                return True
                                                                                           
            await db.execute(
                "DELETE FROM admins WHERE bot_id IN (SELECT bot_id FROM remote_bot_links WHERE root_bot_id = ?) OR bot_id = ?",
                (remote_bot_id, remote_bot_id),
            )
            await db.execute(
                "UPDATE remote_owners SET admin_limit = ? WHERE bot_id = ?",
                (admin_limit, remote_bot_id)
            )
            await db.commit()

        remote_sessions.pop(MAIN_ADMIN_ID, None)
        await reply_styled(msg, 
            f"✅ سقف ادمین‌های ریموت با Owner ID {remote[0]} روی {admin_limit} تنظیم شد.\nادمین‌های قبلی همین ریموت پاک شدند تا اونر دوباره انتخاب کند.\n"
            + ("افزودن ادمین جدید غیرفعال است." if admin_limit == 0 else f"حداکثر {admin_limit} ادمین اضافه مجاز است."),
            parse_mode=None
        )
        return True

    if session["step"] == "set_time":
        if not value.isdigit():
            await reply_styled(msg, "❌ فقط عدد وارد کن. مثال: `30`")
            return True

        days = int(value)
        bot_id = session["bot_id"]

        if days == 0:
            expires = None
        else:
            expires = (datetime.utcnow() + timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")

        async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
            await db.execute(
                "UPDATE remote_owners SET expires_at = ? WHERE bot_id = ?",
                (expires, bot_id)
            )
            await db.commit()

        remote_sessions.pop(MAIN_ADMIN_ID, None)
        await reply_styled(msg, 
            "✅ اعتبار نامحدود شد." if days == 0
            else f"✅ اعتبار روی {days} روز تنظیم شد.\n📅 تا: {expires}"
        )
        return True

    if session["step"] == "set_max":
        if not value.isdigit() or int(value) < 1:
            await reply_styled(msg, "❌ تعداد باید یک عدد حداقل 1 باشد.")
            return True

        max_bots = int(value)
        bot_id = session["bot_id"]

        async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
            await db.execute(
                "UPDATE remote_owners SET max_bots = ? WHERE bot_id = ?",
                (max_bots, bot_id)
            )
            await db.commit()

        remote_sessions.pop(MAIN_ADMIN_ID, None)
        await reply_styled(msg, f"✅ سقف ربات روی {max_bots} تنظیم شد.")
        return True

    if session["step"] == "user_id":
        if not value.isdigit() or int(value) <= 0:
            await reply_styled(msg, "❌ آیدی باید یک عدد مثبت باشد.")
            return True

        target_id = int(value)
        if target_id == MAIN_ADMIN_ID:
            await reply_styled(msg, 
                "ℹ️ Main Admin از قبل ریموت اصلیِ دائمی و نامحدود را دارد.\n"
                "برای ساخت ریموت برای شخص دیگری، آیدی همان شخص را ارسال کنید."
            )
            return True

        session["target_user_id"] = target_id
        session["step"] = "token"
        await reply_styled(msg, "🔑 توکن ربات را ارسال کنید:")
        return True

    if session["step"] == "token":
        token = value

        if token == MAIN_BOT_TOKEN:
            await reply_styled(msg, "❌ توکن Main Bot قابل ثبت نیست.")
            return True

        test_bot = None
        try:
            from telegram import Bot
            test_bot = Bot(token=token)
            await test_bot.initialize()
            info = await test_bot.get_me()

            existing = await get_bot_by_token(token)
            if existing:
                await reply_styled(msg, "❌ این توکن قبلاً ثبت شده است.")
                remote_sessions.pop(MAIN_ADMIN_ID, None)
                return True

            bot_id = await add_bot(token, info.username or f"remote_{info.id}")
            if not bot_id:
                raise RuntimeError("ثبت ریموت در دیتابیس انجام نشد.")

            owner_id = session["target_user_id"]
            await add_admin(owner_id, bot_id)

            async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
                default_expiry = (datetime.now(timezone.utc) + timedelta(days=30)).replace(tzinfo=None).strftime("%Y-%m-%d %H:%M:%S")
                await db.execute(
                    "INSERT OR REPLACE INTO remote_owners "
                    "(bot_id, owner_id, expires_at, max_bots, admin_limit) VALUES (?, ?, ?, 1, 1)",
                    (bot_id, owner_id, default_expiry)
                )
                await db.commit()
            await link_remote_bot(bot_id, bot_id, owner_id)

            remote_app = await bot_manager._create_and_start(token, bot_id)
            if remote_app is None or not getattr(
                getattr(remote_app, "updater", None), "running", False
            ):
                raise RuntimeError("ریموت ساخته شد اما Polling آن شروع نشد.")

            remote_app.bot_data["remote_owner_id"] = owner_id
            remote_app.bot_data["remote_isolated"] = True

            remote_sessions.pop(MAIN_ADMIN_ID, None)
            await reply_styled(msg, 
                f"✅ ریموت ساخته شد.\n\n"
                f"👤 Owner: `{owner_id}`\n"
                f"🤖 @{info.username or 'بدون username'}\n"
                f"🆔 Bot ID: {info.id}",
                parse_mode=None
            )
            return True

        except Exception as e:
            remote_sessions.pop(MAIN_ADMIN_ID, None)
            try:
                existing = await get_bot_by_token(token)
                if existing:
                    await delete_bot_by_token(token)
            except Exception:
                pass
            await reply_styled(msg, f"❌ ساخت ریموت انجام نشد.\n\n{str(e)[:700]}")
            return True
        finally:
            if test_bot is not None:
                try:
                    await test_bot.shutdown()
                except Exception:
                    pass

    return False

async def handle_callback_query(update, context):
    query = update.callback_query
    user_id = update.effective_user.id
    if not await check_admin(update, context):
        await query.answer("⛔ You are not authorized.", show_alert=True)
        return

    data = query.data
    if data.startswith("help:section:") or data == "help:noop":
        # Category heading/separator buttons intentionally do nothing and copy nothing.
        await query.answer()
        return
    if data.startswith("help:cmd:"):
        # Backward compatibility for old help messages that used callback buttons.
        command = data.split(":", 2)[2]
        known_commands = {name for _, names in COMMAND_GROUPS for name in names}
        if command in known_commands:
            await query.answer(_command_text(command), show_alert=False)
        else:
            await query.answer("Unknown command.", show_alert=True)
        return
    if data.startswith('main_'):
        return

                                                                            
                            
    if data == "panel_admin_limits":
        if getattr(context.bot, "token", None) != MAIN_BOT_TOKEN or user_id != MAIN_ADMIN_ID:
            await query.answer("Only the main owner can change this setting from the main bot panel.", show_alert=True)
            return
        async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                """SELECT b.bot_id, b.username, ro.owner_id, ro.admin_limit
                   FROM bots b JOIN remote_owners ro ON ro.bot_id = b.bot_id
                   WHERE b.token != ? AND ro.owner_id != ? ORDER BY b.bot_id DESC""",
                (MAIN_BOT_TOKEN, MAIN_ADMIN_ID)
            )
            remotes = await cur.fetchall()
        if not remotes:
            await reply_styled(query.message, "No remotes have been created yet.", parse_mode=None)
            await query.answer()
            return
        buttons = []
        for remote in remotes:
            limit_value = remote["admin_limit"] if remote["admin_limit"] is not None else 1
            label = f"@{remote['username'] or 'remote'} | Owner {remote['owner_id']} | {limit_value} admins"
            buttons.append([InlineKeyboardButton(label[:64], callback_data=f"panel_admin_limit_select_{remote['bot_id']}")])
        buttons.append([InlineKeyboardButton("🔙 BACK TO PANEL", callback_data="panel_admin_limit_back")])
        await reply_styled(query.message, 
            "REMOTE ADMIN LIMIT\n\nSelect a remote:",
            reply_markup=InlineKeyboardMarkup(buttons),
            parse_mode=None
        )
        await query.answer()
        return

    if data.startswith("panel_admin_limit_select_"):
        if getattr(context.bot, "token", None) != MAIN_BOT_TOKEN or user_id != MAIN_ADMIN_ID:
            await query.answer("You are not authorized.", show_alert=True)
            return
        try:
            remote_bot_id = int(data.rsplit("_", 1)[1])
        except ValueError:
            await query.answer("Invalid remote ID.", show_alert=True)
            return
        async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
            cur = await db.execute(
                "SELECT owner_id, admin_limit FROM remote_owners WHERE bot_id = ? LIMIT 1",
                (remote_bot_id,)
            )
            remote = await cur.fetchone()
        if not remote:
            await query.answer("Remote not found.", show_alert=True)
            return
        if int(remote[0]) == MAIN_ADMIN_ID:
            await query.answer("The main-owner remote is exempt from the additional-admin limit.", show_alert=True)
            return
        remote_sessions[MAIN_ADMIN_ID] = {"step": "set_admin_limit", "bot_id": remote_bot_id}
        current_limit = remote[1] if remote[1] is not None else 1
        await reply_styled(query.message, 
            f"Current additional-admin limit: {current_limit}\n"
            "Send a new value (0–10000).\n"
            "0 disables adding admins.\n"
            "Send /cancel to cancel.",
            parse_mode=None
        )
        await query.answer()
        return

    if data == "panel_admin_limit_back":
        if getattr(context.bot, "token", None) != MAIN_BOT_TOKEN or user_id != MAIN_ADMIN_ID:
            await query.answer("You are not authorized.", show_alert=True)
            return
        remote_sessions.pop(MAIN_ADMIN_ID, None)
        await query.message.edit_text(
            get_command_list_text(),
            reply_markup=get_command_keyboard(),
            parse_mode=None,
        )
        await query.answer()
        return

    if data == "noop":
        await query.answer()
        return

    if data.startswith("desc_"):
        cmd = data.removeprefix("desc_")
        if cmd in COMMAND_ORDER:
            await query.answer(_command_text(cmd), show_alert=False)
        else:
            await query.answer("Unknown command", show_alert=True)
        return

    if data == "about":
        await reply_styled(query.message, 
            "╭─────────────────────────────╮\n"
            f"│{_box_title('ʀᴇᴍᴏᴛᴇ ʙᴏᴛ ɪɴꜰᴏ')}│\n"
            "╰─────────────────────────────╯\n\n"
            "╰┈➤ Version: 3.0\n"
            "╰┈➤ Bot and admin management\n"
            "╰┈➤ Message queue and auto-reply\n"
            "╰┈➤ Interactive command panel\n"
            f"╰┈➤ ᴜᴘᴛɪᴍᴇ ➙ {get_uptime()}",
            parse_mode=None
        )
        await query.answer()
        return

    if data == "refresh_panel":
        is_main_bot = (
            getattr(context.bot, "token", None) == MAIN_BOT_TOKEN
            and query.message.chat.type == "private"
            and user_id == MAIN_ADMIN_ID
        )
        await query.message.edit_text(
            get_command_list_text(),
            reply_markup=get_command_keyboard(),
            parse_mode=None,
        )
        await query.answer()
        return

    commands_map = {
        "cmd_ping": "!ping",
        "cmd_help": "!help",
        "cmd_token": "!token",
        "cmd_deltoken": "!deltoken",
        "cmd_cleartoken": "!cleartoken",
        "cmd_admin": "!admin",
        "cmd_listadmin": "!listadmin",
        "cmd_deladmin": "!deladmin",
        "cmd_clearadmin": "!clearadmin",
        "cmd_addfosh": "!addfosh",
        "cmd_addfoshtext": "!addfoshtext",
        "cmd_delfosh": "!delfosh",
        "cmd_listfosh": "!listfosh",
        "cmd_clearfosh": "!clearfosh",
        "cmd_gpid": "!gpid",
        "cmd_setgp": "!setgp",
        "cmd_settime": "!settime",
        "cmd_setid": "!setid",
        "cmd_delid": "!delid",
        "cmd_clearid": "!clearid",
        "cmd_symbol": "!symbol",
        "cmd_bankai": "!bankai",
        "cmd_satk": "!satk",
        "cmd_status": "!status",
        "cmd_info": "!info",
        "cmd_lockreply": "!lockreply",
        "cmd_clearlockreply": "!clearlockreply",
        "cmd_setreply": "!setreply",
        "cmd_clearreply": "!clearreply",
        "cmd_setname": "!setname",
        "cmd_setbio": "!setbio",
        "cmd_setshort": "!setshort",
        "cmd_setphoto": "!setphoto",
        "cmd_clearphoto": "!clearphoto",
        "cmd_nobation": "!nobation",
        "cmd_nobatioff": "!nobatioff",
        "cmd_nobatitime": "!nobatitime",
    }
    if data in commands_map:
        cmd = commands_map[data]
        await query.answer(text=f"✅ {cmd}", show_alert=False)
    else:
        await query.answer()

async def h_help(update, context, args=""):
    """Display the visually blank glass command panel."""
    if not await check_admin(update, context):
        return

    try:
        if await _try_nobatai_like_ack(update.effective_message):
            return
        await update.effective_message.reply_text(
            get_command_list_text(),
            reply_markup=get_command_keyboard(),
            parse_mode=None,
        )
    except Exception as error:
        print(f"Help panel error: {type(error).__name__}: {error}")


async def h_panel(update, context, args=""):
    """Display the same blank-text glass command panel as !help."""
    try:
        if await _try_nobatai_like_ack(update.effective_message):
            return
        await update.effective_message.reply_text(
            get_command_list_text(),
            reply_markup=get_command_keyboard(),
            parse_mode=None,
        )
    except Exception as error:
        print(f"!panel send error (bot {get_bot_id(context)}): {type(error).__name__}: {error}")

async def h_ping(update, context, args):
    """Simple, styled health check with a single Telegram API request."""
    start = time.perf_counter()
    bot_info = await context.bot.get_me()
    latency = time.perf_counter() - start
    username = f"@{bot_info.username}" if bot_info.username else "unknown"
    text = (
        "╭─────────────────────────────╮\n"
        f"│{_box_title('ʙᴏᴛ ɪꜱ ᴏɴʟɪɴᴇ')}│\n"
        "╰─────────────────────────────╯\n"
        f"╰┈➤ ʙᴏᴛ ➙ {username}\n"
        f"╰┈➤ ʟᴀᴛᴇɴᴄʏ ➙ {latency:.2f} ₛ\n"
        f"╰┈➤ ᴜᴘᴛɪᴍᴇ ➙ {get_uptime()}"
    )
    await reply_styled(update.message, text, parse_mode=None)

async def h_token(update, context, args):
    token = args.strip()
    if not token:
        await reply_styled(update.message, "USAGE: !token [token]")
        return

    current_bot_id = get_bot_id(context)
    is_main = getattr(context.bot, "token", None) == MAIN_BOT_TOKEN

    if token == MAIN_BOT_TOKEN:
        await reply_styled(update.message, "❌ توکن Main Bot قابل ثبت نیست.")
        return

    if is_main:
        existing = await get_bot_by_token(token)
        if existing:
            await reply_styled(update.message, "❌ این توکن قبلاً ثبت شده است.")
            return
        bid = await add_bot(token)
        if not bid:
            await reply_styled(update.message, "❌ FAILED TO REGISTER BOT")
            return

        root_scope = await get_remote_scope(current_bot_id)
        if not root_scope or root_scope["root_bot_id"] != current_bot_id:
            await link_remote_bot(current_bot_id, current_bot_id, MAIN_ADMIN_ID)
            async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
                await db.execute(
                    "INSERT OR REPLACE INTO remote_owners "
                    "(bot_id, owner_id, expires_at, max_bots) VALUES (?, ?, NULL, NULL)",
                    (current_bot_id, MAIN_ADMIN_ID)
                )
                await db.commit()
        await link_remote_bot(bid, current_bot_id, MAIN_ADMIN_ID)
        await add_admin(MAIN_ADMIN_ID, bid)

        started = await bot_manager.add_bot(token, bid)
        if not started:
            await delete_bot_by_token(token)
            await reply_styled(update.message, 
                "❌ ربات ثبت شد ولی اجرا نشد. توکن را از BotFather بررسی کن و دوباره !token بزن."
            )
            return

        await reply_styled(update.message, 
            f"✅ ربات با موفقیت اجرا شد.\n"
            f"🆔 Bot ID: `{bid}`\n"
            f"🔒 Scope: `{current_bot_id}`\n"
            f"♾️ سهمیه: نامحدود"
        )
        return

    current_scope = await get_remote_scope(current_bot_id)
    if not current_scope:
        await reply_styled(update.message, "❌ این ربات ریموت معتبر نیست.")
        return

    if update.effective_user.id != current_scope["owner_id"]:
        await reply_styled(update.message, "⛔ فقط Owner این ریموت می‌تواند ربات جدید بسازد.")
        return

    root_id = current_scope["root_bot_id"]
    lock = remote_creation_locks.setdefault(root_id, asyncio.Lock())

    async with lock:
        async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
            cur = await db.execute(
                "SELECT max_bots FROM remote_owners WHERE bot_id = ? LIMIT 1",
                (root_id,)
            )
            row = await cur.fetchone()

        if not row:
            await reply_styled(update.message, "❌ پلن ریموت پیدا نشد.")
            return

        max_bots = int(row[0] or 1)
        owned_count = await count_remote_bots(root_id)
        if owned_count >= max_bots:
            await reply_styled(update.message, 
                f"❌ سقف ربات‌های این ریموت پر شده است: {max_bots}\n"
                f"📊 استفاده: {owned_count}/{max_bots}"
            )
            return

        existing = await get_bot_by_token(token)
        if existing:
            existing_scope = await get_remote_scope(existing["bot_id"])
            if not existing_scope or existing_scope["root_bot_id"] != root_id:
                await reply_styled(update.message, 
                    "❌ این توکن متعلق به ریموت دیگری است یا در سیستم رزرو شده."
                )
                return
            await reply_styled(update.message, "❌ این توکن قبلاً ثبت شده است.")
            return

        bid = await add_bot(token)
        if not bid:
            await reply_styled(update.message, "FAILED TO ADD BOT")
            return

        await link_remote_bot(bid, root_id, current_scope["owner_id"])
        await add_admin(current_scope["owner_id"], bid)

        started = await bot_manager.add_bot(token, bid)
        if not started:
            await delete_bot_by_token(token)
            await reply_styled(update.message, "FAILED TO START BOT")
            return

        await reply_styled(update.message, 
            f"╭─────────────────────────────╮\n"
            f"│{_box_title('ʀᴇᴍᴏᴛᴇ ʙᴏᴛ ᴀᴅᴅᴇᴅ')}│\n"
            f"╰─────────────────────────────╯\n"
            f"╰┈➤ Bot ID ➙ {bid}\n"
            f"╰┈➤ ᴜꜱᴀɢᴇ ➙ {owned_count + 1}/{max_bots}\n"
            f"╰┈➤ Scope ➙ {root_id}",
            parse_mode=None
        )



async def h_deltoken(update, context, args):
    token = args.strip()
    if not token:
        await reply_styled(update.message, "USAGE: !deltoken [token]")
        return
    if token == MAIN_BOT_TOKEN:
        await reply_styled(update.message, "CANNOT DELETE MAIN BOT")
        return

    current_bot_id = get_bot_id(context)
    is_main = getattr(context.bot, "token", None) == MAIN_BOT_TOKEN
    target = await get_bot_by_token(token)
    if not target:
        await reply_styled(update.message, "BOT NOT FOUND")
        return

    if not is_main:
        current_scope = await get_remote_scope(current_bot_id)
        target_scope = await get_remote_scope(target["bot_id"])
        if (not current_scope or not target_scope or
                current_scope["root_bot_id"] != target_scope["root_bot_id"]):
            await reply_styled(update.message, "❌ این توکن خارج از ریموت شماست.")
            return
        if target["bot_id"] == current_scope["root_bot_id"]:
            await reply_styled(update.message, "❌ ریموت اصلی را از داخل خودش نمی‌توان حذف کرد.")
            return

    await bot_manager.remove_bot(token)
    await delete_bot_by_token(token)
    await reply_styled(update.message, "BOT REMOVED")


async def h_cleartoken(update, context, args):
    current_bot_id = get_bot_id(context)
    is_main = getattr(context.bot, "token", None) == MAIN_BOT_TOKEN

    if is_main:
        await bot_manager.clear_all_except_main()
        await reply_styled(update.message, "ALL BOTS REMOVED EXCEPT MAIN")
        return

    scope = await get_remote_scope(current_bot_id)
    if not scope:
        await reply_styled(update.message, "❌ این ربات ریموت معتبر نیست.")
        return

    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        cur = await db.execute(
            """SELECT b.bot_id, b.token
               FROM bots b
               JOIN remote_bot_links l ON l.bot_id = b.bot_id
               WHERE l.root_bot_id = ? AND b.bot_id != ?""",
            (scope["root_bot_id"], scope["root_bot_id"])
        )
        children = await cur.fetchall()

    removed = 0
    for child_id, child_token in children:
        await bot_manager.remove_bot(child_token)
        await delete_bot_by_token(child_token)
        removed += 1

    await reply_styled(update.message, f"REMOTE CHILD BOTS CLEARED: {removed}")

async def h_admin(update, context, args):
    """Appoint a scoped remote admin; only that remote's owner may do so."""
    bid = get_bot_id(context)
    message = update.effective_message
    actor = update.effective_user
    if not actor or not message:
        return

    is_main_bot = getattr(context.bot, "token", None) == MAIN_BOT_TOKEN
    if is_main_bot:
        await reply_styled(message, "❌ ادمین‌های ریموت را از ریموت خودشان مدیریت کن؛ بات اصلی فقط برای اونر اصلی است.", parse_mode=None)
        return

    scope = await get_remote_scope(bid)
    if not scope:
        await reply_styled(message, "❌ این ربات به ریموت معتبری متصل نیست.", parse_mode=None)
        return

    owner_id = int(scope["owner_id"])
    if int(actor.id) != owner_id:
        await reply_styled(message, "⛔ فقط اونر همین ریموت می‌تواند ادمین اضافه کند.", parse_mode=None)
        return

    admin_id = None
    if message.reply_to_message and message.reply_to_message.from_user:
        admin_id = message.reply_to_message.from_user.id
    elif args.strip():
        try:
            admin_id = int(args.strip())
        except ValueError:
            await reply_styled(message, "❌ آیدی نامعتبر است.", parse_mode=None)
            return

    if not admin_id or admin_id <= 0:
        await reply_styled(message, "استفاده: !admin [ریپلای روی کاربر / آیدی]", parse_mode=None)
        return
    if admin_id == owner_id:
        await reply_styled(message, "❌ اونر همین ریموت از قبل دسترسی کامل دارد.", parse_mode=None)
        return

    root_id = int(scope["root_bot_id"])
                                                                               
    if owner_id != MAIN_ADMIN_ID:
        async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
            cur = await db.execute(
                "SELECT admin_limit FROM remote_owners WHERE bot_id = ? LIMIT 1",
                (root_id,),
            )
            limit_row = await cur.fetchone()
            admin_limit = int(limit_row[0]) if limit_row and limit_row[0] is not None else 1
            cur = await db.execute(
                """SELECT 1 FROM admins
                   WHERE admin_id = ? AND bot_id IN (
                       SELECT bot_id FROM remote_bot_links WHERE root_bot_id = ?
                       UNION SELECT ?
                   ) LIMIT 1""",
                (admin_id, root_id, root_id),
            )
            already_in_scope = await cur.fetchone() is not None
            cur = await db.execute(
                """SELECT COUNT(DISTINCT admin_id) FROM admins
                   WHERE bot_id IN (
                       SELECT bot_id FROM remote_bot_links WHERE root_bot_id = ?
                       UNION SELECT ?
                   ) AND admin_id != ?""",
                (root_id, root_id, owner_id),
            )
            count_row = await cur.fetchone()
            extra_admin_count = int(count_row[0] or 0)

        if not already_in_scope and extra_admin_count >= admin_limit:
            await reply_styled(
                message,
                f"❌ سقف ادمین‌های این ریموت پر شده است.\n👑 سقف مجاز: {admin_limit}\n📊 تعداد فعلی: {extra_admin_count}",
                parse_mode=None,
            )
            return

                                                                             
                                                                                 
    await add_admin(admin_id, root_id)
    await reply_styled(
        message,
        "✅ ادمین اضافه شد.",
        parse_mode=None,
    )

async def h_listadmin(update, context, args):
    bid = get_bot_id(context)
    scope = await get_remote_scope(bid)
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        if scope:
            root_id = int(scope["root_bot_id"])
            cur = await db.execute(
                """SELECT DISTINCT admin_id FROM admins
                   WHERE bot_id IN (
                       SELECT bot_id FROM remote_bot_links WHERE root_bot_id = ?
                       UNION SELECT ?
                   ) ORDER BY admin_id""",
                (root_id, root_id),
            )
        else:
            cur = await db.execute(
                "SELECT DISTINCT admin_id FROM admins WHERE bot_id = ? ORDER BY admin_id",
                (bid,),
            )
        admins = [row[0] for row in await cur.fetchall()]

    if not admins:
        await reply_styled(update.effective_message, "هنوز ادمینی ثبت نشده است.", parse_mode=None)
        return
    text = "ادمین‌های این ریموت:\n" + "\n".join(f"{i}. {aid}" for i, aid in enumerate(admins, 1))
    await reply_styled(update.effective_message, text, parse_mode=None)

async def h_deladmin(update, context, args):
    message = update.effective_message
    admin_id = None
    if message and message.reply_to_message and message.reply_to_message.from_user:
        admin_id = message.reply_to_message.from_user.id
    elif args.strip():
        try:
            admin_id = int(args.strip())
        except ValueError:
            await reply_styled(message, "❌ آیدی نامعتبر است.", parse_mode=None)
            return
    if not admin_id:
        await reply_styled(message, "استفاده: !deladmin [ریپلای / آیدی]", parse_mode=None)
        return

    bid = get_bot_id(context)
    scope = await get_remote_scope(bid)
    if not scope or not update.effective_user or int(update.effective_user.id) != int(scope["owner_id"]):
        await reply_styled(message, "⛔ فقط اونر ریموت می‌تواند ادمین‌ها را حذف کند.", parse_mode=None)
        return
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        if scope:
            root_id = int(scope["root_bot_id"])
            await db.execute(
                "DELETE FROM admins WHERE admin_id = ? AND bot_id IN (SELECT bot_id FROM remote_bot_links WHERE root_bot_id = ? UNION SELECT ?)",
                (admin_id, root_id, root_id),
            )
        else:
            await db.execute("DELETE FROM admins WHERE admin_id = ? AND bot_id = ?", (admin_id, bid))
        await db.commit()
    await reply_styled(message, f"✅ دسترسی ادمین {admin_id} از کل ریموت حذف شد.", parse_mode=None)

async def h_clearadmin(update, context, args):
    bid = get_bot_id(context)
    scope = await get_remote_scope(bid)
    if not scope or not update.effective_user or int(update.effective_user.id) != int(scope["owner_id"]):
        await reply_styled(update.effective_message, "⛔ فقط اونر ریموت می‌تواند ادمین‌ها را پاک کند.", parse_mode=None)
        return
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        if scope:
            root_id = int(scope["root_bot_id"])
            await db.execute(
                "DELETE FROM admins WHERE bot_id IN (SELECT bot_id FROM remote_bot_links WHERE root_bot_id = ? UNION SELECT ?)",
                (root_id, root_id),
            )
        else:
            await db.execute("DELETE FROM admins WHERE bot_id = ?", (bid,))
        await db.commit()
    await reply_styled(update.effective_message, "✅ ادمین‌های این ریموت پاک شدند.", parse_mode=None)

async def h_addfosh(update, context, args):
    bid = get_bot_id(context)
    gid = update.effective_chat.id
    if update.message.reply_to_message:
        content = update.message.reply_to_message.text or ""
        if not content:
            await reply_styled(update.message, "NO TEXT IN REPLIED MESSAGE")
            return
        if _utf16_units(content) > MAX_TELEGRAM_TEXT_UNITS:
            await reply_styled(update.message, "متن ریپلای‌شده از محدودیت ۴۰۹۶ واحد UTF-16 تلگرام بیشتر است؛ متن کوتاه‌تری اضافه کنید.")
            return
        reply_to_msg_id = update.message.reply_to_message.message_id
        await add_queued_message(content, gid, bid, reply_to_msg_id=reply_to_msg_id)
        await reply_styled(update.message, "✅ MESSAGE ADDED TO QUEUE WITH REPLY")
        return
    if args.strip():
        lines = args.strip().split('\n')
        count = 0
        rejected = 0
        for line in lines:
            line = line.strip()
            if line:
                if _utf16_units(line) > MAX_TELEGRAM_TEXT_UNITS:
                    rejected += 1
                    continue
                await add_queued_message(line, gid, bid)
                count += 1
        note = f"\n⚠️ {rejected} line(s) exceeded Telegram's 4096-unit limit and were not queued." if rejected else ""
        await reply_styled(update.message, f"✅ {count} MESSAGE(S) ADDED{note}")
        return
    await reply_styled(update.message, "USAGE: !addfosh [reply/text]")

async def h_addfoshtext(update, context, args):
    """Add a whole multi-line text as ONE queued FOSH message."""
    bid = get_bot_id(context)
    gid = update.effective_chat.id
    message = update.effective_message

    if message.reply_to_message:
        content = message.reply_to_message.text or message.reply_to_message.caption or ""
        if not content.strip():
            await reply_styled(message, "NO TEXT IN REPLIED MESSAGE")
            return
        if _utf16_units(content) > MAX_TELEGRAM_TEXT_UNITS:
            await reply_styled(message, "متن ریپلای‌شده از محدودیت ۴۰۹۶ واحد UTF-16 تلگرام بیشتر است؛ متن کوتاه‌تری اضافه کنید.")
            return
        reply_to_msg_id = message.reply_to_message.message_id
        await add_queued_message(content, gid, bid, reply_to_msg_id=reply_to_msg_id)
        await reply_styled(message, "✅ MULTI-LINE MESSAGE ADDED AS ONE QUEUED MESSAGE WITH REPLY")
        return

    content = args
    if not content.strip():
        await reply_styled(message, "USAGE: !addfoshtext [multi-line text]\nیا روی یک پیام متنی ریپلای کنید.")
        return
    if _utf16_units(content) > MAX_TELEGRAM_TEXT_UNITS:
        await reply_styled(message, "متن از محدودیت ۴۰۹۶ واحد UTF-16 تلگرام بیشتر است؛ آن را کوتاه‌تر کنید.")
        return

    await add_queued_message(content, gid, bid)
    line_count = len(content.splitlines())
    await reply_styled(message, 
        f"✅ MULTI-LINE MESSAGE ADDED AS ONE QUEUED MESSAGE\n"
        f"📄 LINES: {line_count}"
    )


async def h_delfosh(update, context, args):
    bid = get_bot_id(context)
    gid = update.effective_chat.id
    if not args.strip():
        messages = await get_queued_messages(gid, bid)
        if not messages:
            await reply_styled(update.message, "QUEUE IS EMPTY")
            return
        text = "QUEUE LIST:\n"
        for msg in messages:
            text += f"{msg['order_index']}. {msg['content']}\n"
        await reply_styled(update.message, text)
        return
    try:
        index = int(args.strip())
    except ValueError:
        await reply_styled(update.message, "INVALID INDEX")
        return
    await delete_queued_message_by_index(index, gid, bid)
    await reply_styled(update.message, f"MESSAGE {index} DELETED")

async def h_listfosh(update, context, args):
    bid = get_bot_id(context)
    gid = update.effective_chat.id
    messages = await get_queued_messages(gid, bid)
    if not messages:
        await reply_styled(update.message, "QUEUE IS EMPTY")
        return
    text = "QUEUE LIST:\n"
    for msg in messages:
        text += f"{msg['order_index']}. {msg['content']}\n"
    await reply_styled(update.message, text)

async def h_clearfosh(update, context, args):
    bid = get_bot_id(context)
    gid = update.effective_chat.id
    await clear_queued_messages(gid, bid)
    await reply_styled(update.message, "QUEUE CLEARED")

async def h_gpid(update, context, args):
    gid = update.effective_chat.id
    await reply_styled(update.message, f"GROUP ID: {gid}")

async def h_setgp(update, context, args):
    bid = get_bot_id(context)
    gid = update.effective_chat.id
    if args.strip():
        try: target_group = int(args.strip())
        except ValueError:
            await reply_styled(update.message, "INVALID GROUP ID")
            return
    else:
        target_group = gid
    await create_or_update_group_settings(gid, bid, target_group_id=target_group)
    await reply_styled(update.message, f"TARGET GROUP: {target_group}")

async def h_settime(update, context, args):
    """Set the FOSH interval for every bot in the same remote namespace."""
    bid = get_bot_id(context)
    gid = update.effective_chat.id
    if not args.strip():
        await reply_styled(update.message, "USAGE: !settime [seconds]")
        return
    try:
        interval = float(args.strip())
    except (TypeError, ValueError, OverflowError):
        await reply_styled(update.message, "INVALID NUMBER; use a finite number of seconds")
        return
    if not math.isfinite(interval) or interval <= 0:
        await reply_styled(update.message, "INTERVAL MUST BE A FINITE NUMBER GREATER THAN 0")
        return
    if interval > MAX_CONFIGURED_SEND_INTERVAL:
        await reply_styled(update.message, "MAXIMUM INTERVAL IS 86400 SECONDS (24 HOURS)")
        return

    requested_interval = interval
    interval = _effective_send_interval(interval)

    root_id = await get_remote_root_id(bid)
    scope_ids = await get_remote_bot_ids(root_id, include_root=True)
    if bid not in scope_ids:
        scope_ids.append(bid)

    scope_ids = sorted(set(int(scoped_bid) for scoped_bid in scope_ids))
    if not scope_ids:
        await reply_styled(update.message, "هیچ رباتی در این ریموت پیدا نشد.", parse_mode=None)
        return
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        await db.executemany(
            """INSERT INTO group_settings (group_id, bot_id, send_interval)
               VALUES (?, ?, ?)
               ON CONFLICT(group_id, bot_id) DO UPDATE SET send_interval=excluded.send_interval""",
            [(int(gid), scoped_bid, float(interval)) for scoped_bid in scope_ids],
        )
        await db.commit()

    adjustment = (
        f"\nحداقل فاصلهٔ تنظیم‌شده {MIN_CONFIGURED_SEND_INTERVAL:g} ثانیه است؛ "
        f"مقدار درخواستی به {interval:g} ثانیه تبدیل شد."
        if requested_interval < MIN_CONFIGURED_SEND_INTERVAL else ""
    )
    await reply_styled(update.message,
        f"INTERVAL: {interval:g}s\nAPPLIED TO {len(scope_ids)} BOT(S) IN THIS REMOTE SCOPE"
        f"\nفاصلهٔ زمان‌بندی‌شده برای هر بات در هر گروه: {MIN_GROUP_SEND_INTERVAL:g} ثانیه.{adjustment}"
    )

async def h_setid(update, context, args):
    bid = get_bot_id(context)
    gid = update.effective_chat.id
    user_id = None
    if update.message.reply_to_message:
        user_id = update.message.reply_to_message.from_user.id
    elif args.strip():
        try: user_id = int(args.strip())
        except ValueError:
            await reply_styled(update.message, "INVALID ID")
            return
    if not user_id:
        await reply_styled(update.message, "USAGE: !setid [reply/id]")
        return
    await add_tag_id(user_id, bid, gid)
    await reply_styled(update.message, f"USER TAGGED: {user_id}")

async def h_delid(update, context, args):
    bid = get_bot_id(context)
    gid = update.effective_chat.id
    user_id = None
    if update.message.reply_to_message:
        user_id = update.message.reply_to_message.from_user.id
    elif args.strip():
        try: user_id = int(args.strip())
        except ValueError:
            await reply_styled(update.message, "INVALID ID")
            return
    if not user_id:
        await reply_styled(update.message, "USAGE: !delid [reply/id]")
        return
    await delete_tag_id(user_id, bid, gid)
    await reply_styled(update.message, f"USER UNTAGGED: {user_id}")

async def h_clearid(update, context, args):
    bid = get_bot_id(context)
    gid = update.effective_chat.id
    await clear_tag_ids(bid, gid)
    await reply_styled(update.message, "TAGS CLEARED")

async def h_symbol(update, context, args):
    """Set the visual symbol used for saved user-ID tags.

    IMPORTANT: !symbol is NOT the command prefix.  Older versions incorrectly
    wrote the symbol into bots.command_prefix, which made the bot appear
    offline because it stopped recognizing commands beginning with !.
    The symbol belongs to the current bot + current group in group_settings.
    """
    bid = get_bot_id(context)
    gid = update.effective_chat.id
    symbol = args.strip()

    if not symbol:
        await reply_styled(update.message, "USAGE: !symbol [symbol]")
        return

    settings = await get_group_settings(gid, bid)
    if not settings:
        await create_or_update_group_settings(
            gid, bid,
            target_group_id=gid,
            send_interval=1.0,
            tag_symbol=symbol
        )
    else:
        await create_or_update_group_settings(gid, bid, tag_symbol=symbol)

    await update_bot_prefix(bid, "!")
    context.application.bot_data['prefix'] = "!"

    await reply_styled(update.message, f"TAG SYMBOL: {symbol}")
    print(f"🏷️ Tag symbol changed for bot {bid}, group {gid}: {symbol}")

_fosh_tasks = {}


def _fosh_task_key(bot_id, group_id):
    return (int(bot_id), int(group_id))


def _cleanup_fosh_task(task):
    for key, current in list(_fosh_tasks.items()):
        if current is task:
            _fosh_tasks.pop(key, None)


async def _stop_fosh_task(bot_id, group_id):
    key = _fosh_task_key(bot_id, group_id)
    task = _fosh_tasks.pop(key, None)
    if task and not task.done():
        task.cancel()
        try:
            await asyncio.wait_for(task, timeout=5)
        except (asyncio.CancelledError, asyncio.TimeoutError):
            pass
        except Exception as e:
            print(f"⚠️ FOSH task stop error ({bot_id}, {group_id}): {e}")


def _start_fosh_task(bot, group_id, bot_id, context):
    key = _fosh_task_key(bot_id, group_id)
    old = _fosh_tasks.get(key)
    if old and not old.done():
        return old
    task = asyncio.create_task(
        run_fosh_forever(bot, group_id, bot_id, context),
        name=f"fosh-{bot_id}-{group_id}"
    )
    _fosh_tasks[key] = task
    task.add_done_callback(_cleanup_fosh_task)
    return task


def _is_fosh_task_running(bot_id, group_id):
    task = _fosh_tasks.get(_fosh_task_key(bot_id, group_id))
    return bool(task and not task.done())


async def resume_fosh_tasks_for_bot(bot, bot_id):
    """Resume jobs whose persisted status was active before a bot/runtime restart."""
    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        cur = await db.execute(
            "SELECT group_id FROM fosh_status WHERE bot_id = ? AND is_sending = 1",
            (int(bot_id),)
        )
        group_ids = [int(row[0]) for row in await cur.fetchall()]
    for group_id in group_ids:
        try:
            if not _is_fosh_task_running(bot_id, group_id):
                _start_fosh_task(bot, group_id, bot_id, None)
                print(f"🔁 Resumed BANKAI for bot {bot_id}, group {group_id}")
        except Exception as e:
            print(f"⚠️ Could not resume BANKAI (bot {bot_id}, group {group_id}): {e}")


async def h_bankai(update, context, args):
    bid = get_bot_id(context)
    gid = update.effective_chat.id

    is_sending = await get_fosh_status(gid, bid)
    task_running = _is_fosh_task_running(bid, gid)
    if is_sending and task_running:
        await reply_styled(update.message, "⏳ FOSH در حال اجراست")
        return
    if is_sending and not task_running:
        print(f"⚠️ Stale FOSH status repaired for group {gid}, bot {bid}")
        await set_fosh_status(gid, bid, 0)

    messages = await get_queued_messages(gid, bid)
    if not messages:
        await reply_styled(update.message, "📭 صف خالی است")
        return
    settings = await get_group_settings(gid, bid)
    if not settings:
        await create_or_update_group_settings(
            gid, bid,
            target_group_id=gid,
            send_interval=1.0,
            tag_symbol='𒀽'
        )
        print(f"✅ تنظیمات پیش‌فرض برای گروه {gid} ایجاد شد")
        settings = await get_group_settings(gid, bid)
    await _stop_fosh_task(bid, gid)
    await set_fosh_status(gid, bid, 1)
    _start_fosh_task(context.bot, gid, bid, context)
    await reply_styled(update.message, "✅ BANKAI شروع شد (ارسال پیام‌ها)")
    print(f"🚀 FOSH started for group {gid} with {len(messages)} messages")

async def h_satk(update, context, args):
    bid = get_bot_id(context)
    gid = update.effective_chat.id
    is_sending = await get_fosh_status(gid, bid)
    if not is_sending:
        await reply_styled(update.message, "BANKAI NOT RUNNING")
        return
    await set_fosh_status(gid, bid, 0)
    await _stop_fosh_task(bid, gid)
    await reply_styled(update.message, "BANKAI STOPPED")

async def h_status(update, context, args):
    bid = get_bot_id(context)
    gid = update.effective_chat.id
    is_sending = await get_fosh_status(gid, bid)
    messages = await get_queued_messages(gid, bid)
    settings = await get_group_settings(gid, bid)
    interval = _effective_send_interval(settings.get('send_interval', 1.0) if settings else 1.0)
    target = settings.get('reply_target_msg_id') if settings else None
    rr_enabled = settings.get('round_robin_enabled', 0) if settings else 0
    rr_interval = _effective_send_interval(settings.get('round_robin_interval', 1.0) if settings else 1.0)
    await reply_styled(update.message, 
        f"STATUS: {'RUNNING' if is_sending else 'STOPPED'}\n"
        f"QUEUE: {len(messages)} MESSAGES\n"
        f"INTERVAL: {interval}s\n"
        f"REPLY TARGET: {target if target else 'NONE'}\n"
        f"NOBATI: {'ON' if rr_enabled else 'OFF'}\n"
        f"NOBATI INTERVAL: {rr_interval:g}s\n"
        f"UPTIME: {get_uptime()}\n"
        f"GROUP ID: {gid}"
    )

async def h_info(update, context, args):
    bid = get_bot_id(context)
    gid = update.effective_chat.id
    counts = await get_mention_counts(bid, gid)
    tag_user_ids = await get_tag_ids(bid, gid)

    if not tag_user_ids:
        await reply_styled(update.message, "ℹ️ برای این گروه هیچ کاربری با !setid ثبت نشده است.")
        return

    count_map = {user_id: count for user_id, count in counts}
    lines = ["📊 INFO — آمار منشن‌ها", ""]
    for user_id in tag_user_ids:
        count = count_map.get(user_id, 0)
        try:
            chat = await context.bot.get_chat(user_id)
            display = f"@{chat.username}" if getattr(chat, "username", None) else (getattr(chat, "full_name", None) or str(user_id))
        except Exception:
            display = str(user_id)
        lines.append(f"👤 {display} — {count} بار")

    await reply_styled(update.message, "\n".join(lines))

async def h_lockreply(update, context, args):
    message = update.effective_message
    target = message.reply_to_message if message else None
    if not target:
        await reply_styled(message, 
            "USAGE: Reply to a message and send !lockreply to set it as reply target for BANKAI."
        )
        return

    bid = get_bot_id(context)
    gid = update.effective_chat.id
    target_user_id = target.from_user.id if target.from_user else None
    target_chat_id = target.chat.id if target.chat else gid
    target_message_id = target.message_id

    if target.text and target_user_id:
        await cache_reply_text_message(
            target_chat_id, bid, target_user_id, target_message_id, target.text
        )

    await create_or_update_group_settings(
        gid,
        bid,
        reply_target_msg_id=target_message_id,
        reply_target_user_id=target_user_id,
        reply_target_chat_id=target_chat_id,
    )
    await reply_styled(message, "🔒 تنظیم شد")

async def h_clearlockreply(update, context, args):
    """Clear the !lockreply target for this group/bot only."""
    message = update.effective_message
    bid = get_bot_id(context)
    gid = update.effective_chat.id
    settings = await get_group_settings(gid, bid)
    if not settings or not settings.get("reply_target_msg_id"):
        await reply_styled(message, "ℹ️ REPLY LOCK IS ALREADY CLEAR")
        return
    await _clear_reply_lock(gid, bid)
    await reply_styled(message, "🔓 پاک شد")


async def h_setreply(update, context, args):
    """Enable Auto Reply for the sender of any replied message type."""
    message = update.effective_message
    bid = get_bot_id(context)
    gid = update.effective_chat.id

    user_id = None
    if message.reply_to_message and message.reply_to_message.from_user:
        user_id = message.reply_to_message.from_user.id
    elif args.strip():
        try:
            user_id = int(args.strip())
        except ValueError:
            await reply_styled(message, "INVALID USER ID")
            return

    if not user_id:
        await reply_styled(message, 
            "USAGE: Reply to any user's message (text/GIF/sticker/photo/etc.) and send !setreply"
        )
        return
    if user_id == bid:
        await reply_styled(message, "❌ CANNOT SET AUTO REPLY FOR THE BOT ITSELF")
        return

    await add_auto_reply_user(user_id, bid)
    await set_auto_reply_setting(bid, 1, scope_type='group', scope_group_id=gid)

    queue = await get_queued_messages(gid, bid)
    valid_count = sum(1 for m in queue if m.get('content') and m['content'].strip())
    await reply_styled(message, "✅ فعال شد")


async def h_clearreply(update, context, args):
    """Clear every Auto Reply registration for the current bot."""
    message = update.effective_message
    bid = get_bot_id(context)
    gid = update.effective_chat.id

    users = await get_auto_reply_users(bid)
    await clear_auto_reply_users(bid)
    await set_auto_reply_setting(bid, 0, scope_type='group', scope_group_id=gid)

    await reply_styled(message, "✅ پاک شد")


async def h_nobation(update, context, args=""):
    bid = get_bot_id(context)
    gid = update.effective_chat.id
    settings = await get_group_settings(gid, bid)
    if not settings:
        await create_or_update_group_settings(
            gid, bid,
            target_group_id=gid,
            send_interval=1.0,
            round_robin_interval=1.0,
            tag_symbol='𒀽'
        )
    await set_round_robin_enabled(gid, bid, True)
    await reply_styled(update.message,
        "✅ NOBATI ACTIVATED\n\n"
        "Bots in this group will send messages in turn.\n"
        "Use !nobatioff to disable or !nobatitime [seconds] to change the turn interval."
    )
    print(f"✅ Nobati activated for group {gid}, bot {bid}")


async def h_nobatioff(update, context, args=""):
    bid = get_bot_id(context)
    gid = update.effective_chat.id
    await set_round_robin_enabled(gid, bid, False)
    await reply_styled(update.message,
        "❌ NOBATI DEACTIVATED\n\n"
        "Bots will send messages independently.\n"
        "Use !nobation to activate again."
    )
    print(f"✅ Nobati deactivated for group {gid}, bot {bid}")


async def h_nobatitime(update, context, args=""):
    """Show or configure the per-turn delay used only by Nobati round-robin."""
    bid = get_bot_id(context)
    gid = update.effective_chat.id
    if not (args or "").strip():
        settings = await get_group_settings(gid, bid)
        interval = _effective_send_interval(
            settings.get("round_robin_interval", 1.0) if settings else 1.0
        )
        await reply_styled(update.message, f"NOBATI INTERVAL: {interval:g}s\nUsage: !nobatitime [seconds]")
        return

    try:
        requested_interval = float(args.strip())
    except (TypeError, ValueError, OverflowError):
        await reply_styled(update.message, "INVALID NUMBER; use a finite number of seconds")
        return
    if not math.isfinite(requested_interval) or requested_interval <= 0:
        await reply_styled(update.message, "INTERVAL MUST BE A FINITE NUMBER GREATER THAN 0")
        return
    if requested_interval > MAX_CONFIGURED_SEND_INTERVAL:
        await reply_styled(update.message, "MAXIMUM INTERVAL IS 86400 SECONDS (24 HOURS)")
        return

    interval = _effective_send_interval(requested_interval)
    root_id = await get_remote_root_id(bid)
    scope_ids = sorted(set(await get_remote_bot_ids(root_id, include_root=True) + [bid]))
    for scoped_bid in scope_ids:
        await create_or_update_group_settings(gid, scoped_bid, round_robin_interval=interval)

    adjustment = (
        f"\nMinimum interval is {MIN_CONFIGURED_SEND_INTERVAL:g}s; adjusted to {interval:g}s."
        if requested_interval < MIN_CONFIGURED_SEND_INTERVAL else ""
    )
    await reply_styled(update.message,
        f"✅ NOBATI INTERVAL: {interval:g}s\nAPPLIED TO {len(scope_ids)} BOT(S) IN THIS REMOTE SCOPE{adjustment}"
    )

async def h_setname(update, context, args):
    if not args.strip():
        await reply_styled(update.message, "USAGE: !setname [name]")
        return
    new_name = args.strip()
    bot = context.bot
    try:
        await bot.set_my_name(new_name)
        await reply_styled(update.message, f"NAME CHANGED TO: {new_name}")
    except Exception as e:
        await reply_styled(update.message, f"FAILED: {str(e)}")

async def h_setbio(update, context, args):
    """Set the bio/description for the exact bot receiving this command.

    Telegram exposes two bot profile text fields: description and short description.
    Keep both in sync so !setbio behaves consistently for Main Bot and every remote.
    """
    message = update.effective_message
    new_bio = (args or "").strip()
    if not new_bio:
        await reply_styled(message, "USAGE: !setbio [bio]")
        return

    bot = context.bot
    bot_id = get_bot_id(context)
    try:
        me = await bot.get_me()

        await bot.set_my_description(description=new_bio)

        short_bio = new_bio[:120]
        await bot.set_my_short_description(short_description=short_bio)

        await reply_styled(message, 
            f"✅ BIO CHANGED\n"
            f"🤖 @{me.username or 'unknown'}\n"
            f"🆔 Bot ID: {me.id}\n"
            f"🔧 Internal ID: {bot_id}\n\n"
            f"Description:\n{new_bio}\n\n"
            f"Short Description:\n{short_bio}"
        )
        print(f"✅ Bio updated for @{me.username} (bot_id={bot_id}, telegram_id={me.id})")
    except Exception as e:
        print(f"❌ setbio failed for bot_id={bot_id}: {type(e).__name__}: {e}")
        await reply_styled(message, 
            f"❌ SETBIO FAILED\n"
            f"🤖 Bot ID: {bot_id}\n"
            f"⚠️ {type(e).__name__}: {e}"
        )

async def h_setshort(update, context, args):
    """Set only the short description for the exact bot receiving this command."""
    message = update.effective_message
    new_short = (args or "").strip()
    if not new_short:
        await reply_styled(message, "USAGE: !setshort [short description]")
        return

    if len(new_short) > 120:
        await reply_styled(message, "❌ Short Description حداکثر ۱۲۰ کاراکتر است.")
        return

    bot = context.bot
    bot_id = get_bot_id(context)
    try:
        me = await bot.get_me()
        await bot.set_my_short_description(short_description=new_short)
        await reply_styled(message, 
            f"✅ SHORT DESCRIPTION CHANGED\n"
            f"🤖 @{me.username or 'unknown'}\n"
            f"🆔 Bot ID: {me.id}\n"
            f"🔧 Internal ID: {bot_id}\n\n"
            f"{new_short}"
        )
        print(
            f"✅ Short description updated for @{me.username} "
            f"(bot_id={bot_id}, telegram_id={me.id})"
        )
    except Exception as e:
        print(
            f"❌ setshort failed for bot_id={bot_id}: "
            f"{type(e).__name__}: {e}"
        )
        await reply_styled(message, 
            f"❌ SETSHORT FAILED\n"
            f"🤖 Bot ID: {bot_id}\n"
            f"⚠️ {type(e).__name__}: {e}"
        )


async def h_setphoto(update, context, args):
    """Set the profile photo of the exact bot receiving this command.

    Usage: reply to a photo with !setphoto.
    """
    message = update.effective_message
    reply = message.reply_to_message if message else None

    if not reply or not reply.photo:
        await reply_styled(message, 
            "USAGE: روی یک عکس ریپلای کنید و `!setphoto` را ارسال کنید."
        )
        return

    bot = context.bot
    bot_id = get_bot_id(context)

    try:
        from telegram import InputProfilePhotoStatic

        if not hasattr(bot, "set_my_profile_photo"):
            await reply_styled(message, 
                "❌ نسخه python-telegram-bot نصب‌شده از تغییر عکس پروفایل بات پشتیبانی نمی‌کند.\n"
                "این قابلیت به نسخه 22.7 یا بالاتر نیاز دارد."
            )
            return

        photo = reply.photo[-1]

                                                                              
                                                                               
                                                                               
        tg_file = await photo.get_file()
        with tempfile.NamedTemporaryFile(prefix="setphoto_", suffix=".jpg", delete=False) as tmp:
            temp_photo_path = tmp.name

        try:
            await tg_file.download_to_drive(custom_path=temp_photo_path)
            with open(temp_photo_path, "rb") as photo_file:
                profile_photo = InputProfilePhotoStatic(photo=photo_file)

                me = await bot.get_me()
                await bot.set_my_profile_photo(photo=profile_photo)
        finally:
            try:
                os.remove(temp_photo_path)
            except OSError:
                pass

        await reply_styled(message, "✅ عکس پروفایل تغییر کرد.", parse_mode=None)
        print(
            f"✅ Profile photo updated for @{me.username} "
            f"(bot_id={bot_id}, telegram_id={me.id})"
        )
    except Exception as e:
        print(
            f"❌ setphoto failed for bot_id={bot_id}: "
            f"{type(e).__name__}: {e}"
        )
        await reply_styled(message, 
            f"❌ SETPHOTO FAILED\n"
            f"🤖 Bot ID: {bot_id}\n"
            f"⚠️ {type(e).__name__}: {e}"
        )


async def h_clearphoto(update, context, args):
    """Remove profile photos only from bots in the invoking remote namespace."""
    message = update.effective_message
    bid = get_bot_id(context)

    try:
        from telegram import Bot

        root_id = await get_remote_root_id(bid)
        scoped_ids = sorted(set(await get_remote_bot_ids(root_id, include_root=True) + [bid]))
        placeholders = ",".join("?" for _ in scoped_ids)
        async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
            cur = await db.execute(
                f"SELECT bot_id, token, username FROM bots "
                f"WHERE bot_id IN ({placeholders}) AND token != ? ORDER BY bot_id",
                (*scoped_ids, MAIN_BOT_TOKEN),
            )
            rows = await cur.fetchall()

        if not rows:
            await reply_styled(
                message,
                "ℹ️ در محدودهٔ ریموت فعلی ربات دیگری برای پاک‌کردن عکس پروفایل وجود ندارد.",
                parse_mode=None,
            )
            return

        success = []
        failed = []
        for bot_id, token, username in rows:
            try:
                async with Bot(token=token) as remote_bot:
                    if not hasattr(remote_bot, "remove_my_profile_photo"):
                        failed.append(f"{bot_id} (نسخهٔ کتابخانه پشتیبانی نمی‌کند)")
                        continue
                    await remote_bot.remove_my_profile_photo()
                    success.append(f"@{username}" if username else str(bot_id))
            except asyncio.CancelledError:
                raise
            except Exception as error:
                failed.append(f"{username or bot_id}: {type(error).__name__}")

        await reply_styled(
            message,
            "✅ انجام شد." if success else "❌ انجام نشد.",
            parse_mode=None,
        )
    except asyncio.CancelledError:
        raise
    except Exception as error:
        await reply_styled(
            message,
            f"❌ پاک‌کردن عکس پروفایل ناموفق بود: {type(error).__name__}",
            parse_mode=None,
        )



class BotManager:
    def __init__(self):
        self.applications = {}
        self.main_token = MAIN_BOT_TOKEN
        self.monitor_task = None
        self.restart_locks = {}
        self.token_locks = {}
        self.stopping = False

    @staticmethod
    def configure_application(app, bot_id):
        app.bot_data['bot_id'] = bot_id
        app.bot_data['prefix'] = DEFAULT_COMMAND_PREFIX

        if getattr(app.bot, "token", None) == MAIN_BOT_TOKEN:
            app.bot_data["is_main_bot"] = True

        if app.bot_data.get("is_main_bot") or getattr(app.bot, "token", None) == MAIN_BOT_TOKEN:
            app.add_handler(
                MessageHandler(
                    filters.Regex(r"(?i)^\s*!remot\s*$") & filters.ChatType.PRIVATE,
                    main_start,
                ),
                group=-1000,
            )
            app.add_handler(
                MessageHandler(
                    filters.TEXT & filters.ChatType.PRIVATE,
                    handle_main_remote_input,
                ),
                group=-90,
            )
        if getattr(app.bot, "token", None) == MAIN_BOT_TOKEN:
            app.add_handler(
                CallbackQueryHandler(main_remote_callback, pattern=r"^main_")
            )
                                                                                              
        app.add_handler(
            MessageHandler(filters.ALL, handle_message),
            group=-50,
        )
        app.add_handler(CallbackQueryHandler(handle_callback_query))
        app.add_error_handler(handle_bot_error)
        return app

    @staticmethod
    def build_application(token):
        return (
            Application.builder()
            .token(token)
            .connect_timeout(30)
            .read_timeout(60)
            .write_timeout(60)
            .pool_timeout(30)
            .get_updates_connect_timeout(30)
            .get_updates_read_timeout(60)
            .get_updates_write_timeout(60)
            .get_updates_pool_timeout(30)
            .build()
        )

    async def start_application(self, app):
        await app.initialize()
        try:
            await app.bot.delete_webhook(drop_pending_updates=False)
        except Exception as e:
            print(f"⚠️ delete_webhook failed: {e}")
        bot_info = await app.bot.get_me()
        await app.start()
        if not getattr(app, 'updater', None):
            raise RuntimeError('Updater is unavailable')
        await app.updater.start_polling(
            allowed_updates=Update.ALL_TYPES,
            drop_pending_updates=False,
            bootstrap_retries=-1,
        )
        if not app.updater.running:
            raise RuntimeError('Polling failed to start')
        print(f"✅ Bot started: @{bot_info.username} (ID: {bot_info.id})")

    @staticmethod
    async def stop_application(app):
        try:
            if hasattr(app, 'updater') and app.updater and app.updater.running:
                await app.updater.stop()
        except Exception as e:
            print(f"Stop updater error: {e}")
        try:
            if app.running:
                await app.stop()
        except Exception as e:
            print(f"Stop application error: {e}")
        try:
            await app.shutdown()
        except Exception as e:
            print(f"Shutdown error: {e}")

    async def _create_and_start(self, token, bot_id):
        lock = self.token_locks.setdefault(token, asyncio.Lock())
        async with lock:
            existing = self.applications.get(token)
            if existing is not None and getattr(getattr(existing, 'updater', None), 'running', False):
                return existing
            if existing is not None:
                try:
                    await self.stop_application(existing)
                except Exception:
                    pass
                self.applications.pop(token, None)
            app = self.build_application(token)
            self.configure_application(app, bot_id)
            app.bot_data['prefix'] = await get_bot_prefix(bot_id)
            try:
                await self.start_application(app)
                self.applications[token] = app
                await resume_fosh_tasks_for_bot(app.bot, bot_id)
                return app
            except Exception:
                try:
                    await self.stop_application(app)
                except Exception:
                    pass
                raise

    async def restart_bot(self, token, reason='health check'):
        if self.stopping:
            return False
        lock = self.restart_locks.setdefault(token, asyncio.Lock())
        if lock.locked():
            return False
        async with lock:
            if self.stopping:
                return False
            row = await get_bot_by_token(token)
            if not row:
                print(f"⚠️ Cannot restart bot: token is no longer registered")
                return False
            bot_id = row['bot_id']
            old_app = self.applications.get(token)
            print(f"🔄 Restarting bot {bot_id} ({reason})")
            for key in [k for k in list(_fosh_tasks) if k[0] == int(bot_id)]:
                await _stop_fosh_task(*key)
            if old_app is not None:
                try:
                    await self.stop_application(old_app)
                except Exception as e:
                    print(f"⚠️ Old app stop failed: {e}")
                self.applications.pop(token, None)
            delay = 2
            for attempt in range(1, 6):
                if self.stopping:
                    return False
                try:
                    await self._create_and_start(token, bot_id)
                    print(f"✅ Bot recovered: {bot_id}")
                    return True
                except Exception as e:
                    msg = str(e)
                    if 'Conflict' in msg or 'terminated by other getUpdates request' in msg:
                        print(f"🚨 BOT CONFLICT for {bot_id}: another process/instance is polling this token. Stop the other instance.")
                    print(f"❌ Restart attempt {attempt}/5 failed for {bot_id}: {type(e).__name__}: {e}")

                    delay = min(delay * 2, 60)
            print(f"🚨 Bot {bot_id} could not be recovered now; watchdog will retry.")
            return False

    async def enforce_expired_remote_subscriptions(self):
        """Disable expired scopes and stop their polling/sender tasks."""
        async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
            cur = await db.execute("SELECT bot_id, expires_at FROM remote_owners WHERE expires_at IS NOT NULL")
            rows = await cur.fetchall()
        now = datetime.now(timezone.utc)
        for root_id, raw_expiry in rows:
            try:
                expiry = datetime.fromisoformat(str(raw_expiry).replace("Z", "+00:00"))
                if expiry.tzinfo is None:
                    expiry = expiry.replace(tzinfo=timezone.utc)
            except (TypeError, ValueError, OverflowError):
                continue
            if expiry > now:
                continue
            if not await get_remote_scope_state(int(root_id)):
                continue
            await set_remote_scope_active(int(root_id), False)
            scoped_ids = set(await get_remote_bot_ids(int(root_id), include_root=True) + [int(root_id)])
            for bot_id in scoped_ids:
                for task_key in [key for key in list(_fosh_tasks) if key[0] == int(bot_id)]:
                    await _stop_fosh_task(*task_key)
                async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
                    cur = await db.execute("SELECT token FROM bots WHERE bot_id=? LIMIT 1", (int(bot_id),))
                    token_row = await cur.fetchone()
                if not token_row:
                    continue
                token = token_row[0]
                app = self.applications.pop(token, None)
                if app is not None:
                    try:
                        await self.stop_application(app)
                    except Exception as error:
                        print(f"⚠️ Expired remote stop failed (bot={bot_id}): {type(error).__name__}")
            print(f"⏰ Remote subscription expired and disabled: root={root_id}")

    async def watchdog(self):
        print("🛡️ Bot watchdog started")
        failures = {}
        semaphore = asyncio.Semaphore(10)

        async def check_one(token, app):
            async with semaphore:
                bot_id = app.bot_data.get("bot_id", "unknown")
                try:
                    if not app.running:
                        raise RuntimeError("Application is not running")
                    updater = getattr(app, "updater", None)
                    if not updater or not updater.running:
                        raise RuntimeError("Polling updater is not running")
                    updater_task = getattr(updater, "_polling_task", None)
                    if updater_task is not None and updater_task.done():
                        exc = updater_task.exception() if not updater_task.cancelled() else None
                        raise RuntimeError(f"Polling task stopped: {exc!r}")
                    await asyncio.wait_for(app.bot.get_me(), timeout=12)
                    failures.pop(token, None)
                except asyncio.CancelledError:
                    raise
                except Exception as error:
                    failures[token] = failures.get(token, 0) + 1
                    print(f"⚠️ Health check failed for bot {bot_id} ({failures[token]}/3): {type(error).__name__}: {error}")
                    if failures[token] >= 3:
                        await self.restart_bot(token, reason="3 consecutive health-check failures")
                        failures.pop(token, None)

        while not self.stopping:
            try:
                await self.enforce_expired_remote_subscriptions()
                apps = list(self.applications.items())
                await asyncio.gather(*(check_one(token, app) for token, app in apps))
                await asyncio.sleep(30)
            except asyncio.CancelledError:
                break
            except Exception as error:
                print(f"❌ Watchdog error: {type(error).__name__}: {error}")
                await asyncio.sleep(10)
        print("🛡️ Bot watchdog stopped")

    def start_watchdog(self):
        if self.monitor_task is None or self.monitor_task.done():
            self.monitor_task = asyncio.create_task(self.watchdog(), name='bot-watchdog')

    async def stop_watchdog(self):
        task = self.monitor_task
        self.monitor_task = None
        if task and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    async def add_bot(self, token, bot_id=None):
        if not bot_id:
            existing = await get_bot_by_token(token)
            if existing:
                bot_id = existing['bot_id']
            else:
                bot_id = await add_bot(token)
                if not bot_id:
                    existing = await get_bot_by_token(token)
                    bot_id = existing['bot_id'] if existing else None
        if not bot_id:
            print("❌ Error getting bot_id for a stored bot")
            return False
        if token in self.applications:
            return False
        try:
                                                                   
            await asyncio.wait_for(self._create_and_start(token, bot_id), timeout=45)
            print(f"✅ Bot started: {bot_id}")
            return True
        except asyncio.TimeoutError:
            print(f"⚠️ Bot {bot_id} start timed out; skipped so other bots can continue.")
            return False
        except Exception as e:
            error_text = str(e)
            error_name = type(e).__name__
            print(f"❌ Bot {bot_id} start error: {error_name}: {error_text}")
            lowered = error_text.lower()
            if (
                error_name.lower() in {"invalidtoken", "unauthorized"}
                or "invalid token" in lowered
                or "unauthorized" in lowered
                or "token is invalid" in lowered
            ):
                print(f"⛔ Stored bot {bot_id} has an invalid/unauthorized token; it was skipped.")
            return False

    async def remove_bot(self, token):
        if token == self.main_token:
            return False
        if token in self.applications:
            app = self.applications[token]
            bot_id = app.bot_data.get('bot_id')
            if bot_id is not None:
                for key in [k for k in list(_fosh_tasks) if k[0] == int(bot_id)]:
                    await _stop_fosh_task(*key)
            try:
                await self.stop_application(app)
            except Exception:
                pass
            del self.applications[token]
        await delete_bot_by_token(token)
        return True

    async def clear_all_except_main(self):
        # Stop processes first but leave DB relationships intact until the cleanup
        # function can identify every root scope and remove its dependent settings.
        tokens = [t for t in self.applications.keys() if t != self.main_token]
        for token in tokens:
            app = self.applications.pop(token, None)
            if app is None:
                continue
            bot_id = app.bot_data.get("bot_id")
            if bot_id is not None:
                for task_key in [key for key in list(_fosh_tasks) if key[0] == int(bot_id)]:
                    await _stop_fosh_task(*task_key)
            try:
                await self.stop_application(app)
            except Exception as error:
                print(f"⚠️ Bot stop during !cleartoken failed: {type(error).__name__}")
        await clear_all_tokens_except_main(self.main_token)
        return True

    async def load_existing_bots(self):
        bots = await get_all_bots()
        loaded_roots = set()
        for bot in bots:
            token = bot['token']
            bid = bot['bot_id']
            if token == self.main_token or token in self.applications:
                continue

            scope = await get_remote_scope(bid)
            if scope:
                root_id = scope["root_bot_id"]
                if await _is_remote_subscription_expired(int(root_id)):
                    print(f"⏭️ Skipping bot {bid}: subscription expired for root {root_id}")
                    await set_remote_scope_active(int(root_id), False)
                    continue
                if root_id in loaded_roots:
                    root_active = True
                else:
                    root_active = await get_remote_scope_state(root_id)
                    if root_active:
                        loaded_roots.add(root_id)
                if not root_active:
                    print(
                        f"⏭️ Skipping bot {bid}: remote root "
                        f"{root_id} is inactive"
                    )
                    continue

            try:
                await self.add_bot(token, bid)
            except Exception as e:
                print(
                    f"⚠️ Skipping stored bot {bid}: "
                    f"{type(e).__name__}: {e}"
                )
                continue

    async def shutdown_all(self):
        self.stopping = True
        await self.stop_watchdog()
        for token in list(self.applications):
            app = self.applications.pop(token)
            bot_id = app.bot_data.get('bot_id')
            if bot_id is not None:
                for key in [k for k in list(_fosh_tasks) if k[0] == int(bot_id)]:
                    await _stop_fosh_task(*key)
            try:
                await self.stop_application(app)
            except Exception as e:
                print(f"Shutdown error: {e}")

async def handle_bot_error(update, context):
    bot = getattr(context, "bot", None)
    bot_username = getattr(bot, "username", None) or "unknown"
    print(f"❌ Error @{bot_username}: {type(context.error).__name__}: {context.error}")

async def main():
    global bot_manager
    bot_manager = BotManager()

    validate_configuration()
    print("=" * 50)
    print("🤖 BOT MANAGER STARTING...")
    print("=" * 50)

    await init_db()
    print("✅ DB READY")

    existing = await get_bot_by_token(MAIN_BOT_TOKEN)
    if not existing:
        bid = await add_bot(MAIN_BOT_TOKEN, "main_bot")
        if not bid:
            existing = await get_bot_by_token(MAIN_BOT_TOKEN)
            bid = existing['bot_id'] if existing else None
        print(f"✅ Main bot registered: {bid}")
    else:
        bid = existing['bot_id']
        print(f"✅ Main bot exists: {bid}")

    await add_admin(MAIN_ADMIN_ID, bid)

    async with aiosqlite.connect(DB_PATH, timeout=30.0) as db:
        await db.execute(
            "INSERT OR REPLACE INTO remote_owners "
            "(bot_id, owner_id, expires_at, max_bots) VALUES (?, ?, NULL, NULL)",
            (bid, MAIN_ADMIN_ID)
        )
        await db.execute(
            "INSERT OR REPLACE INTO remote_bot_links "
            "(bot_id, root_bot_id, owner_id) VALUES (?, ?, ?)",
            (bid, bid, MAIN_ADMIN_ID)
        )
        await db.commit()
    print(f"✅ Admin registered: {MAIN_ADMIN_ID}")
    print("♾️ Main Admin remote: unlimited bots / unlimited time")

                                                                 
                                                                               
    bot_manager.stopping = False
    app = bot_manager.build_application(MAIN_BOT_TOKEN)
    bot_manager.configure_application(app, bid)
    app.bot_data['prefix'] = await get_bot_prefix(bid)
    bot_manager.applications[MAIN_BOT_TOKEN] = app

    print("🚀 Starting Main Bot...")
    await bot_manager.start_application(app)
    await resume_fosh_tasks_for_bot(app.bot, bid)
    bot_manager.start_watchdog()
    print("✅ Main Bot polling is running")

    global backup_task
    if backup_task is None or backup_task.done():
        backup_task = asyncio.create_task(backup_scheduler(), name="hourly-remote-state-backup")

                                                                
    try:
        await bot_manager.load_existing_bots()
    except Exception as e:
        print(f"⚠️ Stored remote restore finished with errors: {type(e).__name__}: {e}")

    loaded_extra = max(0, len(bot_manager.applications) - 1)
    print(f"✅ Loaded {loaded_extra} extra bots")
    if loaded_extra:
        print("✅ Restored remote bots are being loaded from the restored DB.")
    print("=" * 50)
    print("🚀 BOT IS READY")
    print("=" * 50)

    try:
        await asyncio.Event().wait()
    finally:
        await bot_manager.shutdown_all()

if __name__ == "__main__":
    restart_delay = 10
    while True:
        try:
            asyncio.run(main())
            print("🛑 Main loop ended; restarting in 10 seconds...")
        except KeyboardInterrupt:
            print("\n👋 Bots stopped by user")
            break
        except Exception as e:
            print(f"🔥 Fatal main-loop error: {type(e).__name__}: {e}")
            traceback.print_exc()
            print(f"🔄 Process supervisor will restart in {restart_delay} seconds...")
        time.sleep(restart_delay)


