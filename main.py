from beacon.bot import BeaconAutoShardedBot
import discord
import logging
from logging.handlers import RotatingFileHandler
import config
from src.core.container import Container
import os
import traceback
import asyncio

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
intents.members = True
intents.dm_messages = True

allowed_mentions = discord.AllowedMentions(replied_user=False)

async def on_shard_ready(shard_id: int):
    total_shards = bot.shard_count or len(bot.shards)
    activity_name = f"✨ DM or Mention me {shard_id}/{total_shards}"
    await bot.change_presence(
        activity=discord.Streaming(name=activity_name, url="https://www.twitch.tv/dopaminediscordbot"),
        shard_id=shard_id
    )

bot = BeaconAutoShardedBot(
    command_prefix="!",
    intents=intents,
    minimal_caching=True,
    allowed_mentions=allowed_mentions,
    version_file="VERSION.txt",
    accent_colour=discord.Colour(0xbd6869),
    on_shard_ready_callback=on_shard_ready,
    cogs_path="src/cogs",
)

# Initialize DI container and attach to bot
bot.container = Container(bot=bot)

if __name__ == "__main__":
    async def main_async():
        try:
            async with bot:
                await bot.start(config.TOKEN)
        except Exception as e:
            print(f"ERROR: Failed to start the bot: {e}")
            traceback.print_exc()

    asyncio.run(main_async())
