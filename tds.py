"""Niko's Slime Defense (NSD): a vertical tower defense minigame.

main.py connects it with tds.setup(...), tds.HubView() and tds.on_ready(guild).
"""
import asyncio
import random
import time

import discord

# ----------------------------------------------------------------------
#  Settings
# ----------------------------------------------------------------------
HUB_CHANNEL_ID = 1578199981511151696
MATCH_CATEGORY_ID = 1575154632173297825
LOG_CHANNEL_ID = 1578202884430897187

COLS, ROWS = 7, 6                  # columns 1-7, rows A (bottom) .. F (top)
ROW_NAMES = "ABCDEF"
SPAWN_ROW = ROWS - 1               # F: slimes appear here, no towers allowed

TICK = 0.5                         # seconds per game step
RENDER_EVERY = 1.1                 # seconds between message edits (Discord rate limits)
SPEEDS = (1, 2, 3, 4)              # picked before a match; balance is the same on every speed
DEFAULT_SPEED = 2
IDLE_LIMIT = 30 * 60               # paused / waiting this long = the match ends
CLOSE_AFTER = 10 * 60              # finished match channels delete themselves

START_BURGERS = 450

TOWERS = {
    "cannon":    {"name": "Cannon", "emoji": "CANNON", "fallback": "💣", "damage": 5, "cooldown": 1.0,
                  "hp": 20, "cost": 150, "price": 0, "freeze": 0.0},
    "cardboard": {"name": "Cardboard Box", "emoji": "Cardboardbox", "fallback": "📦", "damage": 0, "cooldown": 0.0,
                  "hp": 100, "cost": 200, "price": 300, "freeze": 0.0},
    "double":    {"name": "Double Cannon", "emoji": "DoubleCannon", "fallback": "🔫", "damage": 5, "cooldown": 1.0,
                  "shots": 2, "hp": 30, "cost": 300, "price": 500, "freeze": 0.0},
    "ice":       {"name": "Ice Cannon", "emoji": "ice_cannon", "fallback": "❄️", "damage": 1, "cooldown": 6.0,
                  "hp": 20, "cost": 150, "price": 600, "freeze": 3.0},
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
}
MEDIUM_BOSS_HP = 350
BOSS_FREEZE = 0.5                  # freezing lasts half as long on the Mega Cube
BOSS_CHILDREN = 3                  # Big Slimes that come out of a dying Mega Cube (not on Medium)
ENDLESS_BOSS_EVERY = 10
ENDLESS_BOSS_GROWTH = 0.5          # every next Endless boss has +50% of the first one's HP

# big / enchanted: first wave they appear in.  growth: extra slime HP per wave after grow_after
MODES = {
    "easy":    {"name": "Easy", "waves": 10, "big": None, "enchanted": None, "growth": 0.0, "grow_after": 0,
                "win_pancakes": 100, "win_xp": 100, "per_wave": 5},
    "medium":  {"name": "Medium", "waves": 15, "big": 5, "enchanted": 9, "growth": 0.02, "grow_after": 8,
                "win_pancakes": 250, "win_xp": 250, "per_wave": 8},
    "hard":    {"name": "Hard", "waves": 20, "big": 4, "enchanted": 7, "growth": 0.04, "grow_after": 8,
                "win_pancakes": 500, "win_xp": 500, "per_wave": 12},
    "endless": {"name": "Endless", "waves": None, "big": 6, "enchanted": 10, "growth": 0.05, "grow_after": 10,
                "win_pancakes": 0, "win_xp": 0, "per_wave": 8},
}
XP_PER_WAVE = 30

REMOVE_TOOL = "remove_tool"        # stored next to the owned towers
REMOVE_TOOL_PRICE = 100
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
UPDATE_TIME = 1796417820           # unix time, Discord shows it as "2 days ago"
UPDATE_NOTES = [
    "New: Niko's Guide (enemies, towers, modes)",
    "Medium & Hard modes",
    "Enchanted Slime & Big Slime [Boss]",
    "Double Cannon & Ice Cannon",
    "Remove Tool",
    "Upgrades 20% cheaper",
    "Match history: look back at every wave",
]

_client = None
_db = None
_give_xp = None
_find_emoji = None
_mod_log = None
GAMES: dict[tuple[int, int], "Game"] = {}
STARTING: set[tuple[int, int]] = set()


def setup(client, db, give_xp, find_emoji, mod_log):
    global _client, _db, _give_xp, _find_emoji, _mod_log
    _client, _db, _give_xp, _find_emoji, _mod_log = client, db, give_xp, find_emoji, mod_log
    c = db.conn
    c.execute("CREATE TABLE IF NOT EXISTS tds_players (guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, "
              "pancakes INTEGER NOT NULL DEFAULT 0, hp INTEGER NOT NULL DEFAULT 1, wave INTEGER NOT NULL DEFAULT 1, "
              "lim INTEGER NOT NULL DEFAULT 1, bag INTEGER NOT NULL DEFAULT 1, PRIMARY KEY (guild_id, user_id))")
    c.execute("CREATE TABLE IF NOT EXISTS tds_towers (guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, "
              "tower TEXT NOT NULL, PRIMARY KEY (guild_id, user_id, tower))")
    c.execute("CREATE TABLE IF NOT EXISTS tds_channels (channel_id INTEGER PRIMARY KEY)")
    c.execute("CREATE TABLE IF NOT EXISTS tds_history (message_id INTEGER NOT NULL, page INTEGER NOT NULL, "
              "wave INTEGER NOT NULL, text TEXT NOT NULL, PRIMARY KEY (message_id, page))")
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
    if key in owned_towers(gid, uid):
        return "You already own this tower!"
    if not spend_pancakes(gid, uid, TOWERS[key]["price"]):
        return f"Not enough Pancakes! You need {TOWERS[key]['price']}."
    _db.conn.execute("INSERT OR IGNORE INTO tds_towers (guild_id, user_id, tower) VALUES (?, ?, ?)", (gid, uid, key))
    _db.conn.commit()
    return f"You bought **{TOWERS[key]['name']}**!"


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


# ----------------------------------------------------------------------
#  Game engine (no Discord calls in here)
# ----------------------------------------------------------------------
class Tower:
    def __init__(self, key):
        self.key = key
        self.hp = TOWERS[key]["hp"]
        self.wait = 0.0


class Slime:
    def __init__(self, kind, col, hp):
        self.kind, self.col, self.row = kind, col, SPAWN_ROW
        self.hp = self.max_hp = hp
        self.move = 0.0
        self.attack = 0.0
        self.frozen = 0.0


class Snapshot:
    """How the field looked at the end of one wave (used by the match history)."""

    def __init__(self, e):
        self.wave, self.base_hp = e.wave, e.base_hp
        self.towers = {spot: Tower(t.key) for spot, t in e.towers.items()}
        self.slimes = [Slime(s.kind, s.col, s.hp) for s in e.slimes]
        for copy, original in zip(self.slimes, e.slimes):
            copy.row = original.row

    def slime_at(self, col, row):
        return next((s for s in self.slimes if s.col == col and s.row == row), None)


class Engine:
    def __init__(self, mode, loadout, upgrades):
        self.mode = mode
        self.loadout = list(loadout)
        self.base_hp = self.max_base_hp = upgrade_value("hp", upgrades["hp"])
        self.per_wave = upgrade_value("wave", upgrades["wave"])
        self.tower_limit = upgrade_value("limit", upgrades["limit"])
        self.burgers = START_BURGERS
        self.towers: dict[tuple[int, int], Tower] = {}      # (col, row)
        self.slimes: list[Slime] = []
        self.wave = 0
        self.cleared = 0
        self.in_wave = False
        self.queue: list[str] = []                          # slimes still to come this wave
        self.spawn_wait = 0.0
        self.result = None                                  # None / "win" / "loss"
        self.history: list[Snapshot] = []                   # one per played wave

    def slime_hp(self, kind, wave):
        mode = MODES[self.mode]
        if kind == "mega":
            if self.mode == "medium":
                return MEDIUM_BOSS_HP
            if self.mode == "endless":
                return round(SLIMES[kind]["hp"] * (1 + ENDLESS_BOSS_GROWTH * max(0, wave // ENDLESS_BOSS_EVERY - 1)))
            return SLIMES[kind]["hp"]
        return round(SLIMES[kind]["hp"] * (1 + mode["growth"]) ** max(0, wave - mode["grow_after"]))

    def composition(self, wave) -> dict:
        mode, total = MODES[self.mode], self.wave_size(wave)
        counts = {}
        for kind, most in (("big", 0.30), ("enchanted", 0.30)):
            first = mode[kind]
            if first and wave >= first:
                share = min(most, 0.12 + 0.02 * (wave - first))
                counts[kind] = max(1, int(total * share))
        counts["classic"] = total - sum(counts.values())
        if self.has_boss(wave):
            counts["mega"] = 1
        return counts

    def has_boss(self, wave):
        if self.mode == "endless":
            return wave % ENDLESS_BOSS_EVERY == 0
        return self.mode in ("medium", "hard") and wave == MODES[self.mode]["waves"]

    def wave_size(self, wave):
        return min(2 + wave, 30)

    def spawn_gap(self, wave):
        return max(1.2, 3.5 - 0.15 * wave)

    def start_wave(self) -> bool:
        if self.in_wave or self.result:
            return False
        self.wave += 1
        self.in_wave = True
        self.queue = [kind for kind, n in self.composition(self.wave).items() for _ in range(n)]
        random.shuffle(self.queue)
        self.queue.sort(key=lambda kind: kind != "mega")    # taken from the end: the boss comes last
        self.spawn_wait = 0.0
        return True

    def slime_at(self, col, row):
        return next((s for s in self.slimes if s.col == col and s.row == row), None)

    def split(self, boss):
        """Big Slimes appear around a dead boss; those without a free spot come from the top."""
        hp = self.slime_hp("big", self.wave)
        cols = [c for c in (boss.col, boss.col - 1, boss.col + 1) if 0 <= c < COLS]
        placed = 0
        for col in cols[:BOSS_CHILDREN]:
            if not self.slime_at(col, boss.row) and (col, boss.row) not in self.towers:
                child = Slime("big", col, hp)
                child.row = boss.row
                self.slimes.append(child)
                placed += 1
        self.queue += ["big"] * (BOSS_CHILDREN - placed)

    def remove(self, col, row) -> int | None:
        """Removes a tower and returns the refunded burgers (None if nothing is there)."""
        tower = self.towers.pop((col, row), None)
        if tower is None or self.result:
            return None
        refund = int(TOWERS[tower.key]["cost"] * REMOVE_REFUND)
        self.burgers += refund
        return refund

    def place(self, key, col, row) -> str | None:
        """Returns an error text, or None when the tower was placed."""
        if self.result: return "The match is over."
        if key not in self.loadout: return "That tower is not in your bag."
        if not (0 <= col < COLS and 0 <= row < SPAWN_ROW): return "You can't build there."
        if (col, row) in self.towers or self.slime_at(col, row): return "That spot is taken!"
        if len(self.towers) >= self.tower_limit: return f"Tower limit reached ({self.tower_limit})!"
        cost = TOWERS[key]["cost"]
        if self.burgers < cost: return f"Not enough burgers! You need {cost}."
        self.burgers -= cost
        self.towers[(col, row)] = Tower(key)
        return None

    def step(self, dt=TICK) -> bool:
        """Advances the battle. Returns True if something visible changed."""
        if not self.in_wave or self.result:
            return False
        changed = False
        # spawn
        self.spawn_wait -= dt
        if self.queue and self.spawn_wait <= 0:
            free = [c for c in range(COLS) if not self.slime_at(c, SPAWN_ROW)]
            if free:
                kind = self.queue.pop()
                self.slimes.append(Slime(kind, random.choice(free), self.slime_hp(kind, self.wave)))
                self.spawn_wait = self.spawn_gap(self.wave)
                changed = True
        # towers shoot the closest slime above them
        for (col, row), tower in self.towers.items():
            spec = TOWERS[tower.key]
            if not spec["damage"]:
                continue
            tower.wait = max(0.0, tower.wait - dt)
            if tower.wait > 0:
                continue
            targets = [s for s in self.slimes if s.col == col and s.row > row and s.hp > 0]
            if targets:
                target = min(targets, key=lambda s: s.row)
                target.hp -= spec["damage"] * spec.get("shots", 1)
                if spec["freeze"] and not SLIMES[target.kind]["freeze_immune"]:
                    target.frozen = spec["freeze"] * (BOSS_FREEZE if target.kind == "mega" else 1)
                tower.wait = spec["cooldown"]
                changed = True
        dead = [s for s in self.slimes if s.hp <= 0]
        if dead:
            self.slimes = [s for s in self.slimes if s.hp > 0]
            self.burgers += sum(SLIMES[s.kind]["reward"] for s in dead)
            for boss in [s for s in dead if s.kind == "mega" and self.mode != "medium"]:
                self.split(boss)
        # slimes move / attack (lowest first, so a queue moves smoothly)
        for s in sorted(self.slimes, key=lambda s: s.row):
            spec = SLIMES[s.kind]
            if s.frozen > 0:
                s.frozen -= dt
                continue
            tower = self.towers.get((s.col, s.row - 1))
            if tower:
                s.attack += dt
                if s.attack >= spec["attack_every"]:
                    s.attack = 0.0
                    tower.hp -= spec["damage"]
                    changed = True
                    if tower.hp <= 0:
                        del self.towers[(s.col, s.row - 1)]
                continue
            s.move = min(s.move + dt, spec["speed"])
            if s.move < spec["speed"]:
                continue
            if s.row == 0:
                self.slimes.remove(s)
                self.base_hp = max(0, self.base_hp - spec["base_damage"])
                changed = True
            elif not self.slime_at(s.col, s.row - 1):
                s.row -= 1
                s.move = 0.0
                changed = True
        # end of wave / match
        if self.base_hp <= 0:
            self.result, self.in_wave = "loss", False
            self.history.append(Snapshot(self))
            return True
        if not self.queue and not self.slimes:
            self.in_wave = False
            self.cleared = self.wave
            self.burgers += self.per_wave
            self.history.append(Snapshot(self))
            if MODES[self.mode]["waves"] == self.wave:
                self.result = "win"
            return True
        return changed

    def rewards(self):
        """(pancakes, xp)"""
        if self.result == "win":
            return MODES[self.mode]["win_pancakes"], XP_PER_WAVE * self.cleared + MODES[self.mode]["win_xp"]
        return MODES[self.mode]["per_wave"] * self.cleared, XP_PER_WAVE * self.cleared


# ----------------------------------------------------------------------
#  Drawing
# ----------------------------------------------------------------------
def draw_board(guild, e: Engine) -> str:
    grass = em(guild, "grass", "🌿")
    lines = ["".join(f"{n}️⃣" for n in range(1, COLS + 1))]
    for row in range(ROWS - 1, -1, -1):
        cells = []
        for col in range(COLS):
            s = e.slime_at(col, row)
            t = e.towers.get((col, row))
            cells.append(slime_icon(guild, s.kind) if s else tower_icon(guild, t.key) if t else grass)
        lines.append("".join(cells) + f"  **{ROW_NAMES[row]}**")
    lines.append("**------------ BASE ------------**")
    return "\n".join(lines)


def wave_label(e: Engine) -> str:
    total = MODES[e.mode]["waves"]
    return f"{e.wave}/{total}" if total else str(e.wave)


def match_embed(guild, game) -> discord.Embed:
    e = game.engine
    text = draw_board(guild, e)
    text += (f"\n💗 **{e.base_hp}**  |  WAVE **{wave_label(e)}**  |  {burger(guild)} **{e.burgers}**"
             f"  |  🔒 {len(e.towers)}/{e.tower_limit}")
    embed = discord.Embed(title=f"Niko's Slime Defense · {MODES[e.mode]['name']} · x{game.speed}", description=text, colour=COLOUR)
    if e.slimes:
        ordered = sorted(e.slimes, key=lambda s: s.row)
        parts = [f"`{s.col + 1}{ROW_NAMES[s.row]}` {slime_icon(guild, s.kind)} {s.hp}/{s.max_hp}{' 🧊' if s.frozen > 0 else ''}" for s in ordered[:12]]
        if len(ordered) > 12:
            parts.append(f"+{len(ordered) - 12} more")
        embed.add_field(name=f"{slime_icon(guild, 'classic')} Slime HP", value=" · ".join(parts), inline=False)
    if e.towers:
        parts = [f"`{c + 1}{ROW_NAMES[r]}` {tower_icon(guild, t.key)} {t.hp}" for (c, r), t in sorted(e.towers.items())]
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
        status = f"Build, then press Start wave. Next: {coming}"
    embed.set_footer(text=status)
    return embed


# ----------------------------------------------------------------------
#  One running match
# ----------------------------------------------------------------------
class Game:
    def __init__(self, member, channel, engine, speed=DEFAULT_SPEED):
        self.speed = speed
        self.member, self.guild, self.channel, self.engine = member, member.guild, channel, engine
        self.paused = False
        self.message = None
        self.pause_message = None
        self.dirty = False
        self.over = False
        self.last_action = time.time()
        self.lock = asyncio.Lock()
        self.task = None

    @property
    def key(self):
        return self.guild.id, self.member.id

    async def render(self):
        if self.over or self.message is None:
            return
        async with self.lock:
            if self.over:
                return
            self.dirty = False
            try:
                await self.message.edit(embed=match_embed(self.guild, self), view=MatchView(self))
            except discord.NotFound:
                self.message = None
            except discord.HTTPException:
                self.dirty = True

    async def run(self):
        last_render = 0.0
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
                    if self.engine.step():
                        self.dirty = True
                    if not self.engine.in_wave:
                        self.dirty = True
                elif time.time() - self.last_action > IDLE_LIMIT:
                    await self.finish(forced=True)
                    return
                if self.engine.result:
                    await self.finish()
                    return
                if self.dirty and time.time() - last_render >= RENDER_EVERY:
                    last_render = time.time()
                    await self.render()
        except asyncio.CancelledError:
            raise
        except Exception as error:                      # never leave a stuck match behind
            print(f"TDS match crashed: {error!r}")
            await self.finish(forced=True)

    async def set_paused(self, value: bool):
        self.paused = value
        self.last_action = time.time()
        if not value and self.pause_message:
            try: await self.pause_message.delete()
            except discord.HTTPException: pass
            self.pause_message = None
        await self.render()

    async def finish(self, forced=False):
        if self.over:
            return
        self.over = True                                 # set before any await: rewards are paid once
        e = self.engine
        if forced and not e.result:
            if e.in_wave or not e.history:                # quit in the middle of a wave (or before the first)
                e.history.append(Snapshot(e))
            e.result, e.in_wave = "loss", False
        GAMES.pop(self.key, None)
        pancakes, xp = e.rewards()
        add_pancakes(self.guild.id, self.member.id, pancakes)
        if xp:
            try: await _give_xp(self.member, xp)
            except discord.HTTPException: pass
        g = self.guild
        title = "TRIUMPH" if e.result == "win" else "LOSS"
        waves = "All Cleared" if e.result == "win" else (
            f"{e.cleared}/{MODES[e.mode]['waves']}" if MODES[e.mode]["waves"] else str(e.cleared))
        summary = (f"{pancake(g)} Pancakes: **+{pancakes}**\n✨ XP: **+{xp}**\n"
                   f"🎚️ Mode: **{MODES[e.mode]['name']}**\n🌊 Waves: **{waves}**")
        result = discord.Embed(title=f"{coin(g)} {title} {coin(g)}", description=summary, colour=COLOUR)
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
        log = g.get_channel(LOG_CHANNEL_ID)
        if log:
            loadout = "\n".join(f"{tower_icon(g, k)} {TOWERS[k]['name']}" for k in e.loadout)
            footer = f"{summary}\n\n**Loadout:**\n{loadout}"
            pages = [(snap.wave, f"{draw_board(g, snap)}\n💗 **{snap.base_hp}**  |  "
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
            except discord.HTTPException as error:
                print(f"TDS log failed: {error!r}")
        asyncio.create_task(close_channel(self.channel, CLOSE_AFTER))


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
    def __init__(self, game: Game):
        super().__init__(game.member.id, timeout=None)
        self.game = game
        button(self, "Place tower", self.place, discord.ButtonStyle.success)
        if has_remove_tool(*game.key):
            button(self, "Remove tower", self.remove, disabled=not game.engine.towers)
        button(self, "Start wave", self.start, discord.ButtonStyle.primary, disabled=game.engine.in_wave or game.paused)
        button(self, "Pause", self.pause, disabled=game.paused)
        button(self, "End match", self.end, discord.ButtonStyle.danger)

    async def place(self, i):
        if self.game.over:
            await i.response.send_message("The match is over.", ephemeral=True); return
        self.game.last_action = time.time()
        view = PickTowerView(self.game)
        await i.response.send_message(view.text(), view=view, ephemeral=True)

    async def remove(self, i):
        if self.game.over or not self.game.engine.towers:
            await i.response.send_message("There is nothing to remove.", ephemeral=True); return
        self.game.last_action = time.time()
        view = RemoveView(self.game)
        await i.response.send_message(view.text(), view=view, ephemeral=True)

    async def start(self, i):
        await i.response.defer()
        if not self.game.paused and self.game.engine.start_wave():
            self.game.last_action = time.time()
            await self.game.render()

    async def pause(self, i):
        await i.response.defer()
        if self.game.over or self.game.paused:
            return
        await self.game.set_paused(True)
        self.game.pause_message = await self.game.channel.send(
            "⏸️ **You paused your game!**\n*Click below to resume*", view=ResumeView(self.game))

    async def end(self, i):
        if self.game.over:
            await i.response.send_message("The match is over.", ephemeral=True); return
        self.game.paused = True
        self.game.dirty = True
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
    """Pick one of the placed towers to remove (a menu holds 25, so there can be two)."""

    def __init__(self, game):
        super().__init__(game.member.id, timeout=180)
        self.game = game
        placed = sorted(game.engine.towers.items(), key=lambda item: (item[0][1], item[0][0]))
        for n in range(0, len(placed), 25):
            menu = discord.ui.Select(placeholder="Pick a tower to remove" + (" (more)" if n else ""), options=[
                discord.SelectOption(label=f"{c + 1}{ROW_NAMES[r]} {TOWERS[t.key]['name']}", value=f"{c}:{r}",
                                     description=f"HP {t.hp} · refund {int(TOWERS[t.key]['cost'] * REMOVE_REFUND)} burgers")
                for (c, r), t in placed[n:n + 25]])
            menu.callback = self.pick(menu)
            self.add_item(menu)

    def text(self, note=""):
        g = self.game.guild
        return (f"{note}\n" if note else "") + f"{burger(g)} **{self.game.engine.burgers}**\n**Which tower do you want to remove?**"

    def pick(self, menu):
        async def callback(i):
            col, row = map(int, menu.values[0].split(":"))
            refund = None if self.game.over else self.game.engine.remove(col, row)
            note = "⚠️ That tower is already gone." if refund is None else f"✅ Removed **{col + 1}{ROW_NAMES[row]}**, +{refund} burgers."
            if self.game.over or not self.game.engine.towers:
                await i.response.edit_message(content=note, view=None)
            else:
                view = RemoveView(self.game)
                await i.response.edit_message(content=view.text(note), view=view)
            self.game.last_action = time.time()
            await self.game.render()
        return callback


class PickTowerView(OwnedView):
    """Step 1: tower. Step 2: column. Step 3: row (only free spots are clickable)."""

    def __init__(self, game, tower=None, col=None):
        super().__init__(game.member.id, timeout=180)
        self.game, self.tower, self.col = game, tower, col
        g, e = game.guild, game.engine
        if tower is None:
            for key in e.loadout:
                button(self, f"{TOWERS[key]['name']} - {TOWERS[key]['cost']}", self.go(tower=key),
                       discord.ButtonStyle.primary, emoji=tower_icon(g, key))
        elif col is None:
            for c in range(COLS):
                button(self, str(c + 1), self.go(tower=tower, col=c), discord.ButtonStyle.primary, row=c // 4)
            button(self, "Back", self.go(), row=2)
        else:
            for n, r in enumerate(range(SPAWN_ROW - 1, -1, -1)):
                taken = (col, r) in e.towers or e.slime_at(col, r) is not None
                button(self, f"{col + 1}{ROW_NAMES[r]}", self.build(r), discord.ButtonStyle.success,
                       row=n // 3, disabled=taken)
            button(self, "Back", self.go(tower=tower), row=2)

    def text(self, note=""):
        g, e = self.game.guild, self.game.engine
        head = f"{note}\n" if note else ""
        head += f"{burger(g)} **{e.burgers}**  |  🔒 {len(e.towers)}/{e.tower_limit}\n"
        if self.tower is None:
            return head + "**Pick a tower to place!**"
        name = f"{tower_icon(g, self.tower)} {TOWERS[self.tower]['name']}"
        if self.col is None:
            return head + f"{name}: **pick a column (1-7)**"
        return head + f"{name}, column {self.col + 1}: **pick a row** (E is the top, A is next to the base)"

    def go(self, tower=None, col=None):
        async def callback(i):
            view = PickTowerView(self.game, tower, col)
            await i.response.edit_message(content=view.text(), view=view)
        return callback

    def build(self, row):
        async def callback(i):
            if self.game.over:
                await i.response.edit_message(content="The match is over.", view=None); return
            error = self.game.engine.place(self.tower, self.col, row)
            if error:
                view = PickTowerView(self.game, self.tower, self.col)
                await i.response.edit_message(content=view.text(f"⚠️ {error}"), view=view); return
            self.game.last_action = time.time()
            # stay on the same tower, so building several in a row is quick
            view = PickTowerView(self.game, self.tower)
            await i.response.edit_message(content=view.text(f"✅ Placed at **{self.col + 1}{ROW_NAMES[row]}**!"), view=view)
            await self.game.render()
        return callback


class LeaveView(OwnedView):
    def __init__(self, owner_id):
        super().__init__(owner_id, timeout=None)
        button(self, "Leave", self.leave, discord.ButtonStyle.danger)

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
        self.build()

    def build(self):
        self.clear_items()
        mode = discord.ui.Select(placeholder="Pick a mode", row=0, options=[
            discord.SelectOption(label=m["name"], value=k, default=k == self.mode,
                                 description=f"{m['waves']} waves" if m["waves"] else "Waves never stop")
            for k, m in MODES.items()])
        towers = discord.ui.Select(placeholder="Pick your towers", row=1, min_values=1,
                                   max_values=min(self.bag, len(self.owned)), options=[
            discord.SelectOption(label=TOWERS[k]["name"], value=k, default=k in self.towers,
                                 description=f"Place cost: {TOWERS[k]['cost']} burgers")
            for k in self.owned])

        async def mode_cb(i):
            self.mode = mode.values[0]; self.build()
            await i.response.edit_message(content=self.text(), view=self)

        async def towers_cb(i):
            self.towers = list(towers.values); self.build()
            await i.response.edit_message(content=self.text(), view=self)

        speed = discord.ui.Select(placeholder="Pick a game speed", row=2, options=[
            discord.SelectOption(label=f"Speed x{n}", value=str(n), default=n == self.speed) for n in SPEEDS])

        async def speed_cb(i):
            self.speed = int(speed.values[0]); self.build()
            await i.response.edit_message(content=self.text(), view=self)

        mode.callback, towers.callback, speed.callback = mode_cb, towers_cb, speed_cb
        self.add_item(mode); self.add_item(towers); self.add_item(speed)
        button(self, "Confirm and start", self.confirm, discord.ButtonStyle.success, row=3)

    def text(self):
        names = ", ".join(TOWERS[k]["name"] for k in self.towers)
        return (f"**New match**\nMode: **{MODES[self.mode]['name']}**\nSpeed: **x{self.speed}**\n"
                f"Tower bag ({len(self.towers)}/{self.bag}): **{names}**")

    async def confirm(self, i):
        key = (i.guild.id, i.user.id)
        if key in GAMES or key in STARTING:
            await i.response.send_message("You already have a running match!", ephemeral=True); return
        STARTING.add(key)
        try:
            self.stop()
            await i.response.edit_message(content="Creating your match...", view=None)
            try:
                game = await start_game(i.user, self.mode, self.towers, self.speed)
            except (discord.HTTPException, RuntimeError) as error:
                print(f"TDS could not start a match: {error!r}")
                await i.edit_original_response(content="I couldn't create your match channel. Please tell an admin!")
                return
            await i.edit_original_response(content=f"Your match is ready: {game.channel.mention}")
        finally:
            STARTING.discard(key)


async def start_game(member, mode, loadout, speed=DEFAULT_SPEED) -> Game:
    guild = member.guild
    category = guild.get_channel(MATCH_CATEGORY_ID)
    if category is None:
        raise RuntimeError("match category not found")
    overwrites = {
        guild.default_role: discord.PermissionOverwrite(view_channel=False),
        member: discord.PermissionOverwrite(view_channel=True, read_message_history=True, send_messages=False),
        guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True,
                                              embed_links=True, manage_channels=True),
    }
    channel = await guild.create_text_channel(f"nsd-{member.name}"[:90], category=category, overwrites=overwrites)
    _db.conn.execute("INSERT OR IGNORE INTO tds_channels (channel_id) VALUES (?)", (channel.id,))
    _db.conn.commit()
    ups = player(guild.id, member.id)
    game = Game(member, channel, Engine(mode, loadout, ups), speed)
    try:
        game.message = await channel.send(content=member.mention, embed=match_embed(guild, game), view=MatchView(game))
    except discord.HTTPException:
        await close_channel(channel)
        raise
    GAMES[game.key] = game
    game.task = asyncio.create_task(game.run())
    return game


# ---------------- shops ----------------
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
    text += f"\nYour Pancakes: **{data['pancakes']}** {pancake(guild)}"
    return discord.Embed(description=f"## Niko's Pancake Shop! {niko(guild)}\n" + text, colour=COLOUR)


class ShopView(OwnedView):
    def __init__(self, guild, uid):
        super().__init__(uid)
        for n, (key, up) in enumerate(UPGRADES.items()):
            button(self, up[0], self.buy(key), discord.ButtonStyle.success, row=n // 2)
        button(self, "Remove Tool", self.tool, discord.ButtonStyle.success, row=2, disabled=has_remove_tool(guild.id, uid))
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

    async def towers(self, i):
        await i.response.edit_message(content=None, embed=tower_shop_embed(i.guild, i.user.id, 0),
                                      view=TowerShopView(i.guild, i.user.id, 0))


PER_PAGE = 3


def tower_pages():
    keys = list(TOWERS)
    return [keys[n:n + PER_PAGE] for n in range(0, len(keys), PER_PAGE)]


def tower_shop_embed(guild, uid, page) -> discord.Embed:
    owned = owned_towers(guild.id, uid)
    text = f"Buy upgrades, towers and many more! ^~^\n\n**Tower Page {page + 1} --**\n"
    for key in tower_pages()[page]:
        t = TOWERS[key]
        text += f"\n{tower_icon(guild, key)} **{t['name']}**\n"
        if t["damage"]:
            shots = f" x{t['shots']}" if "shots" in t else ""
            text += f"⚔️ Damage: {t['damage']}{shots}\n⌛ Cooldown: {t['cooldown']:g}s (at x1 speed)\n"
        text += f"❤️ HP: {t['hp']}\n{burger(guild)} Place: {t['cost']}\n"
        if t["freeze"]:
            text += f"✨ Spec: freezes an enemy for {t['freeze']:g}s (at x1 speed), not Enchanted Slimes\n"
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
GUIDE_TABS = {"play": "How to play", "enemies": "Enemies", "towers": "Towers", "modes": "Modes"}


def guide_embed(guild, tab) -> discord.Embed:
    parts = []
    if tab == "play":
        parts.append("1. Press **START A GAME**, pick a mode, towers and speed\n"
                     "2. **Place tower**: tower -> column -> row\n"
                     "3. Press **Start wave**\n"
                     "4. Towers shoot **up** their column. Don't let slimes reach the BASE!\n"
                     "5. **Pause** stops the battle, you can still build")
    elif tab == "enemies":
        for key, slime in SLIMES.items():
            icon = slime_icon(guild, key)
            boss = " (BOSS)" if key == "mega" else ""
            text = f"{icon} **{slime['name']}{boss}** {icon}\nHealth: {slime['hp']}"
            if key == "mega":
                text += f" *({MEDIUM_BOSS_HP} on Medium, grows in Endless)*"
            text += f"\nSpeed: {slime['speed']:g}s per row\nDamage: {slime['damage']}"
            if slime["freeze_immune"]:
                text += "\n✨ *Can't be frozen!*"
            if key == "mega":
                text += f"\n✨ *Splits into {BOSS_CHILDREN} Big Slimes (not on Medium). Freezing lasts half as long*"
            parts.append(text)
        parts.append("*Health is the starting value, it grows in later waves.*")
    elif tab == "towers":
        for key, tower in TOWERS.items():
            icon = tower_icon(guild, key)
            text = f"{icon} **{tower['name']}** {icon}\n"
            if tower["damage"]:
                shots = f" x{tower['shots']}" if "shots" in tower else ""
                text += f"Damage: {tower['damage']}{shots}\nCooldown: {tower['cooldown']:g}s\n"
            text += f"Health: {tower['hp']}\nPlace$: {tower['cost']}"
            if tower["freeze"]:
                text += f"\n✨ *Freezes an enemy for {tower['freeze']:g}s*"
            if not tower["damage"]:
                text += "\n✨ *Blocks slimes*"
            parts.append(text)
    else:
        for key, mode in MODES.items():
            if mode["waves"]:
                boss = ", boss at the end" if key in ("medium", "hard") else ""
                parts.append(f"**{mode['name']}**\n{mode['waves']} waves{boss}\n"
                             f"Reward: {mode['win_pancakes']} {pancake(guild)} for a win")
            else:
                parts.append(f"**{mode['name']}**\nNever ends, boss every {ENDLESS_BOSS_EVERY} waves\n"
                             f"Reward: {mode['per_wave']} {pancake(guild)} per cleared wave")
    if tab in ("enemies", "towers"):
        parts.append("*Times are for speed x1.*")
    heading = f"## 📖 Niko's Guide: {GUIDE_TABS[tab]} {niko(guild)}\n"
    return discord.Embed(description=heading + "\n\n".join(parts), colour=COLOUR)


class GuideView(OwnedView):
    def __init__(self, uid, tab="play"):
        super().__init__(uid, timeout=600)
        for key, label in GUIDE_TABS.items():
            style = discord.ButtonStyle.primary if key == tab else discord.ButtonStyle.secondary
            button(self, label, self.show(key), style)

    def show(self, tab):
        async def callback(i):
            await i.response.edit_message(embed=guide_embed(i.guild, tab), view=GuideView(self.owner_id, tab))
        return callback


# ---------------- hub ----------------
class HubView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        button(self, "START A GAME", self.start, discord.ButtonStyle.success, custom_id="nsd_start")
        button(self, "NIKO'S SHOP", self.shop, discord.ButtonStyle.primary, custom_id="nsd_shop")
        button(self, "PANCAKES INTO MUPS", self.exchange, custom_id="nsd_exchange")
        button(self, "GUIDE", self.guide, custom_id="nsd_guide", row=1, emoji="📖")

    async def start(self, i):
        game = GAMES.get((i.guild.id, i.user.id))
        if game:
            await i.response.send_message(f"You already have a running match: {game.channel.mention}", ephemeral=True); return
        view = StartView(i.user)
        await i.response.send_message(view.text(), view=view, ephemeral=True)

    async def shop(self, i):
        if (i.guild.id, i.user.id) in GAMES:
            await i.response.send_message("The shop is closed while you're in a match!", ephemeral=True); return
        await i.response.send_message(embed=shop_embed(i.guild, i.user.id), view=ShopView(i.guild, i.user.id), ephemeral=True)

    async def guide(self, i):
        await i.response.send_message(embed=guide_embed(i.guild, "play"), view=GuideView(i.user.id), ephemeral=True)

    async def exchange(self, i):
        await i.response.send_message(embed=ExchangeView.embed(i.guild, i.user.id), view=ExchangeView(i.user.id), ephemeral=True)


def hub_embed(guild) -> discord.Embed:
    text = ("There you can play in the TDS minigame!!!\n"
            "All pancakes you earn you can exchange into Mups / Vups / Robux\n\n"
            "**ABOUT --**\n"
            "*NSD (Niko's Slime Defense) is a wave defense minigame where you defend your base "
            "against evil slimes! You can buy new towers and upgrades which will increase your chances to win! "
            "Currently there are 4 modes: EASY / MEDIUM / HARD / ENDLESS. You can play all of them! "
            "Classic modes (Easy, Medium, Hard) give you a bigger reward after completion!*\n\n"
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
