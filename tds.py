"""Niko's Slime Defense (NSD): a vertical tower defense minigame.

main.py connects it with tds.setup(...), tds.HubView() and tds.on_ready(guild).
"""
import asyncio
import datetime
import json
import math
import random
import re
import time

import discord
from discord import app_commands

# ----------------------------------------------------------------------
#  Settings
# ----------------------------------------------------------------------
HUB_CHANNEL_ID = 1578199981511151696
MATCH_CATEGORY_ID = 1575154632173297825
LOG_CHANNEL_ID = 1578202884430897187

COLS = 7                           # columns 1-7
ROW_LETTERS = "ABCDEFGHIJKLMNOP"   # grass rows, A is next to the base
# Every map has dirt rows on top (slimes walk there and appear in the top one, no towers) and grass rows below.
# reward = multiplier for the pancakes and XP you get after a match.
# Maps with a "layout" are drawn cell by cell (grass rows from the top; the Snow Map also lists its dirt rows).
# g grass  a sand  w water  t leaves  l lava  k stone  G glowstone  m mud  n netherrack  i ice  s snow
# tier = how hard the map is (it decides which Endless rewards count). pace < 1 = slimes walk faster everywhere.
MAPS = {
    "easy":   {"name": "Easy Map",   "dirt": 2, "grass": 9, "reward": 0.75, "tier": "easy"},
    "forest": {"name": "Forest",     "dirt": 2, "grass": 8, "reward": 0.75, "tier": "easy",
               "layout": ["ggggggg", "gttggtg", "gttgggg", "ggggggg", "gggttgg", "ggggttg", "gtggggg", "ggggggg"]},
    "medium": {"name": "Medium Map", "dirt": 2, "grass": 7, "reward": 1.0, "tier": "medium"},
    "desert": {"name": "Desert",     "dirt": 2, "grass": 7, "reward": 1.0, "tier": "medium",
               "layout": ["aaaaaaa", "aakaaka", "aaaaaaa", "akaaaaa", "aaaaaka", "aaaaaaa", "aaaaaaa"]},
    "river":  {"name": "River",      "dirt": 2, "grass": 7, "reward": 1.0, "tier": "medium",
               "layout": ["ggggggg", "ggggggg", "wwwawww", "wwwawww", "ggggggg", "ggggggg", "ggggggg"]},
    "hard":   {"name": "Hard Map",   "dirt": 2, "grass": 5, "reward": 1.5, "tier": "hard"},
    "swamp":  {"name": "Swamp",      "dirt": 2, "grass": 6, "reward": 1.5, "tier": "hard",
               "layout": ["gmmgmmg", "mttmmtm", "mmgggmm", "gmmttmg", "mmmmmmm", "ggmmmgg"]},
    "nether": {"name": "Nether",     "dirt": 2, "grass": 5, "reward": 1.5, "tier": "hard", "pace": 0.95,
               "layout": ["nnlnlnn", "nlnnnln", "nnnlnnn", "lnnnnnl", "nnlnlnn"]},
    "cave":   {"name": "Cave",       "dirt": 2, "grass": 5, "reward": 1.5, "tier": "hard", "dark": True,
               "layout": ["gggkggg", "gkgggGg", "ggggggg", "gGgkggg", "ggggggg"]},
    "volcano": {"name": "Volcano",   "dirt": 2, "grass": 5, "reward": 1.5, "tier": "hard", "pace": 0.95,
                "layout": ["nnknlkn", "nlnnnln", "knnlnnk", "nnlnnln", "nnnknnn"]},
    "mesa":   {"name": "Mesa",      "dirt": 2, "grass": 6, "reward": 1.5, "tier": "hard",
               "layout": ["aaaaaaa", "nknnnkn", "aaakaaa", "nnnnnnn", "akaaaka", "nnnnnnn"]},
    # event map: i = ice (slimes are faster, no building), s = snow (you can build there). Top row first.
    "snow":   {"name": "Snow Map",   "dirt": 5, "grass": 4, "reward": 1.0, "event": True, "tier": "easy",
               "layout": ["iiiiiii", "iiiiiii", "iiiiiii", "iiisiii", "iisssii",
                          "iisssii", "isssssi", "sssssss", "sssssss"]},
}
LAVA_DPS = 40                      # lava hurts slimes and towers standing on it
MUD_SPEED = 0.65                   # on mud everyone is 35% slower
WATER_SPEED = 0.8                  # a river makes slimes 20% slower
GLOW_RANGE = 2                     # glowstone lights 5x5
VOTE_TIME = 60                     # seconds to pick a map
MAX_SKIPS = 5                      # how many times you can ask for new maps
DEFAULT_MAP = "medium"
DIRT_LABEL = "-"

# Endless Leaderboard: only matches on this map count (None = every map counts)
LEADERBOARD_TIER = "hard"                # only Endless matches on maps of this tier count
# the weekly winner gets the reward tower of that week, the list repeats
REWARD_ROTATION = ["tree", "template"]     # week 2026-W49 = tree, then they take turns
ROTATION_START = (2026, 49)
AUTO_DELAY = 5                     # seconds before the next wave when Auto-start is on
RADAR_RANGE = 4                    # the Radar lights 9x9 (4 cells each side)
GOLDEN_CHANCE = 0.03               # chance that a Classic Slime spawns as a Golden Slime

# ---- Christmas event (mode "christmas" always uses the Snow Map) ----
CHRISTMAS_ENABLED = True           # set to False to hide the event from the start menu
GIFT_CELLS = [(1, 0), (2, 0), (4, 0), (5, 0), (3, 1)]    # (column, row), columns start at 0: 2A 3A 5A 6A 4B
TREE_CELL = (3, 0)                 # decoration (4A): slimes just walk through it
GIFT_COUNT = len(GIFT_CELLS)
ICE_SPEED = 0.8                    # on ice a slime needs 20% less time per row (25% faster)
SNOW_FREEZE = 0.5                  # the Ice Cannon freezes half as long in the Christmas mode
CHRISTMAS_WIN = (1500, 3000)       # pancakes, XP for saving every gift (and the Golden Gift tower)
CHRISTMAS_MUPS = {1: 800, 2: 500, 3: 250, 4: 100, 5: 50}   # mups when you lost that many gifts
REPEAT_SCALE = 0.5                 # every next clear of the event pays half
EVENT_ONLY = ("bow", "frozed", "gift2")   # these slimes only come in the Christmas event and in Endless

TICK = 0.5                         # seconds per game step
RENDER_EVERY = 2.5                 # seconds between game-screen edits to reduce Discord HTTP 429s
SPEEDS = (1, 2)                    # picked before a match; balance is the same on every speed
DEFAULT_SPEED = 2
IDLE_LIMIT = 30 * 60               # paused / waiting this long = the match ends
CLOSE_AFTER = 10 * 60              # finished match channels delete themselves

START_BURGERS = 450

TOWERS = {
    "cannon":    {"name": "Cannon", "emoji": "CANNON", "fallback": "💣", "damage": 5, "cooldown": 1.0,
                  "hp": 20, "cost": 150, "price": 0, "freeze": 0.0},
    "cardboard": {"name": "Cardboard Box", "emoji": "Cardboardbox", "fallback": "📦", "damage": 0, "cooldown": 0.0,
                  "hp": 100, "cost": 200, "price": 300, "freeze": 0.0, "blocks": True},
    "double":    {"name": "Double Cannon", "emoji": "DoubleCannon", "fallback": "🔫", "damage": 9, "cooldown": 2.5,
                  "shots": 2, "hp": 45, "cost": 450, "price": 500, "freeze": 0.0},
    "ice":       {"name": "Ice Cannon", "emoji": "ice_cannon", "fallback": "❄️", "damage": 1, "cooldown": 6.0,
                  "hp": 20, "cost": 150, "price": 500, "freeze": 3.0},
    "festive":   {"name": "Festive Box", "emoji": "Festive_Box", "fallback": "🎁", "damage": 0, "cooldown": 0.0,
                  "hp": 50, "cost": 400, "price": 600, "freeze": 0.0, "blocks": True,
                  "explode": {"damage": 40, "push": 1}},
    "syrup":     {"name": "Syrup Trap", "emoji": "syrup_trap", "fallback": "🍯", "damage": 0, "cooldown": 0.0,
                  "hp": 1, "cost": 500, "price": 925, "freeze": 0.0,
                  "trap": {"kill_hp": 500, "boss_damage": 300}},
    "triple":    {"name": "Triple Cannon", "emoji": "Triple_cannon", "fallback": "🟠", "damage": 10, "cooldown": 4.0,
                  "shots": 3, "pierce": 3, "hp": 30, "cost": 800, "price": 1200, "freeze": 0.0},
    "splinker":  {"name": "Splinker", "emoji": "Splinker", "fallback": "💦", "damage": 1, "cooldown": 1.0,
                  "hp": 10, "cost": 150, "price": 500, "freeze": 0.0, "water": {"up": 1, "down": 1, "slow": 2}},
    "radar":     {"name": "Radar", "emoji": "radar", "fallback": "📡", "damage": 20, "cooldown": 10.0,
                  "hp": 450, "cost": 2500, "price": 800, "freeze": 0.0, "max": 1, "radar": True},
    # Endless rewards (not sold): given for clearing the "milestone" wave
    "master":    {"name": "Master Splinker", "emoji": "MasterSplinker", "fallback": "🌊", "damage": 4, "cooldown": 1.0,
                  "hp": 20, "cost": 750, "price": 0, "freeze": 0.0, "reward": True, "milestone": 20,
                  "water": {"up": 1, "down": 1, "slow": 3}},
    "king":      {"name": "King Cannon", "emoji": "King_cannon", "fallback": "👑", "damage": 300, "cooldown": 6.0,
                  "hp": 120, "cost": 1200, "price": 0, "freeze": 0.0, "reward": True, "milestone": 40},
    # weekly reward (not sold): the Endless Leaderboard winner gets it
    "tree":      {"name": "Christmas Tree", "emoji": "Christmas_Tree", "fallback": "🎄", "damage": 0, "cooldown": 0.0,
                  "hp": 60, "cost": 550, "price": 0, "freeze": 0.0, "reward": True, "max": 1,
                  "gift": {"every": 6.0, "burgers": 35},
                  "star": {"every": 20.0, "max_hp": 1000, "share": 0.35, "count": 3}},
    "template":  {"name": "Template", "emoji": "pancake", "fallback": "🥞", "damage": 5, "cooldown": 2.0,
                  "hp": 30, "cost": 300, "price": 0, "freeze": 0.0, "reward": True},       # placeholder for next week's reward
    # made by the Christmas Tree, never in a bag or a shop
    "star":      {"name": "Star", "emoji": "Star_block", "fallback": "⭐", "damage": 0, "cooldown": 0.0,
                  "hp": 1, "cost": 0, "price": 0, "freeze": 0.0, "hidden": True, "blocks": True},
    # Christmas event reward (not sold): save every gift to get it
    "goldgift":  {"name": "Golden Gift", "emoji": "Golden_Gift", "fallback": "🎁", "damage": 0, "cooldown": 0.0,
                  "hp": 25, "cost": 1400, "price": 0, "freeze": 0.0, "reward": True, "event": True,
                  "gold": {"haste": 0.5, "per_kills": 10, "bonus": 0.02, "max_bonus": 0.20}},
}

# speed = seconds needed to move one row; every new slime type gets its own values
SLIMES = {
    "classic": {"name": "Classic Slime", "emoji": "classic_slime", "fallback": "🟩", "hp": 20, "speed": 2.5,
                "damage": 3, "attack_every": 1.0, "base_damage": 3, "reward": 25, "freeze_immune": False},
    "big": {"name": "Big Slime", "emoji": "Big_slime", "fallback": "🟢", "hp": 70, "speed": 3.5,
            "damage": 8, "attack_every": 1.0, "base_damage": 8, "reward": 60, "freeze_immune": False},
    "enchanted": {"name": "Enchanted Slime", "emoji": "Enchanted_Slime", "fallback": "🔷", "hp": 35, "speed": 1.8,
                  "damage": 5, "attack_every": 1.0, "base_damage": 5, "reward": 45, "freeze_immune": True},
    "mega": {"name": "Mega Cube", "emoji": "mega_cube", "fallback": "🟪", "hp": 600, "speed": 4.0,
             "damage": 20, "attack_every": 1.0, "base_damage": 20, "reward": 300, "freeze_immune": False},
    "golden": {"name": "Golden Slime", "emoji": "Gold_slime", "fallback": "🟨", "hp": 60, "speed": 1.5,
               "damage": 3, "attack_every": 1.0, "base_damage": 3, "reward": 250, "freeze_immune": False},
    "toughice": {"name": "Tough Ice Slime", "emoji": "ToughIce_slime", "fallback": "🧊", "hp": 30, "speed": 2.5,
                 "damage": 5, "attack_every": 1.0, "base_damage": 5, "reward": 30, "freeze_immune": True, "max_hit": 6,
                 "split": ("ice", 2)},
    "necro": {"name": "Necromancer Slime", "emoji": "Necro_slime", "fallback": "💀", "hp": 220, "speed": 3.0,
              "damage": 5, "attack_every": 1.0, "base_damage": 5, "reward": 80, "freeze_immune": False, "summons": True},
    "copier": {"name": "Copier Slime", "emoji": "copier_sime", "fallback": "🪞", "hp": 115, "speed": 3.5,
               "damage": 6, "attack_every": 1.0, "base_damage": 6, "reward": 120, "freeze_immune": False, "copies": True},
    "ice": {"name": "Ice Slime", "emoji": "ice_slime", "fallback": "🔹", "hp": 18, "speed": 1.6,
            "damage": 3, "attack_every": 1.0, "base_damage": 3, "reward": 15, "freeze_immune": True, "max_hit": 4},
    "glumpy": {"name": "Glumpy Slime", "emoji": "Glumpy_Slime", "fallback": "🟩", "hp": 300, "speed": 3.5,
               "damage": 10, "attack_every": 1.0, "base_damage": 10, "reward": 150, "freeze_immune": False},
    "nsmall": {"name": "Small Nighter Slime", "emoji": "nighter_small", "fallback": "⚫", "hp": 60, "speed": 2.0,
               "damage": 3, "attack_every": 1.0, "base_damage": 3, "reward": 35, "freeze_immune": False, "dark": 3},
    "nbig": {"name": "Nighter Slime", "emoji": "nighter_slime", "fallback": "⬛", "hp": 150, "speed": 3.0,
             "damage": 6, "attack_every": 1.0, "base_damage": 6, "reward": 70, "freeze_immune": False, "dark": 6},
    "gift2": {"name": "Gift Slime", "emoji": "Gift2_slime", "fallback": "🎁", "hp": 200, "speed": 4.5,
              "damage": 8, "attack_every": 1.0, "base_damage": 8, "reward": 80, "freeze_immune": False, "bows": True},
    "bow": {"name": "Bow Slime", "emoji": "bow_slime", "fallback": "🎀", "hp": 10, "speed": 2.0,
            "damage": 1, "attack_every": 1.0, "base_damage": 1, "reward": 5, "freeze_immune": False},
    "frozed": {"name": "Frozed Slime", "emoji": "frozed_slime", "fallback": "💎", "hp": 550, "speed": 6.0,
               "damage": 12, "attack_every": 1.0, "base_damage": 12, "reward": 120, "freeze_immune": True,
               "split": ("toughice", 2)},
}
BOSS_KINDS = ("mega", "glumpy")
# new enemies: kind -> (biggest share of a wave, most per wave)
SPECIAL_LIMITS = {"toughice": (0.15, 5), "necro": (0.08, 2), "copier": (0.10, 2),
                  "ice": (0.18, 8), "nsmall": (0.10, 5), "nbig": (0.06, 3),
                  "bow": (0.30, 14), "gift2": (0.07, 3), "frozed": (0.05, 2)}
SHIELD_EVERY = 5.0                 # Copier: one shield cycle in seconds ...
SHIELD_TIME = 2.0                  # ... the last part of it the shield is up and reflects shots
COPIER_CLONES = 2                  # copies of the slime ahead that appear when a Copier dies
MEDIUM_BOSS_HP = 350
BOSS_FREEZE = 0.5                  # freezing lasts half as long on the Mega Cube
BOSS_CHILDREN = 3                  # Big Slimes that come out of a dying Mega Cube (not on Medium)
ENDLESS_BOSS_EVERY = 10
ENDLESS_BOSS_GROWTH = 0.5          # every next Endless boss has +50% of the first one's HP

# big / enchanted / ...: first wave they appear in (None = never).  growth: extra slime HP per wave after grow_after
# bosses: wave -> boss kind(s).  night: Night event (every N waves, chance).  size/gap: see Engine.wave_size/spawn_gap
CHRISTMAS_WAVES = [
    {"bow": 12},
    {"bow": 14, "ice": 3},
    {"bow": 16, "ice": 4, "nsmall": 3},
    {"bow": 18, "big": 3, "toughice": 3},
    {"glumpy": 1, "bow": 16, "big": 3, "nsmall": 2, "gift2": 2},
    {"bow": 20, "enchanted": 4, "nsmall": 4, "big": 3, "toughice": 3},
    {"bow": 20, "big": 4, "toughice": 2, "nbig": 2, "gift2": 1, "frozed": 1},
    {"bow": 22, "enchanted": 4, "nsmall": 4, "nbig": 2, "gift2": 3, "frozed": 1},
    {"bow": 24, "big": 5, "toughice": 4, "nbig": 3, "gift2": 3, "frozed": 2},
    {"mega": 1, "bow": 24, "big": 5, "enchanted": 5, "nsmall": 4, "nbig": 4, "gift2": 4, "frozed": 2},
]

MODES = {
    "easy":     {"name": "Easy", "waves": 10, "big": None, "enchanted": None, "toughice": None, "necro": None, "copier": None,
                 "growth": 0.0, "grow_after": 0, "bosses": {},
                 "win_pancakes": 100, "win_xp": 100, "per_wave": 5},
    "medium":   {"name": "Medium", "waves": 15, "big": 5, "enchanted": 9, "toughice": None, "necro": 12, "copier": None,
                 "ice": 8, "nsmall": 11, "bosses": {15: "mega"},
                 "growth": 0.02, "grow_after": 8,
                 "win_pancakes": 250, "win_xp": 250, "per_wave": 8},
    "hard":     {"name": "Hard", "waves": 20, "big": 4, "enchanted": 7, "toughice": 9, "necro": 12, "copier": 16, "copier_max": 1,
                 "ice": 6, "nsmall": 8, "nbig": 13, "bosses": {10: "glumpy", 20: "mega"},
                 "night": {"chance": 0.5, "first": 2},
                 "growth": 0.04, "grow_after": 8,
                 "win_pancakes": 500, "win_xp": 500, "per_wave": 12},
    "insanity": {"name": "Insanity", "waves": 25, "big": 2, "enchanted": 3, "toughice": 4, "necro": 6, "copier": 9, "copier_max": 3,
                 "ice": 2, "nsmall": 5, "nbig": 8,
                 "limits": {"toughice": (0.20, 10), "necro": (0.12, 4), "ice": (0.25, 14), "nsmall": (0.15, 8), "nbig": (0.10, 5)},
                 "share_mult": 1.4, "size": (8, 2.0, 60), "gap": (0.7, 2.0, 0.07),
                 "growth": 0.06, "grow_after": 5, "boss_mult": 1.5, "start_burgers": 800,
                 "bosses": {5: "glumpy", 10: "mega", 15: "glumpy", 20: "mega", 25: ["mega", "glumpy"]},
                 "night": {"chance": 0.5, "first": 2},
                 "win_pancakes": 733, "win_xp": 800, "per_wave": 15},      # 733 x1.5 (Hard Map) = 1100
    "endless":  {"name": "Endless", "waves": None, "big": 6, "enchanted": 10, "toughice": 12, "necro": 15, "copier": 18,
                 "ice": 5, "bow": 6, "nsmall": 11, "nbig": 16, "gift2": 21, "frozed": 26,
                 "night": {"every": 30},
                 "growth": 0.05, "grow_after": 10,
                 "win_pancakes": 0, "win_xp": 0, "per_wave": 8},
    "christmas": {"name": "Christmas", "waves": 10, "fixed": CHRISTMAS_WAVES, "event": True,
                  "start_burgers": 1800, "size": (2, 1, 30), "gap": (0.7, 1.4, 0.07),
                  "growth": 0.03, "grow_after": 5,
                  "win_pancakes": 0, "win_xp": 0, "per_wave": 0},
}
XP_PER_WAVE = 30

REMOVE_TOOL = "remove_tool"        # stored next to the owned towers
REMOVE_TOOL_PRICE = 100
BAIT_TOOL = "golden_bait"          # stored next to the owned towers, once per match
BAIT_PRICE = 50
REMOVE_REFUND = 0.5                # share of the place cost you get back

UPGRADES = {
    # key: (title, icon, base value, step, base price) - no max level, each level costs more
    "hp":    ("Start Base Health", "💗", 25, 5, 80),
    "wave":  ("Burgers Per Wave", "🍔", 50, 25, 40),
    "limit": ("Tower Limit", "🔒", 10, 1, 100),
    "bag":   ("Tower Bag Limit", "🔒", 3, 1, 160),
}

# exchange: key -> (label, pancake price, mups, vups). Robux are paid out by hand by Maple.
EXCHANGE = {
    "mups":  ("150 Mups", 100, 150, 0),
    "vups":  ("15 Vups", 100, 0, 15),
    "robux": ("5 Robux (MAPLE PAYS YOU)", 10000, 0, 0),
}

COLOUR = 0xF2B866

# news block under the hub message: change both when something new is released
UPDATE_TIME = 1796553084           # unix time, Discord shows it as "2 days ago"
UPDATE_NOTES = [
    "Radar rework: 2500 burgers, hits every enemy and slows their next step. Lights a 9x9 area at night",
    "Night rework: only cells around your towers are visible in the dark",
    "Night waves: Endless every 30 waves, Hard and Insanity about half of the waves",
    "Weekly Endless reward is given on Monday and the winner gets a DM",
    "Christmas: slimes no longer use the two side columns",
    "You can build on water, Master Splinker water is 3x3, Copier shield blocks water",
    "New button: Auto-start waves",
    "Co-op mode: Duo and Trio party lobbies, team chat threads, separate player wallets and team records",
    "New Hard map: Mesa",
    "Game speed is now x1 or x2, and the start button says Create A match",
    "Map vote: after you confirm a match you pick one of 3 random maps (Skip up to 5 times, 60 seconds)",
    "8 new maps: Forest, Desert, River, Swamp, Nether, Cave, Volcano, Mesa",
    "New blocks: Stone (blocks shots), Lava (40 damage per second), Leaves (hide slimes), Glowstone (light), Mud (35% slower), River water (20% slower)",
    "Christmas Tree: only 1 on the field, turns up to 3 enemies into Stars every 20s, Stars have 35% of the enemy's HP",
]

_client = None
_db = None
_give_xp = None
_find_emoji = None
_mod_log = None
GAMES: dict[tuple[int, int], "Game"] = {}
STARTING: set[tuple[int, int]] = set()
LOBBIES: dict[tuple[int, int], "Lobby"] = {}
LOBBY_BY_PLAYER: dict[tuple[int, int], "Lobby"] = {}


def setup(client, db, give_xp, find_emoji, mod_log):
    global _client, _db, _give_xp, _find_emoji, _mod_log
    _client, _db, _give_xp, _find_emoji, _mod_log = client, db, give_xp, find_emoji, mod_log
    if hasattr(client, "tree"):
        register_commands(client)
    c = db.conn
    c.execute("CREATE TABLE IF NOT EXISTS tds_players (guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, "
              "pancakes INTEGER NOT NULL DEFAULT 0, hp INTEGER NOT NULL DEFAULT 1, wave INTEGER NOT NULL DEFAULT 1, "
              "lim INTEGER NOT NULL DEFAULT 1, bag INTEGER NOT NULL DEFAULT 1, PRIMARY KEY (guild_id, user_id))")
    c.execute("CREATE TABLE IF NOT EXISTS tds_towers (guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, "
              "tower TEXT NOT NULL, PRIMARY KEY (guild_id, user_id, tower))")
    c.execute("CREATE TABLE IF NOT EXISTS tds_channels (channel_id INTEGER PRIMARY KEY)")
    c.execute("CREATE TABLE IF NOT EXISTS tds_history (message_id INTEGER NOT NULL, page INTEGER NOT NULL, "
              "wave INTEGER NOT NULL, text TEXT NOT NULL, PRIMARY KEY (message_id, page))")
    c.execute("CREATE TABLE IF NOT EXISTS tds_checkpoint (guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, "
              "data TEXT NOT NULL, at INTEGER NOT NULL, PRIMARY KEY (guild_id, user_id))")
    c.execute("CREATE TABLE IF NOT EXISTS tds_endless (guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, "
              "scope TEXT NOT NULL, best INTEGER NOT NULL, at INTEGER NOT NULL, "
              "PRIMARY KEY (guild_id, user_id, scope))")
    c.execute("CREATE TABLE IF NOT EXISTS tds_coop_endless (guild_id INTEGER NOT NULL, party_size INTEGER NOT NULL, "
              "team_key TEXT NOT NULL, members TEXT NOT NULL, scope TEXT NOT NULL, best INTEGER NOT NULL, at INTEGER NOT NULL, "
              "PRIMARY KEY (guild_id, party_size, team_key, scope))")
    c.execute("CREATE TABLE IF NOT EXISTS tds_coop_checkpoint (guild_id INTEGER NOT NULL, team_key TEXT NOT NULL, "
              "data TEXT NOT NULL, at INTEGER NOT NULL, PRIMARY KEY (guild_id, team_key))")
    c.execute("CREATE TABLE IF NOT EXISTS tds_flags (guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, "
              "flag TEXT NOT NULL, PRIMARY KEY (guild_id, user_id, flag))")
    c.commit()


# ----------------------------------------------------------------------
#  Player data
# ----------------------------------------------------------------------
_COLUMN = {"hp": "hp", "wave": "wave", "limit": "lim", "bag": "bag"}


def player(gid, uid) -> dict:
    _db.conn.execute("INSERT OR IGNORE INTO tds_players (guild_id, user_id) VALUES (?, ?)", (gid, uid))
    _db.conn.commit()
    row = _db.conn.execute("SELECT pancakes, hp, wave, lim, bag FROM tds_players WHERE guild_id=? AND user_id=?",
                           (gid, uid)).fetchone()
    return dict(zip(("pancakes", "hp", "wave", "limit", "bag"), row))


def owned_towers(gid, uid) -> list[str]:
    rows = _db.conn.execute("SELECT tower FROM tds_towers WHERE guild_id=? AND user_id=?", (gid, uid)).fetchall()
    have = {r[0] for r in rows} | {"cannon"}
    return [k for k in TOWERS if k in have]


def has_remove_tool(gid, uid) -> bool:
    return _db.conn.execute("SELECT 1 FROM tds_towers WHERE guild_id=? AND user_id=? AND tower=?",
                            (gid, uid, REMOVE_TOOL)).fetchone() is not None


def buy_remove_tool(gid, uid) -> str:
    if has_remove_tool(gid, uid):
        return "You already own the Remove Tool!"
    if not spend_pancakes(gid, uid, REMOVE_TOOL_PRICE):
        return f"Not enough Pancakes! You need {REMOVE_TOOL_PRICE}."
    _db.conn.execute("INSERT INTO tds_towers (guild_id, user_id, tower) VALUES (?, ?, ?)", (gid, uid, REMOVE_TOOL))
    _db.conn.commit()
    return "You bought the **Remove Tool**!"


def has_bait(gid, uid) -> bool:
    return _db.conn.execute("SELECT 1 FROM tds_towers WHERE guild_id=? AND user_id=? AND tower=?",
                            (gid, uid, BAIT_TOOL)).fetchone() is not None


def buy_bait(gid, uid) -> str:
    if has_bait(gid, uid):
        return "You already own the Golden Bait!"
    if not spend_pancakes(gid, uid, BAIT_PRICE):
        return f"Not enough Pancakes! You need {BAIT_PRICE}."
    _db.conn.execute("INSERT INTO tds_towers (guild_id, user_id, tower) VALUES (?, ?, ?)", (gid, uid, BAIT_TOOL))
    _db.conn.commit()
    return "You bought the **Golden Bait**!"


def has_flag(gid, uid, flag) -> bool:
    return _db.conn.execute("SELECT 1 FROM tds_flags WHERE guild_id=? AND user_id=? AND flag=?",
                            (gid, uid, flag)).fetchone() is not None


def set_flag(gid, uid, flag):
    _db.conn.execute("INSERT OR IGNORE INTO tds_flags (guild_id, user_id, flag) VALUES (?, ?, ?)", (gid, uid, flag))
    _db.conn.commit()


def upgrade_value(key, level) -> int:
    _, _, base, step, _ = UPGRADES[key]
    return base + step * (level - 1)


def upgrade_price(key, level) -> int:
    return UPGRADES[key][4] * level


def add_pancakes(gid, uid, amount):
    player(gid, uid)
    _db.conn.execute("UPDATE tds_players SET pancakes=pancakes+? WHERE guild_id=? AND user_id=?", (amount, gid, uid))
    _db.conn.commit()


def spend_pancakes(gid, uid, amount) -> bool:
    player(gid, uid)
    cur = _db.conn.execute("UPDATE tds_players SET pancakes=pancakes-? WHERE guild_id=? AND user_id=? AND pancakes>=?",
                           (amount, gid, uid, amount))
    _db.conn.commit()
    return cur.rowcount == 1


def buy_upgrade(gid, uid, key) -> str:
    level = player(gid, uid)[key]
    price = upgrade_price(key, level)
    if not spend_pancakes(gid, uid, price):
        return f"Not enough Pancakes! You need {price}."
    _db.conn.execute(f"UPDATE tds_players SET {_COLUMN[key]}=? WHERE guild_id=? AND user_id=?", (level + 1, gid, uid))
    _db.conn.commit()
    return f"Upgraded **{UPGRADES[key][0]}** to Lv.{level + 1}!"


def buy_tower(gid, uid, key) -> str:
    if TOWERS[key].get("reward") or TOWERS[key].get("hidden"):
        return "This tower can't be bought!"
    if key in owned_towers(gid, uid):
        return "You already own this tower!"
    if not spend_pancakes(gid, uid, TOWERS[key]["price"]):
        return f"Not enough Pancakes! You need {TOWERS[key]['price']}."
    _db.conn.execute("INSERT OR IGNORE INTO tds_towers (guild_id, user_id, tower) VALUES (?, ?, ?)", (gid, uid, key))
    _db.conn.commit()
    return f"You bought **{TOWERS[key]['name']}**!"


# ----------------------------------------------------------------------
#  Endless Leaderboard (weeks are Monday 00:00 UTC to Monday 00:00 UTC)
# ----------------------------------------------------------------------
def _now_utc() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def week_key(moment=None) -> str:
    year, week, _ = (moment or _now_utc()).isocalendar()
    return f"{year}-W{week:02d}"


def previous_week_key() -> str:
    return week_key(_now_utc() - datetime.timedelta(days=7))


def next_reset() -> int:
    now = _now_utc()
    monday = (now + datetime.timedelta(days=7 - now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    return int(monday.timestamp())


def reward_for_week(key) -> str:
    year, week = key.split("-W")
    now = datetime.date.fromisocalendar(int(year), int(week), 1)
    start = datetime.date.fromisocalendar(*ROTATION_START, 1)
    return REWARD_ROTATION[((now - start).days // 7) % len(REWARD_ROTATION)]


def record_endless(gid, uid, waves):
    """Keeps the best wave of a player, for this week and for all time (equal waves: the earlier one wins)."""
    now = int(time.time() * 1000)                       # milliseconds, so ties are decided exactly
    for scope in (week_key(), "all"):
        row = _db.conn.execute("SELECT best FROM tds_endless WHERE guild_id=? AND user_id=? AND scope=?",
                               (gid, uid, scope)).fetchone()
        if row is None:
            _db.conn.execute("INSERT INTO tds_endless (guild_id, user_id, scope, best, at) VALUES (?, ?, ?, ?, ?)",
                             (gid, uid, scope, waves, now))
        elif waves > row[0]:
            _db.conn.execute("UPDATE tds_endless SET best=?, at=? WHERE guild_id=? AND user_id=? AND scope=?",
                             (waves, now, gid, uid, scope))
    _db.conn.commit()


def leaderboard(gid, scope, limit=10) -> list[tuple[int, int]]:
    return _db.conn.execute("SELECT user_id, best FROM tds_endless WHERE guild_id=? AND scope=? "
                            "ORDER BY best DESC, at ASC LIMIT ?", (gid, scope, limit)).fetchall()


def record_coop_endless(gid, party_size, member_ids, waves):
    """Store the best Endless wave for a specific co-op team, separate from Solo records."""
    team = sorted(int(uid) for uid in member_ids)
    team_key = ",".join(str(uid) for uid in team)
    now = int(time.time() * 1000)
    for scope in (week_key(), "all"):
        row = _db.conn.execute(
            "SELECT best FROM tds_coop_endless WHERE guild_id=? AND party_size=? AND team_key=? AND scope=?",
            (gid, party_size, team_key, scope)).fetchone()
        if row is None:
            _db.conn.execute("INSERT INTO tds_coop_endless "
                             "(guild_id, party_size, team_key, members, scope, best, at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                             (gid, party_size, team_key, json.dumps(team), scope, waves, now))
        elif waves > row[0]:
            _db.conn.execute("UPDATE tds_coop_endless SET best=?, at=?, members=? "
                             "WHERE guild_id=? AND party_size=? AND team_key=? AND scope=?",
                             (waves, now, json.dumps(team), gid, party_size, team_key, scope))
    _db.conn.commit()


def my_rank(gid, uid, scope):
    """(best wave, place) or None."""
    row = _db.conn.execute("SELECT best, at FROM tds_endless WHERE guild_id=? AND user_id=? AND scope=?",
                           (gid, uid, scope)).fetchone()
    if row is None:
        return None
    ahead = _db.conn.execute("SELECT COUNT(*) FROM tds_endless WHERE guild_id=? AND scope=? AND "
                             "(best>? OR (best=? AND at<?))", (gid, scope, row[0], row[0], row[1])).fetchone()[0]
    return row[0], ahead + 1


# ----------------------------------------------------------------------
#  Emojis
# ----------------------------------------------------------------------
def em(guild, name, fallback) -> str:
    emoji = _find_emoji(guild, name) if guild else None
    return str(emoji) if emoji else fallback


def pancake(g): return em(g, "pancake", "🥞")
def niko(g): return em(g, "niko_pancake", "🐱")
def burger(g): return em(g, "HamburgerCat", "🍔")
def coin(g): return em(g, "coin_slimey", "🪙")
def tower_icon(g, key): return em(g, TOWERS[key]["emoji"], TOWERS[key]["fallback"])
def slime_icon(g, key): return em(g, SLIMES[key]["emoji"], SLIMES[key]["fallback"])
def dirt(g): return em(g, "Dirt", "🟫")


def row_label(grass, row) -> str:
    """Letter of a grass row; dirt rows have no letter."""
    return ROW_LETTERS[row] if row < grass else "↑"


# ----------------------------------------------------------------------
#  Game engine (no Discord calls in here)
# ----------------------------------------------------------------------
class Tower:
    def __init__(self, key, hp=None, owner_id=None):
        spec = TOWERS[key]
        self.key = key
        self.owner_id = owner_id
        self.hp = spec["hp"] if hp is None else hp
        self.wait = 0.0
        self.gift_wait = spec["gift"]["every"] if "gift" in spec else 0.0
        self.star_wait = spec["star"]["every"] if "star" in spec else 0.0


class Slime:
    def __init__(self, kind, col, hp, row):
        self.kind, self.col, self.row = kind, col, row
        self.hp = self.max_hp = hp
        self.move = 0.0
        self.attack = 0.0
        self.frozen = 0.0
        self.summoned = False                       # Necromancer: calls helpers only once
        self.age = 0.0                              # drives the Copier's shield
        self.ahead = None                           # kind that appeared before it
        self.gold_hit = False                       # last hit came from a tower standing on gold
        self.reward_owner = None                    # co-op: the player whose tower dealt the last damage

    @property
    def shielded(self):
        return bool(SLIMES[self.kind].get("copies")) and self.age % SHIELD_EVERY >= SHIELD_EVERY - SHIELD_TIME


def water_slow(towers, col, row) -> int:
    """How many times slower a slime is on this cell (0 = no water). Overlapping zones don't stack."""
    best = 0
    for (c, r), tower in towers.items():
        zone = TOWERS[tower.key].get("water")
        if zone and abs(col - c) <= 1 and r - zone["down"] <= row <= r + zone["up"]:
            best = max(best, zone["slow"])
    return best


TERRAIN_CODES = {"g": "grass", "a": "sand", "w": "water", "t": "leaves", "l": "lava", "k": "stone", "G": "glow",
                 "m": "mud", "n": "nether", "i": "ice", "s": "snow"}
NO_BUILD = {"ice": "ice", "stone": "stone", "glow": "glowstone"}


def terrain(map_key, col, row):
    """What lies on a cell of a map with a layout ('grass', 'lava', 'stone', 'ice'...), else None."""
    layout = MAPS[map_key].get("layout")
    if not layout or not (0 <= row < len(layout)) or not (0 <= col < COLS):
        return None
    return TERRAIN_CODES[layout[len(layout) - 1 - row][col]]


def buildable(map_key, col, row) -> bool:
    """Grass rows only. Ice, stone and glowstone can't be built on."""
    if not (0 <= col < COLS and 0 <= row < MAPS[map_key]["grass"]):
        return False
    return terrain(map_key, col, row) not in NO_BUILD


def gold_zone(towers, map_key) -> set:
    """Cells turned to gold by Golden Gifts: 3x3 around each one, only where you can build."""
    cells = set()
    for (c, r), tower in towers.items():
        if TOWERS[tower.key].get("gold"):
            for dc in (-1, 0, 1):
                for dr in (-1, 0, 1):
                    if buildable(map_key, c + dc, r + dr):
                        cells.add((c + dc, r + dr))
    return cells


def map_counts_for(wave, map_key) -> bool:
    """Endless rewards: up to wave 30 on any map, 31-60 on Medium or Hard maps, above 60 on Hard maps."""
    if wave <= 30:
        return True
    tier = MAPS[map_key].get("tier")
    if wave <= 60:
        return tier in ("medium", "hard")
    return tier == "hard"


def night_text(mode) -> str:
    cfg = mode["night"]
    when = f"every {cfg['every']} waves" if cfg.get("every") else f"about {round(cfg.get('chance', 1) * 100)}% of the waves"
    return f"🌙 Night: {when}. You only see around your towers (a Radar lights more)"


def milestone_text(key) -> str:
    wave = TOWERS[key]["milestone"]
    where = "any map" if wave <= 30 else "Medium or Hard maps" if wave <= 60 else "Hard maps only"
    return f"clear wave {wave} in Endless ({where})"


def unlock_milestones(gid, uid, engine) -> list[str]:
    """Gives every Endless reward tower this match has earned and returns the new ones."""
    if engine.mode != "endless":
        return []
    new = []
    for key, spec in TOWERS.items():
        wave = spec.get("milestone")
        if wave and engine.cleared >= wave and map_counts_for(wave, engine.map_key) and key not in owned_towers(gid, uid):
            _db.conn.execute("INSERT OR IGNORE INTO tds_towers (guild_id, user_id, tower) VALUES (?, ?, ?)", (gid, uid, key))
            _db.conn.commit()
            new.append(key)
    return new


class Snapshot:
    """How the field looked at the end of one wave (used by the match history)."""
    dirt_cells = frozenset()

    def __init__(self, e):
        self.wave, self.base_hp = e.wave, e.base_hp
        self.rows, self.grass, self.map_key = e.rows, e.grass, e.map_key
        self.gifts = set(e.gifts)
        self.dirt_cells = set(e.dirt_cells)
        self.towers = {spot: Tower(t.key, t.hp, getattr(t, "owner_id", None)) for spot, t in e.towers.items()}
        self.slimes = [Slime(s.kind, s.col, s.hp, s.row) for s in e.slimes]

    def slime_at(self, col, row):
        return next((s for s in self.slimes if s.col == col and s.row == row), None)

    def radar_alert(self):
        return None

    def lit(self):
        return None                                     # history is never in the dark

    def hides(self, slime):
        return False


class Engine:
    def __init__(self, mode, loadout, upgrades, map_key=DEFAULT_MAP, owned=None, speed=1,
                 coop_profiles=None, coop_type=1):
        if mode == "christmas":
            map_key = "snow"                                # the event has its own map
        elif map_key not in MAPS or MAPS[map_key].get("event"):
            map_key = DEFAULT_MAP
        self.mode = mode
        self.map_key = map_key
        self.grass = MAPS[map_key]["grass"]
        self.rows = self.grass + MAPS[map_key]["dirt"]
        self.spawn_row = self.rows - 1                      # top dirt row: slimes appear here
        cells = [(c, r) for r in range(self.grass) for c in range(COLS)]
        self.lava_cells = {x for x in cells if terrain(map_key, *x) == "lava"}
        self.glow_cells = [x for x in cells if terrain(map_key, *x) == "glow"]
        self.loadout = list(loadout)
        self.owned = list(owned or [])                      # a broken Golden Gift opens into one of these
        self.speed = max(1, speed)                          # darkness is counted in real seconds
        self.base_hp = self.max_base_hp = upgrade_value("hp", upgrades["hp"])
        self.per_wave = upgrade_value("wave", upgrades["wave"])
        self.tower_limit = upgrade_value("limit", upgrades["limit"])
        self.burgers = MODES[mode].get("start_burgers", START_BURGERS)
        self.coop_type = coop_type if coop_profiles else 1
        self.coop_players = {int(uid): dict(profile) for uid, profile in (coop_profiles or {}).items()}
        self.is_coop = bool(self.coop_players)
        self.bait_used_by = set()
        if self.is_coop:
            # Keep the creator's legacy fields populated; all co-op actions use the relevant profile.
            creator_id = next(iter(self.coop_players))
            creator = self.coop_players[creator_id]
            self.loadout = list(creator.get("loadout", self.loadout))
            self.owned = list(creator.get("owned", self.owned))
            self.burgers = int(creator.get("burgers", self.burgers))
            self.per_wave = int(creator.get("per_wave", self.per_wave))
            self.tower_limit = int(creator.get("tower_limit", self.tower_limit))
        self.towers: dict[tuple[int, int], Tower] = {}      # (col, row)
        self.slimes: list[Slime] = []
        self.gifts = set(GIFT_CELLS) if map_key == "snow" else set()      # Christmas: what you defend
        self.decor = {TREE_CELL} if map_key == "snow" else set()          # the tree: nobody builds or fights there
        self.last_spawned = None
        self.wave = 0
        self.cleared = 0
        self.in_wave = False
        self.queue: list[str] = []                          # slimes still to come this wave
        self.spawn_wait = 0.0
        self.result = None                                  # None / "win" / "loss"
        self.history: list[Snapshot] = []                   # one per played wave
        self.bait_used = False
        self.paid = 0                                       # waves that were already paid (a restored match)
        self.boss_cols: dict[tuple[int, int], int] = {}     # (wave, n-th boss) -> column, chosen in advance for the Radar
        self.bosses_spawned = 0
        self.night = False                                  # Night event of this wave
        self.dark = 0.0                                     # darkness from Nighter Slimes, real seconds left
        self.dirt_cells: set[tuple[int, int]] = set()       # where a Radar broke: dirt until the match ends
        self.cols = list(range(1, COLS - 1)) if mode == "christmas" else list(range(COLS))   # where slimes may walk in
        self.gold_kills = 0                                 # kills made by towers standing on gold

    def wallet(self, owner_id=None):
        if self.is_coop and owner_id in self.coop_players:
            return int(self.coop_players[owner_id].get("burgers", 0))
        return int(self.burgers)

    def loadout_for(self, owner_id=None):
        if self.is_coop and owner_id in self.coop_players:
            return list(self.coop_players[owner_id].get("loadout", []))
        return list(self.loadout)

    def owned_for(self, owner_id=None):
        if self.is_coop and owner_id in self.coop_players:
            return list(self.coop_players[owner_id].get("owned", []))
        return list(self.owned)

    def limit_for(self, owner_id=None):
        if self.is_coop and owner_id in self.coop_players:
            return int(self.coop_players[owner_id].get("tower_limit", self.tower_limit))
        return int(self.tower_limit)

    def used_slots(self, owner_id=None) -> int:
        """Hidden Stars do not count; in co-op each player has an independent tower limit."""
        return sum(1 for t in self.towers.values()
                   if not TOWERS[t.key].get("hidden") and (owner_id is None or t.owner_id == owner_id))

    def add_wallet(self, owner_id, amount):
        if self.is_coop and owner_id in self.coop_players:
            self.coop_players[owner_id]["burgers"] = max(0, self.wallet(owner_id) + int(amount))
        else:
            self.burgers += int(amount)

    # ---- waves ----
    def slime_hp(self, kind, wave):
        mode = MODES[self.mode]
        if kind in BOSS_KINDS:
            if kind == "mega" and self.mode == "medium":
                return MEDIUM_BOSS_HP
            base = SLIMES[kind]["hp"]
            if self.mode == "endless":
                return round(base * (1 + ENDLESS_BOSS_GROWTH * max(0, wave // ENDLESS_BOSS_EVERY - 1)))
            return round(base * mode.get("boss_mult", 1.0))
        return round(SLIMES[kind]["hp"] * (1 + mode["growth"]) ** max(0, wave - mode["grow_after"]))

    def boss_list(self, wave) -> list[str]:
        """Bosses of a wave, in the order they come."""
        mode = MODES[self.mode]
        if self.mode == "endless":
            if wave % ENDLESS_BOSS_EVERY:
                return []
            return ["glumpy" if (wave // ENDLESS_BOSS_EVERY) % 2 == 1 else "mega"]
        fixed = mode.get("fixed")
        if fixed:
            return [k for k in fixed[wave - 1] if k in BOSS_KINDS] if 1 <= wave <= len(fixed) else []
        boss = mode.get("bosses", {}).get(wave, [])
        return [boss] if isinstance(boss, str) else list(boss)

    def composition(self, wave) -> dict:
        mode = MODES[self.mode]
        fixed = mode.get("fixed")
        if fixed:
            counts = dict(fixed[min(wave, len(fixed)) - 1])
            if self.is_coop:
                multiplier = 1.5 if self.coop_type == 2 else 2.0
                for kind, count in list(counts.items()):
                    if kind not in BOSS_KINDS:
                        counts[kind] = math.ceil(count * multiplier)
            return counts
        total, mult = self.wave_size(wave), mode.get("share_mult", 1.0)
        counts = {}
        for kind, most in (("big", 0.30), ("enchanted", 0.30)):
            first = mode.get(kind)
            if first and wave >= first:
                share = min(most, (0.12 + 0.02 * (wave - first)) * mult)
                counts[kind] = max(1, int(total * share))
        for kind, (share, most) in {**SPECIAL_LIMITS, **mode.get("limits", {})}.items():
            first = mode.get(kind)
            if first and wave >= first:
                part = min(share, (0.06 + 0.02 * (wave - first)) * mult)
                counts[kind] = max(1, min(mode.get(f"{kind}_max", most), int(total * part)))
        counts["classic"] = max(0, total - sum(counts.values()))
        for boss in self.boss_list(wave):
            counts[boss] = counts.get(boss, 0) + 1
        return counts

    def has_boss(self, wave):
        return bool(self.boss_list(wave))

    def wave_size(self, wave):
        base, step, cap = MODES[self.mode].get("size", (2, 1, 30))
        total = min(round(base + step * wave), cap)
        if self.is_coop:
            total = math.ceil(total * (1.5 if self.coop_type == 2 else 2.0))
        return total

    def spawn_gap(self, wave):
        floor, start, drop = MODES[self.mode].get("gap", (1.2, 3.5, 0.15))
        return max(floor, start - drop * wave)

    def roll_night(self):
        cfg = MODES[self.mode].get("night")
        self.night = bool(cfg and self.wave >= cfg.get("first", 1) and self.wave % cfg.get("every", 1) == 0
                          and random.random() < cfg.get("chance", 1.0))

    def start_wave(self) -> bool:
        if self.in_wave or self.result:
            return False
        self.wave += 1
        self.in_wave = True
        self.queue = [kind for kind, n in self.composition(self.wave).items() for _ in range(n)]
        random.shuffle(self.queue)
        self.queue.sort(key=lambda kind: kind not in BOSS_KINDS)    # taken from the end: the bosses come last
        self.spawn_wait = 0.0
        self.bosses_spawned = 0
        self.roll_night()
        return True

    # ---- Radar ----
    def boss_column(self, wave, n) -> int:
        """Column of the n-th boss of a wave. Chosen the first time somebody asks, then it never changes."""
        if (wave, n) not in self.boss_cols:
            self.boss_cols[(wave, n)] = random.choice(self.cols)
        return self.boss_cols[(wave, n)]

    def radar_alert(self):
        """(boss kind, column) while a Radar stands on the field and a boss is still to come, else None."""
        if self.result or not any(TOWERS[t.key].get("radar") for t in self.towers.values()):
            return None
        wave = self.wave if self.in_wave else self.wave + 1
        bosses = self.boss_list(wave)
        n = self.bosses_spawned if self.in_wave else 0
        if n >= len(bosses):
            return None
        return bosses[n], self.boss_column(wave, n)

    # ---- Night and darkness ----
    @property
    def is_dark(self) -> bool:
        return self.night or self.dark > 0 or bool(MAPS[self.map_key].get("dark"))

    def lit(self):
        """Cells you can see right now: None = everything. In the dark only the 3x3 around each tower
        (9x9 around a Radar). Presents, the tree and Stars give no light."""
        if not self.is_dark:
            return None
        cells = set()
        for (c, r), tower in self.towers.items():
            spec = TOWERS[tower.key]
            if spec.get("hidden"):
                continue
            reach = RADAR_RANGE if spec.get("radar") else 1
            for dc in range(-reach, reach + 1):
                for dr in range(-reach, reach + 1):
                    cells.add((c + dc, r + dr))
        for c, r in self.glow_cells:                    # glowstone always shines, 5x5
            for dc in range(-GLOW_RANGE, GLOW_RANGE + 1):
                for dr in range(-GLOW_RANGE, GLOW_RANGE + 1):
                    cells.add((c + dc, r + dr))
        return cells

    def radar_cells(self) -> set:
        cells = set()
        for (c, r), tower in self.towers.items():
            if TOWERS[tower.key].get("radar"):
                cells.update((c + dc, r + dr) for dc in range(-RADAR_RANGE, RADAR_RANGE + 1)
                             for dr in range(-RADAR_RANGE, RADAR_RANGE + 1))
        return cells

    def hides(self, slime) -> bool:
        """Slimes on leaves can't be seen, unless a Radar covers them."""
        return terrain(self.map_key, slime.col, slime.row) == "leaves" and (slime.col, slime.row) not in self.radar_cells()

    def wall_above(self, col, row):
        """The first stone above a tower: shots don't go through it."""
        for r in range(row + 1, self.grass):
            if terrain(self.map_key, col, r) == "stone":
                return r
        return None

    def tower_pace(self, spot) -> float:
        """Towers on mud shoot 35% slower."""
        return 1 / MUD_SPEED if terrain(self.map_key, *spot) == "mud" else 1.0

    def darken(self, seconds):
        self.dark = max(self.dark, seconds)

    # ---- Golden Gift ----
    def gold_bonus(self) -> float:
        g = TOWERS["goldgift"]["gold"]
        return min(g["max_bonus"], g["bonus"] * (self.gold_kills // g["per_kills"]))

    def open_gift(self, spot, owner_id=None):
        """A broken Golden Gift opens and becomes a random tower owned by its player."""
        placed = {t.key for t in self.towers.values()}
        pool = [k for k in self.owned_for(owner_id) if not TOWERS[k].get("hidden") and not TOWERS[k].get("gold")
                and not (TOWERS[k].get("max") and k in placed)]
        if pool:
            self.towers[spot] = Tower(random.choice(pool), owner_id=owner_id)

    def summon_golden(self, owner_id=None) -> bool:
        """Golden Bait: one bait per player in co-op, once per match in Solo."""
        used = owner_id in self.bait_used_by if self.is_coop else self.bait_used
        if used or not self.in_wave or self.result:
            return False
        if self.is_coop:
            self.bait_used_by.add(owner_id)
        else:
            self.bait_used = True
        self.queue.append("golden")
        self.spawn_wait = 0.0
        return True

    # ---- the field ----
    def slime_at(self, col, row):
        return next((s for s in self.slimes if s.col == col and s.row == row), None)

    # used_slots is defined with the co-op player helpers above.

    def is_free(self, col, row) -> bool:
        return (not self.slime_at(col, row) and (col, row) not in self.towers
                and (col, row) not in self.gifts and (col, row) not in self.decor)

    def can_build(self, col, row) -> bool:
        return self.is_free(col, row) and buildable(self.map_key, col, row) and (col, row) not in self.dirt_cells

    def appear(self, kind, col, row):
        """A new slime on this spot, or later from the top if there is no room."""
        if col in self.cols and self.is_free(col, row):
            self.slimes.append(Slime(kind, col, self.slime_hp(kind, self.wave), row))
        else:
            self.queue.append(kind)

    def summon(self, caller):
        """Necromancer: a Big Slime on one side and a Classic or Tough Ice Slime on the other."""
        caller.summoned = True
        sides = [caller.col - 1, caller.col + 1]
        random.shuffle(sides)
        for kind, col in zip(("big", random.choice(("classic", "toughice"))), sides):
            self.appear(kind, col, caller.row)

    def kind_ahead(self, copier):
        """The slime in front of the Copier (same column), else the one that appeared before it."""
        below = [s for s in self.slimes if s is not copier and s.col == copier.col and s.row < copier.row]
        kind = max(below, key=lambda s: s.row).kind if below else copier.ahead
        # bosses, Golden Slimes and Copiers are never copied
        return "classic" if kind in (None, "golden", "copier") or kind in BOSS_KINDS else kind

    def break_tower(self, spot):
        tower = self.towers.pop(spot)
        spec = TOWERS[tower.key]
        if spec.get("explode"):
            self.explode(*spot, spec["explode"], tower.owner_id)
        if spec.get("gold"):
            self.open_gift(spot, tower.owner_id)
        if spec.get("radar"):
            self.dirt_cells.add(spot)                        # a broken Radar leaves dirt

    def split(self, boss):
        """Big Slimes appear around a dead boss; those without a free spot come from the top."""
        hp = self.slime_hp("big", self.wave)
        cols = [c for c in (boss.col, boss.col - 1, boss.col + 1) if c in self.cols]
        placed = 0
        for col in cols[:BOSS_CHILDREN]:
            if self.is_free(col, boss.row):
                child = Slime("big", col, hp, boss.row)
                self.slimes.append(child)
                placed += 1
        self.queue += ["big"] * (BOSS_CHILDREN - placed)

    def on_death(self, s):
        """Tough Ice / Frozed fall apart, Gift Slimes burst into bows."""
        spec = SLIMES[s.kind]
        if spec.get("split"):
            kind, n = spec["split"]
            placed = 0
            for col in (s.col, s.col + 1, s.col - 1):            # its own cell first, then the sides
                if placed < n and col in self.cols and self.is_free(col, s.row):
                    self.slimes.append(Slime(kind, col, self.slime_hp(kind, self.wave), s.row))
                    placed += 1
            self.queue += [kind] * (n - placed)                  # no room: they come later from the top
        if spec.get("bows"):
            for dc in (-1, 0, 1):
                for dr in (-1, 0, 1):
                    col, row = s.col + dc, s.row + dr
                    if col in self.cols and 0 <= row <= self.spawn_row and self.is_free(col, row):
                        self.slimes.append(Slime("bow", col, self.slime_hp("bow", self.wave), row))

    def remove(self, col, row, owner_id=None) -> int | None:
        """Removes a tower; co-op players can only reclaim their own towers."""
        tower = self.towers.get((col, row))
        if tower is None or self.result or TOWERS[tower.key].get("hidden"):
            return None
        if self.is_coop and tower.owner_id != owner_id:
            return None
        del self.towers[(col, row)]
        refund = int(TOWERS[tower.key]["cost"] * REMOVE_REFUND)
        self.add_wallet(owner_id, refund)
        return refund

    def place(self, key, col, row, owner_id=None) -> str | None:
        """Returns an error text, or None when the tower was placed."""
        if self.result: return "The match is over."
        loadout = self.loadout_for(owner_id)
        if key not in loadout: return "That tower is not in your bag."
        if not (0 <= col < COLS and 0 <= row < self.grass): return "You can't build there."
        if (col, row) in self.towers or self.slime_at(col, row) or (col, row) in self.gifts or (col, row) in self.decor:
            return "That spot is taken!"
        if not buildable(self.map_key, col, row):
            return f"You can't build on {NO_BUILD.get(terrain(self.map_key, col, row), 'that')}!"
        if (col, row) in self.dirt_cells: return "You can't build on dirt!"
        most = TOWERS[key].get("max")
        if most and sum(1 for t in self.towers.values() if t.key == key) >= most:
            return f"You can only have {most} {TOWERS[key]['name']} on the field!"
        limit = self.limit_for(owner_id)
        if self.used_slots(owner_id if self.is_coop else None) >= limit:
            return f"Tower limit reached ({limit})!"
        cost = TOWERS[key]["cost"]
        if self.wallet(owner_id) < cost: return f"Not enough burgers! You need {cost}."
        self.add_wallet(owner_id, -cost)
        self.towers[(col, row)] = Tower(key, owner_id=owner_id)
        return None

    # ---- helpers of step() ----
    def reap(self) -> bool:
        """Removes dead slimes, pays the burgers, lets a dead boss split."""
        callers = [s for s in self.slimes if SLIMES[s.kind].get("summons") and not s.summoned and s.hp <= s.max_hp / 2]
        for caller in callers:
            self.summon(caller)
        dead = [s for s in self.slimes if s.hp <= 0]
        if not dead:
            return bool(callers)
        clones = [(s, self.kind_ahead(s)) for s in dead if SLIMES[s.kind].get("copies")]
        self.slimes = [s for s in self.slimes if s.hp > 0]
        if self.is_coop:
            for slime in dead:
                if slime.reward_owner in self.coop_players:
                    self.add_wallet(slime.reward_owner, SLIMES[slime.kind]["reward"])
        else:
            self.burgers += sum(SLIMES[s.kind]["reward"] for s in dead)
        self.gold_kills += sum(1 for s in dead if s.gold_hit)
        for s in dead:
            if SLIMES[s.kind].get("dark"):
                self.darken(SLIMES[s.kind]["dark"])
        for boss in [s for s in dead if s.kind == "mega" and self.mode != "medium"]:
            self.split(boss)
        for s in dead:
            self.on_death(s)
        for copier, kind in clones:
            side = copier.col + 1 if copier.col + 1 in self.cols else copier.col - 1
            for col in (copier.col, side)[:COPIER_CLONES]:
                self.appear(kind, col, copier.row)
        return True

    def explode(self, col, row, spec, owner_id=None):
        """Hurts every slime in the 3x3 around a broken box; its owner gets the kill reward."""
        hit = [s for s in self.slimes if s.hp > 0 and abs(s.col - col) <= 1 and abs(s.row - row) <= 1]
        for s in hit:
            s.hp -= spec["damage"]
            if owner_id is not None:
                s.reward_owner = owner_id
        for s in sorted((s for s in hit if s.hp > 0), key=lambda s: -s.row):      # the top ones go first
            for _ in range(spec["push"]):
                spot = (s.col, s.row + 1)
                if s.row + 1 > self.spawn_row or not self.is_free(*spot):
                    break
                s.row += 1
                s.move = 0.0

    def trigger_trap(self, slime, col, row):
        trap_tower = self.towers[(col, row)]
        spec = TOWERS[trap_tower.key]["trap"]
        del self.towers[(col, row)]                          # one use
        if trap_tower.owner_id is not None:
            slime.reward_owner = trap_tower.owner_id
        if slime.hp <= spec["kill_hp"]:
            slime.hp = 0
        else:
            slime.hp -= spec["boss_damage"]

    def make_star(self, tower_col, spec, owner_id=None):
        """Christmas Tree: one random slime on its column or the two nearest ones turns into a Star (a wall)."""
        near = [tower_col, tower_col + 1, tower_col - 1]
        if tower_col == 0:
            near = [0, 1, 2]
        elif tower_col == COLS - 1:
            near = [COLS - 1, COLS - 2, COLS - 3]
        cols = set(near[:3])
        made = 0
        for col in random.sample(sorted(cols), len(cols)):            # one Star per column, up to "count" of them
            if made >= spec.get("count", 1):
                break
            targets = [s for s in self.slimes if s.hp > 0 and s.col == col and s.hp <= spec["max_hp"]
                       and (s.col, s.row) not in self.towers]
            if not targets:
                continue
            slime = random.choice(targets)
            self.slimes.remove(slime)
            self.towers[(slime.col, slime.row)] = Tower("star", max(1, round(slime.hp * spec["share"])), owner_id)
            made += 1
        return made > 0

    def break_gift(self, spot=None):
        """A slime reached a gift: the gift is gone (a random one if the slime ran past the bottom)."""
        if spot is None:
            spot = random.choice(sorted(self.gifts)) if self.gifts else None
        self.gifts.discard(spot)

    def step(self, dt=TICK) -> bool:
        """Advances the battle. Returns True if something visible changed."""
        if not self.in_wave or self.result:
            return False
        changed = False
        if self.dark > 0:                                        # darkness is counted in real seconds
            self.dark = max(0.0, self.dark - dt / self.speed)
            if self.dark == 0:
                changed = True
        # spawn
        self.spawn_wait -= dt
        if self.queue and self.spawn_wait <= 0:
            free = [c for c in self.cols if not self.slime_at(c, self.spawn_row)]
            kind = self.queue[-1]
            col = None
            if free:
                if kind in BOSS_KINDS:                           # the Radar promised this column, so wait for it
                    want = self.boss_column(self.wave, self.bosses_spawned)
                    col = want if want in free else None
                else:
                    col = random.choice(free)
            if col is not None:
                self.queue.pop()
                if kind in ("classic", "bow") and random.random() < GOLDEN_CHANCE:
                    kind = "golden"
                if kind in BOSS_KINDS:
                    self.bosses_spawned += 1
                newcomer = Slime(kind, col, self.slime_hp(kind, self.wave), self.spawn_row)
                newcomer.ahead, self.last_spawned = self.last_spawned, kind
                self.slimes.append(newcomer)
                self.spawn_wait = self.spawn_gap(self.wave)
                changed = True
        for s in self.slimes:                                    # Copier shields go up and down
            before = s.shielded
            s.age += dt
            if s.shielded != before:
                changed = True
        # towers
        if self.lava_cells:                                      # lava burns slimes and towers
            burn = round(LAVA_DPS * dt)
            for s in self.slimes:
                if s.hp > 0 and (s.col, s.row) in self.lava_cells:
                    s.hp -= burn
                    changed = True
            for spot, tower in list(self.towers.items()):
                if spot in self.lava_cells:
                    tower.hp -= burn
                    changed = True
                    if tower.hp <= 0:
                        self.break_tower(spot)
        gold = gold_zone(self.towers, self.map_key)
        for spot, tower in list(self.towers.items()):
            if self.towers.get(spot) is not tower:
                continue
            col, row = spot
            spec = TOWERS[tower.key]
            if "gift" in spec:                                   # Christmas Tree: presents
                tower.gift_wait -= dt
                if tower.gift_wait <= 0:
                    tower.gift_wait += spec["gift"]["every"]
                    self.add_wallet(tower.owner_id, spec["gift"]["burgers"])
                    changed = True
            if "star" in spec:                                   # Christmas Tree: Star
                tower.star_wait -= dt
                if tower.star_wait <= 0:
                    tower.star_wait += spec["star"]["every"]
                    if self.make_star(col, spec["star"], tower.owner_id):
                        changed = True
            if not spec["damage"]:
                continue
            tower.wait = max(0.0, tower.wait - dt)
            if tower.wait > 0:
                continue
            on_gold = spot in gold
            if spec.get("radar"):                                # Radar: hits the whole map, every next step takes 2x longer
                hit = [s for s in self.slimes if s.hp > 0]
                if hit:
                    for target in hit:
                        if not target.shielded:
                            target.hp -= min(spec["damage"], SLIMES[target.kind].get("max_hit", spec["damage"]))
                            if tower.owner_id is not None:
                                target.reward_owner = tower.owner_id
                            if on_gold:
                                target.gold_hit = True
                        target.move -= SLIMES[target.kind]["speed"]
                    tower.wait = spec["cooldown"] * (TOWERS["goldgift"]["gold"]["haste"] if on_gold else 1.0) * self.tower_pace(spot)
                    changed = True
                continue
            zone = spec.get("water")
            if zone:                                             # Splinkers spray everything in their water
                targets = [s for s in self.slimes if s.hp > 0 and abs(s.col - col) <= 1
                           and row - zone["down"] <= s.row <= row + zone["up"]]
                reach = len(targets)
            else:
                wall = self.wall_above(col, row)
                targets = sorted((s for s in self.slimes if s.col == col and s.row > row and s.hp > 0
                                  and (wall is None or s.row < wall)), key=lambda s: s.row)
                reach = spec.get("pierce", 1)
            if targets:
                shots = spec.get("shots", 1)
                freeze = spec["freeze"] * (SNOW_FREEZE if self.map_key == "snow" else 1)
                for target in targets[:reach]:
                    if target.shielded:                              # the Copier throws the volley back (water just bounces off)
                        if not zone:
                            tower.hp -= spec["damage"] * shots
                        continue
                    volley = spec["damage"] * shots
                    target.hp -= min(volley, SLIMES[target.kind].get("max_hit", volley))
                    if tower.owner_id is not None:
                        target.reward_owner = tower.owner_id
                    if on_gold:
                        target.gold_hit = True
                    if freeze and not SLIMES[target.kind]["freeze_immune"]:
                        target.frozen = freeze * (BOSS_FREEZE if target.kind in BOSS_KINDS else 1)
                haste = TOWERS["goldgift"]["gold"]["haste"] if on_gold else 1.0
                tower.wait = spec["cooldown"] * haste * self.tower_pace(spot)
                changed = True
                if tower.hp <= 0:
                    self.break_tower(spot)
        if self.reap():
            changed = True
        # slimes move / attack (lowest first, so a queue moves smoothly)
        for s in sorted(self.slimes, key=lambda s: s.row):
            if s.hp <= 0:                                        # died to a trap or an explosion a moment ago
                continue
            spec = SLIMES[s.kind]
            if s.frozen > 0:
                s.frozen -= dt
                continue
            below = (s.col, s.row - 1)
            tower = self.towers.get(below)
            if tower and TOWERS[tower.key].get("trap"):
                tower = None                                     # slimes walk into a trap, they don't fight it
            if tower:
                s.attack += dt
                if s.attack >= spec["attack_every"]:
                    s.attack = 0.0
                    tower.hp -= spec["damage"]
                    changed = True
                    if tower.hp <= 0:
                        self.break_tower(below)
                continue
            need = spec["speed"] * (water_slow(self.towers, s.col, s.row) or 1)     # water slows down
            kind = terrain(self.map_key, s.col, s.row)
            if kind == "ice":
                need *= ICE_SPEED                                # ice makes slimes slide faster
            elif kind == "mud":
                need /= MUD_SPEED                                # mud: 35% slower
            elif kind == "water":
                need /= WATER_SPEED                              # a river: 20% slower
            need *= MAPS[self.map_key].get("pace", 1.0)
            s.move = min(s.move + dt, need)
            if s.move < need:
                continue
            if below in self.gifts:                              # a slime reached a gift: both are gone
                self.slimes.remove(s)
                self.break_gift(below)
                changed = True
            elif s.row == 0:
                self.slimes.remove(s)
                if self.map_key == "snow":
                    self.break_gift()                            # ran past the bottom: a random gift breaks
                else:
                    self.base_hp = max(0, self.base_hp - spec["base_damage"])
                changed = True
            elif terrain(self.map_key, s.col, s.row - 1) == "stone":      # stone in the way: walk around it
                options = [c for c in (s.col - 1, s.col + 1) if c in self.cols and self.is_free(c, s.row)
                           and terrain(self.map_key, c, s.row - 1) != "stone"]
                if options:
                    s.col = random.choice(options)
                    s.move = 0.0
                    changed = True
            elif not self.slime_at(s.col, s.row - 1):
                s.row -= 1
                s.move = 0.0
                changed = True
                trap = self.towers.get((s.col, s.row))
                if trap and TOWERS[trap.key].get("trap"):
                    self.trigger_trap(s, s.col, s.row)
        if self.reap():
            changed = True
        # end of wave / match
        lost = (not self.gifts) if self.map_key == "snow" else self.base_hp <= 0
        if lost:
            self.result, self.in_wave, self.night, self.dark = "loss", False, False, 0.0
            self.history.append(Snapshot(self))
            return True
        if not self.queue and not self.slimes:
            self.in_wave, self.night, self.dark = False, False, 0.0
            self.cleared = self.wave
            if self.is_coop:
                for uid, profile in self.coop_players.items():
                    self.add_wallet(uid, profile.get("per_wave", self.per_wave))
            else:
                self.burgers += self.per_wave
            self.history.append(Snapshot(self))
            if MODES[self.mode]["waves"] == self.wave:
                self.result = "win"
            return True
        return changed

    def perfect(self) -> bool:
        """Christmas: won without losing a single gift."""
        return self.mode == "christmas" and self.result == "win" and len(self.gifts) == GIFT_COUNT

    def rewards(self, repeat=False):
        """(pancakes, xp, mups). The map multiplies pancakes and XP; the Golden Gift adds a bonus; a repeated
        Christmas clear pays half."""
        boost = 1 + self.gold_bonus()
        if self.mode == "christmas":
            lost = GIFT_COUNT - len(self.gifts)
            scale = REPEAT_SCALE if repeat else 1.0
            if self.perfect():
                pancakes, xp, mups = CHRISTMAS_WIN[0], CHRISTMAS_WIN[1], 0
            elif self.result == "win" or not self.gifts:        # lost some gifts (or all of them)
                pancakes, xp, mups = 0, 0, CHRISTMAS_MUPS.get(lost, 0)
            else:                                               # quit in the middle
                pancakes, xp, mups = 0, 0, 0
            return round(pancakes * scale * boost), round(xp * scale * boost), round(mups * scale)
        mult = MAPS[self.map_key]["reward"]
        new_waves = max(0, self.cleared - self.paid)           # waves paid before a recovery are not paid twice
        if self.result == "win":
            pancakes, xp = MODES[self.mode]["win_pancakes"], XP_PER_WAVE * new_waves + MODES[self.mode]["win_xp"]
        else:
            pancakes, xp = MODES[self.mode]["per_wave"] * new_waves, XP_PER_WAVE * new_waves
        return round(pancakes * mult * boost), round(xp * mult * boost), 0


# ----------------------------------------------------------------------
#  Drawing
# ----------------------------------------------------------------------
def ground_icons(guild) -> dict:
    return {"grass": em(guild, "grass", "🌿"), "sand": em(guild, "Sand", "🟨"), "water": em(guild, "Water", "🟦"),
            "leaves": em(guild, "leaves", "🌳"), "lava": em(guild, "lava", "🔥"), "stone": em(guild, "stone", "⬜"),
            "glow": em(guild, "glowstone", "💡"), "mud": em(guild, "Mud", "⬛"), "nether": em(guild, "Netherrack", "🟥"),
            "snow": em(guild, "Snowy_grass", "⬜"), "ice": em(guild, "ice_grass", "🟦")}


MAP_RULES = {
    "stone": "can't build, blocks shots, slimes walk around it",
    "lava": "40 damage per second to everything on it, slimes and towers",
    "leaves": "hide slimes (a Radar shows them)",
    "glow": "can't build, always lights 5x5",
    "mud": "slows everything on it by 35%, slimes and towers",
    "water": "slows slimes by 20%",
}
MAP_NAMES = {"stone": "Stone", "lava": "Lava", "leaves": "Leaves", "glow": "Glowstone", "mud": "Mud", "water": "Water"}


def map_preview(guild, key) -> str:
    """The empty field of a map, as it will look, with a line for each special block."""
    m, icons = MAPS[key], ground_icons(guild)
    lines = [dirt(guild) * COLS + f"  {DIRT_LABEL}"]
    present = []
    for row in range(m["grass"] - 1, -1, -1):
        cells = []
        for col in range(COLS):
            kind = terrain(key, col, row) or "grass"
            cells.append(icons[kind])
            if kind in MAP_RULES and kind not in present:
                present.append(kind)
        lines.append("".join(cells) + f"  **{ROW_LETTERS[row]}**")
    lines.append("**------------ BASE ------------**")
    for kind in present:
        lines.append(f"{icons[kind]} **{MAP_NAMES[kind]}**: {MAP_RULES[kind]}")
    if m.get("dark"):
        lines.append("🌙 **Always night**: you only see around your towers")
    if m.get("pace", 1) < 1:
        lines.append(f"⚡ Slimes are {round((1 - m['pace']) * 100)}% faster here")
    return "\n".join(lines)


def draw_board(guild, e) -> str:
    icons = ground_icons(guild)
    grass, dirt_icon = icons["grass"], dirt(guild)
    water, gold_icon, hidden_icon = em(guild, "Water", "🟦"), em(guild, "Gold", "🟨"), em(guild, "hidden", "⬛")
    lines = []
    alert = e.radar_alert()
    if alert:                                           # Radar: a warning above the column of the next boss
        lines.append("".join("⚠️" if c == alert[1] else "⬛" for c in range(COLS)))
    lines.append("".join(f"{n}️⃣" for n in range(1, COLS + 1)))
    lit = e.lit()
    gold = gold_zone(e.towers, e.map_key)
    for row in range(e.rows - 1, -1, -1):
        cells = []
        for col in range(COLS):
            s = e.slime_at(col, row)
            t = e.towers.get((col, row))
            kind = terrain(e.map_key, col, row)
            ground = icons[kind] if kind else grass if row < e.grass else dirt_icon
            if (col, row) in e.dirt_cells:
                ground = dirt_icon
            elif water_slow(e.towers, col, row):
                ground = water
            elif (col, row) in gold:
                ground = gold_icon
            if t:
                cell = tower_icon(guild, t.key)
            elif (col, row) in e.gifts:
                cell = "🎁"
            elif lit is not None and (col, row) not in lit:
                cell = hidden_icon                      # Night / darkness: you only see around your towers
            elif s and not e.hides(s):
                cell = slime_icon(guild, s.kind)
            elif e.map_key == "snow" and (col, row) == TREE_CELL:
                cell = tower_icon(guild, "tree")
            else:
                cell = ground
            cells.append(cell)
        label = f"**{ROW_LETTERS[row]}**" if row < e.grass else DIRT_LABEL
        lines.append("".join(cells) + f"  {label}")
    lines.append("**------------ BASE ------------**")
    return "\n".join(lines)


def base_text(e) -> str:
    """Base health, or the gifts you still have on the Snow Map."""
    return f"🎁 **{len(e.gifts)}/{GIFT_COUNT}**" if e.map_key == "snow" else f"💗 **{e.base_hp}**"


def wave_label(e: Engine) -> str:
    total = MODES[e.mode]["waves"]
    return f"{e.wave}/{total}" if total else str(e.wave)


def match_embed(guild, game) -> discord.Embed:
    e = game.engine
    text = draw_board(guild, e)
    if game.is_coop:
        wallets = " · ".join(f"{m.display_name}: {burger(guild)} **{e.wallet(m.id)}** ({e.used_slots(m.id)}/{e.limit_for(m.id)})"
                             for m in game.members)
        text += f"\n{base_text(e)}  |  WAVE **{wave_label(e)}**\n{wallets}"
    else:
        text += (f"\n{base_text(e)}  |  WAVE **{wave_label(e)}**  |  {burger(guild)} **{e.burgers}**"
                 f"  |  🔒 {e.used_slots()}/{e.tower_limit}")
    if e.night or MAPS[e.map_key].get("dark"):
        text += "  |  🌙 **NIGHT**"
    elif e.dark > 0:
        text += f"  |  🌑 **{math.ceil(e.dark)}s**"
    embed = discord.Embed(title=f"Niko's Slime Defense · {MODES[e.mode]['name']} · {MAPS[e.map_key]['name']} · x{game.speed}",
                          description=text, colour=COLOUR)
    alert = e.radar_alert()
    if alert:
        embed.add_field(name="📡 Radar", value=f"{SLIMES[alert[0]]['name']} is coming from column {alert[1] + 1}!", inline=False)
    lit = e.lit()
    seen = [s for s in e.slimes if (lit is None or (s.col, s.row) in lit) and not e.hides(s)]
    if seen:
        ordered = sorted(seen, key=lambda s: s.row)
        parts = [f"`{s.col + 1}{row_label(e.grass, s.row)}` {slime_icon(guild, s.kind)} {s.hp}/{s.max_hp}{' 🧊' if s.frozen > 0 else ''}{' 🛡️' if s.shielded else ''}" for s in ordered[:12]]
        if len(ordered) > 12:
            parts.append(f"+{len(ordered) - 12} more")
        embed.add_field(name=f"{slime_icon(guild, 'classic')} Slime HP", value=" · ".join(parts), inline=False)
    elif e.slimes:
        embed.add_field(name=f"{slime_icon(guild, 'classic')} Slime HP", value="🌙 *You can't see them right now... Build towers (or a Radar) to light the way*", inline=False)
    if e.towers:
        parts = [f"`{c + 1}{row_label(e.grass, r)}` {tower_icon(guild, t.key)} "
                 f"{'trap' if TOWERS[t.key].get('trap') else t.hp}"
                 f"{(' · ' + game.member_by_id[t.owner_id].display_name) if game.is_coop and t.owner_id in game.member_by_id else ''}"
                 for (c, r), t in sorted(e.towers.items())]
        value = " · ".join(parts)
        embed.add_field(name="Tower HP", value=value if len(value) <= 1024 else value[:1000].rsplit(" · ", 1)[0] + " …", inline=False)
    if game.paused:
        status = "⏸️ Paused"
    elif e.in_wave:
        status = f"Wave in progress, {len(e.queue)} slimes still coming"
    else:
        next_wave = e.wave + 1
        coming = ", ".join(f"{n}x {SLIMES[k]['name']} ({e.slime_hp(k, next_wave)} HP)"
                           for k, n in e.composition(next_wave).items() if n)
        action = f"Auto-start is on, next wave in {AUTO_DELAY}s" if game.auto else "Build, then press Start wave"
        status = f"{action}. Next: {coming}"
    embed.set_footer(text=status[:2000])
    return embed


# ----------------------------------------------------------------------
#  One running match
# ----------------------------------------------------------------------
class Game:
    def __init__(self, member, channel, engine, speed=DEFAULT_SPEED, members=None, coop_type=1, thread=None):
        self.speed = speed
        self.member, self.guild, self.channel, self.engine = member, member.guild, channel, engine
        self.members = list(members or [member])
        self.member_by_id = {m.id: m for m in self.members}
        self.coop_type = coop_type if len(self.members) > 1 or coop_type > 1 else 1
        self.is_coop = self.coop_type in (2, 3)
        self.coop_reward_mult = 1.2 if self.coop_type == 2 else 1.5 if self.coop_type == 3 else 1.0
        self.thread = thread
        self.paused = False
        self.auto = False                                # Auto-start waves
        self.auto_left = AUTO_DELAY
        self.message = None
        self.pause_message = None
        self.dirty = False
        self.over = False
        self.last_action = time.time()
        self.lock = asyncio.Lock()
        self.wake = asyncio.Event()                      # "the picture is out of date", wakes the render loop
        self.task = None                                 # the battle
        self.render_task = None                          # the picture, runs on its own so the battle never waits for Discord
        self.view = MatchView(self)                      # one view for the whole match

    @property
    def key(self):
        return self.guild.id, self.member.id

    def request_render(self):
        """Never waits: the render loop does the Discord call."""
        self.dirty = True
        self.wake.set()

    async def render(self):
        if self.over or self.message is None:
            return
        async with self.lock:
            if self.over:
                return
            self.dirty = False
            sig = self.view.signature()
            kwargs = {"embed": match_embed(self.guild, self)}
            if sig != self.view.sent_sig:                # buttons only travel when something about them changed
                self.view.apply()
                kwargs["view"] = self.view
            try:
                await asyncio.wait_for(self.message.edit(**kwargs), timeout=20)
                self.view.sent_sig = sig
            except discord.NotFound:
                self.message = None
            except (discord.HTTPException, asyncio.TimeoutError):
                self.dirty = True                        # try again with the next tick

    async def render_loop(self):
        try:
            while not self.over:
                await self.wake.wait()
                self.wake.clear()
                if self.over:
                    return
                try:
                    await self.render()
                except asyncio.CancelledError:
                    raise
                except Exception as error:
                    self.dirty = True
                    print(f"TDS render failed: {error!r}")
                await asyncio.sleep(RENDER_EVERY)         # Discord rate limit
        except asyncio.CancelledError:
            raise

    async def run(self):
        try:
            while not self.over:
                await asyncio.sleep(TICK / self.speed)
                if self.over:
                    return
                if self.message is None or self.guild.get_channel(self.channel.id) is None:
                    await self.finish(forced=True)
                    return
                if not self.paused and self.engine.in_wave:
                    self.last_action = time.time()
                    if self.engine.step() or not self.engine.in_wave:
                        self.dirty = True
                    if not self.engine.in_wave:
                        self.auto_left = AUTO_DELAY
                        if not self.engine.result:
                            save_checkpoint(self)                    # a wave is cleared: the state to recover from
                        await self.announce_rewards()
                elif self.auto and not self.paused and not self.engine.result:
                    self.auto_left -= TICK / self.speed          # real seconds, whatever the speed
                    if self.auto_left <= 0 and self.engine.start_wave():
                        self.auto_left = AUTO_DELAY
                        self.dirty = True
                elif time.time() - self.last_action > IDLE_LIMIT:
                    await self.finish(forced=True)
                    return
                if self.engine.result:
                    await self.finish()
                    return
                if self.dirty:
                    self.wake.set()                        # also retries a failed edit
        except asyncio.CancelledError:
            raise
        except Exception as error:                      # never leave a stuck match behind
            print(f"TDS match crashed: {error!r}")
            await self.finish(forced=True)

    async def announce_rewards(self):
        for member in self.members:
            for key in unlock_milestones(self.guild.id, member.id, self.engine):
                try:
                    await self.channel.send(f"🎉 {member.mention} unlocked **{TOWERS[key]['name']}** "
                                            f"{tower_icon(self.guild, key)}! You can take it into your next match.")
                except discord.HTTPException as error:
                    print(f"TDS reward message failed: {error!r}")

    async def set_paused(self, value: bool):
        self.paused = value
        self.last_action = time.time()
        if not value and self.pause_message:
            try: await self.pause_message.delete()
            except discord.HTTPException: pass
            self.pause_message = None
        self.request_render()

    async def finish(self, forced=False):
        if self.over:
            return
        self.over = True                                 # set before any await: rewards are paid once
        if self.render_task and self.render_task is not asyncio.current_task():
            self.render_task.cancel()
        self.view.stop()
        e = self.engine
        if forced and not e.result:
            if e.in_wave or not e.history:                # quit in the middle of a wave (or before the first)
                e.history.append(Snapshot(e))
            e.result, e.in_wave = "loss", False
        for member in self.members:
            GAMES.pop((self.guild.id, member.id), None)
        try:
            await self._finish_rest(e)
        except Exception as error:                       # whatever happens, the channel must still go away
            print(f"TDS finish failed: {error!r}")
        finally:
            asyncio.create_task(close_channel(self.channel, CLOSE_AFTER))

    async def _finish_rest(self, e):
        if self.is_coop:
            await self._finish_coop_rest(e)
            return
        gid, uid = self.guild.id, self.member.id
        repeat = e.mode == "christmas" and has_flag(gid, uid, "christmas_clear")
        pancakes, xp, mups = e.rewards(repeat)
        add_pancakes(gid, uid, pancakes)
        mark_paid(gid, uid, e.cleared)
        if mups:
            try: _db.add_currency(gid, uid, mups, 0)
            except Exception as error: print(f"TDS mups failed: {error!r}")
        if xp:
            try: await _give_xp(self.member, xp)
            except Exception as error: print(f"TDS xp failed: {error!r}")
        new_tower = None
        if e.perfect():                                     # every gift saved: the Golden Gift tower, once
            set_flag(gid, uid, "christmas_clear")
            if "goldgift" not in owned_towers(gid, uid):
                _db.conn.execute("INSERT OR IGNORE INTO tds_towers (guild_id, user_id, tower) VALUES (?, ?, ?)",
                                 (gid, uid, "goldgift"))
                _db.conn.commit()
                new_tower = "goldgift"
        if e.mode == "endless" and e.cleared > 0 and MAPS[e.map_key].get("tier") == LEADERBOARD_TIER:
            try: record_endless(self.guild.id, self.member.id, e.cleared)
            except Exception as error: print(f"TDS leaderboard failed: {error!r}")
        g = self.guild
        title = "TRIUMPH" if e.result == "win" else "LOSS"
        waves = "All Cleared" if e.result == "win" else (
            f"{e.cleared}/{MODES[e.mode]['waves']}" if MODES[e.mode]["waves"] else str(e.cleared))
        summary = f"{pancake(g)} Pancakes: **+{pancakes}**\n✨ XP: **+{xp}**\n"
        if e.mode == "christmas":
            summary += f"🎁 Gifts saved: **{len(e.gifts)}/{GIFT_COUNT}**\n🪙 Mups: **+{mups}**\n"
            if repeat:
                summary += f"*Repeated clear: rewards x{REPEAT_SCALE:g}*\n"
            if new_tower:
                summary += f"🎉 New tower: {tower_icon(g, new_tower)} **{TOWERS[new_tower]['name']}**!\n"
            summary += f"🎚️ Mode: **{MODES[e.mode]['name']}**\n🌊 Waves: **{waves}**"
        else:
            summary += (f"🎚️ Mode: **{MODES[e.mode]['name']}**\n🗺️ Map: **{MAPS[e.map_key]['name']}** "
                        f"(reward x{MAPS[e.map_key]['reward']:g})\n🌊 Waves: **{waves}**")
        if e.gold_bonus():
            summary += f"\n🟡 Golden Gift bonus: **+{round(e.gold_bonus() * 100)}%**"
        result = discord.Embed(title=f"{coin(g)} {title} {coin(g)}", description=summary, colour=COLOUR)
        async def say_result():
            async with self.lock:
                if self.pause_message:
                    try: await self.pause_message.delete()
                    except discord.HTTPException: pass
                try:
                    if self.message:
                        await self.message.edit(embed=match_embed(g, self), view=None)
                    await self.channel.send(content=self.member.mention, embed=result, view=LeaveView(self.member.id))
                except discord.HTTPException:
                    pass
        try:
            await asyncio.wait_for(say_result(), timeout=60)
        except asyncio.TimeoutError:
            print("TDS finish: Discord was too slow, going on")
        log = g.get_channel(LOG_CHANNEL_ID)
        if log:
            loadout = "\n".join(f"{tower_icon(g, k)} {TOWERS[k]['name']}" for k in e.loadout)
            footer = f"{summary}\n\n**Loadout:**\n{loadout}"
            pages = [(snap.wave, f"{draw_board(g, snap)}\n{base_text(snap)}  |  "
                                 f"{'WAVE **%d**' % snap.wave if snap.wave else '**Before wave 1**'}"
                                 f"\n\n{self.member.mention}'s game\n{footer}") for snap in e.history]
            last = len(pages) - 1                          # the last wave is shown first
            entry = history_embed(f"{coin(g)} {title} {coin(g)}", pages[last][1], last, len(pages))
            try:
                message = await log.send(embed=entry, view=HistoryView(last, len(pages)),
                                         allowed_mentions=discord.AllowedMentions.none())
                _db.conn.executemany("INSERT OR REPLACE INTO tds_history (message_id, page, wave, text) VALUES (?, ?, ?, ?)",
                                     [(message.id, n, wave, text) for n, (wave, text) in enumerate(pages)])
                _db.conn.commit()
            except Exception as error:
                print(f"TDS log failed: {error!r}")


    async def _finish_coop_rest(self, e):
        """Pays each co-op member independently and records a team Endless result once."""
        gid = self.guild.id
        payouts = []
        for member in self.members:
            uid = member.id
            repeat = e.mode == "christmas" and has_flag(gid, uid, "christmas_clear")
            pancakes, xp, mups = e.rewards(repeat)
            pancakes = round(pancakes * self.coop_reward_mult)
            xp = round(xp * self.coop_reward_mult)
            mups = round(mups * self.coop_reward_mult)
            add_pancakes(gid, uid, pancakes)
            mark_paid(gid, uid, e.cleared)
            if mups:
                try: _db.add_currency(gid, uid, mups, 0)
                except Exception as error: print(f"TDS co-op mups failed: {error!r}")
            if xp:
                try: await _give_xp(member, xp)
                except Exception as error: print(f"TDS co-op XP failed: {error!r}")
            new_tower = None
            if e.perfect():
                set_flag(gid, uid, "christmas_clear")
                if "goldgift" not in owned_towers(gid, uid):
                    _db.conn.execute("INSERT OR IGNORE INTO tds_towers (guild_id, user_id, tower) VALUES (?, ?, ?)",
                                     (gid, uid, "goldgift"))
                    _db.conn.commit()
                    new_tower = "goldgift"
            payouts.append((member, pancakes, xp, mups, repeat, new_tower))

        if e.mode == "endless" and e.cleared > 0 and MAPS[e.map_key].get("tier") == LEADERBOARD_TIER:
            try: record_coop_endless(gid, self.coop_type, [m.id for m in self.members], e.cleared)
            except Exception as error: print(f"TDS co-op leaderboard failed: {error!r}")

        title = "TRIUMPH" if e.result == "win" else "LOSS"
        waves = "All Cleared" if e.result == "win" else (
            f"{e.cleared}/{MODES[e.mode]['waves']}" if MODES[e.mode]["waves"] else str(e.cleared))
        lines = [f"**Co-op: {'Duo' if self.coop_type == 2 else 'Trio'}**",
                 f"Mode: **{MODES[e.mode]['name']}**", f"Map: **{MAPS[e.map_key]['name']}**",
                 f"Waves: **{waves}**", f"Team reward bonus: **x{self.coop_reward_mult:g}**", "", "**Player rewards**"]
        for member, pancakes, xp, mups, repeat, new_tower in payouts:
            lines.append(f"{member.mention}: {pancake(self.guild)} **+{pancakes}** · ✨ XP **+{xp}**")
            if e.mode == "christmas":
                lines.append(f"  🎁 Gifts saved: **{len(e.gifts)}/{GIFT_COUNT}** · 🪙 Mups **+{mups}**")
                if repeat: lines.append("  *Repeated clear: rewards x0.5*")
                if new_tower: lines.append(f"  🎉 New tower: {tower_icon(self.guild, new_tower)} **{TOWERS[new_tower]['name']}**")
        result = discord.Embed(title=f"{coin(self.guild)} {title} {coin(self.guild)}",
                               description="\n".join(lines), colour=COLOUR)
        team_mentions = " ".join(m.mention for m in self.members)
        try:
            if self.pause_message:
                try: await self.pause_message.delete()
                except discord.HTTPException: pass
            if self.message:
                await self.message.edit(embed=match_embed(self.guild, self), view=None)
            await self.channel.send(content=team_mentions, embed=result,
                                    view=LeaveView(self.member.id, allowed_ids={m.id for m in self.members}),
                                    allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException:
            pass

        log = self.guild.get_channel(LOG_CHANNEL_ID)
        if log:
            team_names = ", ".join(m.display_name for m in self.members)
            loadouts = "\n".join(f"{m.display_name}: " + " ".join(tower_icon(self.guild, k)
                                for k in e.loadout_for(m.id)) for m in self.members)
            footer = f"{result.description}\n\n**Team:** {team_names}\n**Loadouts:**\n{loadouts}"
            pages = [(snap.wave, f"{draw_board(self.guild, snap)}\n{base_text(snap)}  |  **WAVE {snap.wave}**\n\n"
                                 f"**Co-op match:** {team_names}\n{footer}") for snap in e.history]
            if pages:
                last = len(pages) - 1
                try:
                    message = await log.send(embed=history_embed(f"{coin(self.guild)} {title} {coin(self.guild)}",
                                                                  pages[last][1], last, len(pages)),
                                             view=HistoryView(last, len(pages)),
                                             allowed_mentions=discord.AllowedMentions.none())
                    _db.conn.executemany("INSERT OR REPLACE INTO tds_history (message_id, page, wave, text) VALUES (?, ?, ?, ?)",
                                         [(message.id, n, wave, text) for n, (wave, text) in enumerate(pages)])
                    _db.conn.commit()
                except Exception as error:
                    print(f"TDS co-op log failed: {error!r}")


async def close_channel(channel, delay=0):
    if delay:
        await asyncio.sleep(delay)
    try:
        await channel.delete(reason="NSD match finished")
    except discord.NotFound:
        pass
    except discord.HTTPException as error:
        print(f"TDS could not delete a channel: {error!r}")
        return
    _db.conn.execute("DELETE FROM tds_channels WHERE channel_id=?", (channel.id,))
    _db.conn.commit()


# ----------------------------------------------------------------------
#  Views
# ----------------------------------------------------------------------
def button(view, label, callback, style=discord.ButtonStyle.secondary, row=None, disabled=False, custom_id=None, emoji=None):
    kwargs = dict(label=label, style=style, row=row, disabled=disabled, emoji=emoji)
    if custom_id:
        kwargs["custom_id"] = custom_id
    item = discord.ui.Button(**kwargs)
    item.callback = callback
    view.add_item(item)
    return item


class OwnedView(discord.ui.View):
    def __init__(self, owner_id, timeout=300):
        super().__init__(timeout=timeout)
        self.owner_id = owner_id

    async def interaction_check(self, interaction):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("This is not your menu!", ephemeral=True)
            return False
        return True


class MatchView(OwnedView):
    """One view for the whole match; co-op actions are checked against the participant list."""

    async def interaction_check(self, interaction):
        if interaction.user.id not in self.game.member_by_id:
            await interaction.response.send_message("You are not a player in this match!", ephemeral=True)
            return False
        return True

    def __init__(self, game: Game):
        super().__init__(game.member.id, timeout=None)
        self.game = game
        self.sent_sig = None
        gid, uid = game.key
        button(self, "Place tower", self.place, discord.ButtonStyle.success)
        self.remove_btn = button(self, "Remove tower", self.remove) if any(
            has_remove_tool(gid, m.id) for m in game.members) else None
        self.start_btn = button(self, "Start wave", self.start, discord.ButtonStyle.primary)
        self.pause_btn = button(self, "Pause", self.pause)
        button(self, "End match", self.end, discord.ButtonStyle.danger)
        self.bait_btn = (button(self, "Golden Bait", self.bait, discord.ButtonStyle.secondary,
                                emoji=slime_icon(game.guild, "golden")) if any(
                                    has_bait(gid, m.id) for m in game.members) else None)
        self.auto_btn = button(self, "Auto-start: OFF", self.auto)
        self.apply()

    def states(self):
        g, e = self.game, self.game.engine
        return {
            "remove": not any(not TOWERS[t.key].get("hidden") and
                              (not g.is_coop or has_remove_tool(g.guild.id, t.owner_id)) for t in e.towers.values()),
            "start": e.in_wave or g.paused or e.result is not None,
            "pause": g.paused,
            "auto": g.auto,
            "bait": (not e.in_wave or g.paused or (not g.is_coop and e.bait_used)),
        }

    def signature(self):
        return tuple(self.states().values())

    def apply(self):
        st = self.states()
        if self.remove_btn: self.remove_btn.disabled = st["remove"]
        self.start_btn.disabled = st["start"]
        self.pause_btn.disabled = st["pause"]
        if self.bait_btn: self.bait_btn.disabled = st["bait"]
        self.auto_btn.label = f"Auto-start: {'ON' if st['auto'] else 'OFF'}"
        self.auto_btn.style = discord.ButtonStyle.success if st["auto"] else discord.ButtonStyle.secondary

    async def place(self, i):
        if self.game.over:
            await i.response.send_message("The match is over.", ephemeral=True); return
        self.game.last_action = time.time()
        view = PickTowerView(self.game, owner_id=i.user.id)
        await i.response.send_message(view.text(), view=view, ephemeral=True)

    async def remove(self, i):
        if self.game.over or not has_remove_tool(self.game.guild.id, i.user.id):
            await i.response.send_message("You don't have the Remove Tool or the match is over.", ephemeral=True); return
        if not any(not TOWERS[t.key].get("hidden") and
                   (not self.game.is_coop or t.owner_id == i.user.id)
                   for t in self.game.engine.towers.values()):
            await i.response.send_message("You have no towers to remove.", ephemeral=True); return
        self.game.last_action = time.time()
        view = RemoveView(self.game, i.user.id)
        await i.response.send_message(view.text(), view=view, ephemeral=True)

    async def start(self, i):
        await i.response.defer()
        if not self.game.over and not self.game.paused and self.game.engine.start_wave():
            self.game.last_action = time.time()
            self.game.request_render()

    async def auto(self, i):
        await i.response.defer()
        if self.game.over:
            return
        self.game.auto = not self.game.auto
        self.game.auto_left = AUTO_DELAY
        self.game.last_action = time.time()
        self.game.request_render()

    async def bait(self, i):
        if self.game.over or self.game.paused or not has_bait(self.game.guild.id, i.user.id) or not self.game.engine.summon_golden(i.user.id):
            await i.response.send_message("Use your Golden Bait during a wave (once per match)!", ephemeral=True); return
        await i.response.defer()
        self.game.last_action = time.time()
        self.game.request_render()

    async def pause(self, i):
        if i.user.id != self.game.member.id:
            await i.response.send_message("Only the match creator can pause the game.", ephemeral=True); return
        await i.response.defer()
        if self.game.over or self.game.paused:
            return
        await self.game.set_paused(True)
        self.game.pause_message = await self.game.channel.send(
            "⏸️ **You paused your game!**\n*Click below to resume*", view=ResumeView(self.game))

    async def end(self, i):
        if i.user.id != self.game.member.id:
            await i.response.send_message("Only the match creator can end the game.", ephemeral=True); return
        if self.game.over:
            await i.response.send_message("The match is over.", ephemeral=True); return
        self.game.paused = True
        self.game.request_render()
        await i.response.send_message("⏸️ **GAME PAUSED**, do you want to quit?",
                                      view=QuitView(self.game))


class ResumeView(OwnedView):
    def __init__(self, game):
        super().__init__(game.member.id, timeout=None)
        self.game = game
        button(self, "Resume", self.resume, discord.ButtonStyle.success)

    async def resume(self, i):
        await i.response.defer()
        await self.game.set_paused(False)


class QuitView(OwnedView):
    def __init__(self, game):
        super().__init__(game.member.id, timeout=None)
        self.game = game
        button(self, "Yes", self.yes, discord.ButtonStyle.danger)
        button(self, "No", self.no, discord.ButtonStyle.success)

    async def yes(self, i):
        self.stop()
        await i.response.defer()
        try: await i.message.delete()
        except discord.HTTPException: pass
        await self.game.finish(forced=True)

    async def no(self, i):
        self.stop()
        await i.response.defer()
        try: await i.message.delete()
        except discord.HTTPException: pass
        if self.game.pause_message is None:      # keep a manual pause as it was
            await self.game.set_paused(False)


class RemoveView(OwnedView):
    """Pick one of the current player's placed towers to remove."""

    def __init__(self, game, owner_id=None):
        super().__init__(owner_id or game.member.id, timeout=180)
        self.game = game
        placed = sorted(((spot, t) for spot, t in game.engine.towers.items()
                         if not TOWERS[t.key].get("hidden") and
                         (not game.is_coop or t.owner_id == self.owner_id)),
                        key=lambda item: (item[0][1], item[0][0]))
        for n in range(0, len(placed), 25):
            menu = discord.ui.Select(placeholder="Pick a tower to remove" + (" (more)" if n else ""), options=[
                discord.SelectOption(label=f"{c + 1}{row_label(game.engine.grass, r)} {TOWERS[t.key]['name']}", value=f"{c}:{r}",
                                     description=f"HP {t.hp} · refund {int(TOWERS[t.key]['cost'] * REMOVE_REFUND)} burgers")
                for (c, r), t in placed[n:n + 25]])
            menu.callback = self.pick(menu)
            self.add_item(menu)

    def text(self, note=""):
        g = self.game.guild
        cash = self.game.engine.wallet(self.owner_id) if self.game.is_coop else self.game.engine.burgers
        return (f"{note}\n" if note else "") + f"{burger(g)} **{cash}**\n**Which tower do you want to remove?**"

    def pick(self, menu):
        async def callback(i):
            col, row = map(int, menu.values[0].split(":"))
            refund = None if self.game.over else self.game.engine.remove(col, row, self.owner_id)
            note = "⚠️ That tower is already gone." if refund is None else f"✅ Removed **{col + 1}{row_label(self.game.engine.grass, row)}**, +{refund} burgers."
            if self.game.over or not any(not TOWERS[t.key].get("hidden") and
                                          (not self.game.is_coop or t.owner_id == self.owner_id)
                                          for t in self.game.engine.towers.values()):
                await i.response.edit_message(content=note, view=None)
            else:
                view = RemoveView(self.game, self.owner_id)
                await i.response.edit_message(content=view.text(note), view=view)
            self.game.last_action = time.time()
            self.game.request_render()
        return callback


class PickTowerView(OwnedView):
    """Step 1: tower. Step 2: column. Step 3: row (only free spots are clickable)."""

    def __init__(self, game, tower=None, col=None, owner_id=None):
        super().__init__(owner_id or game.member.id, timeout=180)
        self.game, self.tower, self.col = game, tower, col
        g, e = game.guild, game.engine
        if tower is None:
            for key in e.loadout_for(self.owner_id):
                button(self, f"{TOWERS[key]['name']} - {TOWERS[key]['cost']}", self.go(tower=key),
                       discord.ButtonStyle.primary, emoji=tower_icon(g, key))
        elif col is None:
            for c in range(COLS):
                button(self, str(c + 1), self.go(tower=tower, col=c), discord.ButtonStyle.primary, row=c // 4)
            button(self, "Back", self.go(), row=2)
        else:
            spots = list(range(e.grass - 1, -1, -1))
            for n, r in enumerate(spots):
                taken = not e.can_build(col, r)
                button(self, f"{col + 1}{ROW_LETTERS[r]}", self.build(r), discord.ButtonStyle.success,
                       row=n // 5, disabled=taken)
            button(self, "Back", self.go(tower=tower), row=len(spots) // 5)

    def text(self, note=""):
        g, e = self.game.guild, self.game.engine
        head = f"{note}\n" if note else ""
        cash = e.wallet(self.owner_id) if self.game.is_coop else e.burgers
        limit = e.limit_for(self.owner_id) if self.game.is_coop else e.tower_limit
        used = e.used_slots(self.owner_id if self.game.is_coop else None)
        head += f"{burger(g)} **{cash}**  |  🔒 {used}/{limit}\n"
        if self.tower is None:
            return head + "**Pick a tower to place!**"
        name = f"{tower_icon(g, self.tower)} {TOWERS[self.tower]['name']}"
        if self.col is None:
            return head + f"{name}: **pick a column (1-7)**"
        return head + f"{name}, column {self.col + 1}: **pick a row** ({ROW_LETTERS[e.grass - 1]} is the top, A is next to the base)"

    def go(self, tower=None, col=None):
        async def callback(i):
            view = PickTowerView(self.game, tower, col, self.owner_id)
            await i.response.edit_message(content=view.text(), view=view)
        return callback

    def build(self, row):
        async def callback(i):
            if self.game.over:
                await i.response.edit_message(content="The match is over.", view=None); return
            error = self.game.engine.place(self.tower, self.col, row, self.owner_id)
            if error:
                view = PickTowerView(self.game, self.tower, self.col, self.owner_id)
                await i.response.edit_message(content=view.text(f"⚠️ {error}"), view=view); return
            self.game.last_action = time.time()
            # stay on the same tower, so building several in a row is quick
            view = PickTowerView(self.game, self.tower, owner_id=self.owner_id)
            await i.response.edit_message(content=view.text(f"✅ Placed at **{self.col + 1}{ROW_LETTERS[row]}**!"), view=view)
            self.game.request_render()
        return callback


class LeaveView(OwnedView):
    def __init__(self, owner_id, allowed_ids=None):
        super().__init__(owner_id, timeout=None)
        self.allowed_ids = set(allowed_ids or {owner_id})
        button(self, "Leave", self.leave, discord.ButtonStyle.danger)

    async def interaction_check(self, interaction):
        if interaction.user.id not in self.allowed_ids:
            await interaction.response.send_message("You are not a player in this match!", ephemeral=True)
            return False
        return True

    async def leave(self, i):
        await i.response.send_message("Bye bye! Closing the channel...", ephemeral=True)
        await close_channel(i.channel, 2)


# ---------------- start menu ----------------
class StartView(OwnedView):
    def __init__(self, member):
        super().__init__(member.id)
        self.member = member
        gid, uid = member.guild.id, member.id
        self.owned = owned_towers(gid, uid)
        self.bag = upgrade_value("bag", player(gid, uid)["bag"])
        self.mode = "easy"
        self.towers = ["cannon"]
        self.speed = DEFAULT_SPEED
        self.party_size = 1
        self.build()

    def build(self):
        self.clear_items()
        party = discord.ui.Select(placeholder="Pick Solo, Duo or Trio", row=0, options=[
            discord.SelectOption(label=name, value=str(size), default=size == self.party_size,
                                 description=desc)
            for size, name, desc in ((1, "Solo", "Play by yourself"), (2, "Duo", "Play with one teammate"),
                                     (3, "Trio", "Play with two teammates"))])

        def mode_note(m):
            if m.get("event"):
                return "Event · save the gifts"
            return f"{m['waves']} waves" if m["waves"] else "Waves never stop"
        mode = discord.ui.Select(placeholder="Pick a mode", row=1, options=[
            discord.SelectOption(label=m["name"], value=k, default=k == self.mode, description=mode_note(m))
            for k, m in MODES.items() if CHRISTMAS_ENABLED or not m.get("event")])
        towers = discord.ui.Select(placeholder="Pick your towers", row=2, min_values=1,
                                   max_values=min(self.bag, len(self.owned)), options=[
            discord.SelectOption(label=TOWERS[k]["name"], value=k, default=k in self.towers,
                                 description=f"Place cost: {TOWERS[k]['cost']} burgers")
            for k in self.owned])
        speed = discord.ui.Select(placeholder="Pick a game speed", row=3, options=[
            discord.SelectOption(label=f"Speed x{n}", value=str(n), default=n == self.speed) for n in SPEEDS])

        async def party_cb(i):
            self.party_size = int(party.values[0]); self.build()
            await i.response.edit_message(content=self.text(), view=self)
        async def mode_cb(i):
            self.mode = mode.values[0]; self.build()
            await i.response.edit_message(content=self.text(), view=self)
        async def towers_cb(i):
            self.towers = list(towers.values); self.build()
            await i.response.edit_message(content=self.text(), view=self)
        async def speed_cb(i):
            self.speed = int(speed.values[0]); self.build()
            await i.response.edit_message(content=self.text(), view=self)

        party.callback, mode.callback, towers.callback, speed.callback = party_cb, mode_cb, towers_cb, speed_cb
        self.add_item(party); self.add_item(mode); self.add_item(towers); self.add_item(speed)
        button(self, "Create A match", self.confirm, discord.ButtonStyle.success, row=4)

    def text(self):
        names = ", ".join(TOWERS[k]["name"] for k in self.towers)
        where = "Snow Map (event)" if self.mode == "christmas" else "you vote for it after you confirm"
        party = {1: "Solo", 2: "Duo", 3: "Trio"}[self.party_size]
        return (f"**New match**\nType: **{party}**\nMode: **{MODES[self.mode]['name']}**\n"
                f"Map: **{where}**\nSpeed: **x{self.speed}**\n"
                f"Tower bag ({len(self.towers)}/{self.bag}): **{names}**"
                + ("".join(f"\nReward: **{t['name']}**, {milestone_text(k)}" for k, t in TOWERS.items()
                           if t.get("milestone") and k not in self.owned) if self.mode == "endless" else ""))

    async def confirm(self, i):
        key = (i.guild.id, i.user.id)
        if player_is_busy(*key):
            await i.response.send_message("You already have a lobby or running match!", ephemeral=True); return
        self.stop()
        if self.party_size > 1:
            await create_coop_lobby(i, self)
            return
        STARTING.add(key)
        try:
            if self.mode == "christmas":
                await begin_match(i, i.user, self.mode, self.towers, self.speed, "snow", i)
                return
            vote = MapVoteView(i, self.mode, self.towers, self.speed)
            await i.response.edit_message(content=vote.text(), embeds=vote.embeds(), view=vote)
        except Exception:
            STARTING.discard(key)
            raise


def player_is_busy(gid, uid):
    key = (gid, uid)
    return key in GAMES or key in STARTING or key in LOBBY_BY_PLAYER


def coop_profile(gid, member, mode, loadout, wallet_bonus):
    ups = player(gid, member.id)
    start = MODES[mode].get("start_burgers", START_BURGERS)
    return {"loadout": list(loadout), "owned": owned_towers(gid, member.id),
            "burgers": round(start * wallet_bonus),
            "per_wave": round(upgrade_value("wave", ups["wave"]) * wallet_bonus),
            "tower_limit": upgrade_value("limit", ups["limit"]),
            "has_remove": has_remove_tool(gid, member.id), "has_bait": has_bait(gid, member.id),
            "bait_used": False}


class Lobby:
    def __init__(self, guild, creator, mode, speed, party_size, loadout, channel):
        self.guild, self.creator, self.mode, self.speed = guild, creator, mode, speed
        self.party_size, self.channel = party_size, channel
        self.members = {creator.id: {"member": creator, "loadout": list(loadout)}}
        self.message = None
        self.closed = False
        self.starting = False
        self.view = LobbyView(self)

    def text(self):
        name = "Duo" if self.party_size == 2 else "Trio"
        lines = [f"{self.creator.mention}'s Match!", f"Mode: {MODES[self.mode]['name']}",
                 f"Speed: x{self.speed}", "", "Loadouts:"]
        for entry in self.members.values():
            member = entry["member"]
            icons = " ".join(tower_icon(self.guild, key) for key in entry["loadout"])
            lines.append(f"{member.mention}: {icons}")
        lines.append("")
        lines.append(f"{name} · {len(self.members)}/{self.party_size} players")
        return "\n".join(lines)

    def release(self):
        self.closed = True
        self.view.stop()
        for uid in list(self.members):
            LOBBY_BY_PLAYER.pop((self.guild.id, uid), None)
        LOBBIES.pop((self.guild.id, self.creator.id), None)


class LobbyView(discord.ui.View):
    def __init__(self, lobby):
        super().__init__(timeout=300)
        self.lobby = lobby
        button(self, "Join a party", self.join, discord.ButtonStyle.success, row=0)
        button(self, "Start", self.start, discord.ButtonStyle.primary, row=0)
        button(self, "Cancel", self.cancel, discord.ButtonStyle.danger, row=0)
        button(self, "Leave", self.leave, discord.ButtonStyle.secondary, row=1)

    async def join(self, i):
        l = self.lobby
        if l.closed or l.starting:
            await i.response.send_message("This lobby is closed or already starting.", ephemeral=True); return
        if i.user.id == l.creator.id:
            await i.response.send_message("You are the match creator. You are already in the party!", ephemeral=True); return
        if i.user.id in l.members:
            await i.response.send_message("You are already in this party!", ephemeral=True); return
        if len(l.members) >= l.party_size:
            await i.response.send_message("This party is full.", ephemeral=True); return
        if player_is_busy(i.guild.id, i.user.id):
            await i.response.send_message("You already have a lobby or running match!", ephemeral=True); return
        view = CoopLoadoutView(l, i.user)
        await i.response.send_message(view.text(), view=view, ephemeral=True)

    async def start(self, i):
        l = self.lobby
        if i.user.id != l.creator.id:
            await i.response.send_message("Only the match creator can start this party.", ephemeral=True); return
        if l.closed:
            await i.response.send_message("This lobby is closed.", ephemeral=True); return
        if l.starting:
            await i.response.send_message("This party is already starting.", ephemeral=True); return
        l.starting = True
        l.view.stop()
        for uid in l.members:
            STARTING.add((l.guild.id, uid))
        if l.mode == "christmas":
            await i.response.defer()
            await begin_coop_match(l, "snow")
            return
        vote = CoopMapVoteView(l)
        l.vote = vote
        await i.response.edit_message(content=vote.text(), embeds=vote.embeds(), view=vote)

    async def cancel(self, i):
        l = self.lobby
        if i.user.id != l.creator.id:
            await i.response.send_message("Only the match creator can cancel this lobby.", ephemeral=True); return
        if l.closed or l.starting:
            await i.response.send_message("This lobby is already closed or starting.", ephemeral=True); return
        l.release()
        await i.response.edit_message(content="This match lobby was cancelled.", view=None)

    async def leave(self, i):
        l = self.lobby
        if l.starting:
            await i.response.send_message("The match is starting; you can no longer leave this lobby.", ephemeral=True); return
        if l.closed or i.user.id not in l.members:
            await i.response.send_message("You are not in this active lobby.", ephemeral=True); return
        if i.user.id == l.creator.id:
            await i.response.send_message("The creator must use Cancel to close the lobby.", ephemeral=True); return
        l.members.pop(i.user.id, None)
        LOBBY_BY_PLAYER.pop((l.guild.id, i.user.id), None)
        await i.response.edit_message(content="You left the party.", view=None)
        try: await l.message.edit(content=l.text(), view=l.view)
        except discord.HTTPException: pass

    async def on_timeout(self):
        l = self.lobby
        if not l.closed:
            l.release()
            if l.message:
                try: await l.message.edit(content="This match lobby expired after 5 minutes.", view=None)
                except discord.HTTPException: pass


class CoopLoadoutView(OwnedView):
    def __init__(self, lobby, member):
        super().__init__(member.id, timeout=180)
        self.lobby, self.member = lobby, member
        self.owned = owned_towers(lobby.guild.id, member.id)
        self.bag = upgrade_value("bag", player(lobby.guild.id, member.id)["bag"])
        self.selected = ["cannon"]
        self.menu = discord.ui.Select(placeholder="Pick your towers", min_values=1,
                                      max_values=min(self.bag, len(self.owned)), options=[
            discord.SelectOption(label=TOWERS[k]["name"], value=k, default=k in self.selected,
                                 description=f"Place cost: {TOWERS[k]['cost']} burgers") for k in self.owned])
        self.menu.callback = self.pick
        self.add_item(self.menu)
        button(self, "Join Party", self.join_party, discord.ButtonStyle.success, row=1)

    def text(self):
        names = ", ".join(TOWERS[k]["name"] for k in self.selected)
        return f"**Pick a loadout!**\nTower bag ({len(self.selected)}/{self.bag}): **{names}**"

    async def pick(self, i):
        self.selected = list(self.menu.values)
        await i.response.edit_message(content=self.text(), view=self)

    async def join_party(self, i):
        l = self.lobby
        if l.closed or l.starting or player_is_busy(l.guild.id, self.member.id):
            await i.response.edit_message(content="This lobby is closed or you are already busy.", view=None); return
        if len(l.members) >= l.party_size:
            await i.response.edit_message(content="This party is full.", view=None); return
        if self.member.id in l.members:
            await i.response.edit_message(content="You are already in this party.", view=None); return
        l.members[self.member.id] = {"member": self.member, "loadout": list(self.selected)}
        LOBBY_BY_PLAYER[(l.guild.id, self.member.id)] = l
        self.stop()
        await i.response.edit_message(content="You joined the party!", view=None)
        try: await l.message.edit(content=l.text(), view=l.view)
        except discord.HTTPException: pass


class CoopMapVoteView(discord.ui.View):
    def __init__(self, lobby):
        super().__init__(timeout=VOTE_TIME)
        self.lobby = lobby
        self.skips = MAX_SKIPS
        self.pool = [k for k, m in MAPS.items() if not m.get("event")]
        self.options = random.sample(self.pool, 3)
        self.deadline = int(time.time()) + VOTE_TIME
        self.build()

    async def interaction_check(self, i):
        if i.user.id != self.lobby.creator.id:
            await i.response.send_message("Only the match creator can pick the map.", ephemeral=True)
            return False
        return True

    def text(self):
        return (f"**Vote for the map!** If you don't pick, a random one of these is chosen <t:{self.deadline}:R>.\n"
                f"Mode: **{MODES[self.lobby.mode]['name']}** · Speed: **x{self.lobby.speed}**")

    def embeds(self):
        result = []
        for key in self.options:
            m = MAPS[key]
            embed = discord.Embed(title=f"{m['name']} · {m['tier'].title()}",
                                  description=map_preview(self.lobby.guild, key), colour=COLOUR)
            embed.set_footer(text=f"{m['grass']} build rows · reward x{m['reward']:g}")
            result.append(embed)
        return result

    def build(self):
        self.clear_items()
        for key in self.options:
            async def pick(i, map_key=key):
                self.stop()
                await i.response.edit_message(content="Creating your co-op match...", embeds=[], view=None)
                await begin_coop_match(self.lobby, map_key)
            button(self, f"Play {MAPS[key]['name']}", pick, discord.ButtonStyle.primary, row=0)
        button(self, f"Skip ({self.skips} left)", self.skip, discord.ButtonStyle.secondary,
               row=1, disabled=self.skips <= 0)

    async def skip(self, i):
        if self.skips <= 0:
            await i.response.send_message("No skips left!", ephemeral=True); return
        self.skips -= 1
        self.options = random.sample([k for k in self.pool if k not in self.options], 3)
        self.deadline = int(time.time()) + VOTE_TIME
        self.build()
        await i.response.edit_message(content=self.text(), embeds=self.embeds(), view=self)

    async def on_timeout(self):
        if not self.lobby.closed:
            try: await self.lobby.message.edit(content="Map vote timed out. Creating your match...", embeds=[], view=None)
            except discord.HTTPException: pass
            await begin_coop_match(self.lobby, random.choice(self.options))


async def create_coop_lobby(interaction, start_view):
    guild = interaction.guild
    channel = guild.get_channel(LOG_CHANNEL_ID)
    if channel is None:
        await interaction.response.send_message("The match lobby channel is unavailable. Please tell an admin.", ephemeral=True)
        return
    lobby = Lobby(guild, interaction.user, start_view.mode, start_view.speed, start_view.party_size,
                  start_view.towers, channel)
    key = (guild.id, interaction.user.id)
    if player_is_busy(*key):
        await interaction.response.send_message("You already have a lobby or running match!", ephemeral=True)
        return
    STARTING.add(key)  # reserve the creator while the lobby message is being created
    try:
        lobby.message = await channel.send(content=lobby.text(), view=lobby.view,
                                           allowed_mentions=discord.AllowedMentions(users=True))
    except discord.HTTPException as error:
        STARTING.discard(key)
        print(f"TDS lobby creation failed: {error!r}")
        await interaction.response.send_message("I couldn't create the party lobby. Please tell an admin.", ephemeral=True)
        return
    LOBBIES[key] = lobby
    LOBBY_BY_PLAYER[key] = lobby
    STARTING.discard(key)
    await interaction.response.edit_message(content=f"Your party lobby is ready in {channel.mention}.", view=None)


async def begin_coop_match(lobby, map_key):
    if lobby.closed:
        return None
    members = [entry["member"] for entry in lobby.members.values()]
    bonus = 1.2 if lobby.party_size == 2 else 1.35
    profiles = {entry["member"].id: coop_profile(lobby.guild.id, entry["member"], lobby.mode,
                                                 entry["loadout"], bonus)
                for entry in lobby.members.values()}
    try:
        game = await start_game(lobby.creator, lobby.mode, lobby.members[lobby.creator.id]["loadout"],
                                lobby.speed, map_key, members=members, coop_type=lobby.party_size,
                                coop_profiles=profiles)
    except Exception as error:
        print(f"TDS co-op match creation failed: {error!r}")
        for m in members: STARTING.discard((lobby.guild.id, m.id))
        lobby.release()
        if lobby.message:
            try: await lobby.message.edit(content="I couldn't create the match channel. Please tell an admin.", view=None, embeds=[])
            except discord.HTTPException: pass
        return None
    lobby.release()
    for m in members: STARTING.discard((lobby.guild.id, m.id))
    if lobby.message:
        try: await lobby.message.edit(content=f"Your co-op match is ready: {game.channel.mention}", view=None, embeds=[])
        except discord.HTTPException: pass
    return game


async def begin_match(source, member, mode, towers, speed, map_key, interaction=None):
    """Creates the match channel. `interaction` is the click that picked the map; on a timeout there is none."""
    if interaction:
        await interaction.response.edit_message(content="Creating your match...", embeds=[], view=None)
    else:
        await source.edit_original_response(content="Creating your match...", embeds=[], view=None)
    try:
        game = await start_game(member, mode, towers, speed, map_key)
    except (discord.HTTPException, RuntimeError) as error:
        print(f"TDS could not start a match: {error!r}")
        await source.edit_original_response(content="I couldn't create your match channel. Please tell an admin!")
        return None
    await source.edit_original_response(content=f"Your match is ready: {game.channel.mention}")
    return game


class MapVoteView(OwnedView):
    """Vote for the map: three random maps, Skip for three new ones (up to MAX_SKIPS times), VOTE_TIME seconds."""

    def __init__(self, source, mode, towers, speed):
        super().__init__(source.user.id, timeout=VOTE_TIME)
        self.source, self.member, self.mode, self.towers, self.speed = source, source.user, mode, towers, speed
        self.skips = MAX_SKIPS
        self.pool = [k for k, m in MAPS.items() if not m.get("event")]
        self.options = random.sample(self.pool, 3)
        self.deadline = int(time.time()) + VOTE_TIME
        self.build()

    def text(self):
        return (f"**Vote for the map!** If you don't pick, a random one of these is chosen <t:{self.deadline}:R>.\n"
                f"Mode: **{MODES[self.mode]['name']}** · Speed: **x{self.speed}**")

    def embeds(self):
        out = []
        for key in self.options:
            m = MAPS[key]
            e = discord.Embed(title=f"{m['name']} · {m['tier'].title()}", description=map_preview(self.member.guild, key),
                              colour=COLOUR)
            e.set_footer(text=f"{m['grass']} build rows · reward x{m['reward']:g}")
            out.append(e)
        return out

    def build(self):
        self.clear_items()
        for key in self.options:
            async def pick(i, key=key):
                await self.choose(i, key)
            button(self, f"Play {MAPS[key]['name']}", pick, discord.ButtonStyle.primary, row=0)
        button(self, f"Skip ({self.skips} left)", self.skip, discord.ButtonStyle.secondary, row=1, disabled=self.skips <= 0)

    async def skip(self, i):
        if self.skips <= 0:
            await i.response.send_message("No skips left!", ephemeral=True); return
        self.skips -= 1
        self.options = random.sample([k for k in self.pool if k not in self.options], 3)    # new maps every time
        self.deadline = int(time.time()) + VOTE_TIME
        self.build()
        await i.response.edit_message(content=self.text(), embeds=self.embeds(), view=self)

    async def choose(self, i, key):
        self.stop()
        try:
            await begin_match(self.source, self.member, self.mode, self.towers, self.speed, key, i)
        finally:
            STARTING.discard((self.member.guild.id, self.member.id))

    async def on_timeout(self):
        try:
            await begin_match(self.source, self.member, self.mode, self.towers, self.speed,
                              random.choice(self.options))
        except discord.HTTPException as error:
            print(f"TDS map vote timeout failed: {error!r}")
        finally:
            STARTING.discard((self.member.guild.id, self.member.id))


async def start_game(member, mode, loadout, speed=DEFAULT_SPEED, map_key=DEFAULT_MAP, state=None,
                     members=None, coop_type=1, coop_profiles=None) -> Game:
    guild = member.guild
    members = list(members or [member])
    category = guild.get_channel(MATCH_CATEGORY_ID)
    if category is None:
        raise RuntimeError("match category not found")
    overwrites = {guild.default_role: discord.PermissionOverwrite(view_channel=False)}
    for player_member in members:
        overwrites[player_member] = discord.PermissionOverwrite(
            view_channel=True, read_message_history=True, send_messages=False, send_messages_in_threads=True)
    overwrites[guild.me] = discord.PermissionOverwrite(
        view_channel=True, send_messages=True, read_message_history=True, embed_links=True,
        manage_channels=True, manage_threads=True, create_private_threads=True,
        send_messages_in_threads=True)
    channel = await guild.create_text_channel(f"nsd-{member.name}"[:90], category=category, overwrites=overwrites)
    _db.conn.execute("INSERT OR IGNORE INTO tds_channels (channel_id) VALUES (?)", (channel.id,))
    _db.conn.commit()
    ups = player(guild.id, member.id)
    engine = Engine(mode, loadout, ups, map_key, owned_towers(guild.id, member.id), speed,
                    coop_profiles=coop_profiles, coop_type=coop_type)
    if state:
        apply_state(engine, state)
    game = Game(member, channel, engine, speed, members=members, coop_type=coop_type)
    try:
        mentions = " ".join(m.mention for m in members)
        game.message = await channel.send(content=mentions, embed=match_embed(guild, game), view=game.view,
                                          allowed_mentions=discord.AllowedMentions.none())
        game.view.sent_sig = game.view.signature()
    except discord.HTTPException:
        await close_channel(channel)
        raise

    if game.is_coop:
        try:
            # Keep the thread private to the party. Fall back only if an older discord.py
            # build does not accept the optional `invitable` keyword.
            thread_args = {"name": "Match chat", "type": discord.ChannelType.private_thread,
                           "auto_archive_duration": 1440, "reason": "NSD co-op team chat"}
            try:
                thread = await channel.create_thread(**thread_args, invitable=False)
            except TypeError:
                thread = await channel.create_thread(**thread_args)
            game.thread = thread
            for player_member in members:
                try:
                    await thread.add_user(player_member)
                except discord.HTTPException as error:
                    print(f"TDS could not add {player_member.id} to Match chat: {error!r}")
        except Exception as error:
            # Missing thread permissions must not prevent the actual game from starting.
            print(f"TDS Match chat thread could not be created: {error!r}")
            try:
                await channel.send("⚠️ I couldn't create the Match chat thread. Please ask an admin to check my Create Private Threads and Manage Threads permissions.")
            except discord.HTTPException:
                pass
    for player_member in members:
        GAMES[(guild.id, player_member.id)] = game
    game.task = asyncio.create_task(game.run())
    game.render_task = asyncio.create_task(game.render_loop())
    return game


# ---------------- recovery (checkpoints) ----------------
def checkpoint_state(game) -> dict:
    """Everything needed to continue from the next wave, including each co-op player's economy."""
    e = game.engine
    state = {"mode": e.mode, "map": e.map_key, "speed": game.speed, "loadout": list(e.loadout), "cleared": e.cleared,
             "base_hp": e.base_hp, "burgers": e.burgers, "bait_used": e.bait_used, "paid": e.paid,
             "towers": [[c, r, t.key, t.hp, getattr(t, "owner_id", None), t.wait,
                         t.gift_wait, t.star_wait] for (c, r), t in e.towers.items()],
             "gifts": [list(x) for x in e.gifts], "dirt": [list(x) for x in e.dirt_cells],
             "gold_kills": e.gold_kills}
    if game.is_coop:
        state["coop"] = True
        state["coop_type"] = game.coop_type
        state["members"] = [m.id for m in game.members]
        state["profiles"] = {str(uid): dict(profile) for uid, profile in e.coop_players.items()}
        state["bait_used_by"] = sorted(e.bait_used_by)
    return state


def save_checkpoint(game):
    try:
        state = checkpoint_state(game)
        now = int(time.time())
        if game.is_coop:
            team_key = ",".join(str(uid) for uid in sorted(state["members"]))
            _db.conn.execute("INSERT OR REPLACE INTO tds_coop_checkpoint (guild_id, team_key, data, at) VALUES (?, ?, ?, ?)",
                             (game.guild.id, team_key, json.dumps(state), now))
            for member in game.members:
                _db.conn.execute("INSERT OR REPLACE INTO tds_checkpoint (guild_id, user_id, data, at) VALUES (?, ?, ?, ?)",
                                 (game.guild.id, member.id, json.dumps(state), now))
        else:
            _db.conn.execute("INSERT OR REPLACE INTO tds_checkpoint (guild_id, user_id, data, at) VALUES (?, ?, ?, ?)",
                             (*game.key, json.dumps(state), now))
        _db.conn.commit()
    except Exception as error:
        print(f"TDS checkpoint failed: {error!r}")


def load_checkpoint(gid, uid):
    row = _db.conn.execute("SELECT data FROM tds_checkpoint WHERE guild_id=? AND user_id=?", (gid, uid)).fetchone()
    return json.loads(row[0]) if row else None


def mark_paid(gid, uid, cleared):
    """Mark the shared checkpoint paid through this wave, for every teammate."""
    try:
        state = load_checkpoint(gid, uid)
        if state is not None:
            state["paid"] = max(state.get("paid", 0), cleared)
            members = state.get("members", [uid]) if state.get("coop") else [uid]
            for player_id in members:
                _db.conn.execute("UPDATE tds_checkpoint SET data=? WHERE guild_id=? AND user_id=?",
                                 (json.dumps(state), gid, int(player_id)))
            if state.get("coop"):
                team_key = ",".join(str(x) for x in sorted(int(v) for v in members))
                _db.conn.execute("UPDATE tds_coop_checkpoint SET data=? WHERE guild_id=? AND team_key=?",
                                 (json.dumps(state), gid, team_key))
            _db.conn.commit()
    except Exception as error:
        print(f"TDS mark_paid failed: {error!r}")


def apply_state(e, st):
    """Puts a saved (or hand-made) state into a fresh Engine."""
    e.cleared = e.wave = max(0, int(st["cleared"]))
    e.base_hp = max(1, min(int(st["base_hp"]), e.max_base_hp))
    e.burgers = max(0, int(st["burgers"]))
    e.bait_used = bool(st.get("bait_used"))
    e.bait_used_by = {int(x) for x in st.get("bait_used_by", [])}
    e.paid = max(0, int(st.get("paid", 0)))
    if st.get("coop"):
        e.coop_players = {int(uid): dict(profile) for uid, profile in st.get("profiles", {}).items()}
        e.is_coop = bool(e.coop_players)
        e.coop_type = int(st.get("coop_type", e.coop_type))
        creator_profile = e.coop_players.get(next(iter(e.coop_players), None), {})
        e.loadout = list(creator_profile.get("loadout", e.loadout))
        e.owned = list(creator_profile.get("owned", e.owned))
        e.burgers = int(creator_profile.get("burgers", e.burgers))
    for item in st.get("towers", []):
        c, r, key, hp = item[:4]
        owner_id = item[4] if len(item) > 4 else None
        if key in TOWERS and e.can_build(c, r):
            tower = Tower(key, hp, owner_id)
            if len(item) > 5: tower.wait = max(0.0, float(item[5]))
            if len(item) > 6: tower.gift_wait = max(0.0, float(item[6]))
            if len(item) > 7: tower.star_wait = max(0.0, float(item[7]))
            e.towers[(c, r)] = tower
    e.gold_kills = max(0, int(st.get("gold_kills", 0)))
    if st.get("gifts") and e.map_key == "snow":
        e.gifts = {tuple(x) for x in st["gifts"]}
    e.dirt_cells = {tuple(x) for x in st.get("dirt", [])}
    e.history.append(Snapshot(e))


def parse_loadout(text):
    """'cannon, double' -> ['cannon', 'double'] (keys or names). Returns (keys, unknown words)."""
    keys, bad = [], []
    parts = re.split(r"[,;]+", text) if re.search(r"[,;]", text) else text.split()
    for word in (w.strip().replace(" ", "") for w in parts):
        if not word:
            continue
        found = next((k for k, t in TOWERS.items() if word.lower() in (k.lower(), t["name"].lower().replace(" ", ""))), None)
        if found and found not in keys:
            keys.append(found)
        elif not found:
            bad.append(word)
    return keys, bad


async def recover_match(guild, member, state) -> str:
    """Creates a solo match or restores the entire co-op team from its shared checkpoint."""
    members = [member]
    coop_type = 1
    profiles = None
    if state.get("coop"):
        coop_type = int(state.get("coop_type", 2))
        members = []
        for player_id in state.get("members", []):
            found = guild.get_member(int(player_id))
            if found is None:
                try: found = await guild.fetch_member(int(player_id))
                except (discord.HTTPException, AttributeError): found = None
            if found is None:
                return f"I couldn't restore the party because member {player_id} is no longer in this server."
            members.append(found)
        if member.id not in {m.id for m in members}:
            return "The selected player is not part of this saved co-op party."
        profiles = {int(uid): dict(profile) for uid, profile in state.get("profiles", {}).items()}
    keys = [(guild.id, m.id) for m in members]
    if any(player_is_busy(guild.id, m.id) for m in members):
        return "One or more players already have a lobby or running match."
    STARTING.update(keys)
    creator = members[0]
    creator_loadout = (profiles or {}).get(creator.id, {}).get("loadout", state["loadout"])
    try:
        game = await start_game(creator, state["mode"], creator_loadout, state.get("speed", DEFAULT_SPEED),
                                state["map"], state, members=members, coop_type=coop_type,
                                coop_profiles=profiles)
    except (discord.HTTPException, RuntimeError) as error:
        print(f"TDS recovery failed: {error!r}")
        return "I couldn't create the match channel."
    finally:
        for key in keys: STARTING.discard(key)
    try:
        if game.is_coop:
            await game.channel.send(f"An admin restored your co-op match. The party continues from wave **{game.engine.wave + 1}**.")
        else:
            await game.channel.send(f"{member.mention} an admin restored your match. You are at wave **{game.engine.wave + 1}** "
                                    f"with {game.engine.burgers} burgers. Your towers can't be restored, build them again!"
                                    if not state.get("towers") else
                                    f"{member.mention} an admin restored your match. You continue from wave "
                                    f"**{game.engine.wave + 1}**.")
    except discord.HTTPException:
        pass
    return f"Restored {member.mention}'s match: {game.channel.mention}"


def register_commands(client):
    """Admin commands. They are hidden from everybody who is not an administrator."""
    tree = client.tree

    async def is_admin(interaction) -> bool:
        if interaction.guild is None or not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message("Only admins can do this.", ephemeral=True)
            return False
        return True

    @tree.command(name="tds_give", description="Give Pancakes to a player (admins only)")
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    @app_commands.describe(member="Who gets the Pancakes", amount="How many Pancakes")
    async def tds_give(interaction: discord.Interaction, member: discord.Member, amount: app_commands.Range[int, 1, 10_000_000]):
        if not await is_admin(interaction):
            return
        add_pancakes(interaction.guild.id, member.id, amount)
        total = player(interaction.guild.id, member.id)["pancakes"]
        await interaction.response.send_message(
            f"Gave {amount} {pancake(interaction.guild)} to {member.mention}. They have {total} now.", ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none())

    @tree.command(name="tds_take", description="Take Pancakes from a player (admins only)")
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    @app_commands.describe(member="Who loses the Pancakes", amount="How many Pancakes")
    async def tds_take(interaction: discord.Interaction, member: discord.Member, amount: app_commands.Range[int, 1, 10_000_000]):
        if not await is_admin(interaction):
            return
        have = player(interaction.guild.id, member.id)["pancakes"]
        take = min(have, amount)                                 # never below zero
        add_pancakes(interaction.guild.id, member.id, -take)
        await interaction.response.send_message(
            f"Took {take} {pancake(interaction.guild)} from {member.mention}. They have {have - take} now.",
            ephemeral=True, allowed_mentions=discord.AllowedMentions.none())

    @tree.command(name="tds_recover", description="Restore a Solo match or the player's full Co-op party (admins only)")
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    @app_commands.describe(member="Whose last match to restore")
    async def tds_recover(interaction: discord.Interaction, member: discord.Member):
        if not await is_admin(interaction):
            return
        state = load_checkpoint(interaction.guild.id, member.id)
        if state is None:
            await interaction.response.send_message("There is no saved match for this player.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        await interaction.followup.send(await recover_match(interaction.guild, member, state), ephemeral=True,
                                        allowed_mentions=discord.AllowedMentions.none())

    modes = [app_commands.Choice(name=m["name"], value=k) for k, m in MODES.items()]
    maps = [app_commands.Choice(name=m["name"], value=k) for k, m in MAPS.items()]

    @tree.command(name="tds_restore", description="Make a match by hand, for example after an update (admins only)")
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    @app_commands.describe(member="Whose match", mode="Game mode", map="Map", wave="The wave they play next",
                           base_hp="Base health", burgers="Burgers", loadout="Towers, like: cannon, double, tree",
                           speed="Game speed", paid="Were the pancakes for the cleared waves already paid?")
    @app_commands.choices(mode=modes, map=maps, speed=[app_commands.Choice(name=f"x{n}", value=n) for n in SPEEDS])
    async def tds_restore(interaction: discord.Interaction, member: discord.Member, mode: app_commands.Choice[str],
                          map: app_commands.Choice[str], wave: app_commands.Range[int, 1, 1000],
                          base_hp: app_commands.Range[int, 1, 100000], burgers: app_commands.Range[int, 0, 100_000_000],
                          loadout: str, speed: app_commands.Choice[int] = None, paid: bool = False):
        if not await is_admin(interaction):
            return
        keys, bad = parse_loadout(loadout)
        if bad or not keys:
            await interaction.response.send_message(
                f"I don't know these towers: {', '.join(bad) or 'none given'}. Use names like cannon, double, tree.",
                ephemeral=True)
            return
        state = {"mode": mode.value, "map": map.value, "speed": speed.value if speed else DEFAULT_SPEED, "loadout": keys,
                 "cleared": wave - 1, "base_hp": base_hp, "burgers": burgers, "paid": wave - 1 if paid else 0}
        await interaction.response.defer(ephemeral=True)
        await interaction.followup.send(await recover_match(interaction.guild, member, state), ephemeral=True,
                                        allowed_mentions=discord.AllowedMentions.none())


# ---------------- shops ----------------
def tower_specs(key) -> list[str]:
    t = TOWERS[key]
    lines = []
    if t.get("freeze"):
        lines.append(f"✨ Spec: freezes an enemy for {t['freeze']:g}s (at x1 speed, only {t['freeze'] * SNOW_FREEZE:g}s "
                     f"on the Snow Map), not Enchanted, Ice and Frozed Slimes")
    if t.get("pierce"):
        lines.append(f"✨ Spec: every shot goes through up to {t['pierce']} enemies")
    if t.get("water"):
        w = t["water"]
        lines.append(f"✨ Spec: makes 3x{w['up'] + w['down'] + 1} water around it, hurts every enemy in it and makes them "
                     f"{w['slow']}x slower. Towers can be built on water, and the Copier's shield blocks it")
    if t.get("blocks"):
        lines.append("✨ Spec: blocks slimes")
    if t.get("explode"):
        b = t["explode"]
        lines.append(f"✨ Spec: when it breaks it explodes in 3x3 ({b['damage']} damage, survivors are pushed back "
                     f"{b['push']} cell). Doesn't hurt your towers")
    if t.get("trap"):
        b = t["trap"]
        lines.append(f"✨ Spec: one-use pit, slimes walk into it. Takes a slime with up to {b['kill_hp']} HP, "
                     f"bigger ones (boss) lose {b['boss_damage']} HP")
    if t.get("radar"):
        lines.append(f"✨ Spec: hits every enemy on the map and makes their next step 2x longer. Lights a "
                     f"{RADAR_RANGE * 2 + 1}x{RADAR_RANGE * 2 + 1} area in the dark. Before a boss wave it tells you which "
                     f"column the boss comes from (and puts a ⚠️ over it). If it breaks, the cell turns into dirt "
                     f"until the match ends")
    if t.get("gold"):
        b = t["gold"]
        lines.append(f"✨ Spec: turns the 3x3 around it into gold: towers there reload {round(1 / b['haste']):g}x faster. "
                     f"Every {b['per_kills']} kills made from gold: +{round(b['bonus'] * 100)}% final reward "
                     f"(max +{round(b['max_bonus'] * 100)}%). When it breaks it opens into a random tower of yours")
    if t.get("max"):
        lines.append(f"✨ Spec: only {t['max']} on the field")
    if t.get("gift"):
        b = t["gift"]
        lines.append(f"✨ Spec: drops a present every {b['every']:g}s (+{b['burgers']} burgers)")
    if t.get("star"):
        b = t["star"]
        lines.append(f"✨ Spec: every {b['every']:g}s turns up to {b.get('count', 1)} enemies (up to {b['max_hp']} HP, one per column "
                     f"on its column and the two nearest ones) into Stars, walls with {round(b['share'] * 100)}% of the "
                     f"enemy's HP. The enemies are gone")
    return lines


def tower_stat_lines(guild, key) -> str:
    t = TOWERS[key]
    text = ""
    if t["damage"]:
        shots = f" x{t['shots']}" if "shots" in t else ""
        text += f"⚔️ Damage: {t['damage']}{shots}\n⌛ Cooldown: {t['cooldown']:g}s (at x1 speed)\n"
    if not t.get("trap"):
        text += f"❤️ HP: {t['hp']}\n"
    text += f"{burger(guild)} Place: {t['cost']}\n"
    for line in tower_specs(key):
        text += line + "\n"
    return text


def shop_embed(guild, uid) -> discord.Embed:
    data = player(guild.id, uid)
    text = "Buy upgrades, towers and many more! ^~^\n\n**Upgrades --**\n"
    for key, (title, icon, *_rest) in UPGRADES.items():
        level = data[key]
        if key == "wave":
            icon = burger(guild)
        text += f"\n**{title} [Lv.{level}]**\n"
        text += (f"*Upgrade: {icon} {upgrade_value(key, level)} -> {icon} {upgrade_value(key, level + 1)}*\n"
                 f"Price: {upgrade_price(key, level)} Pancakes {pancake(guild)}\n")
    owned = " ✅ Owned" if has_remove_tool(guild.id, uid) else ""
    text += (f"\n**Remove Tool**{owned}\n*Adds a Remove tower button to your matches "
             f"({int(REMOVE_REFUND * 100)}% burgers back)*\nPrice: {REMOVE_TOOL_PRICE} Pancakes {pancake(guild)}\n")
    owned = " ✅ Owned" if has_bait(guild.id, uid) else ""
    text += (f"\n**Golden Bait**{owned}\n*Adds a Golden Bait button to your matches: call a Golden Slime "
             f"({SLIMES['golden']['reward']} burgers when it dies), once per match, during a wave*\n"
             f"Price: {BAIT_PRICE} Pancakes {pancake(guild)}\n")
    text += f"\nYour Pancakes: **{data['pancakes']}** {pancake(guild)}"
    return discord.Embed(description=f"## Niko's Pancake Shop! {niko(guild)}\n" + text, colour=COLOUR)


class ShopView(OwnedView):
    def __init__(self, guild, uid):
        super().__init__(uid)
        for n, (key, up) in enumerate(UPGRADES.items()):
            button(self, up[0], self.buy(key), discord.ButtonStyle.success, row=n // 2)
        button(self, "Remove Tool", self.tool, discord.ButtonStyle.success, row=2, disabled=has_remove_tool(guild.id, uid))
        button(self, "Golden Bait", self.bait, discord.ButtonStyle.success, row=2, disabled=has_bait(guild.id, uid))
        button(self, "Tower shop", self.towers, discord.ButtonStyle.primary, row=2)

    def buy(self, key):
        async def callback(i):
            note = buy_upgrade(i.guild.id, i.user.id, key)
            await i.response.edit_message(content=note, embed=shop_embed(i.guild, i.user.id),
                                          view=ShopView(i.guild, i.user.id))
        return callback

    async def tool(self, i):
        note = buy_remove_tool(i.guild.id, i.user.id)
        await i.response.edit_message(content=note, embed=shop_embed(i.guild, i.user.id),
                                      view=ShopView(i.guild, i.user.id))

    async def bait(self, i):
        note = buy_bait(i.guild.id, i.user.id)
        await i.response.edit_message(content=note, embed=shop_embed(i.guild, i.user.id),
                                      view=ShopView(i.guild, i.user.id))

    async def towers(self, i):
        await i.response.edit_message(content=None, embed=tower_shop_embed(i.guild, i.user.id, 0),
                                      view=TowerShopView(i.guild, i.user.id, 0))


PER_PAGE = 3


def tower_pages():
    keys = [k for k, t in TOWERS.items() if not t.get("reward") and not t.get("hidden")]
    return [keys[n:n + PER_PAGE] for n in range(0, len(keys), PER_PAGE)]


def tower_shop_embed(guild, uid, page) -> discord.Embed:
    owned = owned_towers(guild.id, uid)
    text = f"Buy upgrades, towers and many more! ^~^\n\n**Tower Page {page + 1} --**\n"
    for key in tower_pages()[page]:
        t = TOWERS[key]
        text += f"\n{tower_icon(guild, key)} **{t['name']}**\n" + tower_stat_lines(guild, key)
        if key == "cannon":
            text += "Price: **Free** (Starter Tower)"
        else:
            text += f"Price: {t['price']} Pancakes {pancake(guild)}"
        text += " ✅ Owned\n" if key in owned else "\n"
    text += f"\nYour Pancakes: **{player(guild.id, uid)['pancakes']}** {pancake(guild)}"
    return discord.Embed(description=f"## Niko's Tower Bag! {niko(guild)}\n" + text, colour=COLOUR)


class TowerShopView(OwnedView):
    def __init__(self, guild, uid, page):
        super().__init__(uid)
        self.page = page
        owned = owned_towers(guild.id, uid)
        for key in tower_pages()[page]:
            button(self, f"Buy {TOWERS[key]['name']}", self.buy(key), discord.ButtonStyle.success,
                   row=0, disabled=key in owned)
        pages = len(tower_pages())
        if pages > 1:
            button(self, "Previous page", self.show((page - 1) % pages), row=1)
            button(self, "Next page", self.show((page + 1) % pages), row=1)
        button(self, "Back to upgrades", self.back, discord.ButtonStyle.primary, row=1)

    def show(self, page):
        async def callback(i):
            await i.response.edit_message(content=None, embed=tower_shop_embed(i.guild, i.user.id, page),
                                          view=TowerShopView(i.guild, i.user.id, page))
        return callback

    def buy(self, key):
        async def callback(i):
            note = buy_tower(i.guild.id, i.user.id, key)
            await i.response.edit_message(content=note, embed=tower_shop_embed(i.guild, i.user.id, self.page),
                                          view=TowerShopView(i.guild, i.user.id, self.page))
        return callback

    async def back(self, i):
        await i.response.edit_message(content=None, embed=shop_embed(i.guild, i.user.id),
                                      view=ShopView(i.guild, i.user.id))


# ---------------- exchange ----------------
class ExchangeView(OwnedView):
    def __init__(self, uid):
        super().__init__(uid)
        for key, (label, price, _, _) in EXCHANGE.items():
            button(self, f"{price} Pancakes → {label.split(' (')[0]}", self.swap(key), discord.ButtonStyle.success)

    @staticmethod
    def embed(guild, uid, note=""):
        lines = [f"{pancake(guild)} Your Pancakes: **{player(guild.id, uid)['pancakes']}**"]
        lines += [f"• {price} Pancakes → {label}" for label, price, _, _ in EXCHANGE.values()]
        text = "\n".join(lines) + (f"\n\n{note}" if note else "")
        return discord.Embed(description=f"## Pancake Exchange {niko(guild)}\n" + text, colour=COLOUR)

    def swap(self, key):
        async def callback(i):
            label, price, mups, vups = EXCHANGE[key]
            gid, uid = i.guild.id, i.user.id
            if not spend_pancakes(gid, uid, price):
                await i.response.edit_message(embed=self.embed(i.guild, uid, "⚠️ Not enough Pancakes!"), view=self); return
            if key == "robux":
                await i.response.defer()
                sent = await _mod_log(i.guild, "NSD: Robux request",
                                      f"{i.user.mention} (`{uid}`) exchanged {price} Pancakes for 5 Robux. Maple, please pay it out.")
                if sent is False:
                    add_pancakes(gid, uid, price)
                    note = "⚠️ I couldn't reach the admins, your Pancakes were returned."
                else:
                    note = "✅ Request sent! Maple will pay you your Robux."
                await i.edit_original_response(embed=self.embed(i.guild, uid, note), view=self)
                return
            _db.add_currency(gid, uid, mups, vups)
            await i.response.edit_message(embed=self.embed(i.guild, uid, f"✅ You got **{label}**!"), view=self)
        return callback


# ---------------- match history ----------------
def history_embed(title, text, page, total) -> discord.Embed:
    embed = discord.Embed(title=title, description=text, colour=COLOUR)
    embed.set_footer(text=f"Page {page + 1}/{total}")
    return embed


class HistoryView(discord.ui.View):
    """Wave Back / Wave Forward under a match log. Keeps working after a restart."""

    def __init__(self, page=None, total=None):
        super().__init__(timeout=None)
        button(self, "Wave Back", self.move(-1), custom_id="nsd_wave_back", emoji="◀️",
               disabled=page is not None and page <= 0)
        button(self, "Wave Forward", self.move(1), custom_id="nsd_wave_forward", emoji="▶️",
               disabled=page is not None and page >= total - 1)

    def move(self, step):
        async def callback(i):
            rows = _db.conn.execute("SELECT text FROM tds_history WHERE message_id=? ORDER BY page",
                                    (i.message.id,)).fetchall()
            if not rows or not i.message.embeds:
                await i.response.send_message("The history of this match is gone.", ephemeral=True); return
            old = i.message.embeds[0]
            try:
                page = int(old.footer.text.split()[1].split("/")[0]) - 1
            except (AttributeError, IndexError, ValueError):
                page = len(rows) - 1
            page = max(0, min(len(rows) - 1, page + step))
            await i.response.edit_message(embed=history_embed(old.title, rows[page][0], page, len(rows)),
                                          view=HistoryView(page, len(rows)))
        return callback


# ---------------- guide ----------------
GUIDE_TABS = {"play": "How to play", "enemies": "Enemies", "towers": "Towers", "modes": "Modes", "maps": "Maps"}


def mode_bosses(key) -> dict:
    """wave -> boss names of a mode (Endless: see ENDLESS_BOSS_EVERY)."""
    mode = MODES[key]
    found = {}
    if mode.get("fixed"):
        for n, wave in enumerate(mode["fixed"], 1):
            found[n] = [SLIMES[k]["name"] for k in wave if k in BOSS_KINDS]
    else:
        for n, boss in mode.get("bosses", {}).items():
            found[n] = [SLIMES[k]["name"] for k in ([boss] if isinstance(boss, str) else boss)]
    return {n: names for n, names in found.items() if names}


def guide_pages(guild, tab) -> list[str]:
    parts = []
    if tab == "play":
        parts.append("1. Press **START A GAME** and choose **Solo**, **Duo** or **Trio**, a mode, your towers and speed\n"
                     "2. In Duo/Trio, create a party and let teammates join with their own tower bags. Everyone shares one field and base, "
                     "but burgers and tower limits are individual. Use the private **Match chat** thread to talk\n"
                     "3. **Place tower**: tower -> column -> row\n"
                     "4. Press **Start wave** (any teammate can do this)\n"
                     "5. Towers shoot **up** their column. Don't let slimes reach the BASE!\n"
                     "6. Only the match creator can **Pause** or **End match**. Everyone can still build while paused\n"
                     "7. 🌙 **Night**: in some waves the top of the field is covered and you can't see the slimes there. "
                     "Nighter Slimes make the same darkness when they die")
    elif tab == "enemies":
        for key, slime in SLIMES.items():
            icon = slime_icon(guild, key)
            boss = " (BOSS)" if key in BOSS_KINDS else ""
            text = f"{icon} **{slime['name']}{boss}** {icon}\nHealth: {slime['hp']}"
            if key == "mega":
                text += f" *({MEDIUM_BOSS_HP} on Medium, grows in Endless)*"
            text += f"\nSpeed: {slime['speed']:g}s per row\nDamage: {slime['damage']}"
            if slime["freeze_immune"]:
                text += "\n✨ *Can't be frozen!*"
            if key == "mega":
                text += f"\n✨ *Splits into {BOSS_CHILDREN} Big Slimes (not on Medium). Freezing lasts half as long*"
            if key == "glumpy":
                text += "\n✨ *The second boss. Freezing lasts half as long*"
            if key == "golden":
                text += (f"\n✨ *Rare: {round(GOLDEN_CHANCE * 100)}% chance to take the place of a Classic Slime. "
                         f"Gives {slime['reward']} burgers! You can also call it with the Golden Bait*")
            if "max_hit" in slime:
                text += f"\n✨ *Takes at most {slime['max_hit']} damage per volley*"
            if slime.get("split"):
                kind, n = slime["split"]
                text += f"\n✨ *When it dies, it falls apart into {n} {SLIMES[kind]['name']}s*"
            if slime.get("dark"):
                text += f"\n✨ *When it dies, the top of the field goes dark for {slime['dark']}s (real seconds)*"
            if slime.get("bows"):
                text += "\n✨ *When it dies, Bow Slimes appear on the free cells around it (3x3)*"
            if slime.get("summons"):
                text += "\n✨ *At half health calls a Big Slime and a Classic or Tough Ice Slime*"
            if slime.get("copies"):
                text += (f"\n✨ *Every {SHIELD_EVERY:g}s raises a shield for {SHIELD_TIME:g}s that throws shots back. "
                         f"When it dies, {COPIER_CLONES} copies of the slime ahead of it appear*")
            if key in EVENT_ONLY:
                text += "\n🎄 *Only in the Christmas event and in Endless*"
            parts.append(text)
        parts.append("*Health is the starting value, it grows in later waves.*")
    elif tab == "towers":
        for key, tower in TOWERS.items():
            if tower.get("hidden"):
                continue
            icon = tower_icon(guild, key)
            text = f"{icon} **{tower['name']}** {icon}\n" + tower_stat_lines(guild, key).rstrip("\n")
            if tower.get("milestone"):
                text += f"\n🎁 *Endless reward: {milestone_text(key)}, not sold*"
            elif tower.get("event"):
                text += "\n🎄 *Christmas event reward: save every gift. Not sold*"
            elif tower.get("reward"):
                text += "\n🎁 *Weekly reward for the best Endless player, not sold*"
            parts.append(text)
        parts.append("*Times are for speed x1.*")
    elif tab == "modes":
        for key, mode in MODES.items():
            if mode.get("event"):
                if not CHRISTMAS_ENABLED:
                    continue
                bosses = ", ".join(f"wave {n}: {', '.join(names)}" for n, names in mode_bosses(key).items())
                parts.append(f"🎄 **{mode['name']}** (event)\n{mode['waves']} waves on the Snow Map, you start with {mode['start_burgers']} burgers\n"
                             f"Defend the **{GIFT_COUNT} gifts**! A slime that reaches a gift breaks it. The tree is just decoration. "
                             f"Slimes slide faster on ice, and the Ice Cannon freezes for half as long\n"
                             f"Bosses: {bosses}\n"
                             f"Save every gift: {CHRISTMAS_WIN[0]} {pancake(guild)} + {CHRISTMAS_WIN[1]} XP + the "
                             f"{tower_icon(guild, 'goldgift')} Golden Gift tower\n"
                             f"Lost gifts: " + ", ".join(f"{n} → {m} Mups" for n, m in CHRISTMAS_MUPS.items()) +
                             f"\n*Next clears give {round(REPEAT_SCALE * 100)}% of the rewards*")
            elif mode["waves"]:
                bosses = ", ".join(f"wave {n}: {', '.join(names)}" for n, names in mode_bosses(key).items())
                boss = f"\nBosses: {bosses}" if bosses else ""
                night = ""
                if mode.get("night"):
                    night = "\n" + night_text(mode)
                start = f", start with {mode['start_burgers']} burgers" if mode.get("start_burgers") else ""
                parts.append(f"**{mode['name']}**\n{mode['waves']} waves{start}{boss}{night}\n"
                             f"Reward: {mode['win_pancakes']} {pancake(guild)} for a win")
            else:
                gifts = "".join(f"\n{tower_icon(guild, k)} {t['name']}: {milestone_text(k)}"
                                for k, t in TOWERS.items() if t.get("milestone"))
                night = "\n" + night_text(mode) if mode.get("night") else ""
                parts.append(f"**{mode['name']}**\nNever ends, a boss every {ENDLESS_BOSS_EVERY} waves (Glumpy and Mega Cube take turns)"
                             f"{night}\nReward: {mode['per_wave']} {pancake(guild)} per cleared wave{gifts}")
    elif tab == "maps":
        for key, m in MAPS.items():
            if m.get("event"):
                parts.append(f"🎄 **{m['name']}** (Christmas event)\n{m['grass']} rows to build on (A-{ROW_LETTERS[m['grass'] - 1]}), "
                             f"only on snow. Ice can't be built on and makes slimes faster")
                continue
            notes = "".join(f"\n{ground_icons(guild)[k]} {MAP_NAMES[k]}: {MAP_RULES[k]}" for k in MAP_RULES
                            if any(terrain(key, c, r) == k for r in range(m["grass"]) for c in range(COLS)))
            if m.get("dark"):
                notes += "\n🌙 Always night"
            if m.get("pace", 1) < 1:
                notes += f"\n⚡ Slimes are {round((1 - m['pace']) * 100)}% faster"
            parts.append(f"**{m['name']}** ({m['tier'].title()})\n{m['grass']} rows to build on (A-{ROW_LETTERS[m['grass'] - 1]}) + {m['dirt']} dirt rows\n"
                         f"Reward: **x{m['reward']:g}** Pancakes and XP{notes}")
        parts.append(f"{dirt(guild)} Slimes walk on dirt, you can't build there, so nobody can spawn-kill!\n"
                     f"*The mode and the map are separate: you can play Hard mode on the Easy Map. "
                     f"When you start a match you vote for the map: three random maps, Skip gives you three new ones "
                     f"(up to {MAX_SKIPS} times). In Duo/Trio, only the party creator votes. "
                     f"Only the Christmas mode uses the Snow Map.*")
    pages, current = [], ""
    for part in parts:                                          # an embed holds 4096 characters
        if current and len(current) + len(part) + 2 > 3500:
            pages.append(current)
            current = part
        else:
            current = f"{current}\n\n{part}" if current else part
    pages.append(current)
    return pages


def guide_embed(guild, tab, page=0) -> discord.Embed:
    pages = guide_pages(guild, tab)
    page = max(0, min(page, len(pages) - 1))
    heading = f"## 📖 Niko's Guide: {GUIDE_TABS[tab]} {niko(guild)}\n"
    embed = discord.Embed(description=heading + pages[page], colour=COLOUR)
    if len(pages) > 1:
        embed.set_footer(text=f"Page {page + 1}/{len(pages)}")
    return embed


class GuideView(OwnedView):
    def __init__(self, guild, uid, tab="play", page=0):
        super().__init__(uid, timeout=600)
        for key, label in GUIDE_TABS.items():
            style = discord.ButtonStyle.primary if key == tab else discord.ButtonStyle.secondary
            button(self, label, self.show(key), style, row=0)
        total = len(guide_pages(guild, tab))
        if total > 1:
            button(self, "Previous page", self.show(tab, (page - 1) % total), row=1, emoji="◀️")
            button(self, "Next page", self.show(tab, (page + 1) % total), row=1, emoji="▶️")

    def show(self, tab, page=0):
        async def callback(i):
            await i.response.edit_message(embed=guide_embed(i.guild, tab, page),
                                          view=GuideView(i.guild, self.owner_id, tab, page))
        return callback


# ---------------- Endless Leaderboard ----------------
def _name(guild, uid) -> str:
    member = guild.get_member(uid)
    return member.display_name if member else f"<@{uid}>"


def leaderboard_embed(guild, uid, scope) -> discord.Embed:
    key = week_key() if scope == "week" else "all"
    title = "Weekly" if scope == "week" else "All Time"
    text = f"## 🏆 Endless Leaderboard {niko(guild)}\n**{title}**"
    if scope == "week":
        text += f"  ·  resets <t:{next_reset()}:R>"
    text += "\n\n"
    medals = ["🥇", "🥈", "🥉"]
    rows = leaderboard(guild.id, key)
    if rows:
        for n, (user_id, best) in enumerate(rows):
            place = medals[n] if n < 3 else f"`{n + 1}.`"
            text += f"{place} **{_name(guild, user_id)}**: Wave {best}\n"
    else:
        text += "*Nobody is here yet. Be the first!*\n"
    mine = my_rank(guild.id, uid, key)
    text += f"\n*Your best: Wave {mine[0]} (#{mine[1]})*" if mine else "\n*You are not on the board yet*"
    if LEADERBOARD_TIER:
        names = ", ".join(m["name"] for m in MAPS.values() if m.get("tier") == LEADERBOARD_TIER and not m.get("event"))
        text += f"\n*Only Endless matches on the hardest maps count ({names}).*"
    if scope == "week":
        reward = reward_for_week(key)
        text += (f"\n\n**This Week's Reward --**\n{tower_icon(guild, reward)} **{TOWERS[reward]['name']}**\n"
                 f"{tower_stat_lines(guild, reward)}"
                 f"🎁 The best player of the week gets it!")
    return discord.Embed(description=text, colour=COLOUR)


class LeaderboardView(OwnedView):
    def __init__(self, uid, scope="week"):
        super().__init__(uid, timeout=600)
        for key, label in (("week", "Weekly"), ("all", "All Time")):
            style = discord.ButtonStyle.primary if key == scope else discord.ButtonStyle.secondary
            button(self, label, self.show(key), style)

    def show(self, scope):
        async def callback(i):
            await i.response.edit_message(embed=leaderboard_embed(i.guild, i.user.id, scope),
                                          view=LeaderboardView(self.owner_id, scope))
        return callback


def coop_leaderboard_embed(guild, party_size, scope):
    key = week_key() if scope == "week" else "all"
    title = "Weekly" if scope == "week" else "All Time"
    party = "Duo" if party_size == 2 else "Trio"
    text = f"## 🏆 Co-op Endless Leaderboard\n**{party} · {title}**"
    if scope == "week": text += f" · resets <t:{next_reset()}:R>"
    text += "\n\n"
    rows = _db.conn.execute("SELECT members, best FROM tds_coop_endless WHERE guild_id=? AND party_size=? AND scope=? "
                            "ORDER BY best DESC, at ASC LIMIT 10", (guild.id, party_size, key)).fetchall()
    medals = ["🥇", "🥈", "🥉"]
    if rows:
        for n, (raw_members, best) in enumerate(rows):
            try: ids = json.loads(raw_members)
            except (TypeError, ValueError): ids = []
            names = ", ".join(_name(guild, int(uid)) for uid in ids) or "Unknown team"
            place = medals[n] if n < 3 else f"`{n + 1}.`"
            text += f"{place} **{names}**: Wave {best}\n"
    else:
        text += "*No co-op teams have a record yet.*\n"
    text += "\n*Co-op records are separate from Solo. Weekly Solo rewards are not awarded here.*"
    return discord.Embed(description=text, colour=COLOUR)


class CoopLeaderboardView(OwnedView):
    def __init__(self, uid, party_size=2, scope="week"):
        super().__init__(uid, timeout=600)
        for size, name in ((2, "Duo"), (3, "Trio")):
            style = discord.ButtonStyle.primary if size == party_size else discord.ButtonStyle.secondary
            button(self, name, self.show(size, scope), style, row=0)
        for value, label in (("week", "Weekly"), ("all", "All Time")):
            style = discord.ButtonStyle.primary if value == scope else discord.ButtonStyle.secondary
            button(self, label, self.show(party_size, value), style, row=1)

    def show(self, party_size, scope):
        async def callback(i):
            await i.response.edit_message(embed=coop_leaderboard_embed(i.guild, party_size, scope),
                                          view=CoopLeaderboardView(self.owner_id, party_size, scope))
        return callback


async def award_last_week(guild):
    """Gives the reward tower of last week to the best Endless player of that week (once per week)."""
    last = previous_week_key()
    if _db.get_setting("nsd_awarded_week", "") == last:
        return
    _db.set_setting("nsd_awarded_week", last)            # mark it first, so a crash can't pay twice
    rows = leaderboard(guild.id, last, 1)
    if not rows:
        return
    uid, waves = rows[0]
    key = reward_for_week(last)
    _db.conn.execute("INSERT OR IGNORE INTO tds_towers (guild_id, user_id, tower) VALUES (?, ?, ?)", (guild.id, uid, key))
    _db.conn.commit()
    try:                                                 # a DM; if DMs are closed the hub post still goes out
        user = guild.get_member(uid) or await _client.fetch_user(uid)
        await user.send(f"You won the {TOWERS[key]['name']}! Take it into your next match.")
    except (discord.HTTPException, AttributeError) as error:
        print(f"TDS weekly DM failed: {error!r}")
    hub = guild.get_channel(HUB_CHANNEL_ID)
    if hub:
        try:
            await hub.send(f"🏆 **Weekly winner!** <@{uid}> reached **Wave {waves}** in Endless and won the "
                           f"{tower_icon(guild, key)} **{TOWERS[key]['name']}**!",
                           allowed_mentions=discord.AllowedMentions(users=True))
        except discord.HTTPException as error:
            print(f"TDS weekly winner message failed: {error!r}")


async def weekly_loop(guild):
    while True:
        try:
            await award_last_week(guild)
        except Exception as error:
            print(f"TDS weekly reward failed: {error!r}")
        await asyncio.sleep(600)


# ---------------- hub ----------------
class HubView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        button(self, "START A GAME", self.start, discord.ButtonStyle.success, custom_id="nsd_start")
        button(self, "NIKO'S SHOP", self.shop, discord.ButtonStyle.primary, custom_id="nsd_shop")
        button(self, "PANCAKES INTO MUPS", self.exchange, custom_id="nsd_exchange")
        button(self, "GUIDE", self.guide, custom_id="nsd_guide", row=1, emoji="📖")
        button(self, "ENDLESS LEADERBOARD", self.leaderboard, custom_id="nsd_leaderboard", row=1, emoji="🏆")
        button(self, "CO-OP LEADERBOARD", self.coop_leaderboard, custom_id="nsd_coop_leaderboard", row=2, emoji="👥")

    async def start(self, i):
        game = GAMES.get((i.guild.id, i.user.id))
        if game:
            await i.response.send_message(f"You already have a running match: {game.channel.mention}", ephemeral=True); return
        if (i.guild.id, i.user.id) in LOBBY_BY_PLAYER:
            await i.response.send_message("You are already in a party lobby!", ephemeral=True); return
        view = StartView(i.user)
        await i.response.send_message(view.text(), view=view, ephemeral=True)

    async def shop(self, i):
        if player_is_busy(i.guild.id, i.user.id):
            await i.response.send_message("The shop is closed while you're in a lobby or match!", ephemeral=True); return
        await i.response.send_message(embed=shop_embed(i.guild, i.user.id), view=ShopView(i.guild, i.user.id), ephemeral=True)

    async def guide(self, i):
        await i.response.send_message(embed=guide_embed(i.guild, "play"), view=GuideView(i.guild, i.user.id), ephemeral=True)

    async def leaderboard(self, i):
        await i.response.send_message(embed=leaderboard_embed(i.guild, i.user.id, "week"),
                                      view=LeaderboardView(i.user.id, "week"), ephemeral=True)

    async def coop_leaderboard(self, i):
        await i.response.send_message(embed=coop_leaderboard_embed(i.guild, 2, "week"),
                                      view=CoopLeaderboardView(i.user.id, 2, "week"), ephemeral=True)

    async def exchange(self, i):
        await i.response.send_message(embed=ExchangeView.embed(i.guild, i.user.id), view=ExchangeView(i.user.id), ephemeral=True)


def hub_embed(guild) -> discord.Embed:
    text = ("There you can play in the TDS minigame!!!\n"
            "All pancakes you earn you can exchange into Mups / Vups / Robux\n\n"
            "**ABOUT --**\n"
            "*NSD (Niko's Slime Defense) is a wave defense minigame where you defend your base "
            "against evil slimes! You can buy new towers and upgrades which will increase your chances to win! "
            "Currently there are 5 modes: EASY / MEDIUM / HARD / INSANITY / ENDLESS and 11 regular maps, plus the "
            "🎄 CHRISTMAS event with its own Snow Map. You can play all of them! "
            "Classic modes (Easy, Medium, Hard, Insanity) give you a bigger reward after completion, "
            "and every map changes your reward! Solo and Co-op Endless have separate leaderboards; the weekly special tower "
            "is awarded from the Solo leaderboard only!*\n\n"
            "**Click the buttons below to start a game, open the shop or more!**")
    # custom emojis don't render in embed titles reliably, so the heading lives in the description
    heading = f"## {slime_icon(guild, 'classic')} NIKO'S SLIME DEFENSE {niko(guild)}\n\n"
    news = f"\n\n**Update** | <t:{UPDATE_TIME}:R> | --\n" + "\n".join(UPDATE_NOTES)
    return discord.Embed(description=heading + text + news, colour=COLOUR)


_ready_once = False


async def on_ready(guild):
    global _ready_once
    if _ready_once:                       # on_ready can fire again after a reconnect
        return
    _ready_once = True
    _client.add_view(HistoryView())
    asyncio.create_task(weekly_loop(guild))
    # matches do not survive a restart: remove their leftover channels
    for (channel_id,) in _db.conn.execute("SELECT channel_id FROM tds_channels").fetchall():
        channel = guild.get_channel(channel_id)
        if channel:
            await close_channel(channel)
        else:
            _db.conn.execute("DELETE FROM tds_channels WHERE channel_id=?", (channel_id,))
            _db.conn.commit()
    hub = guild.get_channel(HUB_CHANNEL_ID)
    if hub is None:
        print("TDS hub channel not found")
        return
    try:
        overwrite = hub.overwrites_for(guild.default_role)
        if overwrite.send_messages is not False:
            overwrite.send_messages = False
            mine = hub.overwrites_for(guild.me)
            mine.send_messages = True
            await hub.set_permissions(guild.me, overwrite=mine)
            await hub.set_permissions(guild.default_role, overwrite=overwrite)
    except discord.HTTPException:
        print("TDS: please disable Send Messages in the hub channel by hand")
    try:
        old = int(_db.get_setting("nsd_hub_message", "0"))
        if old:
            try:
                message = await hub.fetch_message(old)
                await message.edit(content=None, embed=hub_embed(guild), view=HubView())
                return
            except discord.NotFound:
                pass
        message = await hub.send(embed=hub_embed(guild), view=HubView())
        _db.set_setting("nsd_hub_message", str(message.id))
    except discord.HTTPException as error:
        print(f"TDS hub message failed: {error!r}")
