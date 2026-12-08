import discord
from discord.ext import commands, tasks
from discord import app_commands
import asyncio
import time
import json
import re
import os
import tempfile
import aiohttp
import google.genai as genai
from google.genai.types import HarmCategory, HarmBlockThreshold, GenerationConfig
from google.genai import types
from config import system_prompt, gemini_api_key
import random # used by _trim_to_tokens()
import asyncio
from beacon import preconditions, PrivateLayoutView
from datetime import datetime, timezone
import mimetypes
from dataclasses import dataclass
import io
import functools

# Import our English status msgs
from languages.english.statuses import StatusEngine, THINKING_STEP_CONVERSIONS

#NB: module still contains English hardcoded strings

client = genai.Client(api_key=gemini_api_key)

# PRODUCTION EMOJIS
# reportemoji = "<:ReportEmoji:1515283638164521031>"
# threedotemoji = "<:ThreedotEmoji:1515283624088436767>"
# retryemoji = "<:RetryEmoji:1515283585123483688>"
# backemoji = "<:BackEmoji:1515286702787395724>"
# twilightloading = "<a:twilight_loading_icon:1506347831605198981>"
# loadingdot = "<a:twilight_loading_dot:1506348237722878085>"

# TEST BENCH EMOJIS
reportemoji = "<:ReportEmoji:1516126283778756701>"
threedotemoji = "<:ThreedotEmoji:1516126288182644940>"
retryemoji = "<:RetryEmoji:1516126285775245352>"
backemoji = "<:BackEmoji:1515286702787395724>"
twilightloading = "<a:twilight_loading_icon:1516126476280398014>"
loadingdot = "<a:loadingdot:1516126281719218297>"""

REPORT_CHANNEL=1516324617910878309

MAIN_MODEL = "models/gemma-4-26b-a4b-it"
IMAGE_DESCRIBER_MODEL = "models/gemma-4-31b-it"
MD_SEPARATOR = "𝄖𝄖𝄖𝄖𝄖𝄖𝄖𝄖𝄖𝄖𝄖𝄖𝄖𝄖𝄖𝄖𝄖𝄖"

# PRE-COMPILING REGEX PATTERNS
MEDIA_REGEX = re.compile(r'(https?://\S+)', re.IGNORECASE)
IMAGE_MEDIA_PATTERNS = [
    r"giphy\.com",
    r"tenor\.com",
    r"imgur\.com",
    r"pinimg\.com",
    r"media\.giphy\.com",
    r"i\.giphy\.com"
]
THINKING_REGEX = re.compile(r"<think>(.*?)</think>", re.DOTALL)

LATEX_FRAC_REGEX = re.compile(r'\\frac\{([^{}]+)\}\{([^{}]+)\}')
LATEX_FONT_REGEX = re.compile(r'\\(?:mathbf|mathrm|text|boldsymbol|mathit|cal|mathbb|mathscr)\{([^{}]+)\}')
LATEX_COMMAND_BRACES_REGEX = re.compile(r'\\[a-zA-Z]+\{([^{}]*)\}')
LATEX_COMMAND_REGEX = re.compile(r'\\[a-zA-Z]+')
SPACED_EQUALS_REGEX = re.compile(r'\s*=\s*')
SPACED_PLUS_REGEX = re.compile(r'\s*\+\s*')
SPACED_APPROX_REGEX = re.compile(r'\s*≈\s*')
SUPERSCRIPT_REGEX = re.compile(r'\^(?:\{([^}]+)\}|\(([^)]+)\)|([0-9Tnxyeij+\-θαβγ()=]))')

CODE_BLOCK_REGEX = re.compile(r'```[\s\S]*?```')
DISPLAY_MATH_REGEX = re.compile(r'\$\$([\s\S]*?)\$\$')
INLINE_MATH_REGEX = re.compile(r'\$(.*?)\$')
LATEX_LEFT_RIGHT_REGEX = re.compile(r'\\(left|right)[()\[\]|.\\]')
LATEX_ALIGN_ALIGN_REGEX = re.compile(r'\{[crl\s|]+\}')
MATRIX_ENV_REGEX = re.compile(r'\\begin\{([a-zA-Z]*?)\}([\s\S]*?)\\end\{\1\}')

MD_SEP_REGEX = re.compile(r"^[ \t]*(?:\*{3,}|-{3,}|_{3,})[ \t]*\r?\n?$")

PAREN_HEADER_REGEX = re.compile(r'\(([^)]+)\)')
STRIP_MARKDOWN_REGEX = re.compile(r'[\*\#\_\[\]]')
LEADING_CLEAN_REGEX = re.compile(r'^[\*\-\s\d\.]+')
MENTION_PATTERNS = {
    re.compile(r'<@!?(\d+)>'): "user",
    re.compile(r'<#(\d+)>'): "channel",
    re.compile(r'<@&(\d+)>'): "role"
}
IMAGE_MEDIA_RE_PATTERNS = [re.compile(p, re.IGNORECASE) for p in IMAGE_MEDIA_PATTERNS]
HEADER_COLON_REGEX = re.compile(r'^([^:]+):')

@functools.lru_cache(maxsize=1024)
def get_keyword_regex(keyword: str):
    return re.compile(r'(?<!\w)' + re.escape(keyword) + r'(?!\w)')

@dataclass
class ResponseMetadata:
    response_time_str: str
    model_name: str
    context_percent: str
    token_format: str
    timestamp: float
    channel_id: int  # Added to track where the message lives
    thinking_process: str = ""
    response_text: str = ""


class ResponseCache:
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
        # Create a background task that actively wakes up after 1 hour
        asyncio.create_task(self._track_expiry(message_id))

    def get(self, message_id: int) -> ResponseMetadata | None:
        # Check v.timestamp manually in case a task hasn't finished execution yet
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
                if cog:
                    view = await cog.format_response(
                        user=message.author,
                        text=metadata.response_text,
                        is_final=True,
                        identifier=metadata.channel_id,
                        message_id=message_id,
                        initial_time_str=metadata.response_time_str,
                        view_state="expired"
                    )
                    await message.edit(view=view)
                else:
                    await message.edit(view=PrivateLayoutView(user=message.author))
        except discord.NotFound:
            pass
        except discord.Forbidden:
            print(f"Lacking permissions to update expired view for message {message_id}")
        except Exception as e:
            print(f"Error updating expired view for message {message_id}: {e}")
        finally:
            self.delete(message_id)


class ReportReasonModal(discord.ui.Modal, title="Report Response"):
    reason = discord.ui.TextInput(
        label="Reason for report",
        style=discord.TextStyle.long,
        placeholder="Please describe why you are reporting this generation (e.g., incorrect formatting, harmful content, hallucination)...",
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

        report_channel = interaction.client.get_channel(REPORT_CHANNEL) or await interaction.client.fetch_channel(REPORT_CHANNEL)
        if not report_channel:
            print(f"Could not retrieve report channel.")
            return

        reporter = interaction.user
        original_content = self.message_to_report.content or "*(No text content - possibly embed-only)*"

        embed = discord.Embed(
            title="Response Report Received",
            colour=discord.Colour.red(),
            timestamp=datetime.now(timezone.utc)
        )
        embed.add_field(name="Reported By", value=f"{reporter.mention} ({reporter.id})", inline=True)
        embed.add_field(name="Channel Context", value=f"{interaction.channel.mention if interaction.guild else 'DMs'}",
                        inline=True)
        embed.add_field(name="Reason Provided", value=self.reason.value, inline=False)

        if len(original_content) > 1000:
            original_content = original_content[:1000] + "...\n*(Truncated due to length)*"

        embed.add_field(name="Original Response Text Fragment", value=f"```text\n{original_content}\n```", inline=False)
        embed.add_field(name="Jump to Message",
                        value=f"[Click Here to View Message]({self.message_to_report.jump_url})", inline=False)

        if self.message_to_report.embeds:
            embed_descs = []
            for idx, emb in enumerate(self.message_to_report.embeds):
                if emb.description:
                    desc_frag = emb.description[:300] + "..." if len(emb.description) > 300 else emb.description
                    embed_descs.append(f"Embed {idx + 1}: {desc_frag}")
            if embed_descs:
                embed.add_field(name="Contained Embed Summaries", value="\n".join(embed_descs), inline=False)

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
        text: str = ""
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

        self._build_items()

    def _build_items(self):
        self.clear_items()
        container = discord.ui.Container()
        if not self.is_final:
            container.add_item(discord.ui.TextDisplay(f"## {twilightloading} Just a sec..."))
            container.add_item(discord.ui.TextDisplay(f"{self.text} {loadingdot}"))
        else:
            container.add_item(discord.ui.TextDisplay(self.text))
            if self.view_state == "main":
                btn_time = discord.ui.Button(label=f" {self.initial_time_str} ", style=discord.ButtonStyle.secondary, disabled=True, row=0)
                btn_retry = discord.ui.Button(label="Retry", style=discord.ButtonStyle.secondary, emoji=discord.PartialEmoji.from_str(retryemoji), row=0)
                btn_retry.callback = self.retry_callback

                btn_overflow = discord.ui.Button(emoji=discord.PartialEmoji.from_str(threedotemoji), style=discord.ButtonStyle.secondary, row=0)
                btn_overflow.callback = self.overflow_callback

                row = discord.ui.ActionRow()
                row.add_item(btn_time)
                row.add_item(btn_retry)
                row.add_item(btn_overflow)
                container.add_item(row)

                if self.message_id:
                    self._check_retry_status(btn_retry)

            elif self.view_state == "overflow":
                metadata = self.cache.get(self.message_id) if self.message_id else None
                ctx_label = f"Context: {metadata.context_percent}" if metadata else "Context: --%"
                tok_label = f"Tokens: {metadata.token_format}" if metadata else "Tokens: --/--"
                has_thinking = bool(metadata and metadata.thinking_process)

                btn_back = discord.ui.Button(label="Back", emoji=discord.PartialEmoji.from_str(backemoji), style=discord.ButtonStyle.secondary, row=0)
                btn_back.callback = self.back_callback

                btn_report = discord.ui.Button(label="Report Response", style=discord.ButtonStyle.danger, emoji=discord.PartialEmoji.from_str(reportemoji), row=1)
                btn_report.callback = self.report_callback

                btn_thinking = discord.ui.Button(label="Show Thinking Process", style=discord.ButtonStyle.secondary, row=1, disabled=not has_thinking)
                btn_thinking.callback = self.thinking_callback

                btn_context = discord.ui.Button(label=ctx_label, style=discord.ButtonStyle.secondary, disabled=True, row=2)
                btn_context.callback = self.context_callback

                btn_tokens = discord.ui.Button(label=tok_label, style=discord.ButtonStyle.secondary, disabled=True, row=2)
                btn_tokens.callback = self.token_callback

                row = discord.ui.ActionRow()
                row.add_item(btn_back)
                row.add_item(btn_report)
                row.add_item(btn_thinking)
                row.add_item(btn_context)
                row.add_item(btn_tokens)
                container.add_item(row)

            elif self.view_state == "expired":
                btn_report = discord.ui.Button(label="Report Response", style=discord.ButtonStyle.secondary, emoji=discord.PartialEmoji.from_str(reportemoji), row=0)
                btn_report.callback = self.report_callback
                row = discord.ui.ActionRow()
                row.add_item(btn_report)
                container.add_item(row)

        self.add_item(container)

    def _check_retry_status(self, button):
        if not self.message_id:
            return
        active_id = self.cog._active_responses.get(self.identifier)
        metadata = self.cache.get(self.message_id)

        is_latest = (self.message_id == active_id)
        has_expired = False
        if metadata:
            has_expired = (time.time() - metadata.timestamp > 300)

        if not is_latest or has_expired:
            button.disabled = True

    async def retry_callback(self, interaction: discord.Interaction):
        active_id = self.cog._active_responses.get(self.identifier)
        metadata = self.cache.get(interaction.message.id)

        is_latest = (interaction.message.id == active_id)
        has_expired = (time.time() - metadata.timestamp > 300) if metadata else True

        if not is_latest or has_expired:
            for child in self.children:
                if child.label == "Retry" or (getattr(child, "emoji", None) and str(child.emoji) == retryemoji):
                    child.disabled = True
            await interaction.response.edit_message(view=self)
            await interaction.followup.send(
                "This response is no longer the active head of the conversation history or has expired.",
                ephemeral=True
            )
            return

        for child in self.children:
            if child.label == "Retry" or (getattr(child, "emoji", None) and str(child.emoji) == retryemoji):
                child.disabled = True
        await interaction.response.edit_message(view=self)

        if not interaction.message.reference:
            await interaction.followup.send("Cannot locate the original prompt reference.", ephemeral=True)
            return

        try:
            user_msg = await interaction.channel.fetch_message(interaction.message.reference.message_id)
        except Exception:
            await interaction.followup.send("Could not retrieve the original prompt from channel history.", ephemeral=True)
            return

        await self.cog.on_message(user_msg, retry_message=interaction.message)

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
                    "**Twilight's Thinking Process:**\n*(The thinking process was too long to display in a Discord message, so it has been attached as a file.)*",
                    file=discord_file,
                    ephemeral=True
                )
            else:
                await interaction.response.send_message(
                    f"**Twilight's Thinking Process:**\n\n{thinking_text}\n",
                    ephemeral=True
                )
        else:
            await interaction.response.send_message(
                "No historical thinking process was recorded for this response.",
                ephemeral=True
            )

    async def context_callback(self, interaction: discord.Interaction):
        pass

    async def token_callback(self, interaction: discord.Interaction):
        pass

class AICog(commands.Cog):
    # Convert AI steps into status update messages
    _THINKING_STEP_RULES = THINKING_STEP_CONVERSIONS

    def __init__(self, bot):
        self.bot = bot
        self.response_cache = ResponseCache(bot=self.bot, ttl_seconds=3600)
        self.message_history = {}
        self.last_activity = {}
        self.cooldowns = {}
        self.google_emoji = "GOOGLE"

        self.chat_locks = {}
        self._active_responses = {}

    async def _personality_worker(self, message: discord.Message, stop_event: asyncio.Event, mode: int = 0):
        # We fire up a fresh engine instance for this specific worker loop run!
        # This keeps the history completely isolated to this message-response.
        engine = StatusEngine()

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=5.0)
            return
        except asyncio.TimeoutError:
            pass
            while not stop_event.is_set():
                if stop_event.is_set():
                    break

                picked_respose = engine.get_next_unused_status(mode=mode)
                try:
                    await message.edit(content=f"## {twilightloading} {picked_respose}")
                except discord.NotFound:
                    break

                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=5.0)
                    break
                except asyncio.TimeoutError:
                    continue
        except Exception as e:
            print(f"Personality worker error: {e}")

    def _get_lock(self, identifier):
        if identifier not in self.chat_locks:
            self.chat_locks[identifier] = asyncio.Lock()
        return self.chat_locks[identifier]

    async def _calculate_token_metrics(self, prompt_text: str, history_list: list, response_text: str) -> tuple[
        str, str]:
        try:
            combined_payload = prompt_text + response_text + "".join([str(msg) for msg in history_list])

            token_count_resp = client.models.count_tokens(
                model=MAIN_MODEL,
                contents=combined_payload
            )
            total_tokens = token_count_resp.total_tokens
        except Exception:
            total_tokens = len(prompt_text + response_text) // 4

        max_context = 64000
        token_format = f"{total_tokens}/{max_context // 1000}k"

        calculated_percentage = (total_tokens / max_context) * 100
        context_percent = f"{min(100, calculated_percentage):.1f}%"

        return token_format, context_percent

    def _extract_thinking_content(self, text: str) -> tuple[str, str]:
        thinking_match = THINKING_REGEX.search(text)
        if thinking_match:
            thinking_process = thinking_match.group(1).strip()
            clean_text = THINKING_REGEX.sub("", text).strip()
            return clean_text, thinking_process
        return text, ""

    def _manage_history(self, identifier):
        current_time = time.time()
        if identifier in self.last_activity and (current_time - self.last_activity[identifier] > 3600):
            self.message_history[identifier] = []

        self.last_activity[identifier] = current_time
        if identifier not in self.message_history:
            self.message_history[identifier] = []

    async def _compact_multimodal_history(self, identifier: int, keep_recent_turns: int = 3):
        """
        Multimodal History Compaction:
        Keeps raw file/vision objects in memory for the most recent N turns (for full visual follow-up quality).
        Converts raw files in older turns into lightweight text summaries to prevent 48-hour URI expirations & context bloat.
        """
        history = self.message_history.get(identifier, [])
        if not history:
            return

        keep_entries_count = keep_recent_turns * 2
        compaction_threshold = max(0, len(history) - keep_entries_count)

        for idx in range(compaction_threshold):
            content = history[idx]
            if content.role != "user":
                continue

            file_parts = [
                part for part in content.parts
                if hasattr(part, 'file_data') or hasattr(part, 'inline_data') or (hasattr(part, 'uri') and part.uri)
            ]

            if not file_parts:
                continue

            try:
                desc_resp = await client.aio.models.generate_content(
                    model=IMAGE_DESCRIBER_MODEL,
                    contents=file_parts + [types.Part(
                        text="Describe this image or file in one concise sentence for conversation history context for an AI.")]
                )
                summary_text = f"\n*[System History Context: Attachment contained: {desc_resp.text.strip()}]*"
            except Exception:
                summary_text = "\n*[System History Context: Attachment processed in past turn]*"

            text_parts = [part.text for part in content.parts if hasattr(part, 'text') and part.text]
            combined_text = "\n".join(text_parts) + summary_text

            history[idx] = types.Content(role="user", parts=[types.Part(text=combined_text)])

    async def _trim_to_tokens(self, identifier, active_model_name, gen_config, max_tokens: int):

        if identifier not in self.message_history or not self.message_history[identifier]:
            return

        while True:
            count = random.randint(1, 1000)
            try:
                current_context = self._prepare_search_context(self.message_history[identifier])

                if hasattr(gen_config, 'system_instruction') and gen_config.system_instruction:
                    system_content = types.Content(
                        role="system",
                        parts=[types.Part(text=gen_config.system_instruction)]
                    )
                    current_context = [system_content] + current_context

                token_count_resp = client.models.count_tokens(
                    model=active_model_name,
                    contents=current_context
                )

                if token_count_resp.total_tokens <= max_tokens:
                    break
            except Exception as e:
                print(f"Token counting error: {e}")
                if len(self.message_history[identifier]) <= 2:
                    break

            if len(self.message_history[identifier]) >= 2:
                self.message_history[identifier].pop(0)
                self.message_history[identifier].pop(0)
            else:
                break

    def _replace_markdown_separators(self, text: str) -> str:
        if not text:
            return text

        lines = text.splitlines(keepends=True)
        new_lines = []
        n = len(lines)

        for i, line in enumerate(lines):
            if MD_SEP_REGEX.match(line):
                prev_empty = (i == 0) or (lines[i - 1].strip() == "")
                next_empty = (i == n - 1) or (lines[i + 1].strip() == "")

                if prev_empty and next_empty:
                    nl = "\r\n" if line.endswith("\r\n") else ("\n" if line.endswith("\n") else "")
                    new_lines.append(MD_SEPARATOR + nl)
                    continue

            new_lines.append(line)

        return "".join(new_lines)

    async def format_response(
        self,
        user: discord.User | discord.Member,
        text: str = "",
        is_final=False,
        identifier=None,
        message_id=None,
        initial_time_str="0.0s",
        view_state="main"
    ):
        text = self._replace_markdown_separators(text)

        if len(text) > 8000:
            text = text[:8000] + "\n\n*(Discord limits reached!)*"

        view = ChatResponseView(
            cog=self,
            identifier=identifier,
            message_id=message_id,
            cache=self.response_cache,
            user=user,
            initial_time_str=initial_time_str,
            view_state=view_state,
            is_final=is_final,
            text=text
        )
        return view

    async def _handle_attachments(self, attachments):
        uploaded_parts = []
        async with aiohttp.ClientSession() as session:
            for att in attachments:
                if att.content_type and not att.content_type.startswith(('video/', 'audio/')):

                    mime_type = att.content_type.split(';')[0]

                    if not mime_type or mime_type == "application/octet-stream":
                        mime_type, _ = mimetypes.guess_type(att.filename)

                    if not mime_type:
                        mime_type = "application/octet-stream"

                    async with session.get(att.url) as resp:
                        if resp.status == 200:
                            data = await resp.read()
                            with tempfile.NamedTemporaryFile(delete=False, suffix=f"_{att.filename}") as temp_file:
                                temp_file.write(data)
                                temp_path = temp_file.name

                            try:
                                gemini_file = client.files.upload(
                                    file=temp_path,
                                    config={'display_name': att.filename, 'mime_type': mime_type}
                                )
                                uploaded_parts.append(gemini_file)
                            finally:
                                if os.path.exists(temp_path):
                                    os.remove(temp_path)
        return uploaded_parts

    async def _handle_remote_links(self, message: discord.Message):
        uploaded_parts = []

        links = MEDIA_REGEX.findall(message.content)

        if not links:
            return uploaded_parts

        async with aiohttp.ClientSession() as session:
            for url in links:
                try:
                    async with session.get(url, timeout=10) as resp:
                        if resp.status == 200:
                            content_type = resp.content_type.lower()


                    is_known_media_provider = any(pattern.search(url) for pattern in IMAGE_MEDIA_RE_PATTERNS)


                    if content_type.startswith(('image/', 'video/')) or is_known_media_provider:
                        data = await resp.read()


                    if not content_type.startswith(('image/', 'video/')):

                        url_path = url.split('?')[0]
                        guessed_mime, = mimetypes.guess_type(url_path)

                        if guessed_mime and guessed_mime.startswith(('image/', 'video/')):
                            mime_type = guessed_mime
                        else:
                            mime_type = "image/gif"
                    else:
                        mime_type = content_type

                    ext = mimetypes.guess_extension(mime_type) or ".bin"

                    with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as temp_file:
                        temp_file.write(data)
                    temp_path = temp_file.name

                    try:
                         gemini_file = client.files.upload(
                             file=temp_path,
                                config={'display_name': url.split('/')[-1], 'mime_type': mime_type})
                         uploaded_parts.append(gemini_file)
                    finally:
                        if os.path.exists(temp_path):
                            os.remove(temp_path)
                except Exception as e:
                    print(f"Failed to process remote link {url}: {e}")

        return uploaded_parts

    async def _replace_mentions(self, text, guild):
        if not guild:
            return text

        matches = []
        for pattern, m_type in MENTION_PATTERNS.items():
            for match in pattern.finditer(text):
                matches.append((match.start(), match.end(), match.group(1), m_type))

        matches.sort()

        new_text = ""
        last_idx = 0

        for start, end, m_id, m_type in matches:
            new_text += text[last_idx:start]

            replacement = ""
            try:
                if m_type == "user":
                    user = guild.get_member(int(m_id)) or await guild.fetch_member(int(m_id))
                    user_mention_type = "You, i.e. Twilight" if user == self.bot.user else "A Discord Bot" if user.bot else "A Normal Non-Bot Discord User/Member"
                    replacement = f"@{user.display_name} (System detects that the user has written a Discord mention here, the thing being mentioned is a Discord user. The type of the user is: {user_mention_type})" if user else text[start:end]

                elif m_type == "channel":
                    channel = guild.get_channel(int(m_id)) or await guild.fetch_channel(int(m_id))
                    replacement = f"#{channel.name} (System detects that the user has written a Discord mention here, the thing being mentioned is a Discord channel.)" if channel else text[start:end]

                elif m_type == "role":
                    role = guild.get_role(int(m_id)) or await guild.fetch_role(int(m_id))
                    replacement = f"@{role.name} (System detects that the user has written a Discord mention here, the thing being mentioned is a Discord role.)" if role else text[start:end]
            except Exception as e:
                replacement = text[start:end]
                await guild.owner.send(f"Error in replacing mentions: {e}")

            new_text += replacement
            last_idx = end

        new_text += text[last_idx:]
        return new_text

    def _prepare_search_context(self, history):
        sanitized_history = []
        for content in history:
            clean_parts = []
            for part in content.parts:
                if hasattr(part, 'text') and part.text:
                    clean_parts.append(types.Part(text=part.text))
                elif hasattr(part, 'file_data') or hasattr(part, 'inline_data') or (hasattr(part, 'uri') and part.uri):
                    clean_parts.append(part)

            if clean_parts:
                sanitized_history.append(types.Content(role=content.role, parts=clean_parts))
        return sanitized_history

    def _matches_thinking_keyword(self, line_lower: str, keyword: str) -> bool:
        keyword = keyword.strip()
        if not keyword:
            return False
        if ' ' in keyword:
            return keyword in line_lower

        return get_keyword_regex(keyword).search(line_lower) is not None

    def _derive_thinking_step(self, thinking_text: str) -> str:
        lines = [line.strip() for line in thinking_text.split('\n') if line.strip()]
        if not lines:
            return "Thinking..."

        for line in reversed(lines):
            line_lower = line.lower()
            clean_line = LEADING_CLEAN_REGEX.sub('', line).strip()

            for keywords, step in self._THINKING_STEP_RULES:
                if any(self._matches_thinking_keyword(line_lower, k) for k in keywords):
                    return step

            match_colon = HEADER_COLON_REGEX.match(clean_line)
            if match_colon:
                header = match_colon.group(1)
                header = STRIP_MARKDOWN_REGEX.sub('', header).strip()

                match_paren = PAREN_HEADER_REGEX.search(header)
                if match_paren:
                    content = match_paren.group(1)
                    content = " ".join(word.capitalize() for word in content.split())

                    content_words = content.split()
                    if content_words and content_words[0].lower().endswith("ing"):
                        return f"{content}..."
                    return f"Analysing {content}..."

                words = header.split()
                if 1 <= len(words) <= 5 and words[0].lower() not in ('http', 'https'):
                    header = " ".join(word.capitalize() for word in words)

                    if words[0].lower().endswith("ing"):
                        return f"{header}..."
                    return f"Processing {header}..."

        return "Thinking..."

    def _extract_thought_text(self, chunk):
        thought_text = ""
        if not chunk.candidates:
            return thought_text
        for candidate in chunk.candidates:
            if not candidate.content or not candidate.content.parts:
                continue
            for part in candidate.content.parts:
                if getattr(part, "thought", None) and part.text:
                    thought_text += part.text
        return thought_text

    @commands.Cog.listener()
    async def on_message(self, message, retry_message = None):
        if message.author.bot:
            return

        is_dm = message.guild is None
        is_mentioned = self.bot.user in message.mentions

        if not is_dm and not is_mentioned:
            return

        now_utc = datetime.now(timezone.utc)
        message_timestamp = now_utc.strftime("%H:%M on %d %B %Y")

        identifier = message.channel.id if is_dm else message.guild.id

        prompt = message.content

        prompt = await self._replace_mentions(prompt, message.guild)
        channel_name = self.bot.get_channel(message.channel.id) or await self.bot.fetch_channel(message.channel.id)
        author_display_name = message.author.display_name
        if message.guild and not isinstance(message.author, discord.Member):
            member = message.guild.get_member(message.author.id) or await message.guild.fetch_member(message.author.id)
            if member:
                author_display_name = member.display_name
        prompt = f"USER's PROMPT (User's name is {author_display_name}, prompt sent at {message_timestamp} in Discord channel {channel_name}): {prompt.strip()}\nEND OF USER PROMPT"

        if message.reference and message.reference.resolved:
            ref_msg = message.reference.resolved
            quoted_content = await self._replace_mentions(ref_msg.content, message.guild)

            ref_time = ref_msg.created_at.astimezone(timezone.utc).strftime("%H:%M on %d %B %Y")

            if ref_msg.author.id == self.bot.user.id:
                prompt = (
                    f"CONTEXT: The user is replying to a previous message from YOUR Discord account, Twilight, sent at {ref_time}:\n"
                    f"--- QUOTED MESSAGE ---\n{quoted_content}\n--- END QUOTE ---\n\n{prompt}")
            else:
                prompt = (
                    f"CONTEXT: The following is a message from {ref_msg.author.display_name} sent at {ref_time} that the user is quoting:\n"
                    f"--- QUOTED MESSAGE ---\n{quoted_content}\n--- END QUOTE ---\n\n{prompt}")

        if not prompt and not message.attachments:
            return

        # Message is for Twilight!, generate response
        if retry_message:
            queue_msg = retry_message
            await queue_msg.edit(content=f"## {twilightloading} Just a sec...\n\n", view=None, embed=None)
        else:
            queue_msg = await message.reply(f"## {twilightloading} Just a sec...\n\n", mention_author=False)
        stop_event = asyncio.Event()
        worker_task = asyncio.create_task(self._personality_worker(queue_msg, stop_event, mode=0))

        current_time = time.time()
        if identifier in self.cooldowns:
            last_time, duration = self.cooldowns[identifier]
            history_len = len(self.message_history.get(identifier, []))
            scaled_duration = duration + (history_len * 0.5) if history_len > 10 else duration
            if current_time < (last_time + scaled_duration):
                remaining = (last_time + scaled_duration) - current_time
                if remaining > 0:
                    await asyncio.sleep(remaining)

        chat_lock = self._get_lock(identifier)
        await chat_lock.acquire()

        try:
            start_generation_time = time.time()
            try:
                self._manage_history(identifier)

                used_search = False
                start_time = time.time()
                uploaded_files = await self._handle_attachments(message.attachments)

                remote_files = await self._handle_remote_links(message)

                all_media = uploaded_files + remote_files

                new_user_parts = []
                for feat in all_media:
                    new_user_parts.append(types.Part.from_uri(file_uri=feat.uri, mime_type=feat.mime_type))

                clean_prompt = MEDIA_REGEX.sub("", prompt).strip()
                new_user_parts.append(types.Part(text=clean_prompt))

                new_user_message = types.Content(role="user", parts=new_user_parts)

                try:
                    if message.attachments:
                        try:
                            stop_event.set()
                            await worker_task
                        except Exception as e:
                            print(e)

                        await queue_msg.edit(content=f"## {twilightloading} Analysing...")
                        stop_event = asyncio.Event()
                        worker_task = asyncio.create_task(self._personality_worker(queue_msg, stop_event, mode=3))

                except Exception as e:
                    print(e)

                config_kwargs = {}


                current_model = "Google Gemma 4 26B"
                level = "minimal"
                config_kwargs["thinking_config"] = types.ThinkingConfig(thinking_level=level)


                now_utc = datetime.now(timezone.utc)

                formatted_time = now_utc.strftime("%d %B %Y, %H:%M UTC")

                time_prompt = f"It is currently {formatted_time}."

                linethree = f"\n3. We are in a Discord server called {message.guild.name}, created at {message.guild.created_at.strftime("%d %B %Y, %H:%M UTC")}, and has {message.guild.member_count} members." if message.guild else "3. We are in the user's DMs."
                config_kwargs["system_instruction"] = (
                        system_prompt
                        + f"\n\nSome Extra Info, provided by the system (the word 'system', across all data and metadata provided to you, refers to the Twilight bot code for AI chat):"
                        +  f"\n1. {time_prompt}"
                        + f"\n2. You are running on the model **{current_model}**."
                        + linethree
                )


                gen_config = types.GenerateContentConfig(**config_kwargs)

                current_context = self._prepare_search_context(self.message_history[identifier] + [new_user_message])

                max_retries = 4
                retry_delay = 5
                response = None

                for attempt in range(max_retries):
                    try:
                        full_content = ""
                        full_thinking = ""
                        citations_list = []
                        response = await client.aio.models.generate_content_stream(
                            model=MAIN_MODEL,
                            contents=current_context,
                            config=gen_config
                        )
                        first_chunk_received = False
                        last_update = time.time()
                        last_thinking_update = time.time()
                        last_thinking_step = ""
                        async for chunk in response:
                            thought_chunk = self._extract_thought_text(chunk)
                            if thought_chunk:
                                full_thinking += thought_chunk

                            if chunk.text:
                                full_content += chunk.text

                            current_time = time.time()

                            if not full_content.strip() and full_thinking.strip():
                                if not stop_event.is_set():
                                    stop_event.set()
                                    try:
                                        await worker_task
                                    except Exception:
                                        pass

                                if current_time - last_thinking_update >= 2:
                                    current_step = self._derive_thinking_step(full_thinking)
                                    if current_step != last_thinking_step:
                                        last_thinking_step = current_step
                                        try:
                                            await queue_msg.edit(content=f"## {self.loading_icon} {current_step}")
                                        except discord.NotFound:
                                            break
                                        except discord.HTTPException:
                                            pass
                                    last_thinking_update = current_time

                            elif full_content.strip():
                                if not first_chunk_received:
                                    first_chunk_received = True
                                    stop_event.set()
                                    try:
                                        await worker_task
                                    except Exception:
                                        pass

                                if current_time - last_update >= 2:
                                    view = await self.format_response(message.author, full_content, is_final=False)
                                    try:
                                        await queue_msg.edit(view=view)
                                    except discord.NotFound:
                                        break
                                    except discord.HTTPException:
                                        pass
                                    last_update = current_time

                        if used_search and citations_list:
                            unique_cites = list(dict.fromkeys(citations_list))
                            full_content += "\n\n> Sources: " + " | ".join(unique_cites)

                        if full_content:
                            response_time_str = f"{time.time() - start_generation_time:.1f}s"

                            extracted_thinking = full_thinking.strip()
                            clean_display_text = full_content
                            if not extracted_thinking:
                                clean_display_text, extracted_thinking = self._extract_thinking_content(full_content)

                            token_format, context_percent = await self._calculate_token_metrics(
                                prompt_text=prompt,
                                history_list=current_context,
                                response_text=clean_display_text
                            )

                            self._active_responses[identifier] = queue_msg.id

                            view = await self.format_response(
                                user=message.author,
                                text=clean_display_text,
                                is_final=True,
                                identifier=identifier,
                                message_id=queue_msg.id,
                                initial_time_str=response_time_str,
                                view_state="main"
                            )

                            try:
                                await queue_msg.edit(content=None, view=view)
                            except Exception as e:
                                await message.channel.send(f"Error: Response was too large to format properly.\n{e}")

                            self.response_cache.set(
                                message_id=queue_msg.id,
                                response_time=response_time_str,
                                model=current_model or "Google Gemma 4 26B",
                                context=context_percent,
                                tokens=token_format,
                                channel_id=message.channel.id,
                                thinking_process=extracted_thinking,
                                response_text=clean_display_text
                            )
                        break

                    except Exception as e:
                        is_server_error = "500" or "503" in str(e) or "internal" in str(e).lower()

                        if is_server_error and attempt < max_retries - 1:
                            self.bot.logger.warning(f"Attempt {attempt + 1} failed with 500/503 error. Retrying in {retry_delay}s...")
                            await asyncio.sleep(retry_delay)
                            retry_delay *= 2
                            continue

                        if "quota" in str(e).lower() or "search" in str(e).lower():
                            gen_config.tools = None
                            response = await client.aio.models.generate_content_stream(
                                model=MAIN_MODEL,
                                contents=current_context,
                                config=gen_config
                            )
                            async for chunk in response:
                                if chunk.text:
                                    full_content += chunk.text
                            break
                        else:
                            await queue_msg.edit(content="I'm having trouble reaching the servers! This is usually a problem on Google's end. Please try again in a few seconds.")
                            return


            except Exception as e:
                await queue_msg.edit(content=f"""Error: Google AI Studio is currently unavailable or encountered a problem. Please try again later.\n```{e}```""")
                return

            if retry_message and len(self.message_history[identifier]) >= 2:
                self.message_history[identifier].pop()
                self.message_history[identifier].pop()

            self.message_history[identifier].append(new_user_message)

            self.message_history[identifier].append(
                types.Content(role="model", parts=[types.Part(text=self._replace_markdown_separators(full_content))])
            )

            await self._compact_multimodal_history(identifier, keep_recent_turns=3)

            await self._trim_to_tokens(identifier, MAIN_MODEL, gen_config, max_tokens=64000)

            generation_time = time.time() - start_time
            self.cooldowns[identifier] = (time.time(), (generation_time * 0.3) + 10.5)

        finally:
            chat_lock.release()
            stop_event.set()

    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message):
        if after.author.bot:
            return


        if before.content == after.content:
            return

        is_dm = after.guild is None
        is_mentioned = self.bot.user in after.mentions

        if not is_dm and not is_mentioned:
            return

        identifier = after.channel.id if is_dm else after.guild.id

        target_response = None

        active_id = self._active_responses.get(identifier)
        if active_id:
            try:
                target_response = await after.channel.fetch_message(active_id)
                if not (target_response.reference and target_response.reference.message_id == after.id):
                    target_response = None
            except discord.NotFound:
                target_response = None
            except Exception as e:
                print(f"Error fetching target response for edit: {e}")
                target_response = None

        if not target_response:
            return

        await self.on_message(after, retry_message=target_response)

    clear = app_commands.Group(name="clear", description="Commands to clear Twilight's history.")
    @clear.command(
        name="server",
        description="Clears Twilight's conversation history for this server."
    )
    @preconditions.permissions_preset("admin")
    async def clear_server(self, interaction: discord.Interaction):
        if not interaction.guild:
            return await interaction.response.send_message("This command is meant to be used in servers!\nTo clear history in DMs, use `/clear dm`.", ephemeral=True)
        identifier = interaction.guild_id

        if identifier in self.message_history:
            self.message_history[identifier] = []
            if identifier in self.last_activity:
                del self.last_activity[identifier]

            await interaction.response.send_message(
                f"✨ **Memory Wiped!**\nI have forgotten everything we discussed in this server.",
                ephemeral=True
            )
        else:
            await interaction.response.send_message(
                "There is no existing conversation history to clear here.",
                ephemeral=True
            )

    @clear.command(
        name="dm",
        description="Clears Twilight's conversation history for this DM."
    )
    async def clear_dm(self, interaction: discord.Interaction):
        if interaction.guild:
            return await interaction.response.send_message("This command is meant to be used in DMs!\nTo clear history in servers, use `/clear server`.", ephemeral=True)
        identifier = interaction.channel_id

        if identifier in self.message_history:
            self.message_history[identifier] = []
            if identifier in self.last_activity:
                del self.last_activity[identifier]

            await interaction.response.send_message(
                f"✨ **Memory Wiped!**\nI have forgotten everything we discussed in this DM.",
                ephemeral=True
            )
        else:
            await interaction.response.send_message(
                "There is no existing conversation history to clear here.",
                ephemeral=True
            )


async def setup(bot):
    await bot.add_cog(AICog(bot))