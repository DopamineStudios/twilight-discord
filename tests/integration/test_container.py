from src.twilight_discord.core.container import Container
from src.twilight_discord.services.ai_service import AIService
from src.twilight_discord.services.cache_service import CacheService
from src.twilight_discord.services.latex_service import LatexService
from src.twilight_discord.services.media_service import MediaService


def test_container_initialization(mock_bot):
    container = Container(bot=mock_bot)
    assert container.bot == mock_bot
    assert isinstance(container.cache_service, CacheService)
    assert isinstance(container.media_service, MediaService)
    assert isinstance(container.latex_service, LatexService)
    assert isinstance(container.ai_service, AIService)
    assert container.ai_service.cache_service == container.cache_service
    assert container.ai_service.media_service == container.media_service
    assert container.ai_service.latex_service == container.latex_service
