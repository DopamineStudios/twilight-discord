import asyncio
import logging
import os
import traceback
from logging.handlers import RotatingFileHandler

import discord
from beacon.bot import BeaconAutoShardedBot

from src.twilight_discord.core import config
from src.twilight_discord.core.container import Container

if not config.TOKEN:
    raise SystemExit("ERROR: Set DISCORD_TOKEN in a .env in root folder.")

logger = logging.getLogger("discord")
if config.LOGGING_DEBUG_MODE:
    logger.setLevel(logging.DEBUG)
    print("Running logger in DEBUG mode")
else:
    logger.setLevel(logging.INFO)
    print("Running logger in PRODUCTION mode")

log_path = os.path.join(os.path.dirname(__file__), "discord.log")
handler = RotatingFileHandler(
    filename=log_path,
    encoding="utf-8",
    mode="a",
    maxBytes=1 * 1024 * 1024,
    backupCount=5
)
logger.addHandler(handler)

log_format = '%(asctime)s||%(levelname)s: %(message)s'
date_format = '%H:%M:%S %d-%m'
formatter = logging.Formatter(log_format, datefmt=date_format)
handler.setFormatter(formatter)

intents = discord.Intents.default()
intents.message_content = True
intents.dm_messages = True

allowed_mentions = discord.AllowedMentions(replied_user=False)

bot = BeaconAutoShardedBot(
    command_prefix="!",
    intents=intents,
    minimal_caching=True,
    allowed_mentions=allowed_mentions,
    version_file="VERSION.txt",
    accent_colour=discord.Colour(0xbd6869),
    cogs_path="src/twilight_discord/cogs",
)

# Initialize DI container and attach to bot
bot.container = Container(bot=bot)

if __name__ == "__main__":
    async def main_async():
        try:
            config.init_prompt_watcher()
            async with bot:
                await bot.start(config.TOKEN)
        except Exception as e:
            print(f"ERROR: Failed to start the bot: {e}")
            traceback.print_exc()

    asyncio.run(main_async())
