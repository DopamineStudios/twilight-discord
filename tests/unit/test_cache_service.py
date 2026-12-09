import pytest
import time
import asyncio
from unittest.mock import AsyncMock, MagicMock
from src.services.cache_service import CacheService, ResponseMetadata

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
