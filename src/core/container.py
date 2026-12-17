from src.core import config
from src.services.ai_service import AIService
from src.services.cache_service import CacheService
from src.services.latex_service import LatexService
from src.services.media_service import MediaService


class Container:
    def __init__(self, bot):
        self.bot = bot
        self.cache_service = CacheService(bot=bot, ttl_seconds=config.CACHE_TTL_SECONDS)
        self.media_service = MediaService()
        self.latex_service = LatexService()
        self.ai_service = AIService(
            bot=bot,
            cache_service=self.cache_service,
            media_service=self.media_service,
            latex_service=self.latex_service
        )
