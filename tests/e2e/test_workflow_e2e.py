from unittest.mock import AsyncMock, MagicMock

import pytest

from src.twilight_discord.cogs.ai_chat import AICog
from src.twilight_discord.services.ai_service import AIService
from src.twilight_discord.services.cache_service import CacheService
from src.twilight_discord.services.media_service import MediaService


class MockChunkDelta:
    def __init__(self, content=None, reasoning_content=None):
        self.content = content
        self.reasoning_content = reasoning_content

class MockChunkChoice:
    def __init__(self, delta):
        self.delta = delta

class MockChunk:
    def __init__(self, delta):
        self.choices = [MockChunkChoice(delta)]

class AsyncMockStream:
    def __init__(self, chunks):
        self.chunks = chunks

    def __aiter__(self):
        self.iter = iter(self.chunks)
        return self

    async def __anext__(self):
        try:
            return next(self.iter)
        except StopIteration:
            raise StopAsyncIteration

@pytest.mark.asyncio
async def test_complete_chat_workflow_e2e(mock_bot, mock_message):
    cache_service = CacheService(bot=mock_bot, ttl_seconds=3600)
    media_service = MediaService()
    ai_service = AIService(bot=mock_bot, cache_service=cache_service, media_service=media_service)

    cog = AICog(bot=mock_bot, ai_service=ai_service, cache_service=cache_service)
    mock_bot.get_cog = MagicMock(return_value=cog)

    # Mock OpenAI AsyncOpenAI client chat completions
    mock_client = MagicMock()
    stream_chunks = [
        MockChunk(MockChunkDelta(reasoning_content="Thinking about the answer...")),
        MockChunk(MockChunkDelta(content="Hello! I am Twilight, your AI companion."))
    ]
    mock_client.chat.completions.create = AsyncMock(return_value=AsyncMockStream(stream_chunks))
    ai_service.client = mock_client

    # Execute incoming message handling workflow
    await ai_service.handle_incoming_message(mock_message)

    # Verify interaction and caching
    mock_message.reply.assert_called_once()
    assert len(ai_service.message_history.get(mock_message.guild.id, [])) == 2
    
    # Check that metadata was cached
    cached_items = list(cache_service._cache.values())
    assert len(cached_items) == 1
    assert "Hello!" in cached_items[0].response_text
