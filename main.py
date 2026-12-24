
import os
import json
import time
import sqlite3
import asyncio
import discord
import yt_dlp

from discord.ext import commands
from discord import app_commands
from dotenv import load_dotenv

# =====================================
# TOHANIX CONFIG
# =====================================

load_dotenv()

TOKEN = os.getenv("DISCORD_TOKEN")
DEVELOPER_ID = 1461725972251545630
DEVELOPER_NAME = "Tohan Ahmed"

DB = sqlite3.connect("tohanix.db")
DB.execute("""CREATE TABLE IF NOT EXISTS premium (
    guild_id INTEGER PRIMARY KEY,
    expires REAL
)""")
DB.execute("""CREATE TABLE IF NOT EXISTS noprefix (
    user_id INTEGER PRIMARY KEY,
    expires REAL
)""")
DB.execute("""CREATE TABLE IF NOT EXISTS blocked (
    user_id INTEGER PRIMARY KEY
)""")
DB.execute("""CREATE TABLE IF NOT EXISTS settings (
    guild_id INTEGER PRIMARY KEY,
    prefix TEXT
)""")
DB.commit()

queues = {}

# =====================================
# DATABASE HELPERS
# =====================================

def execute(query, values=()):
    DB.execute(query, values)
    DB.commit()

def fetch(query, values=()):
    return DB.execute(query, values).fetchall()

def is_owner(user):
    return user.id == DEVELOPER_ID

def is_blocked(user_id):
    return fetch("SELECT user_id FROM blocked WHERE user_id=?", (user_id,)) != []

def has_noprefix(user_id):
    result = fetch(
        "SELECT expires FROM noprefix WHERE user_id=?",
        (user_id,)
    )
    if not result:
        return False

    expiry = result[0][0]
    if expiry is not None and expiry <= time.time():
        execute("DELETE FROM noprefix WHERE user_id=?", (user_id,))
        return False
    return True

def has_premium(guild_id):
    result = fetch(
        "SELECT expires FROM premium WHERE guild_id=?",
        (guild_id,)
    )
    if not result:
        return False

    expiry = result[0][0]
    if expiry is not None and expiry <= time.time():
        execute("DELETE FROM premium WHERE guild_id=?", (guild_id,))
        return False
    return True

def get_prefix(guild_id):
    result = fetch(
        "SELECT prefix FROM settings WHERE guild_id=?",
        (guild_id,)
    )
    return result[0][0] if result else "$"

async def dynamic_prefix(bot, message):
    prefixes = [f"<@{bot.user.id}> ", f"<@!{bot.user.id}> "]

    if message.guild:
        prefixes.append(get_prefix(message.guild.id))

    if has_noprefix(message.author.id):
        prefixes.append("")

    return prefixes

# =====================================
# BOT SETUP
# =====================================

intents = discord.Intents.default()
intents.message_content = True
intents.voice_states = True

bot = commands.Bot(
    command_prefix=dynamic_prefix,
    intents=intents,
    help_command=None
)

# =====================================
# YT-DLP / FFMPEG
# =====================================

YDL_OPTIONS = {
    "format": "bestaudio/best",
    "noplaylist": True,
    "quiet": True,
    "no_warnings": True
}

FFMPEG_OPTIONS = {
    "before_options": "-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5",
    "options": "-vn"
}

ytdl = yt_dlp.YoutubeDL(YDL_OPTIONS)

async def extract_song(query):
    loop = asyncio.get_running_loop()

    data = await loop.run_in_executor(
        None,
        lambda: ytdl.extract_info(
            "ytsearch1:" + query,
            download=False
        )
    )

    if "entries" in data:
        data = data["entries"][0]

    return {
        "title": data["title"],
        "url": data["url"],
        "webpage": data.get("webpage_url", "")
    }

async def play_next(guild):
    queue = queues.get(guild.id, [])
    voice = guild.voice_client

    if not queue or not voice or not voice.is_connected():
        return

    song = queue.pop(0)

    source = discord.FFmpegPCMAudio(
        song["url"],
        **FFMPEG_OPTIONS
    )

    def after_play(error):
        if error:
            print("Music error:", error)

        asyncio.run_coroutine_threadsafe(
            play_next(guild),
            bot.loop
        )

    voice.play(source, after=after_play)

# =====================================
# ACCESS CHECK
# =====================================

async def allowed(ctx):
    if is_blocked(ctx.author.id):
        await ctx.send("You are blocked from using Tohanix.")
        return False
    return True

def owner_only(interaction):
    return is_owner(interaction.user)

# =====================================
# EVENTS
# =====================================

@bot.event
async def on_ready():
    await bot.tree.sync()
    print(f"{bot.user} is online!")
    print("Developer:", DEVELOPER_NAME)
    print("Developer ID:", DEVELOPER_ID)

@bot.event
async def on_message(message):
    if message.author.bot:
        return
    await bot.process_commands(message)

@bot.event
async def on_command_error(ctx, error):
    if isinstance(error, commands.CommandNotFound):
        return
    if isinstance(error, commands.MissingPermissions):
        await ctx.send("You don't have permission.")
        return
    print("Command error:", error)
    await ctx.send("An error occurred while running this command.")

# =====================================
# MUSIC COMMANDS
# =====================================

@bot.hybrid_command(name="play", description="Play music")
async def play(ctx, *, query: str):
    if not await allowed(ctx):
        return

    if not ctx.author.voice:
        return await ctx.send("Join a voice channel first.")

    try:
        voice = ctx.guild.voice_client

        if voice is None:
            voice = await ctx.author.voice.channel.connect()

        song = await extract_song(query)

        queues.setdefault(ctx.guild.id, []).append(song)

        if not voice.is_playing() and not voice.is_paused():
            await play_next(ctx.guild)

        await ctx.send(f"🎵 Added: **{song['title']}**")

    except Exception as error:
        await ctx.send(f"Could not play this song: {error}")

@bot.hybrid_command(name="pause", description="Pause music")
async def pause(ctx):
    if not await allowed(ctx):
        return

    voice = ctx.guild.voice_client

    if voice and voice.is_playing():
        voice.pause()
        await ctx.send("⏸️ Music paused.")
    else:
        await ctx.send("Nothing is playing.")

@bot.hybrid_command(name="resume", description="Resume music")
async def resume(ctx):
    if not await allowed(ctx):
        return

    voice = ctx.guild.voice_client

    if voice and voice.is_paused():
        voice.resume()
        await ctx.send("▶️ Music resumed.")
    else:
        await ctx.send("Music is not paused.")

@bot.hybrid_command(name="skip", description="Skip music")
async def skip(ctx):
    if not await allowed(ctx):
        return

    voice = ctx.guild.voice_client

    if voice and voice.is_playing():
        voice.stop()
        await ctx.send("⏭️ Skipped.")
    else:
        await ctx.send("Nothing is playing.")

@bot.hybrid_command(name="stop", description="Stop music")
async def stop(ctx):
    if not await allowed(ctx):
        return

    queues[ctx.guild.id] = []
    voice = ctx.guild.voice_client

    if voice:
        voice.stop()
        await voice.disconnect()

    await ctx.send("⏹️ Music stopped.")

@bot.hybrid_command(name="leave", description="Leave voice channel")
async def leave(ctx):
    if not await allowed(ctx):
        return

    voice = ctx.guild.voice_client

    if voice:
        queues[ctx.guild.id] = []
        await voice.disconnect()
        await ctx.send("Left the voice channel.")
    else:
        await ctx.send("I am not in a voice channel.")

@bot.hybrid_command(name="queue", description="Show music queue")
async def queue(ctx):
    if not await allowed(ctx):
        return

    songs = queues.get(ctx.guild.id, [])

    if not songs:
        return await ctx.send("The queue is empty.")

    message = "\n".join(
        f"{i+1}. {song['title']}"
        for i, song in enumerate(songs[:15])
    )

    await ctx.send(f"**🎶 Tohanix Queue**\n{message}")

# =====================================
# PREMIUM COMMANDS
# =====================================

@bot.tree.command(name="addpremium", description="Add server premium")
@app_commands.check(owner_only)
async def addpremium(
    interaction: discord.Interaction,
    server_id: str,
    duration: str
):
    if duration.lower() == "lifetime":
        expiry = None
    elif duration.lower().endswith("d"):
        try:
            days = int(duration[:-1])
            if days < 1:
                raise ValueError()
            expiry = time.time() + days * 86400
        except ValueError:
            return await interaction.response.send_message(
                "Use 30d or lifetime.",
                ephemeral=True
            )
    else:
        return await interaction.response.send_message(
            "Use 30d or lifetime.",
            ephemeral=True
        )

    try:
        guild_id = int(server_id)
    except ValueError:
        return await interaction.response.send_message(
            "Invalid server ID.",
            ephemeral=True
        )

    execute(
        "INSERT OR REPLACE INTO premium VALUES (?, ?)",
        (guild_id, expiry)
    )

    await interaction.response.send_message(
        f"Premium added to server `{guild_id}`."
    )

@bot.tree.command(name="removepremium", description="Remove server premium")
@app_commands.check(owner_only)
async def removepremium(interaction, server_id: str):
    try:
        guild_id = int(server_id)
    except ValueError:
        return await interaction.response.send_message(
            "Invalid server ID.",
            ephemeral=True
        )

    execute("DELETE FROM premium WHERE guild_id=?", (guild_id,))
    await interaction.response.send_message("Premium removed.")

@bot.tree.command(name="premiumlist", description="Show premium servers")
@app_commands.check(owner_only)
async def premiumlist(interaction):
    rows = fetch("SELECT guild_id, expires FROM premium")

    if not rows:
        return await interaction.response.send_message(
            "No premium servers."
        )

    lines = []
    for guild_id, expiry in rows:
        date = "Lifetime" if expiry is None else f"<t:{int(expiry)}:R>"
        lines.append(f"`{guild_id}` — {date}")

    await interaction.response.send_message("\n".join(lines))

# =====================================
# NO PREFIX USER COMMANDS
# =====================================

@bot.tree.command(name="nopadd", description="Give a user no-prefix access")
@app_commands.check(owner_only)
async def nopadd(
    interaction: discord.Interaction,
    user: discord.User,
    duration: str
):
    if duration.lower() == "lifetime":
        expiry = None
    elif duration.lower().endswith("d"):
        try:
            days = int(duration[:-1])
            if days < 1:
                raise ValueError()
            expiry = time.time() + days * 86400
        except ValueError:
            return await interaction.response.send_message(
                "Use 30d or lifetime.",
                ephemeral=True
            )
    else:
        return await interaction.response.send_message(
            "Use 30d or lifetime.",
            ephemeral=True
        )

    execute(
        "INSERT OR REPLACE INTO noprefix VALUES (?, ?)",
        (user.id, expiry)
    )

    await interaction.response.send_message(
        f"✅ No Prefix added for {user.mention}."
    )

@bot.tree.command(name="nopremove", description="Remove no-prefix access")
@app_commands.check(owner_only)
async def nopremove(interaction, user: discord.User):
    execute("DELETE FROM noprefix WHERE user_id=?", (user.id,))
    await interaction.response.send_message(
        f"No Prefix removed from {user.mention}."
    )

@bot.tree.command(name="noplist", description="Show no-prefix users")
@app_commands.check(owner_only)
async def noplist(interaction):
    rows = fetch("SELECT user_id, expires FROM noprefix")

    if not rows:
        return await interaction.response.send_message(
            "No No Prefix users."
        )

    lines = []
    for user_id, expiry in rows:
        date = "Lifetime" if expiry is None else f"<t:{int(expiry)}:R>"
        lines.append(f"`{user_id}` — {date}")

    await interaction.response.send_message("\n".join(lines))

# =====================================
# BLOCK / UNBLOCK USERS
# =====================================

@bot.tree.command(name="blockuser", description="Block a user")
@app_commands.check(owner_only)
async def blockuser(interaction, user: discord.User):
    execute(
        "INSERT OR IGNORE INTO blocked VALUES (?)",
        (user.id,)
    )
    await interaction.response.send_message(
        f"Blocked {user.mention}."
    )

@bot.tree.command(name="unblockuser", description="Unblock a user")
@app_commands.check(owner_only)
async def unblockuser(interaction, user: discord.User):
    execute("DELETE FROM blocked WHERE user_id=?", (user.id,))
    await interaction.response.send_message(
        f"Unblocked {user.mention}."
    )

# =====================================
# SERVER PREFIX / NICKNAME
# =====================================

@bot.hybrid_command(name="setprefix", description="Set server prefix")
@commands.has_permissions(manage_guild=True)
async def setprefix(ctx, prefix: str):
    if not has_premium(ctx.guild.id):
        return await ctx.send("This feature requires Server Premium.")

    if len(prefix) > 5 or prefix.isspace():
        return await ctx.send("Prefix must be 1-5 characters.")

    execute(
        "INSERT OR REPLACE INTO settings VALUES (?, ?)",
        (ctx.guild.id, prefix)
    )
    await ctx.send(f"Prefix changed to `{prefix}`.")

@bot.hybrid_command(name="setnickname", description="Set bot nickname")
@commands.has_permissions(manage_guild=True)
async def setnickname(ctx, *, nickname: str):
    if not has_premium(ctx.guild.id):
        return await ctx.send("This feature requires Server Premium.")

    if len(nickname) > 32:
        return await ctx.send("Nickname must be 32 characters or fewer.")

    try:
        await ctx.guild.me.edit(nick=nickname)
        await ctx.send(f"Nickname changed to **{nickname}**.")
    except discord.Forbidden:
        await ctx.send("I need permission to change my nickname.")

# =====================================
# OWNER DASHBOARD
# =====================================

class OwnerCategory(discord.ui.Select):
    def __init__(self):
        options = [
            discord.SelectOption(label="Configuration", emoji="⚙️"),
            discord.SelectOption(label="Filters", emoji="🔎"),
            discord.SelectOption(label="Information", emoji="ℹ️"),
            discord.SelectOption(label="Music", emoji="🎵"),
            discord.SelectOption(label="Playlist", emoji="📃")
        ]

        super().__init__(
            placeholder="Select a category...",
            options=options
        )

    async def callback(self, interaction):
        if not is_owner(interaction.user):
            return await interaction.response.send_message(
                "Owner only.",
                ephemeral=True
            )

        descriptions = {
            "Configuration":
                "Use /setstatus and /setavatar to manage the bot.",
            "Filters":
                "Music filter controls can be added here.",
            "Information":
                f"Developer: {DEVELOPER_NAME}\n"
                f"Developer ID: {DEVELOPER_ID}",
            "Music":
                "Music commands: /play /pause /resume /skip /stop",
            "Playlist":
                "Playlist management is not enabled yet."
        }

        embed = discord.Embed(
            title=f"TOHANIX — {self.values[0]}",
            description=descriptions[self.values[0]],
            color=discord.Color.purple()
        )

        await interaction.response.edit_message(embed=embed, view=self.view)

class OwnerView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=180)
        self.add_item(OwnerCategory())

@bot.tree.command(name="owner", description="Open Tohanix Owner Dashboard")
@app_commands.check(owner_only)
async def owner(interaction):
    embed = discord.Embed(
        title="TOHANIX — OWNER PANEL",
        description=(
            "⚙️ Configuration\n"
            "🔎 Filters\n"
            "ℹ️ Information\n"
            "🎵 Music\n"
            "📃 Playlist\n\n"
            "Select a category below."
        ),
        color=discord.Color.purple()
    )

    embed.set_footer(text="Tohanix Owner Dashboard")

    await interaction.response.send_message(
        embed=embed,
        view=OwnerView(),
        ephemeral=True
    )

# =====================================
# BOT STATUS
# =====================================

@bot.tree.command(name="setstatus", description="Change bot status")
@app_commands.check(owner_only)
@app_commands.choices(status=[
    app_commands.Choice(name="Online", value="online"),
    app_commands.Choice(name="Idle", value="idle"),
    app_commands.Choice(name="Do Not Disturb", value="dnd"),
    app_commands.Choice(name="Invisible", value="invisible")
])
@app_commands.choices(activity_type=[
    app_commands.Choice(name="Playing", value="playing"),
    app_commands.Choice(name="Listening", value="listening"),
    app_commands.Choice(name="Watching", value="watching")
])
async def setstatus(
    interaction,
    status: app_commands.Choice[str],
    activity_type: app_commands.Choice[str],
    text: str
):
    statuses = {
        "online": discord.Status.online,
        "idle": discord.Status.idle,
        "dnd": discord.Status.dnd,
        "invisible": discord.Status.invisible
    }

    activities = {
        "playing": discord.ActivityType.playing,
        "listening": discord.ActivityType.listening,
        "watching": discord.ActivityType.watching
    }

    activity = discord.Activity(
        type=activities[activity_type.value],
        name=text
    )

    await bot.change_presence(
        status=statuses[status.value],
        activity=activity
    )

    await interaction.response.send_message("Bot status updated.")

# =====================================
# BOT AVATAR
# =====================================

@bot.tree.command(name="setavatar", description="Change bot avatar")
@app_commands.check(owner_only)
async def setavatar(
    interaction: discord.Interaction,
    image: discord.Attachment
):
    if not image.content_type or not image.content_type.startswith("image/"):
        return await interaction.response.send_message(
            "Please upload an image.",
            ephemeral=True
        )

    if image.size > 8 * 1024 * 1024:
        return await interaction.response.send_message(
            "Image is too large.",
            ephemeral=True
        )

    try:
        data = await image.read()
        await bot.user.edit(avatar=data)
        await interaction.response.send_message(
            "Bot avatar updated."
        )
    except discord.HTTPException:
        await interaction.response.send_message(
            "Could not update avatar. Try another image later."
        )

# =====================================
# HELP
# =====================================

@bot.hybrid_command(name="help", description="Show Tohanix commands")
async def help_command(ctx):
    embed = discord.Embed(
        title="🎵 TOHANIX MUSIC BOT",
        description=(
            "**Music**\n"
            "`/play` `/pause` `/resume` `/skip` `/stop` `/queue` `/leave`\n\n"
            "**Server Premium**\n"
            "`/setprefix` `/setnickname`\n\n"
            "**Owner**\n"
            "`/owner` `/addpremium` `/removepremium`\n"
            "`/nopadd` `/nopremove` `/noplist`\n"
            "`/blockuser` `/unblockuser`\n"
            "`/setstatus` `/setavatar`"
        ),
        color=discord.Color.purple()
    )

    await ctx.send(embed=embed)

# =====================================
# START
# =====================================

import os
MTU1NzM1ODE4NDMxNjgwMTA3NQ.G_nUjv.CzwE1KA7LDEOchy9pSPWaKa9AwhLj5qVRiqe3A
TOKEN = os.getenv("DISCORD_TOKEN")

if not TOKEN:
    raise RuntimeError(
        "DISCORD_TOKEN is missing. Set it in your hosting environment."
    )

bot.run(TOKEN)
