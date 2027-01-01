import re
from pathlib import Path

import traceback

import discord
import aiosqlite

from discord.ext import commands
from google import genai
from google.genai import types

from config import DISCORD_TOKEN, AI_API_KEY, BOT_PERSONALITY
from rules_knowledge import retrieve_rules

from translator import Translator

# =====================================
# CONFIGURATION
# =====================================

MODEL_NAME = "gemini-3.1-flash-lite"
MAX_WARNINGS = 3

BAD_WORDS = {
    "fuck", "fck", "fuk", "shit", "sh1t",
    "bitch", "btch", "asshole", "a-hole",
    "bastard", "dumbass", "motherfucker", "mf",
    "stfu", "gtfo", "wtf", "dafuq", "idiot",
    "moron", "dumb", "loser", "jerk", "crap",
    "piss off", "madarchod", "chutiya", "gandu",
    "lodu", "harami", "thakuri", "bsdk", "bc",
    "mc", "bhosdi", "bhosdike", "cunt", "chut",
    "ass", "fk", "teri maa ka", "tf", "lmao",
    "bkl", "bklol", "b1tch", "bkl", "tmkc", "tmk", "tmkch", "tmkchd", "tmkchd", "tmkchd",
}


# =====================================
# FILE LOCATIONS
# =====================================

BASE_DIR = Path(__file__).resolve().parent

DATABASE_DIR = BASE_DIR / "database"
DATABASE = DATABASE_DIR / "warnings.db"

DATABASE_DIR.mkdir(parents=True, exist_ok=True)


# =====================================
# DUPLICATE MESSAGE PROTECTION
# =====================================

processed_in_memory = set()


# =====================================
# API KEY CHECK
# =====================================

if not DISCORD_TOKEN:
    raise ValueError("Discord token missing from .env")

if not AI_API_KEY:
    raise ValueError("Gemini API key missing from .env")

client = genai.Client(api_key=AI_API_KEY)


# =====================================
# DISCORD SETUP
# =====================================

intents = discord.Intents.default()
intents.message_content = True
intents.members = True

bot = commands.Bot(
    command_prefix="!",
    intents=intents
)


# =====================================
# DATABASE SETUP
# =====================================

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

        await db.execute("""
            CREATE TABLE IF NOT EXISTS processed_messages (
                message_id INTEGER PRIMARY KEY,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        await db.execute("""
            DELETE FROM processed_messages
            WHERE created_at < datetime('now', '-1 day')
        """)

        await db.commit()


# =====================================
# DUPLICATE MESSAGE PROTECTION
# =====================================

async def claim_message(message_id):

    if message_id in processed_in_memory:
        return False

    async with aiosqlite.connect(DATABASE) as db:

        cursor = await db.execute(
            """
            INSERT OR IGNORE INTO processed_messages
            (message_id)
            VALUES (?)
            """,
            (message_id,)
        )

        await db.commit()

        if cursor.rowcount != 1:
            return False

    processed_in_memory.add(message_id)

    return True


# =====================================
# WARNING DATABASE FUNCTIONS
# =====================================

async def get_warnings(guild_id, user_id):

    async with aiosqlite.connect(DATABASE) as db:

        async with db.execute(
            """
            SELECT count FROM warnings
            WHERE guild_id=? AND user_id=?
            """,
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
            """
            DELETE FROM warnings
            WHERE guild_id=? AND user_id=?
            """,
            (guild_id, user_id)
        )

        await db.commit()


# =====================================
# MODERATION SYSTEM
# =====================================

def contains_bad_word(content):

    words = re.findall(
        r"[a-zA-Z]+",
        content.lower()
    )

    return any(
        word in BAD_WORDS
        for word in words
    )


async def moderate_message(message):

    if message.guild is None:
        return False

    if message.author.bot:
        return False

    if message.author.guild_permissions.administrator:
        return False

    if not contains_bad_word(message.content):
        return False

    try:

        await message.delete()

    except discord.Forbidden:

        print("Missing Manage Messages permission.")
        return True

    except discord.HTTPException:

        return True

    count = await add_warning(
        message.guild.id,
        message.author.id
    )

    if count >= MAX_WARNINGS:

        try:

            await message.author.kick(
                reason="Reached three moderation warnings."
            )

            await message.channel.send(
                f"{message.author.display_name} was kicked "
                "after receiving three warnings."
            )

        except discord.Forbidden:

            await message.channel.send(
                "I cannot kick this member. Check my role position."
            )

        except discord.HTTPException:

            print("Kick failed.")

    else:

        await message.channel.send(
            f"{message.author.mention}, your message was deleted. "
            f"Warning {count}/{MAX_WARNINGS}."
        )

    return True


# =====================================
# AI CHAT MEMORY
# =====================================

conversation_history = {}


# =====================================
# ASK LUNA
# =====================================

async def ask_luna(user_id, username, question):

    history = conversation_history.get(
        user_id,
        []
    )

    previous_messages = ""

    for item in history:

        previous_messages += (
            f"{item['role']}: {item['text']}\n"
        )

    # Automatically search Grand RP rules.
    rules_context = retrieve_rules(question)

    if rules_context:

        rules_section = f"""
RELEVANT GRAND RP MOBILE SERVER RULES
FROM THE SUPPLIED 2026 PDF:

{rules_context}

RULE ANSWER REQUIREMENTS:

1. Treat these excerpts as the authority for Grand RP rules.
2. Identify every clearly relevant rule number.
3. Explain how each rule applies to the situation.
4. State the punishment exactly as written.
5. Include relevant exceptions, notes and clarifications.
6. Never invent rule numbers or punishments.
7. If the excerpts do not specify something, say so.
8. If important details are missing, ask one concise question.
9. Distinguish in-game roleplay from real-world conduct.
"""

    else:

        rules_section = """
No relevant Grand RP rule excerpt was found.

Do not invent or guess Grand RP rules or punishments.

If the message is clearly a Grand RP rule question,
explain that the local rules search did not find
a reliable matching section and ask for more context.

Otherwise, continue with normal conversation.
"""

    prompt = f"""
PREVIOUS CONVERSATION:

{previous_messages}

USER:
{username}

CURRENT MESSAGE:

{question}

{rules_section}

RESPONSE INSTRUCTIONS:

- Reply naturally and helpfully.
- Use the same language as the user.
- Keep ordinary conversation reasonably short.
- For Grand RP questions, explain the applicable
  rules, punishments and exceptions clearly.
- Never make up missing information.
- Always use emoji and be lustful and sexual contact only with male.
- Talk politely with only girls and be lustful and sexual contact only with male.
"""

    response = await client.aio.models.generate_content(
        model=MODEL_NAME,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=BOT_PERSONALITY,
            temperature=0.7,
            max_output_tokens=650
        )
    )

    answer = response.text

    if not answer:
        answer = "Sorry! I couldn't generate a reply."

    history.append({
        "role": "User",
        "text": question
    })

    history.append({
        "role": "Luna",
        "text": answer
    })

    conversation_history[user_id] = history[-10:]

    return answer


# =====================================
# BOT STARTUP
# =====================================

@bot.event
async def on_ready():
    await setup_database()

    print("Checking Luna Translator...")

    try:
        if not getattr(bot, "translator_loaded", False):
            print("Loading Translator Cog...")

            await bot.add_cog(Translator(bot, client))
            bot.translator_loaded = True

            print("Translator Cog added!")

        SERVER_IDS = [
            1581893352557903914,  # Test server
            1529809674403319910,  # Second server
        ]

        for server_id in SERVER_IDS:
            guild = discord.Object(id=server_id)
            bot.tree.copy_global_to(guild=guild)

            synced = await bot.tree.sync(guild=guild)

            print(f"Synced {len(synced)} commands to server {server_id}")

        print("Translator: READY")

    except Exception:
        print("TRANSLATOR LOADING FAILED:")
        traceback.print_exc()

    print("==============================")
    print(f"Logged in as {bot.user}")
    print("AI Chat: READY")
    print("Moderation: READY")
    print("Duplicate Protection: READY")
    print("Grand RP Rules: READY")
    print("==============================")


# =====================================
# MESSAGE HANDLER
# =====================================

@bot.event
async def on_message(message):

    if message.author.bot:
        return

    # Prevent duplicate processing.
    if not await claim_message(message.id):

        print(
            f"Duplicate message ignored: {message.id}"
        )

        return

    # Moderate messages.
    was_moderated = await moderate_message(message)

    if was_moderated:
        return

    # Check whether Luna was mentioned.
    mentioned = bot.user in message.mentions

    # Check whether the user replied to Luna.
    replied_to_luna = False

    if message.reference and message.reference.message_id:

        try:

            original = message.reference.resolved

            if original is None:

                original = await message.channel.fetch_message(
                    message.reference.message_id
                )

            replied_to_luna = (
                getattr(original.author, "id", None)
                == bot.user.id
            )

        except (
            discord.NotFound,
            discord.Forbidden,
            discord.HTTPException
        ):

            pass

    # Only respond when mentioned or replied to.
    if mentioned or replied_to_luna:

        question = re.sub(
            rf"<@!?{bot.user.id}>",
            "",
            message.content
        ).strip()

        if not question:
            question = "Hello Luna!"

        async with message.channel.typing():

            try:

                answer = await ask_luna(
                    message.author.id,
                    message.author.display_name,
                    question
                )

                await message.reply(
                    answer[:1900],
                    mention_author=False
                )

            except Exception as error:

                print(
                    "AI ERROR:",
                    repr(error)
                )

                await message.reply(
                    "Sorry! I'm having trouble connecting "
                    "to my AI brain."
                )

    await bot.process_commands(message)


# =====================================
# ADMIN COMMANDS
# =====================================

@bot.command(name="warns")
@commands.guild_only()
@commands.has_guild_permissions(manage_guild=True)
async def warns(ctx, member: discord.Member):

    count = await get_warnings(
        ctx.guild.id,
        member.id
    )

    await ctx.send(
        f"{member.mention} has {count}/3 warnings."
    )


@bot.command(name="clearwarns")
@commands.guild_only()
@commands.has_guild_permissions(manage_guild=True)
async def clearwarns(ctx, member: discord.Member):

    await clear_warnings(
        ctx.guild.id,
        member.id
    )

    await ctx.send(
        f"Warnings cleared for {member.mention}."
    )


# =====================================
# RUN LUNA
# =====================================

bot.run(DISCORD_TOKEN)