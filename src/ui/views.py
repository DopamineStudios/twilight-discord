import io
import time
from datetime import datetime, timezone

import discord
from beacon import PrivateLayoutView

import config


class ReportReasonModal(discord.ui.Modal, title="Report Response"):
    reason = discord.ui.TextInput(
        label="Reason for report",
        style=discord.TextStyle.long,
        placeholder="Please describe why you are reporting this generation...",
        required=True,
        max_length=1000
    )

    def __init__(self, message_to_report: discord.Message):
        super().__init__()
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
        original_content = self.message_to_report.content or "*(No text content)*"

        embed = discord.Embed(
            title="Response Report Received",
            colour=discord.Colour.red(),
            timestamp=datetime.now(timezone.utc)
        )
        embed.add_field(name="Reported By", value=f"{reporter.mention} ({reporter.id})", inline=True)
        embed.add_field(name="Channel Context", value=f"{interaction.channel.mention if interaction.guild else 'DMs'}", inline=True)
        embed.add_field(name="Reason Provided", value=self.reason.value, inline=False)

        if len(original_content) > 1000:
            original_content = original_content[:1000] + "...\n*(Truncated)*"

        embed.add_field(name="Original Response Text Fragment", value=f"```text\n{original_content}\n```", inline=False)
        embed.add_field(name="Jump to Message", value=f"[Click Here]({self.message_to_report.jump_url})", inline=False)

        await report_channel.send(embed=embed)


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
                btn_retry = discord.ui.Button(label="Retry", style=discord.ButtonStyle.secondary, emoji=discord.PartialEmoji.from_str(config.RETRY_EMOJI), row=0)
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

                btn_report = discord.ui.Button(label="Report Response", style=discord.ButtonStyle.danger, emoji=discord.PartialEmoji.from_str(config.REPORT_EMOJI), row=1)
                btn_report.callback = self.report_callback

                btn_thinking = discord.ui.Button(label="Show Thinking Process", style=discord.ButtonStyle.secondary, row=1, disabled=not has_thinking)
                btn_thinking.callback = self.thinking_callback

                btn_context = discord.ui.Button(label=ctx_label, style=discord.ButtonStyle.secondary, disabled=True, row=2)
                btn_tokens = discord.ui.Button(label=tok_label, style=discord.ButtonStyle.secondary, disabled=True, row=2)

                row = discord.ui.ActionRow()
                row.add_item(btn_back)
                row.add_item(btn_report)
                row.add_item(btn_thinking)
                row.add_item(btn_context)
                row.add_item(btn_tokens)
                container.add_item(row)

            elif self.view_state == "expired":
                btn_report = discord.ui.Button(label="Report Response", style=discord.ButtonStyle.secondary, emoji=discord.PartialEmoji.from_str(config.REPORT_EMOJI), row=0)
                btn_report.callback = self.report_callback
                row = discord.ui.ActionRow()
                row.add_item(btn_report)
                container.add_item(row)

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

    async def report_callback(self, interaction: discord.Interaction):
        modal = ReportReasonModal(message_to_report=interaction.message)
        await interaction.response.send_modal(modal)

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
