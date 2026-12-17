import os
import pytest
from unittest.mock import AsyncMock, MagicMock

# Set required environment variables before config is imported
os.environ.setdefault("DISCORD_TOKEN", "test_discord_token_xyz")
os.environ.setdefault("OPENAI_API_KEY", "test_openai_key")
os.environ.setdefault("OPENAI_BASE_URL", "https://api.openai.com/v1")
os.environ.setdefault("MAIN_MODEL", "gpt-4o")
os.environ.setdefault("IMAGE_DESCRIBER_MODEL", "gpt-4o")
os.environ.setdefault("MAX_CONTEXT_TOKENS", "16000")
os.environ.setdefault("CACHE_TTL_SECONDS", "3600")
os.environ.setdefault("REPORT_CHANNEL", "123456789012345678")
os.environ.setdefault("REPORT_EMOJI", "🚨")
os.environ.setdefault("THREE_DOT_EMOJI", "⋮")
os.environ.setdefault("RETRY_EMOJI", "🔄")
os.environ.setdefault("BACK_EMOJI", "⬅️")
os.environ.setdefault("TWILIGHT_LOADING", "⏳")
os.environ.setdefault("LOADING_DOT", "•")

@pytest.fixture
def mock_bot():
    bot = MagicMock()
    bot.user = MagicMock()
    bot.user.id = 999999999
    bot.user.mention = "<@999999999>"
    bot.guilds = []
    bot.get_channel = MagicMock(return_value=None)
    bot.fetch_channel = AsyncMock(return_value=None)
    bot.get_cog = MagicMock(return_value=None)
    bot.logger = MagicMock()
    bot.change_presence = AsyncMock()
    bot.wait_until_ready = AsyncMock()
    return bot

@pytest.fixture
def mock_guild():
    guild = MagicMock()
    guild.id = 111111111
    guild.name = "Test Server"
    guild.member_count = 100
    guild.get_member = MagicMock(return_value=None)
    guild.fetch_member = AsyncMock(return_value=None)
    guild.get_channel = MagicMock(return_value=None)
    guild.fetch_channel = AsyncMock(return_value=None)
    guild.get_role = MagicMock(return_value=None)
    guild.fetch_role = AsyncMock(return_value=None)
    return guild

@pytest.fixture
def mock_channel():
    channel = MagicMock()
    channel.id = 222222222
    channel.name = "general"
    channel.send = AsyncMock()
    channel.fetch_message = AsyncMock()
    return channel

@pytest.fixture
def mock_author():
    author = MagicMock()
    author.id = 333333333
    author.display_name = "TestUser"
    author.bot = False
    author.mention = "<@333333333>"
    return author

@pytest.fixture
def mock_message(mock_bot, mock_guild, mock_channel, mock_author):
    msg = MagicMock()
    msg.id = 444444444
    msg.author = mock_author
    msg.guild = mock_guild
    msg.channel = mock_channel
    msg.content = "Hello Twilight!"
    msg.mentions = [mock_bot.user]
    msg.attachments = []
    msg.reference = None
    msg.reply = AsyncMock(return_value=msg)
    msg.edit = AsyncMock()
    msg.jump_url = "https://discord.com/channels/111/222/444"
    return msg
