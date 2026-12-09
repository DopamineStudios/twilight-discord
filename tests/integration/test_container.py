import pytest
from unittest.mock import MagicMock
from src.core.container import Container
from src.services.cache_service import CacheService
from src.services.media_service import MediaService
from src.services.ai_service import AIService

def test_container_initialization(mock_bot):
    container = Container(bot=mock_bot)
    assert container.bot == mock_bot
    assert isinstance(container.cache_service, CacheService)
    assert isinstance(container.media_service, MediaService)
    assert isinstance(container.ai_service, AIService)
    assert container.ai_service.cache_service == container.cache_service
    assert container.ai_service.media_service == container.media_service
