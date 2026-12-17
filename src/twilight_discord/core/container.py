from src.twilight_discord.core import config
from src.twilight_discord.services.ai_service import AIService
from src.twilight_discord.services.cache_service import CacheService
from src.twilight_discord.services.latex_service import LatexService
from src.twilight_discord.services.media_service import MediaService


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
