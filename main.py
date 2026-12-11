import asyncio
import json
import os
import random
import re
import sqlite3
import time
import datetime
from collections import deque
from difflib import SequenceMatcher

from dotenv import load_dotenv
load_dotenv()

import discord
from discord import app_commands
from discord.ext import tasks

import items
import reactroles
import serverlogs
import tds

# ======================================================================
#  Settings
# ======================================================================
TOKEN = os.getenv("DISCORD_TOKEN")

GUILD_ID = int(os.getenv("GUILD_ID", "1564401949019869224"))
WELCOME_CHANNEL_ID = int(os.getenv("WELCOME_CHANNEL_ID", "1564405099004956702"))
VERIFY_CHANNEL_ID = int(os.getenv("VERIFY_CHANNEL_ID", "1564405761105461379"))
CALENDAR_CHANNEL_ID = int(os.getenv("CALENDAR_CHANNEL_ID", "1577395333397225604"))
CHRISTMAS_TREE_CHANNEL_ID = int(os.getenv("CHRISTMAS_TREE_CHANNEL_ID", "1577404640054612038"))
CHRISTMAS_START = int(os.getenv("CHRISTMAS_START", "0"))  # Unix timestamp; 0 means first bot start
CHRISTMAS_END_DAY = 25
CHRISTMAS_MESSAGE_CHANNELS = {
    1564791988010881034, 1575154751723671682, 1564975923508416552,
    1564792076900507790, 1564803221417893991, 1567786844068778085,
}

# Optional: channel for bot warnings to moderators (0 = look for a channel
# named "mod-log" or "moderator-only")
MOD_LOG_CHANNEL_ID = int(os.getenv("MOD_LOG_CHANNEL_ID", "0"))
# Art channel: every picture posted here gets a heart from the bot, and hearts from
# other people are counted as "art likes" in the artist's /profile.
# A moderator/admin reacting with the cross emoji removes all reactions (and likes) from a message.
ART_CHANNEL_ID = int(os.getenv("ART_CHANNEL_ID", "1564792076900507790"))
ART_LIKE_EMOJIS = ("\u2764\ufe0f", "\u2764")      # the red heart (with and without the variation selector)
ART_REMOVE_EMOJI = "\u274c"                         # the cross mark

# Chat: when the bot is pinged or replied to, it just meows (no AI).

JOINED_ROLE_NAME = os.getenv("JOINED_ROLE_NAME", "Just joined!")
NEWCOMER_ROLE_NAME = os.getenv("NEWCOMER_ROLE_NAME", "Newcomer :3")
MUTED_ROLE_NAME = os.getenv("MUTED_ROLE_NAME", "Muted")


# Level rewards. Names are matched ignoring case, emojis and punctuation, so
# "MAPLE SYROUP" finds "🍁 MAPLE SYROUP 🍁".
# IMPORTANT: the level-85 role is "Maplet..........." (with dots). It is looked up as
# "Maplet..." so it can never be confused with the shop role called just "Maplet".
LEVEL_ROLES = [
    (3, "Silly Critter"),
    (10, "Friendly"),
    (15, "PAWSOME"),
    (50, "Half of a Goober"),
    (85, "Maplet..."),
    (100, "MAPLE SYROUP"),
]

# ----------------------------------------------------------------------
#  XP system: EVERY message gives XP
# ----------------------------------------------------------------------
XP_MIN = 20
XP_MAX = 35

# Flood protection: the ONLY thing that can stop XP.
# Very fast + very long messages = no XP for 2 hours.
FLOOD_WORDS = 40                 # a message with this many words (or more) counts as "huge"
FLOOD_MESSAGES = 5               # this many huge messages in a row ...
FLOOD_WINDOW = 120               # ... within this many seconds = flooding
FLOOD_PAUSE_SECONDS = 2 * 3600   # no XP for 2 hours

# Cobweb Cotton Candy triggers after this many XP messages in the last hour

# Voice also gives a little XP (only with 2+ people who can hear). 0 = no voice XP.
VOICE_XP_PER_MINUTE = 5

# Text XP can be limited to some channels: a channel counts if its name
# contains one of these words (decorations like "┊✦〉" don't matter), e.g.
# XP_CHANNELS = ["general", "meme-stuff"]. An empty list means XP in every channel.
XP_CHANNELS = []

# "Real" messages (letters, not a repeat) count for the message wallet and the tree
MIN_LETTERS = 2
MIN_UNIQUE_LETTERS = 2
SPAM_HISTORY = 5
SIMILARITY_LIMIT = 0.85


VOICE_MAX_LIMIT = 10
VOICE_IDLE_SECONDS = 6 * 60 * 60
BLOCKED_WORDS: list[str] = [
    "Nigger",
    "Niger",
    "Fuck",
    "sex",
    "NSFW",
    "18",
    "roleplay",
]

PRONOUN_ROLES = [
    ("He/Him", "He/Him"),
    ("She/Her", "She/Her"),
    ("They/Them", "They/Them"),
    ("It/Its", "It/I"),
    ("Cat/cats", "Cat/cats"),
    ("Ask for pronouns", "Ask for pronouns"),
    ("Neopronouns", "Neopronouns"),
]
COLOR_ROLES = [
    ("Purple", "Purple"),
    ("White", "White"),
    ("Red", "Red"),
    ("Blue", "Blue"),
    ("Light Green", "Light Green"),
    ("Beige", ("Beige", "Biege")),
    ("Green", "Green"),
    ("Pink", "Pink"),
    ("Orange", "Orange"),
    ("Yellow", "Yellow"),
    ("Dark Purple", "Dark Purple"),
    ("Black", "Black"),
]
PING_ROLES = [
    ("Gamenights", "Gamenight"),
    ("Chat.. revive!", "Chat.. REVIVE"),
]

DB_PATH = os.getenv("DB_PATH", os.path.join(os.getenv("DATA_DIR", "data"), "bot.db"))

PINK = discord.Colour.from_str("#f4b6c2")
CREAM = discord.Colour.from_str("#f7e7d3")

intents = discord.Intents.default()
intents.members = True
intents.message_content = True

# /daily
DAILY_COOLDOWN = 24 * 3600
DAILY_WINDOW = 36 * 3600               # the streak survives this long after the last claim (24h cooldown + 12h)
DAILY_HP = 15
DAILY_MESSAGES = 20


# ======================================================================
#  Number formatting
# ======================================================================
def fmt_num(value) -> str:
    """1234 -> '1,234'   10.5 -> '10.5'   0.505 -> '0.51'"""
    value = round(float(value), 2)
    if value == int(value):
        return f"{int(value):,}"
    return f"{value:,.2f}".rstrip("0").rstrip(".")


# ======================================================================
#  Database
# ======================================================================
class Database:
    def __init__(self, path: str):
        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        self.conn = sqlite3.connect(path)

        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )

        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                guild_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                xp INTEGER NOT NULL DEFAULT 0,
                messages INTEGER NOT NULL DEFAULT 0,
                pings INTEGER NOT NULL DEFAULT 0,
                voice_seconds INTEGER NOT NULL DEFAULT 0,
                mups INTEGER NOT NULL DEFAULT 0,
                vups INTEGER NOT NULL DEFAULT 0,
                xp_messages INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (guild_id, user_id)
            )
            """
        )
        columns = {row[1] for row in self.conn.execute("PRAGMA table_info(users)")}
        for column in ("mups", "vups", "xp_messages", "cookies_received", "cookies_given",
                       "last_cookie_given", "tot_cooldown", "xp_buff_end", "karma", "tot_starter"):
            if column not in columns:
                self.conn.execute(f"ALTER TABLE users ADD COLUMN {column} INTEGER NOT NULL DEFAULT 0")

        if "xp_buff_value" not in columns:
            self.conn.execute("ALTER TABLE users ADD COLUMN xp_buff_value REAL NOT NULL DEFAULT 1.0")

        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS voices (
                channel_id INTEGER PRIMARY KEY,
                guild_id INTEGER NOT NULL,
                owner_id INTEGER NOT NULL,
                last_active INTEGER NOT NULL
            )
            """
        )
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS treats (
                guild_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                treat TEXT NOT NULL,
                PRIMARY KEY (guild_id, user_id, treat)
            )
            """
        )
        treat_columns = {row[1] for row in self.conn.execute("PRAGMA table_info(treats)")}
        if "count" not in treat_columns:
            self.conn.execute("ALTER TABLE treats ADD COLUMN count INTEGER NOT NULL DEFAULT 1")

        # Small per-user values for treat buffs, daily streaks and cooldowns
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS user_flags (
                guild_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                key TEXT NOT NULL,
                value REAL NOT NULL DEFAULT 0,
                PRIMARY KEY (guild_id, user_id, key)
            )
            """
        )
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS mutes (
                guild_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                until INTEGER NOT NULL,
                role_ids TEXT NOT NULL DEFAULT '',
                reason TEXT NOT NULL DEFAULT '',
                moderator_id INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (guild_id, user_id)
            )
            """
        )
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS reminders (
                guild_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                kind TEXT NOT NULL,
                due INTEGER NOT NULL,
                PRIMARY KEY (guild_id, user_id, kind)
            )
            """
        )
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS boxes (
                message_id INTEGER PRIMARY KEY,
                channel_id INTEGER NOT NULL,
                claimed_by INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS pot (
                guild_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                treats INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (guild_id, user_id)
            )
            """
        )
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS earned_roles (
                guild_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                role_name TEXT NOT NULL,
                PRIMARY KEY (guild_id, user_id, role_name)
            )
            """
        )
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS art_likes (
                guild_id INTEGER NOT NULL,
                message_id INTEGER NOT NULL,
                author_id INTEGER NOT NULL,
                liker_id INTEGER NOT NULL,
                PRIMARY KEY (message_id, liker_id)
            )
            """
        )
        self.conn.execute("CREATE TABLE IF NOT EXISTS gifts (guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, gift TEXT NOT NULL, count INTEGER NOT NULL DEFAULT 1, PRIMARY KEY (guild_id, user_id, gift))")
        self.conn.execute("CREATE TABLE IF NOT EXISTS event_state (guild_id INTEGER NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL DEFAULT '', PRIMARY KEY (guild_id, key))")

        self.conn.commit()

    def add_gift(self, guild_id: int, user_id: int, gift: str, amount: int = 1):
        self.conn.execute("INSERT INTO gifts (guild_id, user_id, gift, count) VALUES (?, ?, ?, ?) ON CONFLICT(guild_id, user_id, gift) DO UPDATE SET count = count + excluded.count", (guild_id, user_id, gift, amount))
        self.conn.commit()

    def get_gifts(self, guild_id: int, user_id: int) -> dict[str, int]:
        return {row[0]: row[1] for row in self.conn.execute("SELECT gift, count FROM gifts WHERE guild_id=? AND user_id=? AND count>0", (guild_id, user_id)).fetchall()}

    def remove_gift(self, guild_id: int, user_id: int, gift: str, amount: int = 1) -> bool:
        cur = self.conn.execute("UPDATE gifts SET count=count-? WHERE guild_id=? AND user_id=? AND gift=? AND count>=?", (amount, guild_id, user_id, gift, amount))
        self.conn.execute("DELETE FROM gifts WHERE guild_id=? AND user_id=? AND gift=? AND count<=0", (guild_id, user_id, gift))
        self.conn.commit()
        return cur.rowcount == 1

    def get_event_state(self, guild_id: int, key: str, default: str = "") -> str:
        row = self.conn.execute("SELECT value FROM event_state WHERE guild_id=? AND key=?", (guild_id, key)).fetchone()
        return row[0] if row else default

    def set_event_state(self, guild_id: int, key: str, value: str):
        self.conn.execute("INSERT INTO event_state (guild_id, key, value) VALUES (?, ?, ?) ON CONFLICT(guild_id, key) DO UPDATE SET value=excluded.value", (guild_id, key, value))
        self.conn.commit()

    def get_setting(self, key: str, default: str) -> str:
        row = self.conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row[0] if row else default

    def set_setting(self, key: str, value: str):
        self.conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, value))
        self.conn.commit()

    def _ensure(self, guild_id: int, user_id: int):
        self.conn.execute(
            "INSERT OR IGNORE INTO users (guild_id, user_id) VALUES (?, ?)",
            (guild_id, user_id),
        )


    # ----- flags -----
    def get_flag(self, guild_id: int, user_id: int, key: str, default: float = 0.0) -> float:
        row = self.conn.execute(
            "SELECT value FROM user_flags WHERE guild_id = ? AND user_id = ? AND key = ?",
            (guild_id, user_id, key),
        ).fetchone()
        return row[0] if row else default

    def set_flag(self, guild_id: int, user_id: int, key: str, value: float):
        self.conn.execute(
            "INSERT OR REPLACE INTO user_flags (guild_id, user_id, key, value) VALUES (?, ?, ?, ?)",
            (guild_id, user_id, key, value),
        )
        self.conn.commit()

    def add_message(self, guild_id: int, user_id: int, pings: int, xp_gain: int):
        """Counts one message. Returns (old_xp, new_xp)."""
        old_xp, new_xp = self.add_xp(guild_id, user_id, xp_gain)
        self.conn.execute("UPDATE users SET messages = messages + 1, pings = pings + ? WHERE guild_id = ? AND user_id = ?",
                          (pings, guild_id, user_id))
        self.conn.commit()
        return old_xp, new_xp

    def add_xp(self, guild_id: int, user_id: int, amount: int):
        """Add XP without counting a message (voice XP). Returns (old_xp, new_xp)."""
        self._ensure(guild_id, user_id)
        old_xp = self.conn.execute(
            "SELECT xp FROM users WHERE guild_id = ? AND user_id = ?", (guild_id, user_id)
        ).fetchone()[0]
        new_xp = max(0, old_xp + amount)
        self.conn.execute(
            "UPDATE users SET xp = ? WHERE guild_id = ? AND user_id = ?",
            (new_xp, guild_id, user_id),
        )
        self.conn.commit()
        return old_xp, new_xp

    def add_voice(self, guild_id: int, user_id: int, seconds: int):
        self._ensure(guild_id, user_id)
        self.conn.execute("UPDATE users SET voice_seconds = voice_seconds + ? WHERE guild_id = ? AND user_id = ?",
                          (seconds, guild_id, user_id))
        self.conn.commit()

    def get(self, guild_id: int, user_id: int):
        row = self.conn.execute(
            "SELECT xp, messages, pings, voice_seconds, mups, vups, cookies_received, cookies_given, last_cookie_given, tot_cooldown, xp_buff_end, xp_buff_value FROM users "
            "WHERE guild_id = ? AND user_id = ?",
            (guild_id, user_id),
        ).fetchone()
        if row is None:
            return {"xp": 0, "messages": 0, "pings": 0, "voice_seconds": 0, "mups": 0, "vups": 0,
                    "cookies_received": 0, "cookies_given": 0, "last_cookie_given": 0, "tot_cooldown": 0,
                    "xp_buff_end": 0, "xp_buff_value": 1.0}
        return {
            "xp": row[0], "messages": row[1], "pings": row[2], "voice_seconds": row[3],
            "mups": row[4], "vups": row[5], "cookies_received": row[6], "cookies_given": row[7],
            "last_cookie_given": row[8], "tot_cooldown": row[9], "xp_buff_end": row[10], "xp_buff_value": row[11],
        }

    def rank(self, guild_id: int, xp: int) -> int:
        return self.conn.execute("SELECT COUNT(*) + 1 FROM users WHERE guild_id = ? AND xp > ?", (guild_id, xp)).fetchone()[0]

    def top(self, guild_id: int, column: str, limit: int):
        if column not in ("xp", "messages", "voice_seconds"):
            raise ValueError("bad column")
        return self.conn.execute(
            f"SELECT user_id, xp, messages, voice_seconds FROM users WHERE guild_id = ? AND {column} > 0 ORDER BY {column} DESC LIMIT ?", (guild_id, limit)
        ).fetchall()

    def top_currency(self, guild_id: int, limit: int):
        return self.conn.execute("SELECT user_id, mups FROM users WHERE guild_id = ? AND mups > 0 ORDER BY mups DESC LIMIT ?", (guild_id, limit)).fetchall()

    def top_cookies(self, guild_id: int, limit: int):
        return self.conn.execute(
            "SELECT user_id, cookies_received FROM users WHERE guild_id = ? AND cookies_received > 0 ORDER BY cookies_received DESC LIMIT ?",
            (guild_id, limit),
        ).fetchall()

    def spend(self, guild_id: int, user_id: int, mups: float, vups: float) -> bool:
        self._ensure(guild_id, user_id)
        cursor = self.conn.execute(
            "UPDATE users SET mups = ROUND(mups - ?, 2), vups = ROUND(vups - ?, 2) WHERE guild_id = ? AND user_id = ? AND mups >= ? AND vups >= ?",
            (mups, vups, guild_id, user_id, mups, vups),
        )
        self.conn.commit()
        return cursor.rowcount == 1

    def refund(self, guild_id: int, user_id: int, mups: float, vups: float):
        self.conn.execute("UPDATE users SET mups = ROUND(mups + ?, 2), vups = ROUND(vups + ?, 2) WHERE guild_id = ? AND user_id = ?", (mups, vups, guild_id, user_id))
        self.conn.commit()

    def add_currency(self, guild_id: int, user_id: int, mups: float, vups: float, frozen: bool = False):
        self._ensure(guild_id, user_id)
        gifts = self.get_gifts(guild_id, user_id)
        if frozen and "frozen_coin" in gifts:
            if random.random() < 0.50:
                mups, vups = 0, 0
            else:
                mups *= 1.10
                vups *= 1.10
        self.conn.execute("UPDATE users SET mups = ROUND(mups + ?, 2), vups = ROUND(vups + ?, 2) WHERE guild_id = ? AND user_id = ?", (mups, vups, guild_id, user_id))
        self.conn.commit()

    def take_currency(self, guild_id: int, user_id: int, mups: float, vups: float):
        """Takes up to the given amounts (never goes below zero). Returns (mups_taken, vups_taken)."""
        self._ensure(guild_id, user_id)
        have_m, have_v = self.conn.execute(
            "SELECT mups, vups FROM users WHERE guild_id = ? AND user_id = ?", (guild_id, user_id)
        ).fetchone()
        take_m = round(max(0, min(mups, have_m)), 2)
        take_v = round(max(0, min(vups, have_v)), 2)
        self.conn.execute(
            "UPDATE users SET mups = ROUND(mups - ?, 2), vups = ROUND(vups - ?, 2) WHERE guild_id = ? AND user_id = ?",
            (take_m, take_v, guild_id, user_id),
        )
        self.conn.commit()
        return take_m, take_v

    def give_cookie(self, guild_id: int, giver_id: int, receiver_id: int, now: int, amount: int = 1):
        self._ensure(guild_id, giver_id)
        self._ensure(guild_id, receiver_id)
        self.conn.execute("UPDATE users SET cookies_given = cookies_given + ?, last_cookie_given = ? WHERE guild_id = ? AND user_id = ?", (amount, now, guild_id, giver_id))
        self.conn.execute("UPDATE users SET cookies_received = cookies_received + ? WHERE guild_id = ? AND user_id = ?", (amount, guild_id, receiver_id))
        self.conn.commit()

    def set_tot_cooldown(self, guild_id: int, user_id: int, now: int):
        self._ensure(guild_id, user_id)
        self.conn.execute("UPDATE users SET tot_cooldown = ? WHERE guild_id = ? AND user_id = ?", (now, guild_id, user_id))
        self.conn.commit()

    def set_xp_buff(self, guild_id: int, user_id: int, end_time: int, value: float):
        self._ensure(guild_id, user_id)
        self.conn.execute("UPDATE users SET xp_buff_end = ?, xp_buff_value = ? WHERE guild_id = ? AND user_id = ?", (end_time, value, guild_id, user_id))
        self.conn.commit()

    def add_voice_channel(self, guild_id: int, channel_id: int, owner_id: int, now: int):
        self.conn.execute("INSERT OR REPLACE INTO voices (channel_id, guild_id, owner_id, last_active) VALUES (?, ?, ?, ?)", (channel_id, guild_id, owner_id, now))
        self.conn.commit()

    def get_voice_by_owner(self, guild_id: int, owner_id: int):
        row = self.conn.execute("SELECT channel_id FROM voices WHERE guild_id = ? AND owner_id = ?", (guild_id, owner_id)).fetchone()
        return row[0] if row else None

    def list_voices(self, guild_id: int):
        return self.conn.execute("SELECT channel_id, last_active FROM voices WHERE guild_id = ?", (guild_id,)).fetchall()

    def touch_voice(self, channel_id: int, now: int):
        self.conn.execute("UPDATE voices SET last_active = ? WHERE channel_id = ?", (now, channel_id))
        self.conn.commit()

    def remove_voice(self, channel_id: int):
        self.conn.execute("DELETE FROM voices WHERE channel_id = ?", (channel_id,))
        self.conn.commit()

    # ----- Trick or Treat: treats, karma, stealing -----
    def get_treats(self, guild_id: int, user_id: int) -> dict:
        """{treat_key: how many copies}"""
        rows = self.conn.execute(
            "SELECT treat, count FROM treats WHERE guild_id = ? AND user_id = ? AND count > 0", (guild_id, user_id)
        ).fetchall()
        return {row[0]: row[1] for row in rows}

    def add_treat(self, guild_id: int, user_id: int, treat: str) -> bool:
        """Adds one copy. Returns True if it was a brand new treat."""
        row = self.conn.execute(
            "SELECT count FROM treats WHERE guild_id = ? AND user_id = ? AND treat = ?", (guild_id, user_id, treat)
        ).fetchone()
        if row is None:
            self.conn.execute(
                "INSERT INTO treats (guild_id, user_id, treat, count) VALUES (?, ?, ?, 1)", (guild_id, user_id, treat)
            )
            self.conn.commit()
            return True
        self.conn.execute(
            "UPDATE treats SET count = count + 1 WHERE guild_id = ? AND user_id = ? AND treat = ?",
            (guild_id, user_id, treat),
        )
        self.conn.commit()
        return row[0] <= 0

    def remove_treat(self, guild_id: int, user_id: int, treat: str, amount: int = 1) -> bool:
        """Removes copies without allowing the count to go below zero."""
        cursor = self.conn.execute(
            "UPDATE treats SET count = count - ? WHERE guild_id = ? AND user_id = ? AND treat = ? AND count >= ?",
            (amount, guild_id, user_id, treat, amount),
        )
        self.conn.execute(
            "DELETE FROM treats WHERE guild_id = ? AND user_id = ? AND treat = ? AND count <= 0",
            (guild_id, user_id, treat),
        )
        self.conn.commit()
        return cursor.rowcount == 1

    def treat_totals(self, guild_id: int):
        """Returns [(user_id, how many different treats)]."""
        return self.conn.execute(
            "SELECT user_id, COUNT(*) FROM treats WHERE guild_id = ? AND count > 0 GROUP BY user_id", (guild_id,)
        ).fetchall()

    def treat_owners(self, guild_id: int, treat: str) -> list[int]:
        rows = self.conn.execute(
            "SELECT user_id FROM treats WHERE guild_id = ? AND treat = ? AND count > 0", (guild_id, treat)
        ).fetchall()
        return [row[0] for row in rows]

    def treat_holders(self, guild_id: int, treat: str):
        """[(user_id, copies)] for everyone who owns the treat, most copies first."""
        return self.conn.execute(
            "SELECT user_id, count FROM treats WHERE guild_id = ? AND treat = ? AND count > 0 ORDER BY count DESC",
            (guild_id, treat),
        ).fetchall()

    def treat_stats(self, guild_id: int, limit: int):
        """[(user_id, different treats, total copies)] best collectors first."""
        return self.conn.execute(
            "SELECT user_id, COUNT(*), SUM(count) FROM treats WHERE guild_id = ? AND count > 0 "
            "GROUP BY user_id ORDER BY COUNT(*) DESC, SUM(count) DESC LIMIT ?",
            (guild_id, limit),
        ).fetchall()

    def tot_has_starter(self, guild_id: int, user_id: int) -> bool:
        self._ensure(guild_id, user_id)
        row = self.conn.execute(
            "SELECT tot_starter FROM users WHERE guild_id = ? AND user_id = ?", (guild_id, user_id)
        ).fetchone()
        return bool(row[0])

    def tot_give_starter(self, guild_id: int, user_id: int, treat: str):
        self._ensure(guild_id, user_id)
        self.conn.commit()
        self.add_treat(guild_id, user_id, treat)
        self.conn.execute(
            "UPDATE users SET tot_starter = 1 WHERE guild_id = ? AND user_id = ?", (guild_id, user_id)
        )
        self.conn.commit()

    def reset_karma(self, guild_id: int):
        """A new event starts with zero karma. Treats are kept forever."""
        self.conn.execute("UPDATE users SET karma = 0 WHERE guild_id = ?", (guild_id,))
        self.conn.commit()

    def add_karma(self, guild_id: int, user_id: int, amount: int):
        self._ensure(guild_id, user_id)
        self.conn.execute(
            "UPDATE users SET karma = karma + ? WHERE guild_id = ? AND user_id = ?",
            (amount, guild_id, user_id),
        )
        self.conn.commit()

    def get_karma(self, guild_id: int, user_id: int) -> int:
        row = self.conn.execute(
            "SELECT karma FROM users WHERE guild_id = ? AND user_id = ?", (guild_id, user_id)
        ).fetchone()
        return row[0] if row else 0

    def top_karma(self, guild_id: int, limit: int):
        return self.conn.execute(
            "SELECT user_id, karma FROM users WHERE guild_id = ? AND karma > 0 ORDER BY karma DESC LIMIT ?",
            (guild_id, limit),
        ).fetchall()

    def steal_currency(self, guild_id: int, victim_id: int, thief_id: int, amount: float, column: str) -> float:
        """Moves up to `amount` Mups or Vups from the victim to the thief. Returns how much moved."""
        if column not in ("mups", "vups"):
            raise ValueError("bad column")
        self._ensure(guild_id, victim_id)
        self._ensure(guild_id, thief_id)
        have = self.conn.execute(
            f"SELECT {column} FROM users WHERE guild_id = ? AND user_id = ?", (guild_id, victim_id)
        ).fetchone()[0]
        taken = round(max(0, min(amount, have)), 2)
        if taken:
            self.conn.execute(
                f"UPDATE users SET {column} = ROUND({column} - ?, 2) WHERE guild_id = ? AND user_id = ?",
                (taken, guild_id, victim_id),
            )
            self.conn.execute(
                f"UPDATE users SET {column} = ROUND({column} + ?, 2) WHERE guild_id = ? AND user_id = ?",
                (taken, guild_id, thief_id),
            )
            self.conn.commit()
        return taken

    # ----- mutes -----
    def add_mute(self, guild_id: int, user_id: int, until: int, role_ids: str, reason: str, moderator_id: int):
        self.conn.execute(
            "INSERT OR REPLACE INTO mutes (guild_id, user_id, until, role_ids, reason, moderator_id) VALUES (?, ?, ?, ?, ?, ?)",
            (guild_id, user_id, until, role_ids, reason, moderator_id),
        )
        self.conn.commit()

    def get_mute(self, guild_id: int, user_id: int):
        return self.conn.execute(
            "SELECT until, role_ids, reason, moderator_id FROM mutes WHERE guild_id = ? AND user_id = ?",
            (guild_id, user_id),
        ).fetchone()

    def list_mutes(self, guild_id: int):
        return self.conn.execute("SELECT user_id, until FROM mutes WHERE guild_id = ?", (guild_id,)).fetchall()

    def remove_mute(self, guild_id: int, user_id: int):
        self.conn.execute("DELETE FROM mutes WHERE guild_id = ? AND user_id = ?", (guild_id, user_id))
        self.conn.commit()

    # ----- cooldown reminders -----
    def set_reminder(self, guild_id: int, user_id: int, kind: str, due: int):
        self.conn.execute(
            "INSERT OR REPLACE INTO reminders (guild_id, user_id, kind, due) VALUES (?, ?, ?, ?)",
            (guild_id, user_id, kind, due),
        )
        self.conn.commit()

    def due_reminders(self, guild_id: int, now: int):
        return self.conn.execute(
            "SELECT user_id, kind FROM reminders WHERE guild_id = ? AND due <= ?", (guild_id, now)
        ).fetchall()

    def remove_reminder(self, guild_id: int, user_id: int, kind: str):
        self.conn.execute(
            "DELETE FROM reminders WHERE guild_id = ? AND user_id = ? AND kind = ?", (guild_id, user_id, kind)
        )
        self.conn.commit()

    # ----- event part 3: mystery boxes, treat pot, earned event roles -----
    def add_box(self, message_id: int, channel_id: int):
        self.conn.execute("INSERT OR IGNORE INTO boxes (message_id, channel_id) VALUES (?, ?)", (message_id, channel_id))
        self.conn.commit()

    def claim_box(self, message_id: int, user_id: int) -> bool:
        cursor = self.conn.execute(
            "UPDATE boxes SET claimed_by = ? WHERE message_id = ? AND claimed_by = 0", (user_id, message_id)
        )
        self.conn.commit()
        return cursor.rowcount == 1

    def treats_of_others(self, guild_id: int, user_id: int):
        """[(user_id, treat)] for every treat copy owned by other people."""
        return self.conn.execute(
            "SELECT user_id, treat FROM treats WHERE guild_id = ? AND user_id != ? AND count > 0",
            (guild_id, user_id),
        ).fetchall()

    def remove_treats(self, guild_id: int, user_id: int, treat: str, amount: int):
        self.conn.execute(
            "UPDATE treats SET count = count - ? WHERE guild_id = ? AND user_id = ? AND treat = ?",
            (amount, guild_id, user_id, treat),
        )
        self.conn.execute(
            "DELETE FROM treats WHERE guild_id = ? AND user_id = ? AND treat = ? AND count <= 0",
            (guild_id, user_id, treat),
        )
        self.conn.commit()

    def pot_add(self, guild_id: int, user_id: int, amount: int):
        self.conn.execute("INSERT OR IGNORE INTO pot (guild_id, user_id, treats) VALUES (?, ?, 0)", (guild_id, user_id))
        self.conn.execute("UPDATE pot SET treats = treats + ? WHERE guild_id = ? AND user_id = ?", (amount, guild_id, user_id))
        self.conn.commit()

    def pot_totals(self, guild_id: int):
        row = self.conn.execute(
            "SELECT COALESCE(SUM(treats), 0), COUNT(*) FROM pot WHERE guild_id = ? AND treats > 0", (guild_id,)
        ).fetchone()
        return row[0], row[1]

    def pot_list(self, guild_id: int):
        return self.conn.execute("SELECT user_id, treats FROM pot WHERE guild_id = ? AND treats > 0", (guild_id,)).fetchall()

    def pot_clear(self, guild_id: int):
        self.conn.execute("DELETE FROM pot WHERE guild_id = ?", (guild_id,))
        self.conn.commit()

    def mark_earned(self, guild_id: int, user_id: int, role_name: str):
        self.conn.execute(
            "INSERT OR IGNORE INTO earned_roles (guild_id, user_id, role_name) VALUES (?, ?, ?)",
            (guild_id, user_id, role_name),
        )
        self.conn.commit()

    def earned_roles(self, guild_id: int, user_id: int) -> set:
        rows = self.conn.execute(
            "SELECT role_name FROM earned_roles WHERE guild_id = ? AND user_id = ?", (guild_id, user_id)
        ).fetchall()
        return {row[0] for row in rows}

    # ----- art likes -----
    def add_art_like(self, guild_id: int, message_id: int, author_id: int, liker_id: int) -> bool:
        """True if the like is new, False if this person already liked this art."""
        cursor = self.conn.execute(
            "INSERT OR IGNORE INTO art_likes (guild_id, message_id, author_id, liker_id) VALUES (?, ?, ?, ?)",
            (guild_id, message_id, author_id, liker_id),
        )
        self.conn.commit()
        return cursor.rowcount == 1

    def get_art_likes(self, guild_id: int, user_id: int) -> int:
        return self.conn.execute(
            "SELECT COUNT(*) FROM art_likes WHERE guild_id = ? AND author_id = ?",
            (guild_id, user_id),
        ).fetchone()[0]

    def remove_art_like(self, message_id: int, liker_id: int):
        self.conn.execute("DELETE FROM art_likes WHERE message_id = ? AND liker_id = ?", (message_id, liker_id))
        self.conn.commit()

    def clear_art_likes(self, message_id: int):
        self.conn.execute("DELETE FROM art_likes WHERE message_id = ?", (message_id,))
        self.conn.commit()

    def top_art_likes(self, guild_id: int, limit: int):
        return self.conn.execute(
            "SELECT author_id, COUNT(*) FROM art_likes WHERE guild_id = ? "
            "GROUP BY author_id ORDER BY COUNT(*) DESC LIMIT ?",
            (guild_id, limit),
        ).fetchall()

db = Database(DB_PATH)

# ======================================================================
#  Christmas 2026 event data
# ======================================================================
TREE_LEVEL_XP = 115


# ======================================================================
#  Level math and formatting
# ======================================================================
def xp_needed(level: int) -> int:
    return 5 * level * level + 50 * level + 100

def level_from_xp(total_xp: int):
    level = 0
    remaining = total_xp
    while remaining >= xp_needed(level):
        remaining -= xp_needed(level)
        level += 1
    return level, remaining, xp_needed(level)

def xp_for_level(target_level: int) -> int:
    total = 0
    for i in range(target_level):
        total += xp_needed(i)
    return total

def progress_bar(current: int, total: int, length: int = 14) -> str:
    filled = int(length * current / total) if total else 0
    return "█" * filled + "░" * (length - filled)

def progress_percent(current: int, total: int) -> int:
    """Progress to the next level, rounded down to steps of 5 (exact XP numbers are hidden)."""
    percent = int(100 * current / total) if total else 0
    return percent - percent % 5

def format_duration(seconds: int) -> str:
    minutes = seconds // 60
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"

def is_blocked_name(name: str) -> bool:
    lowered = name.lower()
    tokens = re.findall(r"[a-z0-9]+", lowered)
    compact = "".join(tokens)
    for word in BLOCKED_WORDS:
        word = word.lower()
        if len(word) <= 3:
            if word in tokens: return True
        elif word in lowered or word in compact: return True
    return False

# ======================================================================
#  Role helpers
# ======================================================================
def _norm_role(text: str) -> str:
    """Lowercase letters and digits only: '🍁 MAPLE SYROUP 🍁' -> 'maplesyroup'."""
    return re.sub(r"[\W_]+", "", text.lower())

def find_role(guild: discord.Guild, name: str) -> discord.Role | None:
    lowered = name.lower()
    for role in guild.roles:
        if role.name.lower() == lowered: return role
    for role in guild.roles:
        if role.name.lower().startswith(lowered): return role
    wanted = _norm_role(name)
    if wanted:
        for role in guild.roles:
            if _norm_role(role.name) == wanted: return role
    return None

def level_role_set(guild: discord.Guild) -> set:
    found = set()
    for _, role_name in LEVEL_ROLES:
        role = find_role(guild, role_name)
        if role: found.add(role)
    return found

def find_shop_role(guild: discord.Guild, name: str) -> discord.Role | None:
    """Like find_role, but never returns a level-reward role (so the shop can't sell them).

    FIX: exact (case-insensitive) matches win over fuzzy ones, so a shop
    role called "Maplet" no longer resolves to the level role "Maplet...".
    For prefix matches, prefer the SHORTEST candidate ("Maplet" over "Maplet...").
    """
    excluded_ids = {r.id for r in level_role_set(guild)}
    candidates = [r for r in guild.roles if r.id not in excluded_ids]
    lowered = name.lower()
    # 1. exact match first (anywhere in the guild — exact name = the right role)
    for role in guild.roles:
        if role.name.lower() == lowered and role.id not in excluded_ids:
            return role
    # 2. normalized exact match
    wanted = _norm_role(name)
    if wanted:
        for role in candidates:
            if _norm_role(role.name) == wanted:
                return role
    # 3. prefix match — shortest name first so "Maplet" beats "Maplet..."
    prefixed = [r for r in candidates if r.name.lower().startswith(lowered)]
    if prefixed:
        return min(prefixed, key=lambda r: len(r.name))
    return None

async def get_role(guild: discord.Guild, name: str) -> discord.Role | None:
    role = find_role(guild, name)
    if role is None:
        try: role = await guild.create_role(name=name, reason="Created by Mupaw bot")
        except discord.Forbidden: return None
    return role

async def sync_level_roles(member: discord.Member, level: int) -> list[discord.Role]:
    granted = []
    for required_level, role_name in LEVEL_ROLES:
        if level < required_level: continue
        role = await get_role(member.guild, role_name)
        if role is None or role in member.roles: continue
        try:
            await member.add_roles(role, reason=f"Reached level {required_level}")
            granted.append(role)
        except discord.Forbidden: pass
    return granted

async def give_xp(member: discord.Member, amount: int):
    """Adds (or removes) XP outside of messages and hands out level roles if needed."""
    old_xp, new_xp = db.add_xp(member.guild.id, member.id, amount)
    new_level = level_from_xp(new_xp)[0]
    if new_level > level_from_xp(old_xp)[0]:
        await sync_level_roles(member, new_level)

def has_level_role(member: discord.Member) -> bool:
    if member.guild_permissions.administrator: return True
    for _, role_name in LEVEL_ROLES:
        role = find_role(member.guild, role_name)
        if role and role in member.roles: return True
    return False

def find_channel_mention(guild: discord.Guild, keyword: str) -> str:
    channel = discord.utils.find(lambda c: keyword in c.name.lower(), guild.channels)
    return channel.mention if channel else f"#{keyword}"

# ======================================================================
#  Mod log (warnings for moderators)
# ======================================================================
def get_mod_log_channel(guild: discord.Guild):
    if MOD_LOG_CHANNEL_ID:
        channel = guild.get_channel(MOD_LOG_CHANNEL_ID)
        if channel is not None: return channel
    keywords = ("mod-log", "modlog", "moderator-only")
    return discord.utils.find(
        lambda c: isinstance(c, discord.TextChannel) and any(k in c.name.lower() for k in keywords),
        guild.channels,
    )

async def mod_log(guild: discord.Guild, title: str, description: str):
    channel = get_mod_log_channel(guild)
    if channel is None: return
    try: await channel.send(embed=discord.Embed(title=title, description=description, colour=PINK))
    except (discord.Forbidden, discord.HTTPException): pass

# Name emoji roles bought in the old shop (people keep them and can still switch in /profile)
NAME_EMOJI_ROLES = [
    ('Expie Heart', 'Expie Heart'),
    ('BRAIN DAMAGE', 'BRAIN DAMAGE'),
    ('Blehh Expie', 'Blehh Expie'),
    ('Cool femboy', 'Cool femboy'),
    ('Maplet', 'Maplet'),
    ('Black CatPlush', 'Black CatPlush'),
    ('Blue CatPlush', 'Blue CatPlush'),
    ('Blahaj Laying', 'Blahaj Laying'),
    ('Sus cat', 'Sus cat'),
    ('TRUE...', 'TRUE...'),
    ('Meowzer', 'Meowzer'),
    ('ApplePan', 'ApplePan'),
    ('Cardboard silly', 'Cardboard silly'),
    ('Shy Boykisser', 'Shy Boykisser'),
    ('Blahaj Boykisser', 'Blahaj Boykisser'),
    ('Paws Boykisser', 'Paws Boykisser'),
    ('Kiss boykisser', 'Kiss boykisser'),
    ('Ice Cream Boykisser', 'Ice Cream Boykisser'),
    ('Wyphlet', 'Wyphlet'),
    ('Niko crying', 'Niko crying'),
    ('Niko uh...', 'Niko uh...'),
    ('Teto Plush', 'Teto Plush'),
    ('Guitar Miku', 'Guitar Miku'),
    ('BLUE PLUSHIE', 'BLUE PLUSHIE'),
    ('BLACK PLUSHIE', 'BLACK PLUSHIE'),
    ('Jolly Wolf', 'Jolly Wolf'),
]

# ======================================================================
#  Self-assign roles & Profile Edit
# ======================================================================
class RoleGroupSelect(discord.ui.Select):
    def __init__(self, member: discord.Member, group: dict, placeholder: str, multiple: bool, row: int):
        held = set(member.roles)
        has_any = any(role in held for role in group.values() if role)
        options = []
        default_used = False
        for label, role in group.items():
            selected = (role in held) if role else (not has_any)
            # A single-choice menu may only have ONE default value, otherwise Discord rejects the whole menu
            if not multiple and selected:
                if default_used: selected = False
                default_used = True
            options.append(discord.SelectOption(label=label, value=label, default=selected))
        super().__init__(placeholder=placeholder, min_values=0, max_values=len(options) if multiple else 1, options=options[:25], row=row)
        self.group = group

    async def callback(self, interaction: discord.Interaction):
        member = interaction.user
        chosen = set(self.values)
        if "None" in chosen: chosen = set()

        wanted = {role for label, role in self.group.items() if role and label in chosen}
        group_roles = {role for role in self.group.values() if role}
        held = set(member.roles)
        to_add = list(wanted - held)
        to_remove = list((group_roles - wanted) & held)

        try:
            if to_add: await member.add_roles(*to_add, reason="Self-assigned roles")
            if to_remove: await member.remove_roles(*to_remove, reason="Self-assigned roles")
        except discord.Forbidden:
            await interaction.response.send_message("I can't change those roles. Please tell a mod to move my role higher.", ephemeral=True)
            return

        for option in self.options:
            if option.value == "None": option.default = not wanted
            else: option.default = option.value in chosen
        await interaction.response.edit_message(content="Saved! You can change this any time.", view=self.view)

class RolesPanelView(discord.ui.View):
    def __init__(self, member: discord.Member):
        super().__init__(timeout=600)
        guild = member.guild
        groups = [
            ("Choose your pronouns!", PRONOUN_ROLES, True, False),
            ("Choose your name color!", COLOR_ROLES, False, False),
            ("Choose your ping settings!", PING_ROLES, True, True),
        ]
        for row, (placeholder, config, multiple, has_none) in enumerate(groups):
            group = {"None": None} if has_none else {}
            for label, lookup in config:
                names = lookup if isinstance(lookup, (tuple, list)) else (lookup,)
                role = next((r for r in (find_role(guild, n) for n in names) if r), None)
                if role: group[label] = role
            if not any(group.values()): continue
            self.add_item(RoleGroupSelect(member, group, placeholder, multiple, row))

class EmojiSelect(discord.ui.Select):
    def __init__(self, member: discord.Member, guild: discord.Guild):
        self.all_emoji_roles = []
        options = [discord.SelectOption(label="None", value="None")]

        seen = set()
        default_used = False
        for label, role_name in NAME_EMOJI_ROLES:
            role = find_shop_role(guild, role_name)
            if role is None or role.id in seen: continue
            seen.add(role.id)
            self.all_emoji_roles.append(role)
            if role in member.roles:
                # Only ONE default value is allowed in a single-choice menu
                is_default = not default_used
                default_used = True
                options.append(discord.SelectOption(label=label, value=str(role.id), default=is_default))

        if len(options) == 1:
            options = [discord.SelectOption(label="You don't own any name emojis", value="None")]
            super().__init__(placeholder="Edit your Name emoji!", options=options, disabled=True, row=2)
        else:
            options[0].default = not default_used
            super().__init__(placeholder="Edit your Name emoji!", min_values=1, max_values=1, options=options[:25], row=2)

    async def callback(self, interaction: discord.Interaction):
        member = interaction.user
        val = self.values[0]
        wanted = interaction.guild.get_role(int(val)) if val != "None" else None
        held = set(member.roles)
        to_remove = [r for r in self.all_emoji_roles if r in held and r != wanted]
        to_add = [wanted] if wanted and wanted not in held else []

        try:
            if to_remove: await member.remove_roles(*to_remove, reason="Changed name emoji")
            if to_add: await member.add_roles(*to_add, reason="Changed name emoji")
        except discord.Forbidden:
            await interaction.response.send_message("I don't have permission to change these roles.", ephemeral=True)
            return

        for option in self.options: option.default = (option.value == val)
        await interaction.response.edit_message(content="Saved! Name emoji updated.", view=self.view)

class NameChangeModal(discord.ui.Modal, title="Change your name (100 messages)"):
    new_name = discord.ui.TextInput(label="New Name", placeholder="Enter your new nickname...", max_length=32, required=True)
    async def on_submit(self, interaction: discord.Interaction):
        member = interaction.user
        guild = interaction.guild
        if items.wallet(guild.id, member.id) < 100:
            await interaction.response.send_message("You need 100 messages to spend for this!", ephemeral=True)
            return
        try: await member.edit(nick=self.new_name.value.strip(), reason="Bought name change")
        except discord.Forbidden:
            await interaction.response.send_message("I don't have permission to change your name! (You might be a higher rank than me).", ephemeral=True)
            return
        except discord.HTTPException:
            await interaction.response.send_message("Failed to change name.", ephemeral=True)
            return
        items.add_wallet(guild.id, member.id, -100)
        text = f"Your name has been changed to **{self.new_name.value.strip()}** for 100 messages!"
        await interaction.response.send_message(text, ephemeral=True)

class EditNameButton(discord.ui.Button):
    def __init__(self):
        super().__init__(label="Edit your name! (100 messages)", style=discord.ButtonStyle.success, row=3)
    async def callback(self, interaction: discord.Interaction):
        await interaction.response.send_modal(NameChangeModal())

class EditProfilePanel(discord.ui.View):
    def __init__(self, member: discord.Member):
        super().__init__(timeout=600)
        guild = member.guild
        color_group = {"None": None}
        for label, lookup in COLOR_ROLES:
            names = lookup if isinstance(lookup, (tuple, list)) else (lookup,)
            role = next((r for r in (find_role(guild, n) for n in names) if r), None)
            if role: color_group[label] = role
        if len(color_group) > 1:
            self.add_item(RoleGroupSelect(member, color_group, "Edit your Name color!", False, 0))

        pronoun_group = {"None": None}
        for label, lookup in PRONOUN_ROLES:
            names = lookup if isinstance(lookup, (tuple, list)) else (lookup,)
            role = next((r for r in (find_role(guild, n) for n in names) if r), None)
            if role: pronoun_group[label] = role
        if len(pronoun_group) > 1:
            self.add_item(RoleGroupSelect(member, pronoun_group, "Edit your pronouns!", True, 1))

        self.add_item(EmojiSelect(member, guild))
        self.add_item(EditNameButton())

class ProfileView(discord.ui.View):
    def __init__(self, member: discord.Member):
        super().__init__(timeout=600)
        self.member = member

    @discord.ui.button(label="Edit Server Profile!", style=discord.ButtonStyle.primary)
    async def edit_profile(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.member.id:
            await interaction.response.send_message("You can only edit your own profile!", ephemeral=True)
            return
        try:
            view = EditProfilePanel(interaction.user)
            embed = discord.Embed(title="Edit Server Profile", description="Change your roles, emojis, and name here!", colour=CREAM)
            await interaction.response.send_message(embed=embed, view=view, ephemeral=True)
        except Exception as error:
            print(f"Edit profile failed: {error!r}")
            if not interaction.response.is_done():
                await interaction.response.send_message("Something went wrong while opening your profile editor. Please tell a mod.", ephemeral=True)


# ======================================================================
#  Verification
# ======================================================================
class ConfirmView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=300)
    @discord.ui.button(label="I agree, let me in", style=discord.ButtonStyle.success)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild = interaction.guild
        member = interaction.user
        newcomer_role = await get_role(guild, NEWCOMER_ROLE_NAME)
        joined_role = find_role(guild, JOINED_ROLE_NAME)
        try:
            if newcomer_role: await member.add_roles(newcomer_role, reason="Passed verification")
            if joined_role and joined_role in member.roles: await member.remove_roles(joined_role, reason="Passed verification")
        except discord.Forbidden:
            await interaction.response.edit_message(content="I can't change your roles. Please tell a mod to move my role higher.", view=None)
            return
        await interaction.response.edit_message(content="You're verified! Welcome to the server, have fun and be silly :3", view=None)

class VerifyView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
    @discord.ui.button(label="Verify", style=discord.ButtonStyle.primary, custom_id="silly_verify_button")
    async def verify(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild = interaction.guild
        member = interaction.user
        newcomer_role = find_role(guild, NEWCOMER_ROLE_NAME)
        if newcomer_role and newcomer_role in member.roles:
            await interaction.response.send_message("You're already verified!", ephemeral=True)
            return
        rules = find_channel_mention(guild, "rules")
        know = find_channel_mention(guild, "what-to-know")
        await interaction.response.send_message(
            f"Clicking on verify, you accept that you have read channels: {rules} and {know}.\nPress the button below to confirm.",
            view=ConfirmView(), ephemeral=True
        )


# ======================================================================
#  Private voice chats
# ======================================================================
class NameLimitModal(discord.ui.Modal, title="Your voice chat"):
    name_input = discord.ui.TextInput(label="What's your voice name?", placeholder="Cozy corner", max_length=50, required=True)
    limit_input = discord.ui.TextInput(label="How much is limit for people in your voice?", placeholder=f"A number from 1 to {VOICE_MAX_LIMIT}", max_length=2, required=True)
    def __init__(self, parent: "VoiceSetupView"):
        super().__init__()
        self.parent = parent
        if parent.name: self.name_input.default = parent.name
        if parent.limit: self.limit_input.default = str(parent.limit)
    async def on_submit(self, interaction: discord.Interaction):
        name = self.name_input.value.strip()
        if not name:
            await interaction.response.send_message("The name can't be empty.", ephemeral=True)
            return
        try: limit = int(self.limit_input.value.strip())
        except ValueError:
            await interaction.response.send_message(f"The limit must be a number from 1 to {VOICE_MAX_LIMIT}.", ephemeral=True)
            return
        if not 1 <= limit <= VOICE_MAX_LIMIT:
            await interaction.response.send_message(f"The limit must be a number from 1 to {VOICE_MAX_LIMIT}.", ephemeral=True)
            return
        if is_blocked_name(name):
            await interaction.response.send_message("Please choose a different name, that one isn't allowed.", ephemeral=True)
            return
        self.parent.name = name
        self.parent.limit = limit
        await interaction.response.edit_message(embed=self.parent.make_embed(), view=self.parent)

class VoiceSetupView(discord.ui.View):
    def __init__(self, owner: discord.Member, category: discord.CategoryChannel | None):
        super().__init__(timeout=600)
        self.owner = owner
        self.category = category
        self.name: str | None = None
        self.limit: int | None = None
        self.access = "public"
        self.invited: list[discord.Member] = []

    def make_embed(self) -> discord.Embed:
        embed = discord.Embed(title="Create your voice chat", description="Set everything up, then press **Confirm, create voice!**", colour=CREAM)
        embed.add_field(name="What's your voice name?", value=self.name or "Not set yet", inline=False)
        embed.add_field(name="How much is limit for people in your voice?", value=str(self.limit) if self.limit else f"Not set yet (1 to {VOICE_MAX_LIMIT})", inline=False)
        if self.access == "public": access_text = "**Public**: all Newcomers and Silly Critters can join"
        else:
            people = ", ".join(m.mention for m in self.invited) or "nobody picked yet"
            access_text = f"**Private**: only you and {people}"
        embed.add_field(name="Who has access to your voice chat?", value=access_text, inline=False)
        return embed

    @discord.ui.select(
        placeholder="Who has access to your voice chat?",
        options=[
            discord.SelectOption(label="Public", value="public", description="All Newcomers and Silly Critters", default=True),
            discord.SelectOption(label="Private", value="private", description="Only the people you pick"),
        ], row=0
    )
    async def access_select(self, interaction: discord.Interaction, select: discord.ui.Select):
        self.access = select.values[0]
        for option in select.options: option.default = option.value == self.access
        await interaction.response.edit_message(embed=self.make_embed(), view=self)

    @discord.ui.select(cls=discord.ui.UserSelect, placeholder="Private only: who can join? (up to 10)", min_values=0, max_values=10, row=1)
    async def invite_select(self, interaction: discord.Interaction, select: discord.ui.UserSelect):
        self.invited = [user for user in select.values if not user.bot and user.id != self.owner.id]
        await interaction.response.edit_message(embed=self.make_embed(), view=self)

    @discord.ui.button(label="Set name and limit", style=discord.ButtonStyle.secondary, row=2)
    async def set_details(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(NameLimitModal(self))

    @discord.ui.button(label="Confirm, create voice!", style=discord.ButtonStyle.success, row=2)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.name is None or self.limit is None:
            await interaction.response.send_message("Please press **Set name and limit** first.", ephemeral=True)
            return
        guild = interaction.guild
        existing_id = db.get_voice_by_owner(guild.id, self.owner.id)
        if existing_id:
            existing = guild.get_channel(existing_id)
            if existing:
                await interaction.response.edit_message(content=f"You already have a voice chat: {existing.mention}", embed=None, view=None)
                return
            db.remove_voice(existing_id)

        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False, connect=False),
            guild.me: discord.PermissionOverwrite(view_channel=True, connect=True, manage_channels=True, move_members=True),
            self.owner: discord.PermissionOverwrite(view_channel=True, connect=True, speak=True, manage_channels=True, manage_permissions=True, move_members=True, mute_members=True),
        }
        if self.access == "public":
            for role_name in (NEWCOMER_ROLE_NAME, LEVEL_ROLES[0][1]):
                role = find_role(guild, role_name)
                if role: overwrites[role] = discord.PermissionOverwrite(view_channel=True, connect=True)
        else:
            for user in self.invited: overwrites[user] = discord.PermissionOverwrite(view_channel=True, connect=True)

        try:
            channel = await guild.create_voice_channel(name=self.name, user_limit=self.limit, category=self.category, overwrites=overwrites, reason=f"Private voice created by {self.owner}")
        except (discord.Forbidden, discord.HTTPException):
            await interaction.response.edit_message(content="I couldn't create the channel. Please tell a mod.", embed=None, view=None)
            return

        db.add_voice_channel(guild.id, channel.id, self.owner.id, int(time.time()))
        self.stop()
        await interaction.response.edit_message(content=f"Your voice chat is ready: {channel.mention}", embed=None, view=None)
        if self.owner.voice is not None:
            try: await self.owner.move_to(channel)
            except (discord.Forbidden, discord.HTTPException): pass

class CreateVoiceView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
    @discord.ui.button(label="Create Voice", style=discord.ButtonStyle.primary, custom_id="create_voice_button")
    async def create(self, interaction: discord.Interaction, button: discord.ui.Button):
        member = interaction.user
        guild = interaction.guild
        if not has_level_role(member):
            await interaction.response.send_message("Private voice chats are for Silly Critters and up. Keep chatting to reach level 3!", ephemeral=True)
            return
        existing_id = db.get_voice_by_owner(guild.id, member.id)
        if existing_id:
            existing = guild.get_channel(existing_id)
            if existing:
                await interaction.response.send_message(f"You already have a voice chat: {existing.mention}", ephemeral=True)
                return
            db.remove_voice(existing_id)
        category = getattr(interaction.channel, "category", None)
        view = VoiceSetupView(member, category)
        await interaction.response.send_message(embed=view.make_embed(), view=view, ephemeral=True)

class GetRolesView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
    @discord.ui.button(label="Get roles", style=discord.ButtonStyle.primary, custom_id="get_roles_button")
    async def open_panel(self, interaction: discord.Interaction, button: discord.ui.Button):
        embed = discord.Embed(title="Your special roles", description="Pick what you like in the menus below. Changes are saved right away, and you can come back any time.", colour=CREAM)
        await interaction.response.send_message(embed=embed, view=RolesPanelView(interaction.user), ephemeral=True)


# ======================================================================
#  Bot Initialization
# ======================================================================
class SillyBot(discord.Client):
    def __init__(self):
        super().__init__(intents=intents, max_messages=10000)   # bigger cache = better delete logs
        self.tree = app_commands.CommandTree(self)

    def dispatch(self, event, /, *args, **kwargs):
        super().dispatch(event, *args, **kwargs)
        serverlogs.handle(event, args)

    async def setup_hook(self):
        self.add_view(VerifyView())
        self.add_view(CreateVoiceView())
        self.add_view(GetRolesView())
        # Inventory is user-specific and is created per command.
        self.add_view(ApplicationsView())
        self.add_view(CalendarView())
        self.add_view(TreeView())
        self.add_view(tds.HubView())
        self.add_view(items.ShopOfferView())
        christmas_calendar.start()
        voice_tracker.start()
        voice_cleanup.start()
        mute_checker.start()
        reminder_loop.start()
        guild = discord.Object(id=GUILD_ID)
        self.tree.copy_global_to(guild=guild)
        await self.tree.sync(guild=guild)

    async def on_ready(self):
        print(f"Bot is online as {self.user}")
        guild = self.get_guild(GUILD_ID)
        if guild is not None:
            items.migrate(guild.id)
            await refresh_christmas_tree(guild, force=True)
            await tds.on_ready(guild)

client = SillyBot()

# ======================================================================
#  XP engine: every message gives XP, only flooding stops it
# ======================================================================
recent_messages: dict[tuple[int, int], deque] = {}               # for the "similar message" filter (wallet and tree only)
xp_timestamps: dict[tuple[int, int], deque] = {}                 # XP gains in the last hour
flood_times: dict[tuple[int, int], deque] = {}                   # times of the latest huge messages
xp_paused_until: dict[tuple[int, int], float] = {}               # no XP until this time (flooding)

URL_RE = re.compile(r"https?://\S+")
DISCORD_TAG_RE = re.compile(r"<a?:\w+:\d+>|<[@#][!&]?\d+>")

# --- xp engine helpers (pure functions) ---
def letters_only(text: str) -> str:
    text = URL_RE.sub("", text)
    text = DISCORD_TAG_RE.sub("", text)
    return re.sub(r"[\W\d_]+", "", text).lower()

def is_real_message(key: tuple[int, int], content: str) -> bool:
    """Real letters and not a copy of a recent message."""
    letters = letters_only(content)
    if len(letters) < MIN_LETTERS or len(set(letters)) < MIN_UNIQUE_LETTERS: return False
    history = recent_messages.setdefault(key, deque(maxlen=SPAM_HISTORY))
    for old in history:
        if SequenceMatcher(None, old, letters).ratio() >= SIMILARITY_LIMIT: return False
    history.append(letters)
    return True

def word_count(text: str) -> int:
    text = URL_RE.sub(" ", text)
    text = DISCORD_TAG_RE.sub(" ", text)
    return len(text.split())

def is_flooding(key: tuple[int, int], content: str, now: float) -> bool:
    """Many huge messages (FLOOD_WORDS+ words) in a row, very fast."""
    times = flood_times.setdefault(key, deque(maxlen=FLOOD_MESSAGES))
    if word_count(content) < FLOOD_WORDS:
        times.clear()          # a normal message breaks the streak
        return False
    times.append(now)
    return len(times) >= FLOOD_MESSAGES and now - times[0] <= FLOOD_WINDOW

def channel_gives_xp(channel) -> bool:
    """XP only in the channels listed in XP_CHANNELS (text channels and their threads)."""
    if not XP_CHANNELS: return True
    base = getattr(channel, "parent", None) or channel   # a thread counts as its parent channel
    if not isinstance(base, discord.TextChannel): return False
    name = base.name.lower()
    return any(word.lower() in name for word in XP_CHANNELS)

# --- end xp engine helpers ---


# ======================================================================
#  Mute helpers
# ======================================================================
DURATION_RE = re.compile(r"^\s*(\d+)\s*([dhm])\s*$", re.IGNORECASE)

def parse_duration(text: str) -> int | None:
    match = DURATION_RE.match(text)
    if not match: return None
    unit = {"d": 86400, "h": 3600, "m": 60}[match.group(2).lower()]
    seconds = int(match.group(1)) * unit
    if seconds <= 0 or seconds > 365 * 86400: return None
    return seconds

def describe_duration(seconds: int) -> str:
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    minutes = rest // 60
    parts = []
    if days: parts.append(f"{days} day{'s' if days != 1 else ''}")
    if hours: parts.append(f"{hours} hour{'s' if hours != 1 else ''}")
    if minutes or not parts: parts.append(f"{minutes} minute{'s' if minutes != 1 else ''}")
    return " ".join(parts)

def is_moderator(member: discord.Member) -> bool:
    perms = member.guild_permissions
    return member.id == member.guild.owner_id or perms.administrator or perms.moderate_members

async def release_mute(guild: discord.Guild, user_id: int, notify: bool = True) -> bool:
    row = db.get_mute(guild.id, user_id)
    if row is None: return False
    _, role_ids, _, _ = row
    db.remove_mute(guild.id, user_id)
    member = guild.get_member(user_id)
    if member is None: return True

    muted_role = find_role(guild, MUTED_ROLE_NAME)
    try:
        if muted_role and muted_role in member.roles:
            await member.remove_roles(muted_role, reason="Mute is over")
        restore = [guild.get_role(int(x)) for x in role_ids.split(",") if x]
        restore = [r for r in restore if r and r < guild.me.top_role and r not in member.roles]
        if restore:
            await member.add_roles(*restore, reason="Mute is over, roles returned")
    except (discord.Forbidden, discord.HTTPException):
        pass

    if notify:
        try:
            await member.send(embed=discord.Embed(
                title="Mute is over",
                description="Hi! Your mute is over, welcome back. Your roles were returned :3",
                colour=PINK,
            ))
        except (discord.Forbidden, discord.HTTPException):
            pass
    return True

# ======================================================================
#  Christmas event tasks and UI
# ======================================================================
def christmas_day(guild_id: int) -> int:
    now = datetime.datetime.now(datetime.timezone.utc)
    if now.month == 12:
        return min(CHRISTMAS_END_DAY, max(1, now.day))
    started = int(db.get_event_state(guild_id, "christmas_started", "0") or 0)
    if not started:
        started = int(time.time())
        db.set_event_state(guild_id, "christmas_started", str(started))
    return min(CHRISTMAS_END_DAY, max(1, int((time.time() - started) // 86400) + 1))

tree_refresh_last = 0.0
tree_refresh_pending = False

async def _delayed_tree_refresh(guild: discord.Guild, delay: float):
    global tree_refresh_pending
    await asyncio.sleep(max(0.0, delay))
    tree_refresh_pending = False
    await refresh_christmas_tree(guild, force=True)

async def refresh_christmas_tree(guild: discord.Guild, force: bool = False):
    """Keeps the ONE Christmas Tree message in the tree channel up to date (edits are limited to every 20s)."""
    global tree_refresh_last, tree_refresh_pending
    now = time.time()
    if not force and now - tree_refresh_last < 20:
        if not tree_refresh_pending:
            tree_refresh_pending = True
            asyncio.create_task(_delayed_tree_refresh(guild, 20 - (now - tree_refresh_last)))
        return
    tree_refresh_last = now
    channel = guild.get_channel(CHRISTMAS_TREE_CHANNEL_ID)
    if channel is None:
        return
    embed = christmas_tree_embed(guild)
    message_id = db.get_event_state(guild.id, "tree_message", "0")
    if message_id and message_id != "0":
        try:
            message = await channel.fetch_message(int(message_id))
            await message.edit(embed=embed, view=TreeView())
            return
        except (discord.NotFound, discord.Forbidden, discord.HTTPException, ValueError):
            pass
    try:
        message = await channel.send(embed=embed, view=TreeView())
        db.set_event_state(guild.id, "tree_message", str(message.id))
    except (discord.Forbidden, discord.HTTPException):
        pass


CHRISTMAS_GIFT_ROLE_ID = 1577401592653553735
CHRISTMAS_ORNAMENT_ROLE_ID = 1577401911911391332

async def add_calendar_role(member: discord.Member, role_id: int):
    role = member.guild.get_role(role_id)
    if role is not None and role < member.guild.me.top_role and role not in member.roles:
        try:
            await member.add_roles(role, reason="Christmas calendar reward")
        except (discord.Forbidden, discord.HTTPException):
            pass


async def grant_calendar_reward(interaction: discord.Interaction, day: int) -> str:
    gid, uid = interaction.guild.id, interaction.user.id
    if day >= CHRISTMAS_END_DAY:
        items.add(gid, uid, "party_cake", 3)
        got = items.add_random(gid, uid, 15)
        await add_calendar_role(interaction.user, CHRISTMAS_GIFT_ROLE_ID)
        return f"3x Party Cake, {got} and the Christmas Gifty role!"
    if day % 7 == 0:
        items.add(gid, uid, "party_cake")
        return f"A Party Cake and {items.add_random(gid, uid, 2)}!"
    return items.add_random(gid, uid, 2 + day // 8) + "!"


# ----------------------------------------------------------------------
#  The Christmas Tree: ONE tree for the whole server
# ----------------------------------------------------------------------
TREE_MAX_LEVEL = 115
TREE_CLAIM_MIN_CONTRIB = 10          # you must help the tree this much to claim its presents
TREE_MILESTONES = (15, 30, 45, 60, 80, 100, 115)    # these levels give a Party Cake

def tree_xp(gid: int) -> int:
    return int(db.get_event_state(gid, "tree_xp", "0") or 0)

def tree_level(gid: int) -> int:
    return min(TREE_MAX_LEVEL, tree_xp(gid) // TREE_LEVEL_XP + 1)


def tree_add(gid: int, user_id: int, amount: int = 1):
    """Adds XP to the shared tree. Returns (old_level, new_level)."""
    old_level = tree_level(gid)
    db.set_event_state(gid, "tree_xp", str(tree_xp(gid) + amount))
    db.set_flag(gid, user_id, "tree_contrib", db.get_flag(gid, user_id, "tree_contrib") + amount)
    return old_level, tree_level(gid)

def tree_rewards_between(old_level: int, new_level: int):
    """(random items, party cakes) for the levels after old_level up to new_level."""
    return new_level - old_level, sum(1 for n in TREE_MILESTONES if old_level < n <= new_level)

def christmas_tree_embed(guild: discord.Guild) -> discord.Embed:
    gid = guild.id
    level = tree_level(gid)
    progress = TREE_LEVEL_XP if level >= TREE_MAX_LEVEL else tree_xp(gid) % TREE_LEVEL_XP
    filled = min(20, int(20 * progress / TREE_LEVEL_XP))
    bars = "█" * filled + "░" * (20 - filled)
    days_left = max(0, CHRISTMAS_END_DAY - christmas_day(gid) + 1)
    art = "\n".join([
        "               ★",
        "              / \\",
        "             / * \\",
        "            /  o  \\",
        "           / *   * \\",
        "          /  o   o  \\",
        "         / *   @   * \\",
        "        /  o   *   o  \\",
        "       / *   o   o   * \\",
        "      /  @   *   *   @  \\",
        "     / *   o   @   o   * \\",
        "    /_________________________\\",
        "              |   |",
        "              |___|",
    ])
    embed = discord.Embed(title="🎄 CHRISTMAS TREE 🎄", colour=PINK)
    embed.description = (
        f"*DAYS LEFT: {days_left}*\n\n```text\n{art}\n```\n"
        f"**Tree lvl:** {level}/{TREE_MAX_LEVEL}\n`{bars}` {progress}/{TREE_LEVEL_XP} XP\n\n"
        "Talk in the event channels! Every message gives 1 XP to the tree.\n"
        f"Press **Claim tree presents** to get yummy items for new tree levels "
        f"(you need {TREE_CLAIM_MIN_CONTRIB}+ contributions)."
    )
    return embed

async def claim_tree(interaction: discord.Interaction):
    gid, uid = interaction.guild.id, interaction.user.id
    contrib = int(db.get_flag(gid, uid, "tree_contrib"))
    if contrib < TREE_CLAIM_MIN_CONTRIB:
        await interaction.response.send_message(
            f"Help the tree grow first! You need {TREE_CLAIM_MIN_CONTRIB - contrib} more message(s) "
            f"in the event channels.", ephemeral=True)
        return
    level = tree_level(gid)
    claimed = int(db.get_flag(gid, uid, "tree_claimed"))
    if claimed >= level:
        await interaction.response.send_message(
            "You already claimed everything for the current tree level. Come back when the tree grows!", ephemeral=True)
        return
    amount, cakes = tree_rewards_between(claimed, level)
    db.set_flag(gid, uid, "tree_claimed", level)
    got = items.add_random(gid, uid, amount)
    if cakes:
        items.add(gid, uid, "party_cake", cakes)
        got += f", {cakes}x Party Cake"
    await interaction.response.send_message(
        f"🎄 **Tree levels {claimed + 1}-{level} claimed!**\n{got}", ephemeral=True)

class TreeView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Claim tree presents", style=discord.ButtonStyle.success, custom_id="christmas_tree_claim")
    async def claim(self, interaction: discord.Interaction, button: discord.ui.Button):
        await claim_tree(interaction)


class CalendarView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Claim Reward", style=discord.ButtonStyle.success, custom_id="christmas_claim_reward")
    async def claim(self, interaction: discord.Interaction, button: discord.ui.Button):
        day = christmas_day(interaction.guild.id)
        claimed = db.get_flag(interaction.guild.id, interaction.user.id, f"calendar_claim_{day}")
        if claimed:
            await interaction.response.send_message("You already claimed today's reward!", ephemeral=True)
            return
        db.set_flag(interaction.guild.id, interaction.user.id, f"calendar_claim_{day}", 1)
        reward_text = await grant_calendar_reward(interaction, day)
        await interaction.response.send_message(f"🎁 **Day {day}/{CHRISTMAS_END_DAY} claimed!**\n{reward_text}", ephemeral=True)

@tasks.loop(hours=1)
async def christmas_calendar():
    guild = client.get_guild(GUILD_ID)
    if guild is None: return
    channel = guild.get_channel(CALENDAR_CHANNEL_ID)
    if channel is None: return
    day = christmas_day(guild.id)
    old_id = db.get_event_state(guild.id, "calendar_message", "0")
    if db.get_event_state(guild.id, "calendar_day", "0") == str(day) and old_id:
        return
    if old_id:
        try:
            old = await channel.fetch_message(int(old_id)); await old.delete()
        except (discord.NotFound, discord.Forbidden, discord.HTTPException): pass
    message = await channel.send(embed=discord.Embed(title="SillyMass calendar!", description=f"**Day: {day}/{CHRISTMAS_END_DAY}**\n\nSillyMass is here, sillies!\n\nCollect today's gift by clicking the button below!", colour=CREAM), view=CalendarView())
    db.set_event_state(guild.id, "calendar_message", str(message.id))
    db.set_event_state(guild.id, "calendar_day", str(day))
    await refresh_christmas_tree(guild, force=True)

# ======================================================================
#  Background tasks
# ======================================================================
@tasks.loop(seconds=60)
async def voice_tracker():
    guild = client.get_guild(GUILD_ID)
    if guild is None: return
    voice_xp = int(VOICE_XP_PER_MINUTE * float(db.get_setting("global_xp_mult", "1.0")))

    for channel in guild.voice_channels + guild.stage_channels:
        if channel == guild.afk_channel: continue
        # only count people who can actually hear, and need at least 2 of them
        listeners = [
            m for m in channel.members
            if not m.bot and m.voice is not None and m.voice.channel == channel
            and not (m.voice.deaf or m.voice.self_deaf)
        ]
        if len(listeners) < 2: continue

        for member in listeners:
            db.add_voice(guild.id, member.id, 60)
            if voice_xp <= 0: continue
            old_xp, new_xp = db.add_xp(guild.id, member.id, voice_xp)
            new_level = level_from_xp(new_xp)[0]
            if new_level > level_from_xp(old_xp)[0]:
                granted = await sync_level_roles(member, new_level)
                text = f"{member.mention} just reached **level {new_level}**!"
                if granted:
                    names = ", ".join(f"**{role.name}**" for role in granted)
                    text += f" New role unlocked: {names}"
                try: await channel.send(text)
                except (discord.Forbidden, discord.HTTPException, AttributeError): pass

@voice_tracker.before_loop
async def before_voice_tracker():
    await client.wait_until_ready()

@tasks.loop(minutes=5)
async def voice_cleanup():
    guild = client.get_guild(GUILD_ID)
    if guild is None: return
    now = int(time.time())
    for channel_id, last_active in db.list_voices(guild.id):
        channel = guild.get_channel(channel_id)
        if channel is None:
            db.remove_voice(channel_id)
            continue
        if channel.members:
            db.touch_voice(channel_id, now)
            continue
        if now - last_active >= VOICE_IDLE_SECONDS:
            try: await channel.delete(reason="Private voice inactive for too long")
            except (discord.Forbidden, discord.HTTPException): continue
            db.remove_voice(channel_id)

@voice_cleanup.before_loop
async def before_voice_cleanup():
    await client.wait_until_ready()

REMINDER_TEXT = {
    "daily": "Your /daily is ready again! Come and collect it to keep your streak going.",
    "cookie": "You can give another cookie with /award_cookie now.",
}

def schedule_reminder(guild_id: int, user_id: int, kind: str, seconds: float):
    """Remember to send a private message when a cooldown ends. Saved in the database, so restarts don't lose it."""
    db.set_reminder(guild_id, user_id, kind, int(time.time() + seconds))

@tasks.loop(seconds=30)
async def reminder_loop():
    guild = client.get_guild(GUILD_ID)
    if guild is None: return
    for user_id, kind in db.due_reminders(guild.id, int(time.time())):
        db.remove_reminder(guild.id, user_id, kind)
        text = REMINDER_TEXT.get(kind)
        if text is None or db.get_flag(guild.id, user_id, "reminders_off"): continue
        member = guild.get_member(user_id)
        if member is None: continue
        try:
            await member.send(embed=discord.Embed(title="Cooldown is over", description=text, colour=PINK))
        except (discord.Forbidden, discord.HTTPException):
            pass   # their DMs are closed

@reminder_loop.before_loop
async def before_reminder_loop():
    await client.wait_until_ready()

@tasks.loop(seconds=30)
async def mute_checker():
    guild = client.get_guild(GUILD_ID)
    if guild is None: return
    now = int(time.time())
    for user_id, until in db.list_mutes(guild.id):
        if now >= until:
            await release_mute(guild, user_id)

@mute_checker.before_loop
async def before_mute_checker():
    await client.wait_until_ready()


# ======================================================================
#  Events
# ======================================================================
def build_welcome_embed(member: discord.Member) -> discord.Embed:
    verify_channel = member.guild.get_channel(VERIFY_CHANNEL_ID)
    verify_text = verify_channel.mention if verify_channel else "the verify channel"
    embed = discord.Embed(
        title="A new silly critter appeared!",
        description=f"Haii {member.mention}, welcome to **{member.guild.name}**!\n\nHop over to {verify_text} and press the button to get access to the rest of the server. Then grab a snack and be silly with us :3",
        colour=PINK,
    )
    embed.set_thumbnail(url=member.display_avatar.url)
    embed.set_footer(text=f"You are member #{member.guild.member_count}")
    return embed

@client.event
async def on_member_join(member: discord.Member):
    if member.guild.id != GUILD_ID or member.bot: return
    joined_role = await get_role(member.guild, JOINED_ROLE_NAME)
    if joined_role:
        try: await member.add_roles(joined_role, reason="New member")
        except discord.Forbidden: pass
    channel = member.guild.get_channel(WELCOME_CHANNEL_ID)
    if channel is not None:
        await channel.send(content=member.mention, embed=build_welcome_embed(member))

@client.event
async def on_message(message: discord.Message):
    if message.author.bot or message.guild is None or message.guild.id != GUILD_ID: return
    member = message.author
    gid = message.guild.id
    pings = len({m.id for m in message.mentions if not m.bot and m.id != member.id})
    key = (gid, member.id)
    now_f = time.time()

    # "real" message = has letters and is not a repeat: counts for the wallet and the tree
    counted = is_real_message(key, message.content)
    if counted:
        items.count_message(gid, member.id)

    # Christmas event: ONE shared tree for the whole server
    if message.channel.id in CHRISTMAS_MESSAGE_CHANNELS and counted:
        old_tree_level, new_tree_level = tree_add(gid, member.id, 1)
        await refresh_christmas_tree(message.guild, force=new_tree_level > old_tree_level)
        if new_tree_level > old_tree_level:
            tree_channel = message.guild.get_channel(CHRISTMAS_TREE_CHANNEL_ID)
            if tree_channel is not None:
                try:
                    await tree_channel.send(f"🎄 The Christmas Tree reached **level {new_tree_level}**! "
                                            f"Press **Claim tree presents** on the tree to get your gifts.")
                except (discord.Forbidden, discord.HTTPException):
                    pass

    # --- art channel: the bot puts the first heart under every picture ---
    if message.channel.id == ART_CHANNEL_ID and message_has_art(message):
        try: await message.add_reaction(ART_LIKE_EMOJIS[0])
        except (discord.Forbidden, discord.HTTPException): pass

    # --- flood protection: very fast + very long messages = no XP for 2 hours ---
    paused = now_f < xp_paused_until.get(key, 0)
    if not paused and is_flooding(key, message.content, now_f):
        xp_paused_until[key] = now_f + FLOOD_PAUSE_SECONDS
        flood_times[key].clear()
        paused = True
        await mod_log(
            message.guild,
            "XP paused for flooding",
            f"{member.mention} in {message.channel.mention} sent {FLOOD_MESSAGES} huge messages "
            f"({FLOOD_WORDS}+ words) very fast. No XP for {FLOOD_PAUSE_SECONDS // 3600} hours.",
        )

    # --- XP: every message gives 20-35 XP (x2 during /event_2x_xp) ---
    gain = 0
    if not paused and channel_gives_xp(message.channel):
        gain = int(random.randint(XP_MIN, XP_MAX) * float(db.get_setting("global_xp_mult", "1.0")))

    old_xp, new_xp = db.add_message(gid, member.id, pings, gain)
    new_level = level_from_xp(new_xp)[0]
    if new_level > level_from_xp(old_xp)[0]:
        granted = await sync_level_roles(member, new_level)
        text = f"{member.mention} just reached **level {new_level}**!"
        if granted:
            names = ", ".join(f"**{role.name}**" for role in granted)
            text += f" New role unlocked: {names}"
        await message.channel.send(text)

    if items.is_shop_request(message.content):
        await items.send_shop_offer(message)

    # --- meows and chat ---
    await cat_reactions(message)

@client.event
async def on_voice_state_update(member, before, after):
    now = int(time.time())
    for state in (before, after):
        if state.channel is not None:
            db.touch_voice(state.channel.id, now)


# ======================================================================
#  Commands
# ======================================================================
@client.tree.command(name="ping", description="Check if the bot is awake")
async def ping(interaction: discord.Interaction):
    latency = round(client.latency * 1000)
    await interaction.response.send_message(f"Pong! {latency} ms")

@client.tree.command(name="hello", description="Say hi to the bot")
async def hello(interaction: discord.Interaction):
    await interaction.response.send_message(f"Haii {interaction.user.mention}!")

@client.tree.command(name="profile", description="Show your profile or someone else's")
@app_commands.describe(member="Whose profile to show (leave empty for your own)")
@app_commands.guild_only()
async def profile(interaction: discord.Interaction, member: discord.Member | None = None):
    target_member = member or interaction.user

    if target_member.bot:
        await interaction.response.send_message("Bots don't have profiles, they are too busy working.", ephemeral=True)
        return

    data = db.get(interaction.guild.id, target_member.id)
    level, into_level, needed = level_from_xp(data["xp"])
    rank = db.rank(interaction.guild.id, data["xp"])
    art_likes = db.get_art_likes(interaction.guild.id, target_member.id)
    gid = interaction.guild.id
    hugs_given = int(db.get_flag(gid, target_member.id, "hugs_given"))
    hugs_received = int(db.get_flag(gid, target_member.id, "hugs_received"))
    pats_given = int(db.get_flag(gid, target_member.id, "pats_given"))
    pats_received = int(db.get_flag(gid, target_member.id, "pats_received"))

    next_reward = "All roles unlocked"
    for required_level, role_name in LEVEL_ROLES:
        if level < required_level:
            next_reward = f"{role_name.rstrip('.')} at level {required_level}"
            break

    colour = target_member.colour if target_member.colour.value else PINK
    embed = discord.Embed(
        title=f"{target_member.display_name}'s profile",
        description=f"**Level {level}**  |  Rank **#{rank}**\n`{progress_bar(into_level, needed)}`  {progress_percent(into_level, needed)}% to the next level",
        colour=colour,
    )
    embed.set_thumbnail(url=target_member.display_avatar.url)

    embed.add_field(name="HP", value=items.hp_bar(gid, target_member.id), inline=False)
    embed.add_field(name="Messages to spend", value=f"💬 {items.wallet(gid, target_member.id):,}", inline=True)
    embed.add_field(name="Daily streak", value=f"🔥 {int(db.get_flag(gid, target_member.id, 'daily_streak'))}", inline=True)
    embed.add_field(name="Cookies", value=f"🍪 {data['cookies_received']:,}", inline=True)

    embed.add_field(name="Messages sent", value=f"{data['messages']:,}", inline=True)
    embed.add_field(name="Pings sent", value=f"{data['pings']:,}", inline=True)
    embed.add_field(name="Time in voice", value=format_duration(data["voice_seconds"]), inline=True)

    embed.add_field(name="Art likes", value=f"❤️ {art_likes:,}", inline=True)
    embed.add_field(name="Hugs", value=f"🤗 {hugs_received:,} (gave {hugs_given:,})", inline=True)
    embed.add_field(name="Pats", value=f"🐾 {pats_received:,} (gave {pats_given:,})", inline=True)
    embed.add_field(name="Next reward", value=next_reward, inline=False)
    embed.set_footer(text="Keep chatting and be silly :3")

    if target_member.id == interaction.user.id:
        view = ProfileView(target_member)
        await interaction.response.send_message(embed=embed, view=view)
    else:
        await interaction.response.send_message(embed=embed)


@client.tree.command(name="progress", description="See your level progress and upcoming roles!")
@app_commands.guild_only()
async def progress(interaction: discord.Interaction):
    data = db.get(interaction.guild.id, interaction.user.id)
    current_level, into_level, needed = level_from_xp(data["xp"])

    lines = []
    next_found = False
    for req_level, role_name in LEVEL_ROLES:
        shown = role_name.rstrip(".")
        if current_level >= req_level:
            lines.append(f"✅ **Level {req_level}:** {shown} *(Unlocked!)*")
        elif not next_found:
            lines.append(f"🔄 **Level {req_level}:** {shown} *(Next!)*")
            next_found = True
        else:
            lines.append(f"🔒 **Level {req_level}:** {shown}")

    embed = discord.Embed(
        title="📈 Your Level Progress",
        description=f"**Current Level: {current_level}**\n`{progress_bar(into_level, needed)}` {progress_percent(into_level, needed)}% to the next level\n\n**Role Unlocks:**\n" + "\n".join(lines),
        colour=PINK
    )
    await interaction.response.send_message(embed=embed)


def build_leaderboard_embed(guild: discord.Guild, kind: str) -> discord.Embed:
    titles = {"xp": "Top levels", "messages": "Top chatters", "voice_seconds": "Top voice time"}
    rows = db.top(guild.id, kind, 50)
    lines = []
    for user_id, xp, messages, voice_seconds in rows:
        member = guild.get_member(user_id)
        if member is None: continue
        if kind == "xp": value = f"Level {level_from_xp(xp)[0]}"
        elif kind == "messages": value = f"{messages:,} messages"
        else: value = format_duration(voice_seconds)
        lines.append(f"**#{len(lines) + 1}** {member.display_name} | {value}")
        if len(lines) == 10: break

    return discord.Embed(title=titles[kind], description="\n".join(lines) if lines else "Nobody is on the board yet. Start chatting!", colour=PINK)

@client.tree.command(name="leaderboard", description="Shows the top levels")
@app_commands.guild_only()
async def leaderboard(interaction: discord.Interaction):
    await interaction.response.send_message(embed=build_leaderboard_embed(interaction.guild, "xp"))

@client.tree.command(name="messagesleaderboard", description="Shows the top people who write the most messages")
@app_commands.guild_only()
async def messagesleaderboard(interaction: discord.Interaction):
    await interaction.response.send_message(embed=build_leaderboard_embed(interaction.guild, "messages"))

@client.tree.command(name="voiceleaderboard", description="Shows the top people who spent the most time in voice chats")
@app_commands.guild_only()
async def voiceleaderboard(interaction: discord.Interaction):
    await interaction.response.send_message(embed=build_leaderboard_embed(interaction.guild, "voice_seconds"))


@client.tree.command(name="likeboard", description="Shows the artists with the most art likes")
@app_commands.guild_only()
async def likeboard(interaction: discord.Interaction):
    guild = interaction.guild
    lines = []
    for user_id, likes in db.top_art_likes(guild.id, 50):
        member = guild.get_member(user_id)
        if member is None: continue
        lines.append(f"**#{len(lines) + 1}** {member.display_name} | ❤️ {likes:,} like{'s' if likes != 1 else ''}")
        if len(lines) == 10: break
    embed = discord.Embed(
        title="Art Like Leaderboard",
        description="\n".join(lines) if lines else "Nobody has art likes yet. Post your art in the art channel!",
        colour=PINK,
    )
    await interaction.response.send_message(embed=embed)


# ======================================================================
#  Cookies! 🍪
# ======================================================================
@client.tree.command(name="award_cookie", description="Give one cookie to someone every 24 hours :3")
@app_commands.describe(user="Who do you want to give a cookie to?")
@app_commands.guild_only()
async def award_cookie(interaction: discord.Interaction, user: discord.Member):
    giver = interaction.user

    if user.id == giver.id:
        await interaction.response.send_message("You can't give a cookie to yourself! Share with others :3", ephemeral=True)
        return
    if user.bot:
        await interaction.response.send_message("Bots don't eat cookies, they eat RAM! Pick a real person.", ephemeral=True)
        return

    guild_id = interaction.guild.id
    data = db.get(guild_id, giver.id)

    has_booster = any("CERTIFIED PAWBOOSTER" in r.name.upper() for r in giver.roles)
    base_cooldown = 24 * 60 * 60
    cooldown = int(base_cooldown * 0.8) if has_booster else base_cooldown

    now = int(time.time())
    last_given = data.get("last_cookie_given", 0)

    if now - last_given < cooldown:
        remaining = cooldown - (now - last_given)
        hours, remainder = divmod(remaining, 3600)
        minutes, _ = divmod(remainder, 60)
        await interaction.response.send_message(
            f"You already gave a cookie! You can give another one in {hours}h {minutes}m.",
            ephemeral=True
        )
        return

    db.give_cookie(guild_id, giver.id, user.id, now, 1)
    schedule_reminder(guild_id, giver.id, "cookie", cooldown)
    await interaction.response.send_message(f"🍪 {giver.mention} gave a delicious cookie to {user.mention}! So sweet :3")


@client.tree.command(name="my_cookies", description="Check how many cookies you have and gave")
@app_commands.guild_only()
async def my_cookies(interaction: discord.Interaction):
    data = db.get(interaction.guild.id, interaction.user.id)
    received = data.get("cookies_received", 0)
    given = data.get("cookies_given", 0)

    embed = discord.Embed(
        title=f"🍪 {interaction.user.display_name}'s Cookie Jar",
        description=f"**Cookies received:** {received}\n**Cookies given:** {given}",
        colour=CREAM
    )
    await interaction.response.send_message(embed=embed)

@client.tree.command(name="cookieboard", description="Shows the people with the most cookies")
@app_commands.guild_only()
async def cookieboard(interaction: discord.Interaction):
    guild = interaction.guild
    lines = []
    for user_id, cookies in db.top_cookies(guild.id, 50):
        member = guild.get_member(user_id)
        if member is None: continue
        lines.append(f"**#{len(lines) + 1}** {member.display_name} | {cookies:,} cookies")
        if len(lines) == 10: break
    embed = discord.Embed(
        title="Cookie Leaderboard",
        description="\n".join(lines) if lines else "Nobody has cookies yet. Share some with /award_cookie!",
        colour=CREAM,
    )
    await interaction.response.send_message(embed=embed)


# ======================================================================
#  Daily reward
# ======================================================================

def month_key(now: float) -> int:
    moment = datetime.datetime.fromtimestamp(now, datetime.timezone.utc)
    return moment.year * 100 + moment.month

REVIVES_PER_MONTH = 1

def revives_used(guild_id: int, user_id: int, now: float) -> int:
    if int(db.get_flag(guild_id, user_id, "revive_month")) != month_key(now):
        return 0
    return max(1, int(db.get_flag(guild_id, user_id, "revive_count")))   # old saves: a revive was used, count was not stored

def revives_left(guild_id: int, user_id: int, now: float) -> int:
    return max(0, REVIVES_PER_MONTH - revives_used(guild_id, user_id, now))


@client.tree.command(name="daily", description="Collect a yummy item, HP and messages to spend")
@app_commands.guild_only()
async def daily(interaction: discord.Interaction):
    guild_id = interaction.guild.id
    member = interaction.user
    now = int(time.time())
    last = int(db.get_flag(guild_id, member.id, "daily_last"))
    streak = int(db.get_flag(guild_id, member.id, "daily_streak"))

    if last and now - last < DAILY_COOLDOWN:
        remaining = DAILY_COOLDOWN - (now - last)
        hours, rest = divmod(remaining, 3600)
        embed = discord.Embed(title="Daily already collected", description=f"Come back in {hours}h {rest // 60}m.", colour=CREAM)
        await interaction.response.send_message(embed=embed, ephemeral=True)
        return

    broken = bool(last) and now - last > DAILY_WINDOW
    can_revive = broken and streak > 0 and revives_left(guild_id, member.id, now) > 0
    if can_revive and int(db.get_flag(guild_id, member.id, "revive_warned")) != last:
        db.set_flag(guild_id, member.id, "revive_warned", last)
        embed = discord.Embed(
            title="Your streak broke",
            description=f"Your streak of **{streak}** broke, but you can bring it back.\n"
                        f"Use **/revive_streak** to revive it, or use **/daily** again to start over.",
            colour=CREAM,
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)
        return

    new_streak = streak + 1 if (last and not broken) else 1
    db.set_flag(guild_id, member.id, "daily_last", now)
    db.set_flag(guild_id, member.id, "daily_streak", new_streak)
    schedule_reminder(guild_id, member.id, "daily", DAILY_COOLDOWN)

    got = items.add_random(guild_id, member.id, 1)
    items.change_hp(guild_id, member.id, DAILY_HP)
    items.add_wallet(guild_id, member.id, DAILY_MESSAGES)
    text = f"Streak x{new_streak} 🔥\nYou got {got}, +{DAILY_HP} HP and +{DAILY_MESSAGES} messages to spend!"
    if new_streak % 7 == 0:
        items.add(guild_id, member.id, "party_cake")
        text += "\n🎂 **Streak bonus: a Party Cake!**"
    embed = discord.Embed(title="Daily reward collected!", description=text, colour=PINK)
    embed.set_author(name=member.display_name, icon_url=member.display_avatar.url)
    await interaction.response.send_message(embed=embed)

@client.tree.command(name="revive_streak", description="Bring back a broken daily streak (once a month)")
@app_commands.guild_only()
async def revive_streak(interaction: discord.Interaction):
    guild_id = interaction.guild.id
    member = interaction.user
    now = int(time.time())
    last = int(db.get_flag(guild_id, member.id, "daily_last"))
    streak = int(db.get_flag(guild_id, member.id, "daily_streak"))
    if not last or streak <= 0 or now - last <= DAILY_WINDOW:
        await interaction.response.send_message(embed=discord.Embed(
            description="Your streak isn't broken, there is nothing to revive.", colour=CREAM), ephemeral=True)
        return

    used = revives_used(guild_id, member.id, now)
    if used >= REVIVES_PER_MONTH:
        await interaction.response.send_message(embed=discord.Embed(
            description="You already used your revive this month. Try again next month!", colour=CREAM), ephemeral=True)
        return

    db.set_flag(guild_id, member.id, "revive_month", month_key(now))
    db.set_flag(guild_id, member.id, "revive_count", used + 1)
    # Pretend the last claim was one cooldown ago: /daily is ready and the streak continues
    db.set_flag(guild_id, member.id, "daily_last", now - DAILY_COOLDOWN)
    schedule_reminder(guild_id, member.id, "daily", 0)   # /daily is ready right now
    await interaction.response.send_message(embed=discord.Embed(
        title="Streak revived!",
        description=f"Your streak of **{streak}** is back. Use **/daily** to keep it going.", colour=PINK))


# ======================================================================
#  Moderation: mute
# ======================================================================
@client.tree.command(name="reminders", description="Turn private cooldown reminders on or off")
@app_commands.describe(enabled="True: the bot sends you a private message when a cooldown ends. False: no messages.")
@app_commands.guild_only()
async def reminders(interaction: discord.Interaction, enabled: bool):
    db.set_flag(interaction.guild.id, interaction.user.id, "reminders_off", 0 if enabled else 1)
    text = ("Reminders are on. I will send you a private message when /daily or /award_cookie is ready again."
            if enabled else "Reminders are off. I won't message you about cooldowns.")
    await interaction.response.send_message(embed=discord.Embed(description=text, colour=CREAM), ephemeral=True)

@client.tree.command(name="mute", description="Mute someone: removes their roles and gives Muted (mods only)")
@app_commands.describe(user="Who to mute", duration="10d = 10 days, 10h = 10 hours, 10m = 10 minutes", reason="Why they are muted")
@app_commands.default_permissions(moderate_members=True)
@app_commands.guild_only()
async def mute(interaction: discord.Interaction, user: discord.Member, duration: str, reason: str = "No reason given"):
    guild = interaction.guild
    mod = interaction.user
    if not is_moderator(mod):
        await interaction.response.send_message("Only moderators can do this.", ephemeral=True)
        return
    if user.bot or user.id == mod.id or user.id == guild.owner_id:
        await interaction.response.send_message("I can't mute that person.", ephemeral=True)
        return
    if user.top_role >= guild.me.top_role:
        await interaction.response.send_message("That person's role is higher than mine. Please move my role higher.", ephemeral=True)
        return
    muted_role = find_role(guild, MUTED_ROLE_NAME)
    if muted_role is None:
        await interaction.response.send_message(f"I can't find a role called {MUTED_ROLE_NAME}.", ephemeral=True)
        return
    seconds = parse_duration(duration)
    if seconds is None:
        await interaction.response.send_message("Use a duration like 10d, 10h or 10m (up to 365d).", ephemeral=True)
        return

    await interaction.response.defer()

    existing = db.get_mute(guild.id, user.id)
    if existing:
        role_ids = existing[1]   # already stripped before, keep the original list
    else:
        removable = [r for r in user.roles if r != guild.default_role and r != muted_role
                     and not r.managed and r < guild.me.top_role]
        role_ids = ",".join(str(r.id) for r in removable)
        try:
            if removable: await user.remove_roles(*removable, reason=f"Muted by {mod}: {reason}")
        except (discord.Forbidden, discord.HTTPException):
            await interaction.followup.send("I couldn't remove their roles. Please check my permissions.", ephemeral=True)
            return
    try:
        await user.add_roles(muted_role, reason=f"Muted by {mod}: {reason}")
    except (discord.Forbidden, discord.HTTPException):
        await interaction.followup.send("I couldn't give the Muted role. Please check my permissions.", ephemeral=True)
        return

    until = int(time.time()) + seconds
    db.add_mute(guild.id, user.id, until, role_ids, reason, mod.id)
    length = describe_duration(seconds)

    try:
        await user.send(embed=discord.Embed(
            title="You were muted",
            description=f"Hi! Uh.. you were muted!\n\n**Duration is** - {length}\n{mod.mention} has muted you with reason:\n{reason}",
            colour=PINK,
        ))
    except (discord.Forbidden, discord.HTTPException):
        pass

    await interaction.followup.send(embed=discord.Embed(
        title="Muted",
        description=f"{user.mention} was muted for **{length}** by {mod.mention}.\nReason: {reason}",
        colour=PINK,
    ))

@client.tree.command(name="unmute", description="End a mute early and give the roles back (mods only)")
@app_commands.describe(user="Who to unmute")
@app_commands.default_permissions(moderate_members=True)
@app_commands.guild_only()
async def unmute(interaction: discord.Interaction, user: discord.Member):
    if not is_moderator(interaction.user):
        await interaction.response.send_message("Only moderators can do this.", ephemeral=True)
        return
    await interaction.response.defer()
    if await release_mute(interaction.guild, user.id):
        await interaction.followup.send(embed=discord.Embed(
            title="Unmuted", description=f"{user.mention} was unmuted and got their roles back.", colour=PINK))
    else:
        await interaction.followup.send("That person isn't muted by me.", ephemeral=True)


def find_emoji(guild: discord.Guild, name: str) -> discord.Emoji | None:
    lowered = name.lower()
    for emoji in guild.emojis:
        if emoji.name.lower() == lowered: return emoji
    return None


# ======================================================================
#  Admin commands (setup, levels, events)
# ======================================================================
@client.tree.command(name="event_2x_xp", description="Toggle global 2x XP (Admins only)")
@app_commands.default_permissions(administrator=True)
@app_commands.guild_only()
async def event_2x_xp(interaction: discord.Interaction):
    current = float(db.get_setting("global_xp_mult", "1.0"))
    if current == 1.0:
        db.set_setting("global_xp_mult", "2.0")
        await interaction.response.send_message("🚀 **GLOBAL 2x XP IS NOW ACTIVE!**", ephemeral=False)
    else:
        db.set_setting("global_xp_mult", "1.0")
        await interaction.response.send_message("🛑 **Global 2x XP has ended!**", ephemeral=False)


# /give lvl
give_group = app_commands.Group(
    name="give",
    description="Give levels (admins only)",
    default_permissions=discord.Permissions(administrator=True),
    guild_only=True,
)

def is_server_admin(interaction: discord.Interaction) -> bool:
    return interaction.user.id == interaction.guild.owner_id or interaction.user.guild_permissions.administrator


@give_group.command(name="lvl", description="Give levels to a user")
@app_commands.describe(user="Who gets the levels", amount="How many levels (default 1)")
async def give_lvl(interaction: discord.Interaction, user: discord.Member, amount: app_commands.Range[int, 1, 200] = 1):
    if not is_server_admin(interaction):
        await interaction.response.send_message("Only the server creator or admins can do this.", ephemeral=True)
        return
    if user.bot:
        await interaction.response.send_message("Bots don't have levels.", ephemeral=True)
        return

    await interaction.response.defer(ephemeral=True)   # giving roles can take a moment

    guild_id = interaction.guild.id
    old_level = level_from_xp(db.get(guild_id, user.id)["xp"])[0]
    # Add exactly the XP that `amount` levels cost, so the progress inside the level stays the same
    db.add_xp(guild_id, user.id, xp_for_level(old_level + amount) - xp_for_level(old_level))
    new_level = old_level + amount

    granted = await sync_level_roles(user, new_level)
    text = f"Gave {amount} level{'s' if amount != 1 else ''} to {user.mention}: level {old_level} -> level {new_level}."
    if granted:
        text += " Roles unlocked: " + ", ".join(f"**{role.name}**" for role in granted)
    await interaction.followup.send(text, ephemeral=True)

client.tree.add_command(give_group)


@client.tree.command(name="setup_verify", description="Post the verification message (admins only)")
@app_commands.default_permissions(administrator=True)
@app_commands.guild_only()
async def setup_verify(interaction: discord.Interaction):
    channel = interaction.guild.get_channel(VERIFY_CHANNEL_ID)
    if channel is None:
        await interaction.response.send_message("I can't find the verify channel.", ephemeral=True)
        return
    embed = discord.Embed(title="Verification", description="Welcome, little critter! Press the button below to verify and get access to the rest of the server.", colour=CREAM)
    await channel.send(embed=embed, view=VerifyView())
    await interaction.response.send_message(f"Verification posted in {channel.mention}.", ephemeral=True)

@client.tree.command(name="setup_voice", description="Post the create-voice message here (admins only)")
@app_commands.default_permissions(administrator=True)
@app_commands.guild_only()
async def setup_voice(interaction: discord.Interaction):
    embed = discord.Embed(
        title="Private voice chats",
        description="Click on the button below to create your own private voice chat!\nAnd configure it how you want!\n\n**Make sure to follow these simple rules:**\n• Do not create channels with inappropriate text in the name\n• Your channel will be deleted if it is inactive for more than 6 hours\n• If you join a private voice chat, you agree that we can't control what's going on in it. If you see something breaking the rules, report it with a clip, or call staff to check.",
        colour=CREAM,
    )
    await interaction.channel.send(embed=embed, view=CreateVoiceView())
    await interaction.response.send_message("Posted.", ephemeral=True)

@client.tree.command(name="setup_roles", description="Post the get-roles message here (admins only)")
@app_commands.default_permissions(administrator=True)
@app_commands.guild_only()
async def setup_roles(interaction: discord.Interaction):
    embed = discord.Embed(title="Special roles", description="Hi! Here you can get your special roles if you want them!\nSet up everything the way you like by clicking the button below.\n\nYou can also keep yourself without all that, but if it fits you, go for it!", colour=CREAM)
    await interaction.channel.send(embed=embed, view=GetRolesView())
    await interaction.response.send_message("Posted.", ephemeral=True)

@client.tree.command(name="test_welcome", description="Preview the welcome message (admins only)")
@app_commands.default_permissions(administrator=True)
@app_commands.guild_only()
async def test_welcome(interaction: discord.Interaction):
    await interaction.response.send_message(content=interaction.user.mention, embed=build_welcome_embed(interaction.user), ephemeral=True)


# ======================================================================
#  Art channel: automatic heart + art likes from reactions
# ======================================================================
IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp")

def message_has_art(message: discord.Message) -> bool:
    for attachment in message.attachments:
        if (attachment.content_type or "").startswith("image/") or attachment.filename.lower().endswith(IMAGE_EXTENSIONS):
            return True
    for embed in message.embeds:
        if embed.type in ("image", "gifv") or embed.image or embed.thumbnail:
            return True
    return False

def in_art_channel(payload) -> bool:
    return payload.guild_id == GUILD_ID and payload.channel_id == ART_CHANNEL_ID

@client.event
async def on_raw_reaction_add(payload: discord.RawReactionActionEvent):
    await reactroles.on_reaction(payload, True)
    if not in_art_channel(payload) or payload.user_id == client.user.id: return
    channel = client.get_channel(payload.channel_id)
    if channel is None: return
    emoji = str(payload.emoji)

    # A moderator puts the cross: all reactions and likes of this message are removed
    if emoji == ART_REMOVE_EMOJI:
        if payload.member is None or not is_moderator(payload.member): return
        try:
            message = await channel.fetch_message(payload.message_id)
            await message.clear_reactions()
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            return
        db.clear_art_likes(payload.message_id)
        return

    # Somebody else puts a heart: it counts as a like for the artist
    if emoji not in ART_LIKE_EMOJIS: return
    if payload.member is not None and payload.member.bot: return
    try:
        message = await channel.fetch_message(payload.message_id)
    except (discord.NotFound, discord.Forbidden, discord.HTTPException):
        return
    if message.author.bot or message.author.id == payload.user_id or not message_has_art(message): return
    db.add_art_like(payload.guild_id, message.id, message.author.id, payload.user_id)

@client.event
async def on_raw_reaction_remove(payload: discord.RawReactionActionEvent):
    await reactroles.on_reaction(payload, False)
    if in_art_channel(payload) and str(payload.emoji) in ART_LIKE_EMOJIS:
        db.remove_art_like(payload.message_id, payload.user_id)

@client.event
async def on_raw_reaction_clear(payload: discord.RawReactionClearEvent):
    if in_art_channel(payload):
        db.clear_art_likes(payload.message_id)

@client.event
async def on_raw_reaction_clear_emoji(payload: discord.RawReactionClearEmojiEvent):
    if in_art_channel(payload) and str(payload.emoji) in ART_LIKE_EMOJIS:
        db.clear_art_likes(payload.message_id)

@client.event
async def on_raw_message_delete(payload: discord.RawMessageDeleteEvent):
    reactroles.forget_message(payload.message_id)
    if in_art_channel(payload):
        db.clear_art_likes(payload.message_id)


# ======================================================================
#  Hug and pat
# ======================================================================
ACTION_COOLDOWN = 15
ACTION_REPLY_SECONDS = 10

PAT_GIFS: list[str] = [
    "https://media1.tenor.com/m/la-8MgilWWAAAAAC/furry-furry-cuddle.gif",
    "https://media1.tenor.com/m/FraPRlGRUSQAAAAC/crystal-the-cavern-spirit.gif",
    "https://media1.tenor.com/m/jfPxGhnzSe4AAAAd/furry-pet.gif",
    "https://media1.tenor.com/m/Oo81tnLM6jcAAAAC/boykisser-cute.gif",
    "https://media1.tenor.com/m/iV_Oz43GbZ4AAAAC/yumiki-yumi.gif",
    "https://media1.tenor.com/m/8kvNhB9VejwAAAAC/heat-pat-pat-furry.gif",
    "https://media1.tenor.com/m/-9ywIhI-dbcAAAAd/good-boy.gif",
    "https://media1.tenor.com/m/-jJlxJOR2yIAAAAC/moose-protogen.gif"
]
HUG_GIFS: list[str] = [
    "https://media1.tenor.com/m/slJASMK2qooAAAAC/furry-boykisser.gif",
    "https://media1.tenor.com/m/uNmdXKUxI3QAAAAC/boykisser.gif",
    "https://media1.tenor.com/m/bhXYOTy2FGIAAAAC/cute-cuddle.gif"
]

ACTIONS = {
    "hug": {
        "noun": "hug",
        "lines": ["{a} hugged {b}, how adorable!!", "{a} gave {b} a big warm hug, so cozy :3", "{a} wrapped {b} in a hug, the cutest!"],
        "asked": "{a} just hugged you! Answer the same?",
        "back": "{b} hugged {a} back, so cozy :3",
        "gifs": HUG_GIFS,
    },
    "pat": {
        "noun": "pat",
        "lines": ["{a} patted {b} on the head, how sweet!", "{a} gave {b} some gentle headpats, so soft :3", "{a} pats {b}, what a good critter!"],
        "asked": "{a} just patted you! Answer the same?",
        "back": "{b} patted {a} back, so soft :3",
        "gifs": PAT_GIFS,
    },
}

action_last_used: dict[tuple[int, str], float] = {}

def pick_gif(action: str) -> str | None:
    pool = ACTIONS[action]["gifs"]
    return random.choice(pool) if pool else None

def build_action_embed(text: str, image_url: str | None) -> discord.Embed:
    embed = discord.Embed(description=text, colour=PINK)
    if image_url: embed.set_image(url=image_url)
    return embed

class ActionReplyView(discord.ui.View):
    def __init__(self, action: str, giver: discord.Member, target: discord.Member, first_line: str, image_url: str | None):
        super().__init__(timeout=ACTION_REPLY_SECONDS)
        self.action = action
        self.giver = giver
        self.target = target
        self.first_line = first_line
        self.image_url = image_url
        self.message: discord.Message | None = None
        self.answered = False

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.target.id: return True
        await interaction.response.send_message("This one isn't for you!", ephemeral=True)
        return False

    @discord.ui.button(label="Sure!", style=discord.ButtonStyle.success)
    async def sure(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.answered = True
        self.stop()
        back = ACTIONS[self.action]["back"].format(a=self.giver.mention, b=self.target.mention)
        embed = build_action_embed(f"{self.first_line}\n{back}", self.image_url)
        await interaction.response.edit_message(embed=embed, view=None)

    async def on_timeout(self):
        if self.answered or self.message is None: return
        noun = ACTIONS[self.action]["noun"]
        ignored = f"{self.target.mention} didn't answer {self.giver.mention}'s {noun}..."
        embed = build_action_embed(f"{self.first_line}\n{ignored}", self.image_url)
        try: await self.message.edit(embed=embed, view=None)
        except (discord.NotFound, discord.HTTPException): pass

async def run_action(interaction: discord.Interaction, name: str, target: discord.Member):
    giver = interaction.user
    if target.id == giver.id:
        await interaction.response.send_message(f"You can't {name} yourself, pick someone else!", ephemeral=True)
        return
    if target.bot:
        await interaction.response.send_message("Bots are too busy working, pick a person!", ephemeral=True)
        return

    now = time.time()
    key = (giver.id, name)
    remaining = ACTION_COOLDOWN - (now - action_last_used.get(key, 0))
    if remaining > 0:
        seconds = int(remaining) + 1
        unit = "second" if seconds == 1 else "seconds"
        await interaction.response.send_message(f"Command /{name} is on cooldown, try in {seconds} {unit}!", ephemeral=True)
        return
    action_last_used[key] = now

    # counted in /profile
    gid = interaction.guild.id
    db.set_flag(gid, giver.id, f"{name}s_given", db.get_flag(gid, giver.id, f"{name}s_given") + 1)
    db.set_flag(gid, target.id, f"{name}s_received", db.get_flag(gid, target.id, f"{name}s_received") + 1)

    config = ACTIONS[name]
    first_line = random.choice(config["lines"]).format(a=giver.mention, b=target.mention)
    asked = config["asked"].format(a=giver.mention)
    image_url = pick_gif(name)

    view = ActionReplyView(name, giver, target, first_line, image_url)
    await interaction.response.send_message(
        content=target.mention,
        embed=build_action_embed(f"{first_line}\n{asked}", image_url),
        view=view, allowed_mentions=discord.AllowedMentions(users=[target])
    )
    view.message = await interaction.original_response()

@client.tree.command(name="hug", description="Give someone a hug")
@app_commands.describe(user="Who do you want to hug?")
@app_commands.guild_only()
async def hug(interaction: discord.Interaction, user: discord.Member):
    await run_action(interaction, "hug", user)

@client.tree.command(name="pat", description="Give someone a pat")
@app_commands.describe(user="Who do you want to pat?")
@app_commands.guild_only()
async def pat(interaction: discord.Interaction, user: discord.Member):
    await run_action(interaction, "pat", user)

# ======================================================================
#  Meow! The bot meows back when it is pinged or when somebody meows
# ======================================================================
MEOW_SOUNDS = [
    "meow", "mrrow", "mrop", "maw", "meowo", "mew", "mrow", "mrrp", "mraow", "miau", "meep", "mreow",
    "mrawr", "mrrrp", "meowmeow", "mrowr", "myaw", "mewo", "maow", "meeow", "mrah", "mraw", "nyaw",
    "mrrreow", "meowie", "mewmew", "mrrrow", "meyow", "meao", "mraaw", "mreeeow", "mop", "mrep",
    "prrr", "purr", "mrrr", "mawp", "mewp", "mrrowp", "meowrr",
]
MEOW_ENDINGS = ["", "", "", "", " :3", " :3", " ~", " ~w~", "!", "!!", " >w<", " ^w^", " :3c", "~", " owo", " uwu"]

# What counts as a meow when somebody writes it (whole words only)
MEOW_WORD_RE = re.compile(
    r"m+e+o*w+o*|m+i+a+o+w*|m+i+a+u+|m+a+w+p*|m+a+o+w+|m+r+o+w+r*o*|m+r+o*p+|m+r{3,}p*|m+y+a+w+|"
    r"m+e+p+|m+e+o+w+m+e+o+w+|p+u+r{2,}|n+y+a+w+|"
    r"м+я+[ув]+|м+у+р+|м+р{2,}|мяу+м*|мур+м*"
)
MEOW_MAX_WORDS = 10
MEOW_USER_COOLDOWN = 1      # seconds between two meows for the same person
MEOW_CHANNEL_COOLDOWN = 1   # seconds between two meows in the same channel
meow_user_last: dict[int, float] = {}
meow_channel_last: dict[int, float] = {}

def random_meow() -> str:
    """A fresh meow every time: random sounds, stretched letters, different endings."""
    parts = []
    for _ in range(random.choices([1, 2, 3], [6, 3, 1])[0]):
        sound = random.choice(MEOW_SOUNDS)
        i = random.randrange(len(sound))
        sound = sound[:i] + sound[i] * random.randint(1, 4) + sound[i + 1:]
        parts.append(sound)
    text = " ".join(parts)
    style = random.choices(["cap", "lower", "upper"], [6, 3, 1])[0]
    text = text.capitalize() if style == "cap" else text.upper() if style == "upper" else text
    return text + random.choice(MEOW_ENDINGS)

def looks_like_meow(text: str) -> bool:
    cleaned = DISCORD_TAG_RE.sub(" ", URL_RE.sub(" ", text.lower()))
    words = re.findall(r"[a-z\u0430-\u044f\u0451]+", cleaned)
    if not words or len(words) > MEOW_MAX_WORDS: return False
    return any(MEOW_WORD_RE.fullmatch(word) for word in words)

async def send_meow(message: discord.Message):
    now = time.time()
    if now - meow_user_last.get(message.author.id, 0) < MEOW_USER_COOLDOWN: return
    if now - meow_channel_last.get(message.channel.id, 0) < MEOW_CHANNEL_COOLDOWN: return
    meow_user_last[message.author.id] = now
    meow_channel_last[message.channel.id] = now
    no_pings = discord.AllowedMentions.none()
    try:
        await message.reply(random_meow(), mention_author=False, allowed_mentions=no_pings)
    except discord.HTTPException:
        try: await message.channel.send(random_meow(), allowed_mentions=no_pings)   # the message was deleted meanwhile
        except discord.HTTPException: pass

async def is_reply_to_bot(message: discord.Message) -> bool:
    reference = message.reference
    if reference is None or reference.message_id is None: return False
    original = reference.resolved
    if not isinstance(original, discord.Message):
        try: original = await message.channel.fetch_message(reference.message_id)
        except (discord.NotFound, discord.Forbidden, discord.HTTPException): return False
    return original.author.id == client.user.id

async def cat_reactions(message: discord.Message):
    # 1) Somebody replied to the bot or pinged it: meow
    if await is_reply_to_bot(message) or client.user in message.mentions:
        await send_meow(message)
    # 2) Somebody meows: meow back
    elif message.channel.id != ART_CHANNEL_ID and looks_like_meow(message.content):
        await send_meow(message)


# ======================================================================
#  Applications (staff and other roles)
# ======================================================================
APPLICATIONS_CHANNEL_ID = int(os.getenv("APPLICATIONS_CHANNEL_ID", "1567561731063029881"))
# Where finished applications are sent for the staff (0 = the mod-log channel)
APPLICATIONS_LOG_CHANNEL_ID = int(os.getenv("APPLICATIONS_LOG_CHANNEL_ID", "0"))
APPLICATION_COOLDOWN = 7 * 24 * 3600     # the same person can send the same application once a week
APPLICATION_MIN_ANSWER = 20              # minimum characters per answer
APPLICATION_MAX_ANSWER = 900             # maximum characters per answer

# Every application: a name and up to 5 questions as (title up to 45 characters, hint up to 100 characters).
# TODO: the questions below are only placeholders, replace them with the real ones.
APPLICATIONS = {
    "gamenight_hoster": {
        "name": "Gamenight Hoster",
        "questions": [
            ("Do you know how to communicate?", "Your expirience with people."),
            ("Which games can you host?", "Name the games and how you would run them."),
            ("How active can you host gamenights?", "Days, hours and ur time zone."),
        ],
    },
    "moderator": {
        "name": "Moderator",
        "questions": [
            ("Why do you want to be a Mod here?", "What makes you want to help our specific community?"),
            ("Do you know our Rules at least 50%?", "We might test you in voice!"),
            ("How do you handle a heated argument?", "Two members are fighting in chat. Your actions?"),
            ("What if your friend breaks the rules?", "How do you stay fair and unbiased?"),
            ("Do you have prior mod experience?", "Tell us about servers or mod bots you have used."),
        ],
    },
    "minecraft_moderator": {
        "name": "Minecraft Moderator",
        "questions": [
            ("Why do you want this role?", "Tell us in detail why you want to moderate our Minecraft server."),
            ("Minecraft moderation experience?", "Servers, plugins and tools you know."),
            ("How active can you be?", "Days, hours and time zone."),
            ("What if someone steal smt from you?", "What are you gonna do?"),
            ("What if you saw NSFW/18+ actions?", "What are you gonna do?"),
        ],
    },
}
APPLICATION_CHOICES = [app_commands.Choice(name=data["name"], value=key) for key, data in APPLICATIONS.items()]

def enabled_applications() -> list[str]:
    """The applications that are shown in the applications message right now."""
    raw = db.get_setting("apps_enabled", ",".join(APPLICATIONS))
    return [key for key in raw.split(",") if key in APPLICATIONS]

def application_cooldown_left(guild_id: int, user_id: int, key: str, now: float) -> int:
    last = db.get_flag(guild_id, user_id, f"app_{key}_last")
    return max(0, int(APPLICATION_COOLDOWN - (now - last)))

def get_applications_log_channel(guild: discord.Guild):
    if APPLICATIONS_LOG_CHANNEL_ID:
        channel = guild.get_channel(APPLICATIONS_LOG_CHANNEL_ID)
        if channel is not None: return channel
    return get_mod_log_channel(guild)

def build_applications_embed() -> discord.Embed:
    return discord.Embed(
        title="APPLICATIONS ON STAFF/OTHER ROLES",
        description=(
            "There you can make an application for role on our server!\n"
            "Please pick that you really will able to do and fits your mood, do not pick just to be the cool guy.\n"
            "Then you click on this button, you can pick avaible (For now) applications!\n\n"
            "**Choose an aplication!**"
        ),
        colour=CREAM,
    )

class ApplicationModal(discord.ui.Modal):
    def __init__(self, key: str):
        data = APPLICATIONS[key]
        super().__init__(title=f"Application: {data['name']}"[:45])
        self.key = key
        self.fields: list[tuple[str, discord.ui.TextInput]] = []
        for title, hint in data["questions"][:5]:
            field = discord.ui.TextInput(
                label=title[:45], placeholder=hint[:100], style=discord.TextStyle.paragraph,
                required=True, min_length=APPLICATION_MIN_ANSWER, max_length=APPLICATION_MAX_ANSWER,
            )
            self.add_item(field)
            self.fields.append((title, field))

    async def on_submit(self, interaction: discord.Interaction):
        guild = interaction.guild
        member = interaction.user
        data = APPLICATIONS[self.key]
        now = time.time()

        if self.key not in enabled_applications():
            await interaction.response.send_message("This application isn't open anymore, sorry!", ephemeral=True)
            return
        if application_cooldown_left(guild.id, member.id, self.key, now) > 0:
            await interaction.response.send_message("You already sent this application recently. Please wait before sending it again.", ephemeral=True)
            return
        channel = get_applications_log_channel(guild)
        if channel is None:
            await interaction.response.send_message("I can't find where to send your application. Please tell a mod.", ephemeral=True)
            return

        embed = discord.Embed(
            title=f"New application: {data['name']}",
            description=f"From {member.mention} ({member})",
            colour=PINK,
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        for title, field in self.fields:
            embed.add_field(name=title[:256], value=field.value[:1024], inline=False)
        embed.set_footer(text=f"User ID: {member.id}")
        try:
            await channel.send(embed=embed)
        except (discord.Forbidden, discord.HTTPException):
            await interaction.response.send_message("I couldn't send your application. Please tell a mod.", ephemeral=True)
            return

        db.set_flag(guild.id, member.id, f"app_{self.key}_last", now)
        await interaction.response.send_message(
            f"Your application for **{data['name']}** was sent! The staff will look at it, thank you :3", ephemeral=True)

class ApplicationSelect(discord.ui.Select):
    def __init__(self):
        options = [discord.SelectOption(label=APPLICATIONS[key]["name"], value=key) for key in enabled_applications()]
        super().__init__(placeholder="Choose an application!", options=options, min_values=1, max_values=1)

    async def callback(self, interaction: discord.Interaction):
        key = self.values[0]
        if key not in enabled_applications():
            await interaction.response.send_message("This application isn't open anymore, sorry!", ephemeral=True)
            return
        left = application_cooldown_left(interaction.guild.id, interaction.user.id, key, time.time())
        if left > 0:
            await interaction.response.send_message(
                f"You already sent this application. You can send it again in {left // 86400 + 1} day(s).", ephemeral=True)
            return
        await interaction.response.send_modal(ApplicationModal(key))

class ApplicationsView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Apply!", style=discord.ButtonStyle.primary, custom_id="applications_open_button")
    async def open_list(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not enabled_applications():
            await interaction.response.send_message("There are no open applications right now. Come back later!", ephemeral=True)
            return
        view = discord.ui.View(timeout=300)
        view.add_item(ApplicationSelect())
        await interaction.response.send_message("Pick the application you want to fill in:", view=view, ephemeral=True)

@client.tree.command(name="setup_applications", description="Post the applications message in the applications channel (admins only)")
@app_commands.default_permissions(administrator=True)
@app_commands.guild_only()
async def setup_applications(interaction: discord.Interaction):
    if not is_server_admin(interaction):
        await interaction.response.send_message("Only the server creator or admins can do this.", ephemeral=True)
        return
    channel = interaction.guild.get_channel(APPLICATIONS_CHANNEL_ID)
    if channel is None:
        await interaction.response.send_message("I can't find the applications channel.", ephemeral=True)
        return
    try:
        await channel.send(embed=build_applications_embed(), view=ApplicationsView())
    except (discord.Forbidden, discord.HTTPException):
        await interaction.response.send_message("I can't post in that channel.", ephemeral=True)
        return
    await interaction.response.send_message(f"Applications message posted in {channel.mention}.", ephemeral=True)

@client.tree.command(name="add", description="Show an application in the applications message (admins only)")
@app_commands.describe(application="Which application to show")
@app_commands.choices(application=APPLICATION_CHOICES)
@app_commands.default_permissions(administrator=True)
@app_commands.guild_only()
async def add_application(interaction: discord.Interaction, application: str):
    if not is_server_admin(interaction):
        await interaction.response.send_message("Only the server creator or admins can do this.", ephemeral=True)
        return
    enabled = enabled_applications()
    name = APPLICATIONS[application]["name"]
    if application in enabled:
        await interaction.response.send_message(f"**{name}** is already shown.", ephemeral=True)
        return
    enabled.append(application)
    db.set_setting("apps_enabled", ",".join(enabled))
    await interaction.response.send_message(f"**{name}** is now shown in the applications message.", ephemeral=True)

@client.tree.command(name="remove", description="Hide an application from the applications message (admins only)")
@app_commands.describe(application="Which application to hide")
@app_commands.choices(application=APPLICATION_CHOICES)
@app_commands.default_permissions(administrator=True)
@app_commands.guild_only()
async def remove_application(interaction: discord.Interaction, application: str):
    if not is_server_admin(interaction):
        await interaction.response.send_message("Only the server creator or admins can do this.", ephemeral=True)
        return
    enabled = enabled_applications()
    name = APPLICATIONS[application]["name"]
    if application not in enabled:
        await interaction.response.send_message(f"**{name}** is already hidden.", ephemeral=True)
        return
    enabled.remove(application)
    db.set_setting("apps_enabled", ",".join(enabled))
    await interaction.response.send_message(f"**{name}** is now hidden from the applications message.", ephemeral=True)


async def tds_notify(guild: discord.Guild, title: str, description: str) -> bool:
    """Sends a TDS request to the moderators. False if there is nowhere to send it."""
    channel = get_mod_log_channel(guild)
    if channel is None: return False
    try: await channel.send(embed=discord.Embed(title=title, description=description, colour=PINK))
    except (discord.Forbidden, discord.HTTPException): return False
    return True

items.setup(client, db, find_emoji)
reactroles.setup(client, db)
serverlogs.setup(client, GUILD_ID)
tds.setup(client, db, give_xp, find_emoji, tds_notify)

if not TOKEN:
    raise SystemExit("DISCORD_TOKEN environment variable is not set")

client.run(TOKEN)
