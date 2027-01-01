from pathlib import Path

import discord
import aiosqlite

from discord import app_commands
from discord.ext import commands


BASE_DIR = Path(__file__).resolve().parent
DATABASE = BASE_DIR / "database" / "warnings.db"

MODEL_NAME = "gemini-3.1-flash-lite"


class Translator(commands.Cog):

    def __init__(self, bot, ai_client):
        self.bot = bot
        self.ai_client = ai_client

        self.message_menu = app_commands.ContextMenu(
            name="Translate with Luna",
            callback=self.translate_message
        )

    async def cog_load(self):

        DATABASE.parent.mkdir(parents=True, exist_ok=True)

        async with aiosqlite.connect(DATABASE) as db:

            await db.execute("""
                CREATE TABLE IF NOT EXISTS user_languages (
                    user_id INTEGER PRIMARY KEY,
                    language TEXT NOT NULL
                )
            """)

            await db.execute("""
                CREATE TABLE IF NOT EXISTS auto_translate_users (
                    guild_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    enabled INTEGER DEFAULT 1,
                    PRIMARY KEY (guild_id, user_id)
                )
            """)

            await db.commit()

        self.bot.tree.add_command(self.message_menu)

        print("Translator database: READY")

    async def cog_unload(self):

        self.bot.tree.remove_command(
            self.message_menu.name,
            type=self.message_menu.type
        )

    # =================================
    # LANGUAGE SETTINGS
    # =================================

    async def get_language(self, user_id):

        async with aiosqlite.connect(DATABASE) as db:

            async with db.execute(
                "SELECT language FROM user_languages WHERE user_id = ?",
                (user_id,)
            ) as cursor:

                result = await cursor.fetchone()

        return result[0] if result else "English"

    async def save_language(self, user_id, language):

        async with aiosqlite.connect(DATABASE) as db:

            await db.execute("""
                INSERT INTO user_languages (user_id, language)
                VALUES (?, ?)
                ON CONFLICT(user_id)
                DO UPDATE SET language = excluded.language
            """, (user_id, language))

            await db.commit()

    # =================================
    # AUTO TRANSLATION SETTINGS
    # =================================

    async def set_auto_translate(self, guild_id, user_id, enabled):

        async with aiosqlite.connect(DATABASE) as db:

            await db.execute("""
                INSERT INTO auto_translate_users
                (guild_id, user_id, enabled)
                VALUES (?, ?, ?)

                ON CONFLICT(guild_id, user_id)
                DO UPDATE SET enabled = excluded.enabled
            """, (guild_id, user_id, int(enabled)))

            await db.commit()

    async def is_server_auto_translate_enabled(self, guild_id):

        async with aiosqlite.connect(DATABASE) as db:

            async with db.execute("""
                SELECT 1
                FROM auto_translate_users
                WHERE guild_id = ?
                AND enabled = 1
                LIMIT 1
            """, (guild_id,)) as cursor:

                result = await cursor.fetchone()

        return result is not None

    # =================================
    # NORMAL TRANSLATION
    # =================================

    async def translate_text(self, text, target_language):

        prompt = f"""
You are Luna, a multilingual translation engine.

Translate the user's text into {target_language}.

Instructions:

1. Detect the original language automatically.
2. Understand romanized languages written in English letters.
3. Understand informal speech and slang.
4. Preserve the original meaning and tone.
5. Do not translate usernames, URLs or Discord mentions.
6. Never invent a meaning.
7. Return only the translation.

Text:
{text}
"""

        response = await self.ai_client.aio.models.generate_content(
            model=MODEL_NAME,
            contents=prompt
        )

        return response.text or "Translation unavailable."

    # =================================
    # TAMIL AUTO TRANSLATION
    # =================================

    async def translate_tamil_to_english(self, text):

        prompt = f"""
You are Luna's automatic Tamil language detector
and Tamil-to-English translator.

Your task:

1. Determine whether the message is Tamil.
2. Recognize Tamil written in Tamil script.
3. Also recognize romanized Tamil written using English letters.
4. Understand conversational Tamil and informal expressions.
5. Translate Tamil into natural English.
6. Preserve the original meaning and tone.
7. Do not translate English, Hindi, Nepali or other languages.
8. Do not guess when the language is unclear.

If the message is NOT Tamil, return exactly:

NOT_TAMIL

If the message is Tamil, return ONLY its English translation.

Do not include explanations, language labels or extra text.

MESSAGE:
{text}
"""

        response = await self.ai_client.aio.models.generate_content(
            model=MODEL_NAME,
            contents=prompt
        )

        result = (response.text or "").strip()

        if not result or result.upper() == "NOT_TAMIL":
            return None

        return result

    # =================================
    # AUTO TRANSLATE COMMAND
    # =================================

    @app_commands.command(
        name="autotranslate",
        description="Enable or disable automatic Tamil-to-English translation."
    )
    @app_commands.choices(
        mode=[
            app_commands.Choice(name="on", value="on"),
            app_commands.Choice(name="off", value="off")
        ]
    )
    async def autotranslate(
        self,
        interaction: discord.Interaction,
        mode: app_commands.Choice[str]
    ):

        if interaction.guild is None:

            await interaction.response.send_message(
                "This command only works inside a server.",
                ephemeral=True
            )
            return

        enabled = mode.value == "on"

        await self.set_auto_translate(
            interaction.guild.id,
            interaction.user.id,
            enabled
        )

        if enabled:

            response = (
                "🌐 **AutoTranslate enabled!**\n"
                "Luna will automatically translate Tamil "
                "messages into English in this server."
            )

        else:

            response = (
                "🔕 **AutoTranslate disabled for you.**\n"
                "If no other member has it enabled, "
                "automatic translation will stop."
            )

        await interaction.response.send_message(
            response,
            ephemeral=True
        )

    # =================================
    # AUTOMATIC MESSAGE LISTENER
    # =================================

    @commands.Cog.listener()
    async def on_message(self, message):

        if message.guild is None:
            return

        if message.author.bot:
            return

        if not message.content.strip():
            return

        if len(message.content) > 1800:
            return

        # Check whether anyone enabled AutoTranslate
        enabled = await self.is_server_auto_translate_enabled(
            message.guild.id
        )

        if not enabled:
            return

        try:

            translation = await self.translate_tamil_to_english(
                message.content
            )

            if not translation:
                return

            await message.reply(
                f"🌐 **English translation:**\n{translation[:1800]}",
                mention_author=False
            )

        except Exception as error:

            print("AUTO TRANSLATION ERROR:", repr(error))

    # =================================
    # MANUAL TRANSLATE COMMAND
    # =================================

    @app_commands.command(
        name="translate",
        description="Translate text into your preferred language."
    )
    @app_commands.describe(
        text="Text you want Luna to translate",
        language="Target language (optional)"
    )
    async def translate(
        self,
        interaction: discord.Interaction,
        text: str,
        language: str = None
    ):

        target = language or await self.get_language(
            interaction.user.id
        )

        await interaction.response.defer(ephemeral=True)

        try:

            result = await self.translate_text(text, target)

            await interaction.followup.send(
                f"🌐 **Translation → {target}**\n{result[:1800]}",
                ephemeral=True
            )

        except Exception as error:

            print("TRANSLATOR ERROR:", repr(error))

            await interaction.followup.send(
                "Sorry! I couldn't translate that right now.",
                ephemeral=True
            )

    # =================================
    # PREFERRED LANGUAGE COMMAND
    # =================================

    @app_commands.command(
        name="mylanguage",
        description="Set your preferred translation language."
    )
    @app_commands.describe(
        language="Your preferred language, e.g. English, Nepali, Tamil"
    )
    async def mylanguage(
        self,
        interaction: discord.Interaction,
        language: str
    ):

        language = language.strip()

        if not language or len(language) > 40:

            await interaction.response.send_message(
                "Please enter a valid language name.",
                ephemeral=True
            )
            return

        await self.save_language(
            interaction.user.id,
            language
        )

        await interaction.response.send_message(
            f"✅ Your preferred language is now **{language}**.",
            ephemeral=True
        )

    # =================================
    # RIGHT-CLICK TRANSLATION
    # =================================

    async def translate_message(
        self,
        interaction: discord.Interaction,
        message: discord.Message
    ):

        if not message.content.strip():

            await interaction.response.send_message(
                "This message doesn't contain text to translate.",
                ephemeral=True
            )
            return

        target = await self.get_language(
            interaction.user.id
        )

        await interaction.response.defer(ephemeral=True)

        try:

            result = await self.translate_text(
                message.content,
                target
            )

            await interaction.followup.send(
                f"🌐 **Translation → {target}**\n{result[:1800]}",
                ephemeral=True
            )

        except Exception as error:

            print("MESSAGE TRANSLATION ERROR:", repr(error))

            await interaction.followup.send(
                "Sorry! I couldn't translate that right now.",
                ephemeral=True
            )