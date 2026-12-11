"""/reactrole: put a reaction under any message; whoever clicks it gets a role."""
import re

import discord
from discord import app_commands

LINK_RE = re.compile(r"channels/(\d+)/(\d+)/(\d+)")
CUSTOM_RE = re.compile(r"<a?:\w+:(\d+)>")
# roles with any of these permissions can never be handed out by a reaction
DANGEROUS = ("administrator", "manage_guild", "manage_roles", "manage_channels", "manage_messages",
             "manage_webhooks", "manage_nicknames", "manage_expressions", "kick_members", "ban_members",
             "moderate_members", "mention_everyone", "view_audit_log")

_client = None
_db = None


def emoji_key(emoji: str) -> str:
    custom = CUSTOM_RE.fullmatch(emoji)
    return custom.group(1) if custom else emoji.replace("\ufe0f", "")


def setup(client, db):
    global _client, _db
    _client, _db = client, db
    db.conn.execute("CREATE TABLE IF NOT EXISTS reaction_roles (guild_id INTEGER NOT NULL, channel_id INTEGER NOT NULL, "
                    "message_id INTEGER NOT NULL, emoji_key TEXT NOT NULL, emoji TEXT NOT NULL, role_id INTEGER NOT NULL, "
                    "PRIMARY KEY (message_id, emoji_key))")
    db.conn.commit()
    client.tree.add_command(group)


def _role_for(payload):
    row = _db.conn.execute("SELECT role_id FROM reaction_roles WHERE message_id=? AND emoji_key=?",
                           (payload.message_id, emoji_key(str(payload.emoji)))).fetchone()
    return row[0] if row else None


async def on_reaction(payload: discord.RawReactionActionEvent, added: bool):
    if payload.guild_id is None or payload.user_id == _client.user.id:
        return
    role_id = _role_for(payload)
    if role_id is None:
        return
    guild = _client.get_guild(payload.guild_id)
    if guild is None:
        return
    member = payload.member or guild.get_member(payload.user_id)
    role = guild.get_role(role_id)
    if member is None or member.bot or role is None:
        return
    try:
        if added:
            await member.add_roles(role, reason="Reaction role")
        else:
            await member.remove_roles(role, reason="Reaction role removed")
    except (discord.Forbidden, discord.HTTPException):
        pass


def forget_message(message_id: int):
    _db.conn.execute("DELETE FROM reaction_roles WHERE message_id=?", (message_id,))
    _db.conn.commit()


async def _find_message(interaction, link):
    found = LINK_RE.search(link)
    if not found or int(found.group(1)) != interaction.guild.id:
        return None
    channel = interaction.guild.get_channel_or_thread(int(found.group(2)))
    if channel is None:
        return None
    try:
        return await channel.fetch_message(int(found.group(3)))
    except (discord.NotFound, discord.Forbidden, discord.HTTPException):
        return None


group = app_commands.Group(name="reactrole", description="Roles by reaction (admins only)",
                           default_permissions=discord.Permissions(administrator=True), guild_only=True)


async def _admin_only(interaction) -> bool:
    if interaction.user.guild_permissions.administrator:
        return True
    await interaction.response.send_message("Only admins can do this.", ephemeral=True)
    return False


@group.command(name="add", description="Add a role reaction under a message")
@app_commands.describe(message_link="Right click the message > Copy Message Link", emoji="Emoji to click",
                       role="Role people get")
async def add(interaction: discord.Interaction, message_link: str, emoji: str, role: discord.Role):
    if not await _admin_only(interaction):
        return
    me = interaction.guild.me
    if role.is_default() or role.managed or role >= me.top_role:
        await interaction.response.send_message("I can't give that role. Move my role above it.", ephemeral=True)
        return
    if any(getattr(role.permissions, name, False) for name in DANGEROUS):
        await interaction.response.send_message("That role has moderator powers, so I won't hand it out.",
                                                ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True)
    message = await _find_message(interaction, message_link)
    if message is None:
        await interaction.followup.send("I can't find that message.", ephemeral=True)
        return
    emoji = emoji.strip()
    try:
        await message.add_reaction(emoji)
    except (discord.Forbidden, discord.HTTPException, TypeError):
        await interaction.followup.send("I couldn't add that emoji. Use one emoji from this server or a normal one.",
                                        ephemeral=True)
        return
    _db.conn.execute("INSERT OR REPLACE INTO reaction_roles VALUES (?, ?, ?, ?, ?, ?)",
                     (interaction.guild.id, message.channel.id, message.id, emoji_key(emoji), emoji, role.id))
    _db.conn.commit()
    await interaction.followup.send(f"Done! {emoji} now gives {role.mention}.", ephemeral=True)


@group.command(name="remove", description="Remove a role reaction")
async def remove(interaction: discord.Interaction, message_link: str, emoji: str):
    if not await _admin_only(interaction):
        return
    await interaction.response.defer(ephemeral=True)
    found = LINK_RE.search(message_link)
    emoji = emoji.strip()
    cur = _db.conn.execute("DELETE FROM reaction_roles WHERE guild_id=? AND message_id=? AND emoji_key=?",
                           (interaction.guild.id, int(found.group(3)) if found else 0, emoji_key(emoji)))
    _db.conn.commit()
    if not cur.rowcount:
        await interaction.followup.send("There is no such role reaction.", ephemeral=True)
        return
    message = await _find_message(interaction, message_link)
    if message is not None:
        try:
            await message.remove_reaction(emoji, interaction.guild.me)
        except (discord.Forbidden, discord.HTTPException, TypeError):
            pass
    await interaction.followup.send("Removed!", ephemeral=True)


@group.command(name="list", description="Show all role reactions")
async def list_roles(interaction: discord.Interaction):
    if not await _admin_only(interaction):
        return
    rows = _db.conn.execute("SELECT channel_id, message_id, emoji, role_id FROM reaction_roles WHERE guild_id=?",
                            (interaction.guild.id,)).fetchall()
    lines = [f"{e} <@&{r}> — https://discord.com/channels/{interaction.guild.id}/{c}/{m}" for c, m, e, r in rows]
    await interaction.response.send_message("\n".join(lines)[:1900] or "No role reactions yet.", ephemeral=True,
                                            allowed_mentions=discord.AllowedMentions.none())
