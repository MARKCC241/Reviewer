import os
import re
import time
import sqlite3

import discord
from discord.ext import commands
from discord import app_commands
from dotenv import load_dotenv

# ==========================
# LOAD ENV
# ==========================

load_dotenv()

TOKEN = os.getenv("TOKEN")
ANTI_LINK_CHANNEL_ID = int(os.getenv("ANTI_LINK_CHANNEL"))
IMPROPER_LINK_CHANNELS = [
    int(cid.strip())
    for cid in os.getenv("IMPROPER_LINK_CHANNEL", "").split(",")
    if cid.strip()
]
SELLBUY_FILTER_CHANNELS = [
    int(cid.strip())
    for cid in os.getenv("SELLBUY_FILTER_CHANNELS", "").split(",")
    if cid.strip()
]

SELLBUY_CHANNEL_ID = int(os.getenv("SELLBUY_CHANNEL_ID"))

TRADING_FILTER_CHANNELS = [
    int(cid.strip())
    for cid in os.getenv("TRADING_FILTER_CHANNELS", "").split(",")
    if cid.strip()
]

TRADING_CHANNEL_ID = int(os.getenv("TRADING_CHANNEL_ID"))

# ==========================
# DATABASE
# ==========================

DB_PATH = os.getenv("DB_PATH", "database.db")
conn = sqlite3.connect(DB_PATH)
cursor = conn.cursor()

# Vouch Table
cursor.execute("""
CREATE TABLE IF NOT EXISTS vouches(

    seller_id INTEGER,
    buyer_id INTEGER,

    reason TEXT,

    timestamp INTEGER,

    PRIMARY KEY(seller_id,buyer_id)

)
""")

# CashG Table
cursor.execute("""
CREATE TABLE IF NOT EXISTS cashg(

    admin_id INTEGER PRIMARY KEY,

    name TEXT,

    number TEXT

)
""")

# Bonus Vouch Table (manual additions by staff, with attribution)
cursor.execute("""
CREATE TABLE IF NOT EXISTS vouch_bonus(

    id INTEGER PRIMARY KEY AUTOINCREMENT,

    seller_id INTEGER,

    admin_id INTEGER,

    amount INTEGER,

    reason TEXT,

    timestamp INTEGER

)
""")

# Warnings Table
cursor.execute("""
CREATE TABLE IF NOT EXISTS warnings(

    id INTEGER PRIMARY KEY AUTOINCREMENT,

    user_id INTEGER,

    admin_id INTEGER,

    reason TEXT,

    timestamp INTEGER

)
""")

conn.commit()

MAX_WARNINGS = 5


# ==========================
# VOUCH TOTAL HELPER
# ==========================

def get_total_vouches(seller_id: int) -> int:
    """Real vouch rows + sum of staff-added bonus vouches for this seller."""

    cursor.execute(
        """
        SELECT COUNT(*)
        FROM vouches
        WHERE seller_id=?
        """,
        (seller_id,)
    )
    real_total = cursor.fetchone()[0]

    cursor.execute(
        """
        SELECT COALESCE(SUM(amount), 0)
        FROM vouch_bonus
        WHERE seller_id=?
        """,
        (seller_id,)
    )
    bonus_total = cursor.fetchone()[0]

    return real_total + bonus_total


def get_all_sellers_ranked():
    """
    Returns a list of (seller_id, total_vouches) for every seller that has
    at least one real or bonus vouch, sorted from highest to lowest.
    """

    cursor.execute("SELECT DISTINCT seller_id FROM vouches")
    seller_ids = {row[0] for row in cursor.fetchall()}

    cursor.execute("SELECT DISTINCT seller_id FROM vouch_bonus")
    seller_ids.update(row[0] for row in cursor.fetchall())

    ranked = sorted(
        ((sid, get_total_vouches(sid)) for sid in seller_ids),
        key=lambda r: r[1],
        reverse=True
    )

    return ranked


def get_seller_rank(seller_id: int):
    """
    Returns (position, total_sellers, total_vouches) for a given seller_id,
    position is 1-indexed (1 = highest vouches). Returns None if the seller
    has no vouches at all.
    """

    ranked = get_all_sellers_ranked()

    for idx, (sid, total) in enumerate(ranked, start=1):
        if sid == seller_id:
            return idx, len(ranked), total

    return None

# ==========================
# BOT
# ==========================

intents = discord.Intents.default()

intents.members = True
intents.message_content = True

bot = commands.Bot(
    command_prefix="!",
    intents=intents
)

# ==========================
# LINK REGEX
# ==========================

LINK_REGEX = re.compile(
    r"(https?://\S+|www\.\S+|discord\.gg/\S+|discord\.com/invite/\S+)",
    re.IGNORECASE
)

SELLBUY_REGEX = re.compile(
    r"\b(sell|selling|buy|buying|wts|wtb|lf)\b",
    re.IGNORECASE
)

TRADING_REGEX = re.compile(
    r"\b(trade|trading|swap|swapping|wtt)\b",
    re.IGNORECASE
)
IMPROPER_REGEX = re.compile(
    r"\b("
    r"kupal|"
    r"tang\s*ina|tangina|tanginamo|tang\s*ina\s*mo|"
    r"putang\s*ina|putangina|"
    r"puta|pokpok|puke|pekpek|"
    r"gago|gaga|gagi|"
    r"tarantado|tarantada|"
    r"ulol|ungas|engot|bobo|tanga|"
    r"lintik|leche|letse|punyeta|"
    r"hayop\s*ka|hayup|"
    r"kingina|kingana|"
    r"bwisit|peste|pesteng\s*yawa|"
    r"shet|pakshet|pucha|putcha|"
    r"yawa|burat|titi|bayag|"
    r"kantot|kantotin|iyot|"
    r"fuck|fucking|shit|bitch|asshole|bastard"
    r")\b",
    re.IGNORECASE
)

# ==========================
# READY
# ==========================

@bot.event
async def on_ready():

    try:
        guild_id = os.getenv("GUILD_ID")

        if guild_id:
            guild = discord.Object(id=int(guild_id))
            bot.tree.copy_global_to(guild=guild)
            synced = await bot.tree.sync(guild=guild)
        else:
            synced = await bot.tree.sync()

        print(f"Synced {len(synced)} command(s).")

    except Exception as e:
        print(f"Command sync failed: {e}")

    print("="*40)
    print(f"Logged in as {bot.user}")
    print("Marketplace Bot Ready")
    print("="*40)


# ==========================
# ANTI LINK
# ==========================

async def handle_anti_link(message):

    if message.author.guild_permissions.administrator:
        return

    if message.author.guild_permissions.manage_messages:
        return

    trusted_role = discord.utils.get(
        message.guild.roles,
        name=os.getenv("TRUSTED_ROLE")
    )

    if trusted_role and trusted_role in message.author.roles:
        return

    if not LINK_REGEX.search(message.content):
        return

    try:
        await message.delete()
    except (discord.Forbidden, discord.NotFound):
        return

    warn = discord.Embed(
        title="  Link Removed",
        description=f"{message.author.mention}, links are not allowed in this channel.",
        color=discord.Color.red()
    )

    warning = await message.channel.send(embed=warn)
    await warning.delete(delay=5)

    log_channel = message.guild.get_channel(int(os.getenv("MOD_LOG_CHANNEL")))

    if log_channel:
        log = discord.Embed(title="🛡 Anti-Link Triggered", color=discord.Color.orange())
        log.add_field(name="User", value=message.author.mention, inline=False)
        log.add_field(name="Channel", value=message.channel.mention, inline=False)
        log.add_field(name="Message", value=message.content[:1000], inline=False)
        log.set_footer(text=f"User ID: {message.author.id}")
        await log_channel.send(embed=log)


async def handle_anti_improper(message):

    if message.author.guild_permissions.administrator:
        return

    if message.author.guild_permissions.manage_messages:
        return

    trusted_role = discord.utils.get(
        message.guild.roles,
        name=os.getenv("TRUSTED_ROLE")
    )

    if trusted_role and trusted_role in message.author.roles:
        return

    if not IMPROPER_REGEX.search(message.content):
        return

    try:
        await message.delete()
    except (discord.Forbidden, discord.NotFound):
        return

    warn = discord.Embed(
        title="🚫 Message Removed!!",
        description=f"{message.author.mention}, Improper Message Are Not Allowed To This Channel.",
        color=discord.Color.red()
    )

    warning = await message.channel.send(embed=warn)
    await warning.delete(delay=10)


# ==========================
# SELL/BUY FILTER
# ==========================

async def handle_sellbuy_filter(message):

    if message.author.guild_permissions.administrator:
        return

    if message.author.guild_permissions.manage_messages:
        return

    trusted_role = discord.utils.get(
        message.guild.roles,
        name=os.getenv("TRUSTED_ROLE")
    )

    if trusted_role and trusted_role in message.author.roles:
        return

    if not SELLBUY_REGEX.search(message.content):
        return

    try:
        await message.delete()
    except (discord.Forbidden, discord.NotFound):
        return

    sellbuy_channel = message.guild.get_channel(SELLBUY_CHANNEL_ID)
    channel_mention = sellbuy_channel.mention if sellbuy_channel else "ang designated SELL/BUY channel"

    warn = discord.Embed(
        title="🚫 Wrong Channel",
        description=(
            f"{message.author.mention}, hindi pwede mag-SELL/BUY dito.\n"
            f"Pumunta ka sa {channel_mention} para dyan."
        ),
        color=discord.Color.red()
    )

    warning = await message.channel.send(embed=warn)
    await warning.delete(delay=60)


# ==========================
# TRADE/SWAP FILTER
# ==========================

async def handle_trading_filter(message):

    if message.author.guild_permissions.administrator:
        return

    if message.author.guild_permissions.manage_messages:
        return

    trusted_role = discord.utils.get(
        message.guild.roles,
        name=os.getenv("TRUSTED_ROLE")
    )

    if trusted_role and trusted_role in message.author.roles:
        return

    if not TRADING_REGEX.search(message.content):
        return

    try:
        await message.delete()
    except (discord.Forbidden, discord.NotFound):
        return

    trading_channel = message.guild.get_channel(TRADING_CHANNEL_ID)
    channel_mention = trading_channel.mention if trading_channel else "ang designated TRADE channel"

    warn = discord.Embed(
        title="🚫 Wrong Channel",
        description=(
            f"{message.author.mention}, hindi pwede mag-TRADE/SWAP dito.\n"
            f"Pumunta ka sa {channel_mention} para dyan."
        ),
        color=discord.Color.red()
    )

    warning = await message.channel.send(embed=warn)
    await warning.delete(delay=60)


@bot.event
async def on_message(message):

    if message.author.bot:
        return

    if not message.guild:
        return

    await bot.process_commands(message)

    if message.channel.id == ANTI_LINK_CHANNEL_ID:
        await handle_anti_link(message)

    if message.channel.id in IMPROPER_LINK_CHANNELS:
        await handle_anti_improper(message)

    if message.channel.id in SELLBUY_FILTER_CHANNELS:
        await handle_sellbuy_filter(message)

    if message.channel.id in TRADING_FILTER_CHANNELS:
        await handle_trading_filter(message)

    await handle_vouch_message(message)

# ==========================
# /VOUCH
# ==========================

# ==========================
# TEXT-BASED VOUCH ("Vouch @user")
# ==========================

VOUCH_TRIGGER_REGEX = re.compile(r"^vouch\b", re.IGNORECASE)


async def handle_vouch_message(message):

    if not VOUCH_TRIGGER_REGEX.match(message.content.strip()):
        return

    if not message.mentions:
        await message.channel.send(
            "❌ Mention the user you want to vouch. Example: `Vouch @username`",
            delete_after=10
        )
        return

    seller = message.mentions[0]
    buyer = message.author

    # Can't vouch yourself
    if seller.id == buyer.id:
        await message.channel.send(
            f"{buyer.mention} ❌ You can't vouch yourself.",
            delete_after=10
        )
        return

    # Can't vouch bots
    if seller.bot:
        await message.channel.send(
            f"{buyer.mention} ❌ You can't vouch a bot.",
            delete_after=10
        )
        return

    now = int(time.time())

    cursor.execute(
        """
        SELECT timestamp
        FROM vouches
        WHERE seller_id=? AND buyer_id=?
        """,
        (seller.id, buyer.id)
    )

    data = cursor.fetchone()

    if data:

        last = data[0]

        cooldown = 86400 - (now - last)

        if cooldown > 0:

            hours = cooldown // 3600
            minutes = (cooldown % 3600) // 60

            await message.channel.send(
                f"{buyer.mention} ⏰ You already vouched this user.\n"
                f"Try again in **{hours}h {minutes}m**.",
                delete_after=10
            )
            return

        cursor.execute(
            """
            UPDATE vouches
            SET reason=?, timestamp=?
            WHERE seller_id=? AND buyer_id=?
            """,
            (
                None,
                now,
                seller.id,
                buyer.id
            )
        )

    else:

        cursor.execute(
            """
            INSERT INTO vouches
            VALUES(?,?,?,?)
            """,
            (
                seller.id,
                buyer.id,
                None,
                now
            )
        )

    conn.commit()

    total = get_total_vouches(seller.id)

    embed = discord.Embed(
        title="✅ New Vouch",
        color=discord.Color.green()
    )

    embed.set_thumbnail(
        url=seller.display_avatar.url
    )

    embed.add_field(
        name="Seller",
        value=seller.mention,
        inline=False
    )

    embed.add_field(
        name="Buyer",
        value=buyer.mention,
        inline=False
    )

    embed.add_field(
        name="❤️ Total Vouches",
        value=str(total),
        inline=False
    )

    embed.timestamp = discord.utils.utcnow()

    await message.channel.send(embed=embed)

# ==========================
# /ADDVOUCH (Staff Override)
# ==========================

@bot.tree.command(
    name="addvouch",
    description="(Admin/Mod only) Manually add a vouch on behalf of a buyer, bypassing cooldown."
)
@app_commands.describe(
    seller="The seller who is being vouched for",
    buyer="The buyer who supposedly gave the vouch",
    reason="Reason for this vouch"
)
async def addvouch(
    interaction: discord.Interaction,
    seller: discord.Member,
    buyer: discord.Member,
    reason: str
):

    is_staff = (
        interaction.user.guild_permissions.administrator
        or interaction.user.guild_permissions.manage_messages
    )

    if not is_staff:
        await interaction.response.send_message(
            "❌ Only admins/mods can use this command.",
            ephemeral=True
        )
        return

    if seller.id == buyer.id:
        await interaction.response.send_message(
            "❌ Seller and buyer can't be the same user.",
            ephemeral=True
        )
        return

    if seller.bot or buyer.bot:
        await interaction.response.send_message(
            "❌ Bots can't be part of a vouch.",
            ephemeral=True
        )
        return

    now = int(time.time())

    # Staff override: no cooldown check at all.
    # If a vouch from this buyer→seller pair already exists, just refresh it
    # instead of throwing a duplicate-key error (table has a composite PK).
    cursor.execute(
        """
        SELECT timestamp
        FROM vouches
        WHERE seller_id=? AND buyer_id=?
        """,
        (seller.id, buyer.id)
    )

    data = cursor.fetchone()

    if data:
        cursor.execute(
            """
            UPDATE vouches
            SET reason=?, timestamp=?
            WHERE seller_id=? AND buyer_id=?
            """,
            (
                reason,
                now,
                seller.id,
                buyer.id
            )
        )
    else:
        cursor.execute(
            """
            INSERT INTO vouches
            VALUES(?,?,?,?)
            """,
            (
                seller.id,
                buyer.id,
                reason,
                now
            )
        )

    conn.commit()

    total = get_total_vouches(seller.id)

    embed = discord.Embed(
        title="✅ Vouch Added (Staff Override)",
        color=discord.Color.green()
    )

    embed.set_thumbnail(
        url=seller.display_avatar.url
    )

    embed.add_field(
        name="Seller",
        value=seller.mention,
        inline=False
    )

    embed.add_field(
        name="Buyer",
        value=buyer.mention,
        inline=False
    )

    embed.add_field(
        name="Reason",
        value=reason,
        inline=False
    )

    embed.add_field(
        name="❤️ Total Vouches",
        value=str(total),
        inline=False
    )

    embed.set_footer(
        text=f"Added by {interaction.user}"
    )

    embed.timestamp = discord.utils.utcnow()

    await interaction.response.send_message(
        embed=embed
    )

# ==========================
# /ADDBONUSVOUCH (Staff Override - no buyer needed)
# ==========================

@bot.tree.command(
    name="addbonusvouch",
    description="(Admin/Mod only) Add a number of bonus vouches to a seller, with attribution."
)
@app_commands.describe(
    seller="The seller to give bonus vouches to",
    amount="How many vouches to add (use a negative number to subtract)",
    reason="Reason for this bonus adjustment"
)
async def addbonusvouch(
    interaction: discord.Interaction,
    seller: discord.Member,
    amount: int,
    reason: str
):

    is_staff = (
        interaction.user.guild_permissions.administrator
        or interaction.user.guild_permissions.manage_messages
    )

    if not is_staff:
        await interaction.response.send_message(
            "❌ Only admins/mods can use this command.",
            ephemeral=True
        )
        return

    if seller.bot:
        await interaction.response.send_message(
            "❌ Bots can't receive vouches.",
            ephemeral=True
        )
        return

    if amount == 0:
        await interaction.response.send_message(
            "❌ Amount can't be zero.",
            ephemeral=True
        )
        return

    now = int(time.time())

    cursor.execute(
        """
        INSERT INTO vouch_bonus(seller_id, admin_id, amount, reason, timestamp)
        VALUES(?,?,?,?,?)
        """,
        (
            seller.id,
            interaction.user.id,
            amount,
            reason,
            now
        )
    )

    conn.commit()

    total = get_total_vouches(seller.id)

    embed = discord.Embed(
        title="🎁 Bonus Vouch Added" if amount > 0 else "🎁 Bonus Vouch Adjusted",
        color=discord.Color.green() if amount > 0 else discord.Color.red()
    )

    embed.set_thumbnail(
        url=seller.display_avatar.url
    )

    embed.add_field(
        name="Seller",
        value=seller.mention,
        inline=False
    )

    embed.add_field(
        name="Amount",
        value=f"{'+' if amount > 0 else ''}{amount}",
        inline=False
    )

    embed.add_field(
        name="Reason",
        value=reason,
        inline=False
    )

    embed.add_field(
        name="❤️ Total Vouches",
        value=str(total),
        inline=False
    )

    embed.set_footer(
        text=f"Added by {interaction.user}"
    )

    embed.timestamp = discord.utils.utcnow()

    await interaction.response.send_message(
        embed=embed
    )

# ==========================
# /WARN
# ==========================

@bot.tree.command(
    name="warn",
    description="(Admin/Mod only) Warn a user. 5 warnings = automatic ban."
)
@app_commands.describe(
    user="The user to warn",
    reason="Reason for the warning"
)
async def warn(
    interaction: discord.Interaction,
    user: discord.Member,
    reason: str
):

    is_staff = (
        interaction.user.guild_permissions.administrator
        or interaction.user.guild_permissions.manage_messages
    )

    if not is_staff:
        await interaction.response.send_message(
            "❌ Only admins/mods can use this command.",
            ephemeral=True
        )
        return

    if user.bot:
        await interaction.response.send_message(
            "❌ Bots can't be warned.",
            ephemeral=True
        )
        return

    if user.guild_permissions.administrator:
        await interaction.response.send_message(
            "❌ Can't warn an admin.",
            ephemeral=True
        )
        return

    now = int(time.time())

    cursor.execute(
        """
        INSERT INTO warnings(user_id, admin_id, reason, timestamp)
        VALUES(?,?,?,?)
        """,
        (
            user.id,
            interaction.user.id,
            reason,
            now
        )
    )

    conn.commit()

    cursor.execute(
        """
        SELECT COUNT(*)
        FROM warnings
        WHERE user_id=?
        """,
        (user.id,)
    )

    total_warnings = cursor.fetchone()[0]

    # Try to DM the user before any ban happens
    try:
        dm_embed = discord.Embed(
            title="⚠️ You received a warning",
            description=f"Server: **{interaction.guild.name}**",
            color=discord.Color.yellow()
        )
        dm_embed.add_field(name="Reason", value=reason, inline=False)
        dm_embed.add_field(
            name="Warning Count",
            value=f"{total_warnings}/{MAX_WARNINGS}",
            inline=False
        )
        await user.send(embed=dm_embed)
    except (discord.Forbidden, discord.HTTPException):
        pass

    if total_warnings >= MAX_WARNINGS:

        try:
            await user.ban(
                reason=f"Reached {MAX_WARNINGS} warnings."
            )
        except discord.Forbidden:
            await interaction.response.send_message(
                f"⚠️ {user.mention} reached {MAX_WARNINGS} warnings but I don't "
                f"have permission to ban them. Please ban manually.",
                ephemeral=False
            )
            return
        except discord.HTTPException as e:
            await interaction.response.send_message(
                f"⚠️ {user.mention} reached {MAX_WARNINGS} warnings but the ban "
                f"failed: {e}",
                ephemeral=False
            )
            return

        embed = discord.Embed(
            title="🔨 User Banned (Max Warnings Reached)",
            color=discord.Color.dark_red()
        )

        embed.add_field(name="User", value=f"{user.mention} ({user.id})", inline=False)
        embed.add_field(name="Total Warnings", value=str(total_warnings), inline=False)
        embed.add_field(name="Last Warning Reason", value=reason, inline=False)
        embed.set_footer(text=f"Action triggered by {interaction.user}")
        embed.timestamp = discord.utils.utcnow()

        await interaction.response.send_message(embed=embed)
        return

    embed = discord.Embed(
        title="⚠️ User Warned",
        color=discord.Color.orange()
    )

    embed.set_thumbnail(url=user.display_avatar.url)
    embed.add_field(name="User", value=user.mention, inline=False)
    embed.add_field(name="Reason", value=reason, inline=False)
    embed.add_field(
        name="Warning Count",
        value=f"{total_warnings}/{MAX_WARNINGS}",
        inline=False
    )
    embed.set_footer(text=f"Warned by {interaction.user}")
    embed.timestamp = discord.utils.utcnow()

    await interaction.response.send_message(embed=embed)

# ==========================
# /WARNINGS
# ==========================

@bot.tree.command(
    name="warnings",
    description="Check a user's warning history."
)
@app_commands.describe(
    user="User to check"
)
async def warnings_cmd(
    interaction: discord.Interaction,
    user: discord.Member
):

    cursor.execute(
        """
        SELECT admin_id, reason, timestamp
        FROM warnings
        WHERE user_id=?
        ORDER BY timestamp DESC
        """,
        (user.id,)
    )

    rows = cursor.fetchall()

    if not rows:
        await interaction.response.send_message(
            f"✅ {user.mention} has no warnings.",
            ephemeral=True
        )
        return

    embed = discord.Embed(
        title=f"⚠️ {user.display_name}'s Warnings ({len(rows)}/{MAX_WARNINGS})",
        color=discord.Color.orange()
    )

    embed.set_thumbnail(url=user.display_avatar.url)

    for admin_id, reason, ts in rows[:10]:
        admin_member = interaction.guild.get_member(admin_id)
        admin_name = admin_member.mention if admin_member else f"Unknown ({admin_id})"
        embed.add_field(
            name=f"By {admin_name}",
            value=f"Reason: {reason}\n<t:{ts}:R>",
            inline=False
        )

    await interaction.response.send_message(embed=embed)

# ==========================
# /REMOVEWARNING
# ==========================

@bot.tree.command(
    name="removewarning",
    description="(Admin/Mod only) Remove the most recent warning from a user."
)
@app_commands.describe(
    user="User whose latest warning should be removed"
)
async def removewarning(
    interaction: discord.Interaction,
    user: discord.Member
):

    is_staff = (
        interaction.user.guild_permissions.administrator
        or interaction.user.guild_permissions.manage_messages
    )

    if not is_staff:
        await interaction.response.send_message(
            "❌ Only admins/mods can use this command.",
            ephemeral=True
        )
        return

    cursor.execute(
        """
        SELECT id, reason
        FROM warnings
        WHERE user_id=?
        ORDER BY timestamp DESC
        LIMIT 1
        """,
        (user.id,)
    )

    data = cursor.fetchone()

    if not data:
        await interaction.response.send_message(
            "❌ This user has no warnings to remove.",
            ephemeral=True
        )
        return

    warning_id, reason = data

    cursor.execute(
        """
        DELETE FROM warnings
        WHERE id=?
        """,
        (warning_id,)
    )

    conn.commit()

    cursor.execute(
        """
        SELECT COUNT(*)
        FROM warnings
        WHERE user_id=?
        """,
        (user.id,)
    )

    remaining = cursor.fetchone()[0]

    embed = discord.Embed(
        title="🗑️ Warning Removed",
        color=discord.Color.green()
    )

    embed.add_field(name="User", value=user.mention, inline=False)
    embed.add_field(name="Removed Reason", value=reason, inline=False)
    embed.add_field(
        name="Remaining Warnings",
        value=f"{remaining}/{MAX_WARNINGS}",
        inline=False
    )
    embed.set_footer(text=f"Removed by {interaction.user}")

    await interaction.response.send_message(embed=embed)

# ==========================
# /REMOVEVOUCH
# ==========================

@bot.tree.command(
    name="removevouch",
    description="Remove a vouch. Removes your own vouch, or (admin) any specific vouch."
)
@app_commands.describe(
    user="Seller whose vouch you want to remove",
    buyer="(Admin/Mod only) Remove this specific buyer's vouch instead of your own"
)
async def removevouch(
    interaction: discord.Interaction,
    user: discord.Member,
    buyer: discord.Member = None
):

    is_staff = (
        interaction.user.guild_permissions.administrator
        or interaction.user.guild_permissions.manage_messages
    )

    # Only staff can remove someone else's vouch
    if buyer is not None and not is_staff:
        await interaction.response.send_message(
            "❌ Only admins/mods can remove another user's vouch.",
            ephemeral=True
        )
        return

    target_buyer_id = buyer.id if buyer else interaction.user.id

    cursor.execute(
        """
        SELECT reason
        FROM vouches
        WHERE seller_id=? AND buyer_id=?
        """,
        (user.id, target_buyer_id)
    )

    data = cursor.fetchone()

    if not data:
        await interaction.response.send_message(
            "❌ No matching vouch found to remove.",
            ephemeral=True
        )
        return

    cursor.execute(
        """
        DELETE FROM vouches
        WHERE seller_id=? AND buyer_id=?
        """,
        (user.id, target_buyer_id)
    )

    conn.commit()

    total = get_total_vouches(user.id)

    embed = discord.Embed(
        title="🗑️ Vouch Removed",
        color=discord.Color.red()
    )

    embed.set_thumbnail(
        url=user.display_avatar.url
    )

    embed.add_field(
        name="Seller",
        value=user.mention,
        inline=False
    )

    embed.add_field(
        name="Buyer",
        value=(buyer.mention if buyer else interaction.user.mention),
        inline=False
    )

    embed.add_field(
        name="Removed Reason",
        value=data[0],
        inline=False
    )

    embed.add_field(
        name="❤️ Remaining Vouches",
        value=str(total),
        inline=False
    )

    embed.timestamp = discord.utils.utcnow()

    await interaction.response.send_message(
        embed=embed
    )

# ==========================
# /VOUCHES
# ==========================

@bot.tree.command(
    name="vouches",
    description="Check a user's vouches."
)
@app_commands.describe(
    user="User to check"
)
async def vouches(
    interaction: discord.Interaction,
    user: discord.Member
):

    total = get_total_vouches(user.id)

    if total >= 200:
        rank = "🌟 Legendary Seller"

    elif total >= 100:
        rank = "💎 Elite Seller"

    elif total >= 50:
        rank = "⭐ Trusted Seller"

    elif total >= 20:
        rank = "✅ Verified Seller"

    else:
        rank = "🆕 New Seller"

    embed = discord.Embed(
        title="📊 Vouch Profile",
        color=discord.Color.blurple()
    )

    embed.set_thumbnail(
        url=user.display_avatar.url
    )

    embed.add_field(
        name="User",
        value=user.mention,
        inline=False
    )

    embed.add_field(
        name="❤️ Total Vouches",
        value=str(total),
        inline=False
    )

    embed.add_field(
        name="Reputation",
        value=rank,
        inline=False
    )

    rank_info = get_seller_rank(user.id)

    if rank_info:
        position, total_sellers, _ = rank_info
        embed.add_field(
            name="📈 Leaderboard Position",
            value=f"#{position} out of {total_sellers} sellers",
            inline=False
        )

    await interaction.response.send_message(
        embed=embed
    )

# ==========================
# /SETCASHG
# ==========================

@bot.tree.command(
    name="setcashg",
    description="Set your GCash details."
)
@app_commands.describe(
    name="GCash Account Name",
    number="GCash Number"
)
async def setcashg(
    interaction: discord.Interaction,
    name: str,
    number: str
):

    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message(
            "❌ Admin only.",
            ephemeral=True
        )
        return

    cursor.execute("""
    INSERT OR REPLACE INTO cashg(admin_id,name,number)
    VALUES(?,?,?)
    """,
    (
        interaction.user.id,
        name,
        number
    ))

    conn.commit()

    embed = discord.Embed(
        title="✅ GCash Saved",
        color=discord.Color.green()
    )

    embed.add_field(
        name="Account Name",
        value=name,
        inline=False
    )

    embed.add_field(
        name="GCash Number",
        value=number,
        inline=False
    )

    await interaction.response.send_message(
        embed=embed,
        ephemeral=True
    )

# ==========================
# /CASHG
# ==========================

@bot.tree.command(
    name="cashg",
    description="Show your GCash."
)
async def cashg(interaction: discord.Interaction):

    if not interaction.user.guild_permissions.administrator:

        await interaction.response.send_message(
            "❌ Admin only.",
            ephemeral=True
        )
        return

    cursor.execute("""
    SELECT name,number
    FROM cashg
    WHERE admin_id=?
    """,
    (
        interaction.user.id,
    ))

    data = cursor.fetchone()

    if not data:

        await interaction.response.send_message(
            "❌ Set your GCash first using /setcashg",
            ephemeral=True
        )
        return

    embed = discord.Embed(
        title="💳 GCash Details",
        color=discord.Color.gold()
    )

    embed.add_field(
        name="Account Name",
        value=data[0],
        inline=False
    )

    embed.add_field(
        name="GCash Number",
        value=data[1],
        inline=False
    )

    embed.set_footer(
        text=f"Handled by {interaction.user}"
    )

    await interaction.response.send_message(embed=embed)

# ==========================
# /HISTORY
# ==========================

@bot.tree.command(
    name="history",
    description="View user's vouch history."
)
@app_commands.describe(
    user="Seller"
)
async def history(
    interaction: discord.Interaction,
    user: discord.Member
):

    cursor.execute("""
    SELECT buyer_id,reason,timestamp
    FROM vouches
    WHERE seller_id=?
    """,
    (
        user.id,
    ))

    real_rows = cursor.fetchall()

    cursor.execute("""
    SELECT admin_id,amount,reason,timestamp
    FROM vouch_bonus
    WHERE seller_id=?
    """,
    (
        user.id,
    ))

    bonus_rows = cursor.fetchall()

    if not real_rows and not bonus_rows:

        await interaction.response.send_message(
            "No vouches found.",
            ephemeral=True
        )
        return

    # Merge both kinds, tag with type, sort by timestamp desc, take latest 10
    combined = (
        [("real", buyer_id, reason, ts) for buyer_id, reason, ts in real_rows]
        + [("bonus", admin_id, reason, ts, amount) for admin_id, amount, reason, ts in bonus_rows]
    )

    combined.sort(key=lambda r: r[3], reverse=True)
    combined = combined[:10]

    embed = discord.Embed(
        title=f"📜 {user.display_name}'s History",
        color=discord.Color.blue()
    )

    for entry in combined:

        if entry[0] == "real":
            _, buyer_id, reason, ts = entry
            embed.add_field(
                name=f"Buyer ID: {buyer_id}",
                value=f"Reason: {reason}\n<t:{ts}:R>",
                inline=False
            )
        else:
            _, admin_id, reason, ts, amount = entry
            admin_member = interaction.guild.get_member(admin_id)
            admin_name = admin_member.mention if admin_member else f"Unknown ({admin_id})"
            sign = "+" if amount > 0 else ""
            embed.add_field(
                name=f"🎁 Bonus ({sign}{amount}) — Added by {admin_name}",
                value=f"Reason: {reason}\n<t:{ts}:R>",
                inline=False
            )

    await interaction.response.send_message(embed=embed)

# ==========================
# /LEADERBOARD
# ==========================

@bot.tree.command(
    name="leaderboard",
    description="Top trusted sellers, ranked highest to lowest vouches."
)
async def leaderboard(interaction: discord.Interaction):

    ranked = get_all_sellers_ranked()[:10]

    if not ranked:
        await interaction.response.send_message(
            "No sellers with vouches yet.",
            ephemeral=True
        )
        return

    embed = discord.Embed(
        title="🏆 Top Trusted Sellers (Highest → Lowest)",
        color=discord.Color.orange()
    )

    place = 1

    medals = {
        1: "🥇",
        2: "🥈",
        3: "🥉"
    }

    for seller_id, total in ranked:

        member = interaction.guild.get_member(seller_id)

        if member:
            name = member.mention
        else:
            name = f"Unknown ({seller_id})"

        medal = medals.get(place, f"{place}.")

        embed.add_field(
            name=f"{medal} Rank #{place}",
            value=f"{name}\n❤️ {total} Vouches",
            inline=False
        )

        place += 1

    await interaction.response.send_message(
        embed=embed,
        ephemeral=True
    )

# ==========================
# GLOBAL ERROR HANDLER
# ==========================

@bot.tree.error
async def on_app_command_error(
    interaction: discord.Interaction,
    error: app_commands.AppCommandError
):

    if interaction.response.is_done():
        return

    await interaction.response.send_message(
        "❌ Something went wrong while executing this command.",
        ephemeral=True
    )

    print(error)


# ==========================
# BOT RUN
# ==========================

bot.run(TOKEN)
