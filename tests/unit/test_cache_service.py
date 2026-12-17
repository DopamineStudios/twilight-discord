import time
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from src.twilight_discord.services.cache_service import CacheService, ResponseMetadata


def test_response_metadata_dataclass():
    meta = ResponseMetadata(
        response_time_str="1.2s",
        model_name="gpt-4o",
        context_percent="10.5%",
        token_format="100/16k",
        timestamp=1234567890.0,
        channel_id=123,
        thinking_process="thinking...",
        response_text="Hello world"
    )
    assert meta.response_time_str == "1.2s"
    assert meta.model_name == "gpt-4o"
    assert meta.context_percent == "10.5%"
    assert meta.token_format == "100/16k"
    assert meta.timestamp == 1234567890.0
    assert meta.channel_id == 123
    assert meta.thinking_process == "thinking..."
    assert meta.response_text == "Hello world"

def test_cache_service_set_get_delete(mock_bot):
    cache = CacheService(bot=mock_bot, ttl_seconds=3600)
    cache.set(
        message_id=1001,
        response_time="0.8s",
        model="gpt-4o",
        context="5.0%",
        tokens="50/16k",
        channel_id=2002,
        thinking_process="thought",
        response_text="Hi"
    )

    metadata = cache.get(1001)
    assert metadata is not None
    assert metadata.response_text == "Hi"
    assert metadata.model_name == "gpt-4o"

    # Test non-existent
    assert cache.get(9999) is None

    # Test delete
    cache.delete(1001)
    assert cache.get(1001) is None

def test_cache_service_ttl_expired(mock_bot):
    cache = CacheService(bot=mock_bot, ttl_seconds=1)
    cache.set(
        message_id=1002,
        response_time="0.5s",
        model="gpt-4o",
        context="1.0%",
        tokens="10/16k",
        channel_id=2002,
        thinking_process="",
        response_text="Expired test"
    )

    # Force timestamp to be in the past exceeding TTL
    cache._cache[1002].timestamp = time.time() - 5.0

    assert cache.get(1002) is None

@pytest.mark.asyncio
async def test_cache_service_track_expiry_success(mock_bot):
    cache = CacheService(bot=mock_bot, ttl_seconds=0) # instant expiry
    cache.set(
        message_id=3003,
        response_time="0.1s",
        model="gpt-4o",
        context="1.0%",
        tokens="10/16k",
        channel_id=4004,
        thinking_process="",
        response_text="Expiry test"
    )

    mock_channel = MagicMock()
    mock_message = MagicMock()
    mock_message.edit = AsyncMock()
    mock_channel.fetch_message = AsyncMock(return_value=mock_message)
    mock_bot.get_channel = MagicMock(return_value=mock_channel)

    cog = MagicMock()
    cog.format_response = AsyncMock(return_value=MagicMock())
    mock_bot.get_cog = MagicMock(return_value=cog)

    await cache._track_expiry(3003)
    mock_message.edit.assert_called_once()
    assert 3003 not in cache._cache

@pytest.mark.asyncio
async def test_cache_service_track_expiry_fallback_view(mock_bot):
    cache = CacheService(bot=mock_bot, ttl_seconds=0)
    cache.set(
        message_id=3004,
        response_time="0.1s",
        model="gpt-4o",
        context="1.0%",
        tokens="10/16k",
        channel_id=4004,
        thinking_process="",
        response_text="Expiry test"
    )

    mock_channel = MagicMock()
    mock_message = MagicMock()
    mock_message.edit = AsyncMock()
    mock_channel.fetch_message = AsyncMock(return_value=mock_message)
    mock_bot.get_channel = MagicMock(return_value=mock_channel)
    mock_bot.get_cog = MagicMock(return_value=None) # No AICog

    await cache._track_expiry(3004)
    mock_message.edit.assert_called_once()
    assert 3004 not in cache._cache

@pytest.mark.asyncio
async def test_cache_service_track_expiry_exceptions(mock_bot):
    cache = CacheService(bot=mock_bot, ttl_seconds=0)
    cache.set(
        message_id=3005,
        response_time="0.1s",
        model="gpt-4o",
        context="1.0%",
        tokens="10/16k",
        channel_id=4005,
        thinking_process="",
        response_text="Exception test"
    )

    mock_channel = MagicMock()
    # discord.NotFound
    mock_channel.fetch_message = AsyncMock(side_effect=discord.NotFound(MagicMock(), "Not found"))
    mock_bot.get_channel = MagicMock(return_value=mock_channel)

    await cache._track_expiry(3005)
    assert 3005 not in cache._cache

    # discord.Forbidden
    cache.set(
        message_id=3006,
        response_time="0.1s",
        model="gpt-4o",
        context="1.0%",
        tokens="10/16k",
        channel_id=4005,
        thinking_process="",
        response_text="Forbidden test"
    )
    mock_channel.fetch_message = AsyncMock(side_effect=discord.Forbidden(MagicMock(), "Forbidden"))
    await cache._track_expiry(3006)
    assert 3006 not in cache._cache

    # General Exception
    cache.set(
        message_id=3007,
        response_time="0.1s",
        model="gpt-4o",
        context="1.0%",
        tokens="10/16k",
        channel_id=4005,
        thinking_process="",
        response_text="Error test"
    )
    mock_channel.fetch_message = AsyncMock(side_effect=Exception("General error"))
    await cache._track_expiry(3007)
    assert 3007 not in cache._cache
