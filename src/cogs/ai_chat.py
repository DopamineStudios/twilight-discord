import discord
from beacon import preconditions
from discord import app_commands
from discord.ext import commands

from src.ui.views import ChatResponseView


class AICog(commands.Cog):
    def __init__(self, bot, ai_service, cache_service):
        self.bot = bot
        self.ai_service = ai_service
        self.cache_service = cache_service

    async def format_response(
        self,
        user: discord.User | discord.Member,
        text: str = "",
        is_final=False,
        identifier=None,
        message_id=None,
        initial_time_str="0.0s",
        view_state="main",
        loading_text="Just a sec..."
    ):
        text = self.ai_service._replace_markdown_separators(text)
        if len(text) > 8000:
            text = text[:8000] + "\n\n*(Discord limits reached!)*"

        view = ChatResponseView(
            cog=self,
            identifier=identifier,
            message_id=message_id,
            cache=self.cache_service,
            user=user,
            initial_time_str=initial_time_str,
            view_state=view_state,
            is_final=is_final,
            text=text,
            loading_text=loading_text
        )
        return view

    @commands.Cog.listener()
    async def on_message(self, message, retry_message = None):
        if message.author.bot:
            return
        await self.ai_service.handle_incoming_message(message, retry_message=retry_message)

    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message):
        if after.author.bot or before.content == after.content:
            return
        is_dm = after.guild is None
        is_mentioned = self.bot.user in after.mentions
        if not is_dm and not is_mentioned:
            return

        identifier = after.channel.id if is_dm else after.guild.id
        target_response = None
        active_id = self.ai_service._active_responses.get(identifier)
        if active_id:
            try:
                target_response = await after.channel.fetch_message(active_id)
                if not (target_response.reference and target_response.reference.message_id == after.id):
                    target_response = None
            except Exception:
                target_response = None

        if not target_response:
            return

        await self.ai_service.handle_incoming_message(after, retry_message=target_response)

    async def _expire_active_response(self, identifier, interaction):
        active_id = self.ai_service._active_responses.get(identifier)
        if active_id:
            try:
                msg = await interaction.channel.fetch_message(active_id)
                metadata = self.cache_service.get(active_id)
                text_content = metadata.response_text if metadata else msg.content or ""
                time_str = metadata.response_time_str if metadata else "0.0s"
                expired_view = await self.format_response(
                    user=interaction.user,
                    text=text_content,
                    is_final=True,
                    identifier=identifier,
                    message_id=active_id,
                    initial_time_str=time_str,
                    view_state="expired"
                )
                await msg.edit(view=expired_view)
            except Exception:
                pass
            self.ai_service._active_responses.pop(identifier, None)

    clear = app_commands.Group(name="clear", description="Commands to clear Twilight's history.")

    @clear.command(name="server", description="Clears Twilight's conversation history for this server.")
    @preconditions.permissions_preset("admin")
    async def clear_server(self, interaction: discord.Interaction):
        if not interaction.guild:
            return await interaction.response.send_message("Use `/clear dm` in DMs.", ephemeral=True)
        identifier = interaction.guild_id
        await self._expire_active_response(identifier, interaction)
        if identifier in self.ai_service.message_history:
            self.ai_service.message_history[identifier] = []
            if identifier in self.ai_service.last_activity:
                del self.ai_service.last_activity[identifier]
            await interaction.response.send_message("✨ **Memory Wiped!** History cleared for this server.", ephemeral=True)
        else:
            await interaction.response.send_message("No history to clear here.", ephemeral=True)

    @clear.command(name="dm", description="Clears Twilight's conversation history for this DM.")
    async def clear_dm(self, interaction: discord.Interaction):
        if interaction.guild:
            return await interaction.response.send_message("Use `/clear server` in servers.", ephemeral=True)
        identifier = interaction.channel_id
        await self._expire_active_response(identifier, interaction)
        if identifier in self.ai_service.message_history:
            self.ai_service.message_history[identifier] = []
            if identifier in self.ai_service.last_activity:
                del self.ai_service.last_activity[identifier]
            await interaction.response.send_message("✨ **Memory Wiped!** History cleared for this DM.", ephemeral=True)
        else:
            await interaction.response.send_message("No history to clear here.", ephemeral=True)


async def setup(bot):
    await bot.add_cog(AICog(
        bot=bot,
        ai_service=bot.container.ai_service,
        cache_service=bot.container.cache_service
    ))
