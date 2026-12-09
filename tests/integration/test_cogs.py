import pytest
from unittest.mock import AsyncMock, MagicMock
from src.cogs.ai_chat import AICog
from src.cogs.dev_utils import DevUtils
from src.cogs.statuscycler import StatusCog
from src.cogs.uptime import StatusHeartbeat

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

    # Test clear_dm interaction in DMs
    ai_service.message_history = {222: [{"role": "user", "content": "hi"}]}
    interaction_dm = MagicMock()
    interaction_dm.guild = None
    interaction_dm.channel_id = 222
    interaction_dm.response.send_message = AsyncMock()

    await cog.clear_dm.callback(cog, interaction_dm)
    interaction_dm.response.send_message.assert_called_once()
    assert ai_service.message_history[222] == []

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
