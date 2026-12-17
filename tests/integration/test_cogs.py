from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.twilight_discord.cogs.ai_chat import AICog
from src.twilight_discord.cogs.dev_utils import DevUtils
from src.twilight_discord.cogs.statuscycler import StatusCog
from src.twilight_discord.cogs.uptime import StatusHeartbeat


@pytest.mark.asyncio
async def test_ai_cog_clear_commands(mock_bot):
    ai_service = MagicMock()
    ai_service.message_history = {111: [{"role": "user", "content": "hi"}]}
    ai_service.last_activity = {111: 12345}

    cache_service = MagicMock()
    cog = AICog(bot=mock_bot, ai_service=ai_service, cache_service=cache_service)

    # Test clear_server interaction in guild
    interaction = MagicMock()
    interaction.guild = MagicMock()
    interaction.guild_id = 111
    interaction.response.send_message = AsyncMock()

    await cog.clear_server.callback(cog, interaction)
    interaction.response.send_message.assert_called_once()
    assert ai_service.message_history[111] == []

    # Test clear_server when no guild
    interaction_no_guild = MagicMock()
    interaction_no_guild.guild = None
    interaction_no_guild.response.send_message = AsyncMock()
    await cog.clear_server.callback(cog, interaction_no_guild)
    interaction_no_guild.response.send_message.assert_called_once()

    # Test clear_server when no history
    ai_service.message_history = {111: []}
    interaction.response.send_message.reset_mock()
    await cog.clear_server.callback(cog, interaction)
    interaction.response.send_message.assert_called_once()

    # Test clear_dm interaction in DMs
    ai_service.message_history = {222: [{"role": "user", "content": "hi"}]}
    interaction_dm = MagicMock()
    interaction_dm.guild = None
    interaction_dm.channel_id = 222
    interaction_dm.response.send_message = AsyncMock()

    await cog.clear_dm.callback(cog, interaction_dm)
    interaction_dm.response.send_message.assert_called_once()
    assert ai_service.message_history[222] == []

    # Test clear_dm when in guild
    interaction_dm_guild = MagicMock()
    interaction_dm_guild.guild = MagicMock()
    interaction_dm_guild.response.send_message = AsyncMock()
    await cog.clear_dm.callback(cog, interaction_dm_guild)
    interaction_dm_guild.response.send_message.assert_called_once()

    # Test clear_dm when no history
    ai_service.message_history = {222: []}
    interaction_dm.response.send_message.reset_mock()
    await cog.clear_dm.callback(cog, interaction_dm)
    interaction_dm.response.send_message.assert_called_once()

@pytest.mark.asyncio
async def test_ai_cog_on_message(mock_bot):
    ai_service = MagicMock()
    ai_service.handle_incoming_message = AsyncMock()
    cog = AICog(bot=mock_bot, ai_service=ai_service, cache_service=MagicMock())

    # Bot author message should be ignored
    msg_bot = MagicMock()
    msg_bot.author.bot = True
    await cog.on_message(msg_bot)
    ai_service.handle_incoming_message.assert_not_called()

    # Normal user message
    msg_user = MagicMock()
    msg_user.author.bot = False
    await cog.on_message(msg_user)
    ai_service.handle_incoming_message.assert_called_once_with(msg_user, retry_message=None)

@pytest.mark.asyncio
async def test_ai_cog_on_message_edit(mock_bot):
    ai_service = MagicMock()
    ai_service._active_responses = {123: 999}
    ai_service.handle_incoming_message = AsyncMock()
    cog = AICog(bot=mock_bot, ai_service=ai_service, cache_service=MagicMock())

    before = MagicMock()
    after = MagicMock()
    after.author.bot = True
    # Bot author edit -> ignored
    await cog.on_message_edit(before, after)
    ai_service.handle_incoming_message.assert_not_called()

    # Content unchanged -> ignored
    after.author.bot = False
    before.content = "hello"
    after.content = "hello"
    await cog.on_message_edit(before, after)
    ai_service.handle_incoming_message.assert_not_called()

    # Not mentioned and not DM -> ignored
    after.content = "hello new"
    after.guild = MagicMock()
    after.guild.id = 123
    after.mentions = []
    await cog.on_message_edit(before, after)
    ai_service.handle_incoming_message.assert_not_called()

@pytest.mark.asyncio
async def test_dev_utils_ls(mock_bot):
    mock_bot.guilds = [MagicMock(name="Server1", id=1, member_count=50)]
    dev_cog = DevUtils(bot=mock_bot)

    interaction = MagicMock()
    interaction.user = MagicMock()
    interaction.response.send_message = AsyncMock()

    await dev_cog.ls.callback(dev_cog, interaction)
    interaction.response.send_message.assert_called_once()

@pytest.mark.asyncio
async def test_status_cog_loop(mock_bot):
    mock_bot.guilds = [MagicMock(), MagicMock()]
    status_cog = StatusCog(bot=mock_bot)
    status_cog.change_status.cancel()

    await status_cog.change_status()
    mock_bot.change_presence.assert_called_once()

@pytest.mark.asyncio
async def test_status_heartbeat_cog(mock_bot):
    heartbeat_cog = StatusHeartbeat(bot=mock_bot)
    heartbeat_cog.send_heartbeat.cancel()
    assert heartbeat_cog.bot == mock_bot

@pytest.mark.asyncio
async def test_status_heartbeat_execution():
    with patch("src.twilight_discord.core.config.HEARTBEAT_URL", "https://example.com/heartbeat"):
        bot = MagicMock()
        bot.logger = MagicMock()
        heartbeat = StatusHeartbeat(bot=bot)
        heartbeat.send_heartbeat.cancel()
        heartbeat.send_heartbeat.stop = MagicMock()

        # Mock aiohttp ClientSession get response status 200
        class MockResponse:
            status = 200
            async def __aenter__(self):
                return self
            async def __aexit__(self, exc_type, exc_val, exc_tb):
                pass

        class MockSession:
            async def __aenter__(self):
                return self
            async def __aexit__(self, exc_type, exc_val, exc_tb):
                pass
            def get(self, url, **kwargs):
                return MockResponse()

        with patch("aiohttp.ClientSession", return_value=MockSession()):
            await heartbeat.send_heartbeat()

        # Test non-200 status response
        class MockResponseBad:
            status = 500
            async def __aenter__(self):
                return self
            async def __aexit__(self, exc_type, exc_val, exc_tb):
                pass

        class MockSessionBad:
            async def __aenter__(self):
                return self
            async def __aexit__(self, exc_type, exc_val, exc_tb):
                pass
            def get(self, url, **kwargs):
                return MockResponseBad()

        with patch("aiohttp.ClientSession", return_value=MockSessionBad()):
            await heartbeat.send_heartbeat()
            bot.logger.warning.assert_called()

        # Test empty heartbeat url
        heartbeat.heartbeat_url = ""
        await heartbeat.send_heartbeat()
        heartbeat.send_heartbeat.stop.assert_called()
