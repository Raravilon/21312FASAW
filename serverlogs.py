"""Server logs: everything useful that happens on the server goes to one channel."""
import asyncio
import io
import os

import discord

LOG_CHANNEL_ID = int(os.getenv("SERVER_LOG_CHANNEL_ID", "1580910971071762472"))
RED = discord.Colour.from_str("#e57373")
GREEN = discord.Colour.from_str("#81c784")
YELLOW = discord.Colour.from_str("#ffd54f")
BLUE = discord.Colour.from_str("#90caf9")

_client = None
_guild_id = 0
_seen_deletes: dict = {}   # audit entry id -> how many deletions it covered


def setup(client, guild_id):
    global _client, _guild_id
    _client, _guild_id = client, guild_id


def cut(text, size=1000):
    text = str(text) if text else "*(empty)*"
    return text if len(text) <= size else text[:size - 3] + "..."


def who(user):
    return f"{user.mention} ({discord.utils.escape_markdown(str(user))}, `{user.id}`)" if user else "Unknown"


async def log(guild, title, text, colour=BLUE, fields=(), file=None):
    if guild is None or guild.id != _guild_id:
        return
    channel = guild.get_channel(LOG_CHANNEL_ID)
    if channel is None:
        return
    embed = discord.Embed(title=title, description=cut(text, 4000), colour=colour, timestamp=discord.utils.utcnow())
    for name, value in fields:
        embed.add_field(name=name, value=cut(value), inline=False)
    try:
        kwargs = {"embed": embed, "allowed_mentions": discord.AllowedMentions.none()}
        if file is not None:
            kwargs["file"] = file
        await channel.send(**kwargs)
    except (discord.Forbidden, discord.HTTPException) as error:
        print(f"Server log failed: {error!r}")


async def audit(guild, action, target_id=None):
    """The newest matching audit log entry from the last 15 seconds, or None."""
    await asyncio.sleep(1.5)   # Discord writes the audit log a bit late
    try:
        async for entry in guild.audit_logs(limit=8, action=action):
            if (discord.utils.utcnow() - entry.created_at).total_seconds() > 15:
                break
            if target_id is None or getattr(entry.target, "id", None) == target_id:
                return entry
    except (discord.Forbidden, discord.HTTPException):
        pass
    return None


def by(entry):
    if entry is None:
        return ""
    reason = f"\nReason: {entry.reason}" if entry.reason else ""
    return f"\n**By:** {who(entry.user)}{reason}"


# ---------- messages ----------
async def _who_deleted(guild, channel_id, author_id):
    """Discord only records deletions of OTHER people's messages, and groups repeated ones."""
    await asyncio.sleep(1.5)
    try:
        async for entry in guild.audit_logs(limit=8, action=discord.AuditLogAction.message_delete):
            if getattr(entry.target, "id", None) != author_id or entry.extra.channel.id != channel_id:
                continue
            count = entry.extra.count
            fresh = (discord.utils.utcnow() - entry.created_at).total_seconds() < 15
            known = _seen_deletes.get(entry.id)
            _seen_deletes[entry.id] = count
            if (known is not None and count > known) or (known is None and fresh):
                return entry.user
    except (discord.Forbidden, discord.HTTPException):
        return "no_access"
    return None


async def on_raw_message_delete(payload):
    guild = _client.get_guild(payload.guild_id) if payload.guild_id else None
    if guild is None or guild.id != _guild_id:
        return
    message = payload.cached_message
    place = f"<#{payload.channel_id}>"
    if message is None:
        await log(guild, "Message deleted",
                  f"**Channel:** {place}\n**Message ID:** `{payload.message_id}`\n"
                  "It was too old for my memory, so I don't know the text or author.", RED)
        return
    deleter = await _who_deleted(guild, payload.channel_id, message.author.id)
    if deleter == "no_access":
        deleted_by = "Unknown (I need View Audit Log)"
    elif deleter is None:
        deleted_by = "Most likely the author (or a bot)"
    else:
        deleted_by = who(deleter)
    fields = [("Text", message.content)]
    if message.attachments:
        fields.append(("Files", "\n".join(f"{a.filename}: {a.url}" for a in message.attachments)))
    if message.stickers:
        fields.append(("Stickers", ", ".join(s.name for s in message.stickers)))
    if message.embeds and not message.content:
        first = message.embeds[0]
        fields.append(("Embed", f"{first.title or ''}\n{first.description or ''}"))
    await log(guild, "Message deleted",
              f"**Author:** {who(message.author)}\n**Deleted by:** {deleted_by}\n**Channel:** {place}", RED, fields)


async def on_raw_bulk_message_delete(payload):
    guild = _client.get_guild(payload.guild_id) if payload.guild_id else None
    if guild is None or guild.id != _guild_id:
        return
    entry = await audit(guild, discord.AuditLogAction.message_bulk_delete, payload.channel_id)
    saved = "\n".join(f"[{m.created_at:%Y-%m-%d %H:%M}] {m.author} ({m.author.id}): {m.content}"
                      for m in sorted(payload.cached_messages, key=lambda m: m.id))
    file = discord.File(io.BytesIO(saved.encode()), filename="deleted.txt") if saved else None
    await log(guild, "Many messages deleted",
              f"**Channel:** <#{payload.channel_id}>\n**Amount:** {len(payload.message_ids)}{by(entry)}",
              RED, file=file)


async def on_message_edit(before, after):
    if after.guild is None or after.author.bot or before.content == after.content:
        return
    await log(after.guild, "Message edited",
              f"**Author:** {who(after.author)}\n**Channel:** {after.channel.mention}\n[Jump]({after.jump_url})",
              YELLOW, [("Before", before.content), ("After", after.content)])


# ---------- members ----------
async def on_member_join(member):
    await log(member.guild, "Member joined",
              f"{who(member)}\n**Account created:** {discord.utils.format_dt(member.created_at, 'R')}", GREEN)


async def on_raw_member_remove(payload):
    guild = _client.get_guild(payload.guild_id)
    if guild is None or guild.id != _guild_id:
        return
    user = payload.user
    entry = await audit(guild, discord.AuditLogAction.kick, user.id)
    roles = ", ".join(r.mention for r in getattr(user, "roles", [])[1:])
    await log(guild, "Member kicked" if entry else "Member left", f"{who(user)}{by(entry)}", RED,
              [("Roles", roles)] if roles else ())


async def on_member_ban(guild, user):
    entry = await audit(guild, discord.AuditLogAction.ban, user.id)
    await log(guild, "Member banned", f"{who(user)}{by(entry)}", RED)


async def on_member_unban(guild, user):
    entry = await audit(guild, discord.AuditLogAction.unban, user.id)
    await log(guild, "Member unbanned", f"{who(user)}{by(entry)}", GREEN)


async def on_member_update(before, after):
    guild = after.guild
    if before.nick != after.nick:
        entry = await audit(guild, discord.AuditLogAction.member_update, after.id)
        await log(guild, "Nickname changed", f"{who(after)}{by(entry)}", YELLOW,
                  [("Before", before.nick or before.name), ("After", after.nick or after.name)])
    added = [r for r in after.roles if r not in before.roles]
    removed = [r for r in before.roles if r not in after.roles]
    if added or removed:
        entry = await audit(guild, discord.AuditLogAction.member_role_update, after.id)
        fields = []
        if added:
            fields.append(("Added", ", ".join(r.mention for r in added)))
        if removed:
            fields.append(("Removed", ", ".join(r.mention for r in removed)))
        await log(guild, "Roles changed", f"{who(after)}{by(entry)}", YELLOW, fields)
    if before.timed_out_until != after.timed_out_until:
        entry = await audit(guild, discord.AuditLogAction.member_update, after.id)
        until = after.timed_out_until
        text = f"**Until:** {discord.utils.format_dt(until)}" if until else "Timeout removed"
        await log(guild, "Timeout", f"{who(after)}\n{text}{by(entry)}", RED if until else GREEN)


async def on_user_update(before, after):
    guild = _client.get_guild(_guild_id)
    if guild is None or guild.get_member(after.id) is None:
        return
    if str(before) != str(after) or before.global_name != after.global_name:
        await log(guild, "Username changed", who(after), YELLOW,
                  [("Before", f"{before.global_name} ({before})"), ("After", f"{after.global_name} ({after})")])
    if before.avatar != after.avatar:
        await log(guild, "Avatar changed", f"{who(after)}\n[New avatar]({after.display_avatar.url})", YELLOW)


# ---------- voice ----------
async def on_voice_state_update(member, before, after):
    guild = member.guild
    if before.channel != after.channel:
        if before.channel is None:
            await log(guild, "Joined voice", f"{who(member)} → {after.channel.mention}", GREEN)
        elif after.channel is None:
            await log(guild, "Left voice", f"{who(member)} ← {before.channel.mention}", RED)
        else:
            await log(guild, "Moved in voice",
                      f"{who(member)}: {before.channel.mention} → {after.channel.mention}", YELLOW)
    if before.mute != after.mute:
        await log(guild, "Server voice mute", f"{who(member)}: {'muted' if after.mute else 'unmuted'}", YELLOW)
    if before.deaf != after.deaf:
        await log(guild, "Server voice deafen", f"{who(member)}: {'deafened' if after.deaf else 'undeafened'}", YELLOW)


# ---------- channels, threads, roles, server ----------
async def on_guild_channel_create(channel):
    entry = await audit(channel.guild, discord.AuditLogAction.channel_create, channel.id)
    await log(channel.guild, "Channel created", f"{channel.mention} (`{channel.name}`){by(entry)}", GREEN)


async def on_guild_channel_delete(channel):
    entry = await audit(channel.guild, discord.AuditLogAction.channel_delete, channel.id)
    await log(channel.guild, "Channel deleted", f"`#{channel.name}`{by(entry)}", RED)


def _changes(before, after, names):
    return [(n.replace("_", " ").title(), f"{getattr(before, n, None)} → {getattr(after, n, None)}")
            for n in names if getattr(before, n, None) != getattr(after, n, None)]


async def on_guild_channel_update(before, after):
    fields = _changes(before, after, ("name", "topic", "slowmode_delay", "nsfw", "category", "user_limit"))
    permissions = before.overwrites != after.overwrites
    if not fields and not permissions:
        return
    action = discord.AuditLogAction.channel_update if fields else discord.AuditLogAction.overwrite_update
    entry = await audit(after.guild, action, after.id)
    if permissions:
        fields.append(("Permissions", "Channel permissions were changed"))
    await log(after.guild, "Channel changed", f"{after.mention}{by(entry)}", YELLOW, fields)


async def on_thread_create(thread):
    await log(thread.guild, "Thread created", f"{thread.mention} in <#{thread.parent_id}>", GREEN)


async def on_thread_delete(thread):
    entry = await audit(thread.guild, discord.AuditLogAction.thread_delete, thread.id)
    await log(thread.guild, "Thread deleted", f"`{thread.name}` in <#{thread.parent_id}>{by(entry)}", RED)


async def on_thread_update(before, after):
    fields = _changes(before, after, ("name", "archived", "locked"))
    if fields:
        await log(after.guild, "Thread changed", after.mention, YELLOW, fields)


async def on_guild_role_create(role):
    entry = await audit(role.guild, discord.AuditLogAction.role_create, role.id)
    await log(role.guild, "Role created", f"{role.mention}{by(entry)}", GREEN)


async def on_guild_role_delete(role):
    entry = await audit(role.guild, discord.AuditLogAction.role_delete, role.id)
    await log(role.guild, "Role deleted", f"`@{role.name}`{by(entry)}", RED)


async def on_guild_role_update(before, after):
    fields = _changes(before, after, ("name", "colour", "hoist", "mentionable"))
    if before.permissions != after.permissions:
        old = dict(before.permissions)
        fields.append(("Permissions", ", ".join(f"{'+' if v else '-'}{k}" for k, v in after.permissions if old[k] != v)))
    if not fields:
        return
    entry = await audit(after.guild, discord.AuditLogAction.role_update, after.id)
    await log(after.guild, "Role changed", f"{after.mention}{by(entry)}", YELLOW, fields)


async def on_guild_update(before, after):
    fields = _changes(before, after, ("name", "icon", "banner", "verification_level", "owner_id", "afk_channel"))
    if fields:
        entry = await audit(after, discord.AuditLogAction.guild_update)
        await log(after, "Server changed", f"**{after.name}**{by(entry)}", YELLOW, fields)


async def _list_changes(guild, title, before, after):
    old, new = {x.id: x for x in before}, {x.id: x for x in after}
    lines = [f"Added: `{new[i].name}`" for i in new.keys() - old.keys()]
    lines += [f"Removed: `{old[i].name}`" for i in old.keys() - new.keys()]
    lines += [f"Renamed: `{old[i].name}` → `{new[i].name}`" for i in old.keys() & new.keys()
              if old[i].name != new[i].name]
    if lines:
        await log(guild, title, "\n".join(lines), YELLOW)


async def on_guild_emojis_update(guild, before, after):
    await _list_changes(guild, "Emojis changed", before, after)


async def on_guild_stickers_update(guild, before, after):
    await _list_changes(guild, "Stickers changed", before, after)


async def on_invite_create(invite):
    await log(invite.guild, "Invite created",
              f"`{invite.code}` by {who(invite.inviter)} for <#{getattr(invite.channel, 'id', 0)}>", BLUE)


async def on_invite_delete(invite):
    await log(invite.guild, "Invite deleted", f"`{invite.code}`", RED)


async def on_webhooks_update(channel):
    await log(channel.guild, "Webhooks changed", channel.mention, YELLOW)


EVENTS = {name: value for name, value in list(globals().items()) if name.startswith("on_")}


async def _safe(handler, args):
    try:
        await handler(*args)
    except Exception as error:   # logging must never break the bot
        print(f"Server log error in {handler.__name__}: {error!r}")


def handle(event, args):
    handler = EVENTS.get("on_" + event)
    if handler is not None and _client is not None and _client.is_ready():
        asyncio.create_task(_safe(handler, args))
