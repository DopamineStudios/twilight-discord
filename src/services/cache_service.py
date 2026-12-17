import asyncio
import time
from dataclasses import dataclass

import discord
from beacon import PrivateLayoutView


@dataclass
class ResponseMetadata:
    response_time_str: str
    model_name: str
    context_percent: str
    token_format: str
    timestamp: float
    channel_id: int
    thinking_process: str = ""
    response_text: str = ""


class CacheService:
    def __init__(self, bot, ttl_seconds: int = 3600):
        self._cache = {}
        self.bot = bot
        self.ttl = ttl_seconds

    def set(self, message_id: int, response_time: str, model: str, context: str, tokens: str, channel_id: int,
            thinking_process: str = "", response_text: str = ""):
        self._cache[message_id] = ResponseMetadata(
            response_time_str=response_time,
            model_name=model,
            context_percent=context,
            token_format=tokens,
            timestamp=time.time(),
            channel_id=channel_id,
            thinking_process=thinking_process,
            response_text=response_text
        )
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(self._track_expiry(message_id))
        except RuntimeError:
            pass

    def get(self, message_id: int) -> ResponseMetadata | None:
        metadata = self._cache.get(message_id)
        if metadata and (time.time() - metadata.timestamp > self.ttl):
            return None
        return metadata

    def delete(self, message_id: int):
        if message_id in self._cache:
            del self._cache[message_id]

    async def _track_expiry(self, message_id: int):
        await asyncio.sleep(self.ttl)
        if message_id not in self._cache:
            return

        metadata = self._cache[message_id]
        try:
            channel = self.bot.get_channel(metadata.channel_id) or await self.bot.fetch_channel(metadata.channel_id)
            if channel:
                message = await channel.fetch_message(message_id)
                cog = self.bot.get_cog("AICog")
                if cog and hasattr(cog, "format_response"):
                    view = await cog.format_response(
                        user=message.author,
                        text=metadata.response_text,
                        is_final=True,
                        identifier=metadata.channel_id,
                        message_id=message_id,
                        initial_time_str=metadata.response_time_str,
                        view_state="expired"
                    )
                    await message.edit(view=view, allowed_mentions=discord.AllowedMentions.none())
                else:
                    await message.edit(view=PrivateLayoutView(user=message.author), allowed_mentions=discord.AllowedMentions.none())
        except discord.NotFound:
            pass
        except discord.Forbidden:
            pass
        except Exception as e:
            if hasattr(self.bot, 'logger') and self.bot.logger:
                self.bot.logger.error(f"Error tracking cache expiry for message {message_id}: {e}", exc_info=True)
            pass
        finally:
            self.delete(message_id)
