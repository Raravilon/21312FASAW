"""Yummy items: message wallet, HP bar, item shop, bag, /use and the old treats/gifts conversion."""
import random
import re
import time

import discord
from discord import app_commands

MAX_HP = 100
REGEN_HP, REGEN_SECONDS = 5, 600     # +5 HP every 10 minutes
KO_SECONDS = 600                     # knocked out for 10 minutes at 0 HP
KO_WAKE_HP = 50
USE_COOLDOWN = 10                    # seconds between two /use
WALLET_COOLDOWN = 5                  # one message counts for the wallet at most every 5 seconds

# key: (name, server emoji, fallback emoji, HP change, price in messages or None if not sold)
ITEMS = {
    "snowball": ("Snowball", "snowball", "❄️", -5, 10),
    "tomato": ("Tomato", "tomato", "🍅", -10, 15),
    "cookie": ("Cookie", "Cookie", "🍪", 5, 10),
    "coffee": ("Coffee", "Coffee", "☕", 10, 20),
    "cheese": ("Cheese", "cheeze", "🧀", 15, 30),
    "cake": ("Cake", "cake", "🍰", 20, 40),
    "party_cake": ("Party Cake", "party_cake", "🎂", 50, None),
}
SHOP_KEYS = [k for k, v in ITEMS.items() if v[4] is not None]

# Every old treat becomes 3 pieces of one item (per copy owned)
TREAT_TO_ITEM = {
    "pumpkin_cookie": "cookie", "chocolate_pawprint": "cookie", "skeleton_biscuit": "cookie", "candy_bear": "cookie",
    "mummy_muffin": "cake", "witch_hat_truffle": "cake", "cat_paw_fudge": "cake",
    "cauldron_cocoa": "coffee", "moon_caramel": "coffee", "toffee_toad": "coffee", "maple_taffy": "coffee",
    "goober_jelly": "cheese", "gloomy_gumdrop": "cheese", "cursed_candy_corn": "cheese",
    "ghost_marshmallow": "snowball", "cobweb_cotton_candy": "snowball", "sugar_skull": "snowball",
    "spooky_lollipop": "snowball",
    "black_bombob": "tomato", "bat_wing_gummy": "tomato",
}

_client = None
_db = None
_find_emoji = None
_last_wallet: dict = {}
_last_use: dict = {}


def setup(client, db, find_emoji):
    global _client, _db, _find_emoji
    _client, _db, _find_emoji = client, db, find_emoji
    db.conn.execute("CREATE TABLE IF NOT EXISTS items (guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, "
                    "item TEXT NOT NULL, count INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (guild_id, user_id, item))")
    db.conn.commit()
    client.tree.add_command(use_command)
    client.tree.add_command(inventory_command)


# ---------- storage ----------
def add(gid, uid, key, amount=1):
    _db.conn.execute("INSERT INTO items (guild_id, user_id, item, count) VALUES (?, ?, ?, ?) "
                     "ON CONFLICT(guild_id, user_id, item) DO UPDATE SET count = count + excluded.count",
                     (gid, uid, key, amount))
    _db.conn.commit()


def take(gid, uid, key) -> bool:
    cur = _db.conn.execute("UPDATE items SET count = count - 1 WHERE guild_id=? AND user_id=? AND item=? AND count > 0",
                           (gid, uid, key))
    _db.conn.commit()
    return cur.rowcount == 1


def owned(gid, uid) -> dict:
    rows = _db.conn.execute("SELECT item, count FROM items WHERE guild_id=? AND user_id=? AND count>0",
                            (gid, uid)).fetchall()
    return dict(rows)


def add_random(gid, uid, amount=1) -> str:
    """Gives random shop items and returns a readable list."""
    got = {}
    for _ in range(amount):
        key = random.choice(SHOP_KEYS)
        got[key] = got.get(key, 0) + 1
    for key, n in got.items():
        add(gid, uid, key, n)
    return ", ".join(f"{n}x {ITEMS[k][0]}" for k, n in got.items())


def icon(guild, key) -> str:
    found = _find_emoji(guild, ITEMS[key][1])
    return str(found) if found else ITEMS[key][2]


# ---------- message wallet ----------
def wallet(gid, uid) -> int:
    return int(_db.get_flag(gid, uid, "wallet"))


def add_wallet(gid, uid, amount):
    _db.set_flag(gid, uid, "wallet", max(0, wallet(gid, uid) + amount))


def count_message(gid, uid):
    now = time.time()
    if now - _last_wallet.get((gid, uid), 0) >= WALLET_COOLDOWN:
        _last_wallet[(gid, uid)] = now
        add_wallet(gid, uid, 1)


# ---------- HP ----------
def get_hp(gid, uid) -> tuple[int, int]:
    """Returns (hp, seconds still knocked out)."""
    now = int(time.time())
    ko_until = int(_db.get_flag(gid, uid, "ko_until"))
    if ko_until > now:
        return 0, ko_until - now
    stamp = int(_db.get_flag(gid, uid, "hp_time"))
    if not stamp:
        return MAX_HP, 0
    hp = int(_db.get_flag(gid, uid, "hp"))
    if ko_until and hp <= 0:
        hp, stamp = KO_WAKE_HP, ko_until
    hp += (now - stamp) // REGEN_SECONDS * REGEN_HP
    return min(MAX_HP, hp), 0


def change_hp(gid, uid, delta) -> int:
    hp, _ = get_hp(gid, uid)
    new = max(0, min(MAX_HP, hp + delta))
    now = int(time.time())
    # keep the progress towards the next regeneration tick
    stamp = int(_db.get_flag(gid, uid, "hp_time"))
    stamp = now - (now - stamp) % REGEN_SECONDS if stamp and hp < MAX_HP else now
    _db.set_flag(gid, uid, "hp", new)
    _db.set_flag(gid, uid, "hp_time", stamp)
    _db.set_flag(gid, uid, "ko_until", now + KO_SECONDS if new == 0 else 0)
    return new


def hp_bar(gid, uid) -> str:
    hp, ko = get_hp(gid, uid)
    filled = (hp + 9) // 10
    text = f"`{'█' * filled}{'░' * (10 - filled)}` {hp}/{MAX_HP} HP"
    if ko:
        text += f"  (knocked out for {ko // 60 + 1} min)"
    return text


# ---------- shop ----------
def is_shop_request(content: str) -> bool:
    return re.sub(r"[^a-z ]", "", content.lower()).strip() in ("shop", "item shop")


async def send_shop_offer(message: discord.Message):
    try:
        await message.reply("Want a yummy item?", view=ShopOfferView(), mention_author=False)
    except (discord.Forbidden, discord.HTTPException):
        pass


def shop_embed(guild, user, index: int, notice: str = "") -> discord.Embed:
    have = owned(guild.id, user.id)
    lines = []
    for i, key in enumerate(SHOP_KEYS):
        name, _, _, hp, price = ITEMS[key]
        line = f"{icon(guild, key)} **{name} [x{have.get(key, 0)}]** -- {price} msgs ({hp:+} HP)"
        lines.append(("▶ " if i == index else "") + line)
    text = "\n".join(lines) + f"\n\n💬 Your messages to spend: **{wallet(guild.id, user.id)}**"
    if notice:
        text += f"\n{notice}"
    return discord.Embed(title="Item shop ^~^", description=text, colour=discord.Colour.from_str("#f4b6c2"))


class ShopBrowseView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=300)
        self.index = 0

    async def show(self, interaction, notice=""):
        await interaction.response.edit_message(
            embed=shop_embed(interaction.guild, interaction.user, self.index, notice), view=self)

    @discord.ui.button(label="<", style=discord.ButtonStyle.secondary)
    async def previous(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.index = (self.index - 1) % len(SHOP_KEYS)
        await self.show(interaction)

    @discord.ui.button(label="Buy", style=discord.ButtonStyle.success)
    async def buy(self, interaction: discord.Interaction, button: discord.ui.Button):
        gid, uid = interaction.guild.id, interaction.user.id
        key = SHOP_KEYS[self.index]
        name, price = ITEMS[key][0], ITEMS[key][4]
        if wallet(gid, uid) < price:
            await self.show(interaction, f"Not enough messages for {name} yet ~w~")
            return
        add_wallet(gid, uid, -price)
        add(gid, uid, key)
        await self.show(interaction, f"You got a {name}! Yummy :3")

    @discord.ui.button(label=">", style=discord.ButtonStyle.secondary)
    async def following(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.index = (self.index + 1) % len(SHOP_KEYS)
        await self.show(interaction)


class ShopOfferView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Shop", style=discord.ButtonStyle.primary, custom_id="item_shop_open")
    async def open_shop(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message(
            embed=shop_embed(interaction.guild, interaction.user, 0), view=ShopBrowseView(), ephemeral=True)


# ---------- commands ----------
@app_commands.command(name="inventory", description="See your items, HP and messages to spend")
@app_commands.guild_only()
async def inventory_command(interaction: discord.Interaction):
    gid, uid = interaction.guild.id, interaction.user.id
    have = owned(gid, uid)
    lines = [f"{icon(interaction.guild, k)} **{ITEMS[k][0]}** x{have[k]}" for k in ITEMS if k in have]
    text = "\n".join(lines) or "Your bag is empty. Write `shop` in chat!"
    text += f"\n\n{hp_bar(gid, uid)}\n💬 Messages to spend: **{wallet(gid, uid)}**"
    await interaction.response.send_message(
        embed=discord.Embed(title="Your bag", description=text, colour=discord.Colour.from_str("#f7e7d3")),
        ephemeral=True)


@app_commands.command(name="use", description="Eat an item, share it or throw it at someone")
@app_commands.describe(item="Which item", user="On whom (empty = yourself)")
@app_commands.guild_only()
async def use_command(interaction: discord.Interaction, item: str, user: discord.Member | None = None):
    gid, me = interaction.guild.id, interaction.user
    target = user or me

    async def no(text):
        await interaction.response.send_message(text, ephemeral=True)

    if item not in ITEMS:
        return await no("Pick an item from the list!")
    name, _, _, hp, _ = ITEMS[item]
    if target.bot:
        return await no("Bots don't want that.")
    if hp < 0 and target.id == me.id:
        return await no("Don't throw things at yourself! Pick someone :3")
    _, my_ko = get_hp(gid, me.id)
    if my_ko:
        return await no(f"You are knocked out for {my_ko // 60 + 1} more min x_x")
    if hp < 0 and get_hp(gid, target.id)[1]:
        return await no("They are already knocked out, be gentle!")
    wait = USE_COOLDOWN - (time.time() - _last_use.get((gid, me.id), 0))
    if wait > 0:
        return await no(f"Wait {int(wait) + 1}s!")
    if not take(gid, me.id, item):
        return await no(f"You don't have a {name}. Write `shop` in chat!")
    _last_use[(gid, me.id)] = time.time()
    new = change_hp(gid, target.id, hp)
    pic = icon(interaction.guild, item)
    if hp < 0:
        text = f"{pic} {me.mention} threw a **{name}** at {target.mention}! ({hp} HP)"
    elif target.id == me.id:
        text = f"{pic} {me.mention} enjoyed a **{name}**! (+{hp} HP)"
    else:
        text = f"{pic} {me.mention} shared a **{name}** with {target.mention}! (+{hp} HP)"
    text += f"\n{target.display_name}: {hp_bar(gid, target.id)}"
    if new == 0:
        text += f"\nOh no, {target.mention} is knocked out! x_x"
    await interaction.response.send_message(text, allowed_mentions=discord.AllowedMentions(users=[target]))


@use_command.autocomplete("item")
async def use_autocomplete(interaction: discord.Interaction, current: str):
    have = owned(interaction.guild.id, interaction.user.id)
    return [app_commands.Choice(name=f"{ITEMS[k][0]} (x{have[k]})", value=k)
            for k in ITEMS if k in have and current.lower() in ITEMS[k][0].lower()][:25]


# ---------- one-time conversion of the old treats and gifts ----------
def migrate(gid):
    """Runs once. The old tables are left untouched as a backup."""
    if _db.get_setting(f"items_migration_{gid}", "0") == "1":
        return
    converted: dict = {}

    def put(uid, key, n):
        converted[(uid, key)] = converted.get((uid, key), 0) + n

    for uid, treat, count in _db.conn.execute(
            "SELECT user_id, treat, count FROM treats WHERE guild_id=? AND count>0", (gid,)).fetchall():
        if treat in TREAT_TO_ITEM:
            put(uid, TREAT_TO_ITEM[treat], 3 * count)
    for uid, gift, count in _db.conn.execute(
            "SELECT user_id, gift, count FROM gifts WHERE guild_id=? AND count>0", (gid,)).fetchall():
        if gift == "snowflake":
            put(uid, "snowball", max(1, min(100, count // 10)))
        elif gift == "tiny_present":
            put(uid, "cookie", count)
        else:
            pieces = {"present": 3, "big_present": 8}.get(gift, 3) * count
            for _ in range(pieces):
                put(uid, random.choice(SHOP_KEYS), 1)

    with _db.conn:   # all or nothing
        for (uid, key), n in converted.items():
            _db.conn.execute("INSERT INTO items (guild_id, user_id, item, count) VALUES (?, ?, ?, ?) "
                             "ON CONFLICT(guild_id, user_id, item) DO UPDATE SET count = count + excluded.count",
                             (gid, uid, key, n))
        _db.conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, '1')", (f"items_migration_{gid}",))
    print(f"Converted treats and gifts into {len(converted)} item stacks")
