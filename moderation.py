
import re
import aiosqlite
import discord

DATABASE = "database/warnings.db"

# Add or remove words according to your server rules.
BAD_WORDS = {
    "fuck",
    "shit",
    "bitch",
    "asshole",
    "bastard",
    "randi",
    "madarchod",
    "chutiya",
    "gandu",
    "lodu",
    "harami",
    "thakuri",
    "bsdk",
    "bc",
    "mc",
    "bhosdi",
    "bhosdike",
    "mf",
    "cunt",
    "chut",
    "ass",
    "teri maa ka",
}

MAX_WARNINGS = 3


async def setup_database():
    async with aiosqlite.connect(DATABASE) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS warnings (
                guild_id INTEGER,
                user_id INTEGER,
                count INTEGER DEFAULT 0,
                PRIMARY KEY (guild_id, user_id)
            )
        """)
        await db.commit()


def contains_bad_word(content):
    words = re.findall(r"[a-zA-Z]+", content.lower())
    return any(word in BAD_WORDS for word in words)


async def get_warnings(guild_id, user_id):
    async with aiosqlite.connect(DATABASE) as db:
        async with db.execute(
            "SELECT count FROM warnings WHERE guild_id=? AND user_id=?",
            (guild_id, user_id)
        ) as cursor:
            row = await cursor.fetchone()

    return row[0] if row else 0


async def add_warning(guild_id, user_id):
    async with aiosqlite.connect(DATABASE) as db:
        await db.execute("""
            INSERT INTO warnings (guild_id, user_id, count)
            VALUES (?, ?, 1)
            ON CONFLICT(guild_id, user_id)
            DO UPDATE SET count = count + 1
        """, (guild_id, user_id))
        await db.commit()

    return await get_warnings(guild_id, user_id)


async def clear_warnings(guild_id, user_id):
    async with aiosqlite.connect(DATABASE) as db:
        await db.execute(
            "DELETE FROM warnings WHERE guild_id=? AND user_id=?",
            (guild_id, user_id)
        )
        await db.commit()


async def moderate_message(message):
    if message.guild is None:
        return False

    if message.author.bot:
        return False

    # Administrators are exempt from automatic moderation.
    if message.author.guild_permissions.administrator:
        return False

    if not contains_bad_word(message.content):
        return False

    # Delete the inappropriate message.
    try:
        await message.delete()
    except discord.Forbidden:
        await message.channel.send(
            "I need Manage Messages permission to remove messages."
        )
        return True
    except discord.HTTPException:
        return True

    # Add a warning.
    count = await add_warning(
        message.guild.id,
        message.author.id
    )

    if count >= MAX_WARNINGS:
        try:
            await message.author.kick(
                reason="Reached 3 automatic moderation warnings."
            )

            await message.channel.send(
                f"{message.author.mention} was kicked after "
                "receiving 3 warnings."
            )

        except discord.Forbidden:
            await message.channel.send(
                f"{message.author.mention}, you have {count} warnings. "
                "I cannot kick you because of my permissions or role position."
            )

        except discord.HTTPException:
            await message.channel.send(
                "I couldn't complete the kick action."
            )

    else:
        await message.channel.send(
            f"{message.author.mention}, your message was removed. "
            f"Warning {count}/{MAX_WARNINGS}. "
            f"One more violation will result in a kick."
        )

    return True
