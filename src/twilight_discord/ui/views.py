import io
import time

import discord
from beacon import PrivateLayoutView

from src.twilight_discord.core import config


class ReportContainerView(PrivateLayoutView):
    def __init__(self, reporter):
        super().__init__(user=reporter)

    def build_layout(self, reporter, channel_context, reason, filename="response_context.txt"):
        container = discord.ui.Container()
        container.add_item(discord.ui.TextDisplay("## Response Report Received"))
        container.add_item(discord.ui.Separator())
        container.add_item(discord.ui.TextDisplay(f"**Reported By:** {reporter.mention} ({reporter.id})"))
        container.add_item(discord.ui.TextDisplay(f"**Channel Context:** {channel_context}"))
        container.add_item(discord.ui.TextDisplay(f"**Reason Provided:** {reason}"))
        container.add_item(discord.ui.File(media=f"attachment://{filename}"))
        self.add_item(container)


class ReportModal(discord.ui.Modal, title="Report Response"):
    reason = discord.ui.TextInput(
        label="Reason for report",
        style=discord.TextStyle.long,
        placeholder="Please describe why you are reporting this generation...",
        required=True,
        max_length=1000
    )

    def __init__(self, cog, message_to_report: discord.Message):
        super().__init__()
        self.cog = cog
        self.message_to_report = message_to_report

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.send_message(
            "**Response Reported Successfully:** This generation has been reported for internal review. Thank you!",
            ephemeral=True
        )

        report_channel = interaction.client.get_channel(config.REPORT_CHANNEL) or await interaction.client.fetch_channel(config.REPORT_CHANNEL)
        if not report_channel:
            return

        reporter = interaction.user
        full_context = await self.cog.ai_service.extract_full_message_context(self.message_to_report)
        file_stream = io.BytesIO(full_context.encode('utf-8'))
        discord_file = discord.File(fp=file_stream, filename="response_context.txt")

        view = ReportContainerView(reporter=reporter)
        view.build_layout(
            reporter=reporter,
            channel_context=interaction.channel.mention if interaction.guild else 'DMs',
            reason=self.reason.value,
            filename="response_context.txt"
        )

        await report_channel.send(view=view, file=discord_file)


class ChatResponseView(PrivateLayoutView):
    def __init__(
        self,
        cog,
        identifier,
        message_id: int | None,
        cache,
        user: discord.User | discord.Member,
        initial_time_str: str = "0.0s",
        view_state: str = "main",
        timeout: float = 3600.0,
        is_final: bool = True,
        text: str = "",
        loading_text: str = "Just a sec..."
    ):
        super().__init__(user=user, timeout=timeout)
        self.cog = cog
        self.identifier = identifier
        self.message_id = message_id
        self.cache = cache
        self.view_state = view_state
        self.initial_time_str = initial_time_str
        self.is_final = is_final
        self.text = text
        self.loading_text = loading_text

        self._build_items()

    def _build_items(self):
        self.clear_items()
        container = discord.ui.Container()
        if not self.is_final:
            container.add_item(discord.ui.TextDisplay(f"## {config.TWILIGHT_LOADING} {self.loading_text}"))
            if self.text:
                text = self.text if len(
                    self.text) <= 3900 else f"{self.text[:3800]}... (Discord character limit reached, try asking Twilight to write a shorter response)"
                container.add_item(discord.ui.TextDisplay(f"{text} {config.LOADING_DOT}"))
        else:
            text = self.text if len(self.text) <= 3900 else f"{self.text[:3914]}... (Discord character limit reached, try asking Twilight to write a shorter response)"
            container.add_item(discord.ui.TextDisplay(text))
            if self.view_state == "main":
                btn_time = discord.ui.Button(label=f" {self.initial_time_str} ", style=discord.ButtonStyle.secondary, disabled=True, row=0)
                btn_retry = discord.ui.Button(style=discord.ButtonStyle.secondary, emoji=discord.PartialEmoji.from_str(config.RETRY_EMOJI), row=0)
                btn_retry.callback = self.retry_callback

                btn_overflow = discord.ui.Button(emoji=discord.PartialEmoji.from_str(config.THREE_DOT_EMOJI), style=discord.ButtonStyle.secondary, row=0)
                btn_overflow.callback = self.overflow_callback

                row = discord.ui.ActionRow()
                row.add_item(btn_time)
                row.add_item(btn_retry)
                row.add_item(btn_overflow)
                container.add_item(row)

            elif self.view_state == "overflow":
                metadata = self.cache.get(self.message_id) if self.message_id else None
                ctx_label = f"Context: {metadata.context_percent}" if metadata else "Context: --%"
                tok_label = f"Tokens: {metadata.token_format}" if metadata else "Tokens: --/--"
                has_thinking = bool(metadata and metadata.thinking_process)

                btn_back = discord.ui.Button(label="Back", emoji=discord.PartialEmoji.from_str(config.BACK_EMOJI), style=discord.ButtonStyle.secondary, row=0)
                btn_back.callback = self.back_callback

                btn_thinking = discord.ui.Button(label="Show Thinking Process", style=discord.ButtonStyle.secondary, row=0, disabled=not has_thinking)
                btn_thinking.callback = self.thinking_callback

                btn_context = discord.ui.Button(label=ctx_label, style=discord.ButtonStyle.secondary, disabled=True, row=1)
                btn_tokens = discord.ui.Button(label=tok_label, style=discord.ButtonStyle.secondary, disabled=True, row=1)

                row = discord.ui.ActionRow()
                row.add_item(btn_back)
                row.add_item(btn_thinking)
                row.add_item(btn_context)
                row.add_item(btn_tokens)
                container.add_item(row)

            elif self.view_state == "expired":
                pass

        self.add_item(container)

    async def retry_callback(self, interaction: discord.Interaction):
        active_id = self.cog.ai_service._active_responses.get(self.identifier)
        metadata = self.cache.get(interaction.message.id)
        is_latest = (interaction.message.id == active_id)
        has_expired = (time.time() - metadata.timestamp > 300) if metadata else True

        if not is_latest or has_expired:
            await interaction.response.send_message("This response is no longer active or has expired.", ephemeral=True)
            return

        await interaction.response.edit_message(view=self)

        if not interaction.message.reference:
            await interaction.followup.send("Cannot locate original prompt reference.", ephemeral=True)
            return

        try:
            user_msg = await interaction.channel.fetch_message(interaction.message.reference.message_id)
        except Exception:
            await interaction.followup.send("Could not retrieve original prompt.", ephemeral=True)
            return

        await self.cog.ai_service.handle_incoming_message(user_msg, retry_message=interaction.message)

    async def overflow_callback(self, interaction: discord.Interaction):
        metadata = self.cache.get(interaction.message.id)
        time_str = metadata.response_time_str if metadata else self.initial_time_str
        text_content = metadata.response_text if metadata else ""
        new_view = await self.cog.format_response(
            user=interaction.user,
            text=text_content,
            is_final=True,
            identifier=self.identifier,
            message_id=interaction.message.id,
            initial_time_str=time_str,
            view_state="overflow"
        )
        await interaction.response.edit_message(view=new_view)

    async def back_callback(self, interaction: discord.Interaction):
        metadata = self.cache.get(interaction.message.id)
        time_str = metadata.response_time_str if metadata else self.initial_time_str
        text_content = metadata.response_text if metadata else ""
        new_view = await self.cog.format_response(
            user=interaction.user,
            text=text_content,
            is_final=True,
            identifier=self.identifier,
            message_id=interaction.message.id,
            initial_time_str=time_str,
            view_state="main"
        )
        await interaction.response.edit_message(view=new_view)

    async def thinking_callback(self, interaction: discord.Interaction):
        metadata = self.cache.get(interaction.message.id)
        if metadata and metadata.thinking_process:
            thinking_text = metadata.thinking_process
            if len(thinking_text) > 1990:
                file_stream = io.BytesIO(thinking_text.encode('utf-8'))
                discord_file = discord.File(fp=file_stream, filename="thinking_process.txt")
                await interaction.response.send_message(
                    "**Twilight's Thinking Process:** (Attached as file due to length)",
                    file=discord_file,
                    ephemeral=True
                )
            else:
                await interaction.response.send_message(
                    f"**Twilight's Thinking Process:**\n\n{thinking_text}",
                    ephemeral=True
                )
        else:
            await interaction.response.send_message("No thinking process recorded.", ephemeral=True)
