import time
import re
import random
import asyncio
import functools
import discord
import google.genai as genai
from google.genai.types import GenerationConfig
from google.genai import types
from datetime import datetime, timezone
from languages.english.statuses import StatusEngine, THINKING_STEP_CONVERSIONS
import config

MD_SEPARATOR = "𝄖𝄖𝄖𝄖𝄖𝄖𝄖𝄖𝄖𝄖𝄖𝄖𝄖𝄖𝄖𝄖𝄖𝄖"
THINKING_REGEX = re.compile(r"<think>(.*?)</think>", re.DOTALL)
MD_SEP_REGEX = re.compile(r"^[ \t]*(?:\*{3,}|-{3,}|_{3,})[ \t]*\r?\n?$")
LEADING_CLEAN_REGEX = re.compile(r'^[\*\-\s\d\.]+')
STRIP_MARKDOWN_REGEX = re.compile(r'[\*\#\_\[\]]')
PAREN_HEADER_REGEX = re.compile(r'\(([^)]+)\)')
HEADER_COLON_REGEX = re.compile(r'^([^:]+):')

MENTION_PATTERNS = {
    re.compile(r'<@!?(\d+)>'): "user",
    re.compile(r'<#(\d+)>'): "channel",
    re.compile(r'<@&(\d+)>'): "role"
}

@functools.lru_cache(maxsize=1024)
def get_keyword_regex(keyword: str):
    return re.compile(r'(?<!\w)' + re.escape(keyword) + r'(?!\w)')

class AIService:
    _THINKING_STEP_RULES = THINKING_STEP_CONVERSIONS

    def __init__(self, bot, cache_service, media_service):
        self.bot = bot
        self.cache_service = cache_service
        self.media_service = media_service
        
        self.client = genai.Client(api_key=config.GEMINI_API_KEY) if config.GEMINI_API_KEY else None
        
        self.message_history = {}
        self.last_activity = {}
        self.cooldowns = {}
        self.chat_locks = {}
        self._active_responses = {}
        self.system_prompt = config.SYSTEM_PROMPT

    def _get_lock(self, identifier):
        if identifier not in self.chat_locks:
            self.chat_locks[identifier] = asyncio.Lock()
        return self.chat_locks[identifier]

    def _manage_history(self, identifier):
        current_time = time.time()
        if identifier in self.last_activity and (current_time - self.last_activity[identifier] > 3600):
            self.message_history[identifier] = []
        self.last_activity[identifier] = current_time
        if identifier not in self.message_history:
            self.message_history[identifier] = []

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

    def _extract_thinking_content(self, text: str) -> tuple[str, str]:
        thinking_match = THINKING_REGEX.search(text)
        if thinking_match:
            thinking_process = thinking_match.group(1).strip()
            clean_text = THINKING_REGEX.sub("", text).strip()
            return clean_text, thinking_process
        return text, ""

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
                    return f"Analysing {content}..."
                words = header.split()
                if 1 <= len(words) <= 5 and words[0].lower() not in ('http', 'https'):
                    header = " ".join(word.capitalize() for word in words)
                    return f"Processing {header}..."
        return "Thinking..."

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
                    user_mention_type = "You, i.e. Twilight" if user == self.bot.user else "A Discord Bot" if user.bot else "A Normal Non-Bot Discord User"
                    replacement = f"@{user.display_name} ({user_mention_type})" if user else text[start:end]
                elif m_type == "channel":
                    channel = guild.get_channel(int(m_id)) or await guild.fetch_channel(int(m_id))
                    replacement = f"#{channel.name}" if channel else text[start:end]
                elif m_type == "role":
                    role = guild.get_role(int(m_id)) or await guild.fetch_role(int(m_id))
                    replacement = f"@{role.name}" if role else text[start:end]
            except Exception:
                replacement = text[start:end]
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

    async def _calculate_token_metrics(self, prompt_text: str, history_list: list, response_text: str) -> tuple[str, str]:
        try:
            combined_payload = prompt_text + response_text + "".join([str(msg) for msg in history_list])
            token_count_resp = self.client.models.count_tokens(
                model=config.MAIN_MODEL,
                contents=combined_payload
            )
            total_tokens = token_count_resp.total_tokens
        except Exception:
            total_tokens = len(prompt_text + response_text) // 4

        max_context = config.MAX_CONTEXT_TOKENS
        token_format = f"{total_tokens}/{max_context // 1000}k"
        calculated_percentage = (total_tokens / max_context) * 100
        context_percent = f"{min(100, calculated_percentage):.1f}%"
        return token_format, context_percent

    async def _compact_multimodal_history(self, identifier: int, keep_recent_turns: int = 3):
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
                desc_resp = await self.client.aio.models.generate_content(
                    model=config.IMAGE_DESCRIBER_MODEL,
                    contents=file_parts + [types.Part(text="Describe this attachment in one concise sentence.")]
                )
                summary_text = f"\n*[History Context: Attachment contained: {desc_resp.text.strip()}]*"
            except Exception:
                summary_text = "\n*[History Context: Attachment processed]*"
            text_parts = [part.text for part in content.parts if hasattr(part, 'text') and part.text]
            combined_text = "\n".join(text_parts) + summary_text
            history[idx] = types.Content(role="user", parts=[types.Part(text=combined_text)])

    async def _trim_to_tokens(self, identifier, active_model_name, gen_config, max_tokens: int):
        if identifier not in self.message_history or not self.message_history[identifier]:
            return
        while True:
            try:
                current_context = self._prepare_search_context(self.message_history[identifier])
                if hasattr(gen_config, 'system_instruction') and gen_config.system_instruction:
                    system_content = types.Content(role="system", parts=[types.Part(text=gen_config.system_instruction)])
                    current_context = [system_content] + current_context
                token_count_resp = self.client.models.count_tokens(model=active_model_name, contents=current_context)
                if token_count_resp.total_tokens <= max_tokens:
                    break
            except Exception:
                if len(self.message_history[identifier]) <= 2:
                    break
            if len(self.message_history[identifier]) >= 2:
                self.message_history[identifier].pop(0)
                self.message_history[identifier].pop(0)
            else:
                break

    async def _personality_worker(self, message: discord.Message, stop_event: asyncio.Event, mode: int = 0):
        engine = StatusEngine()
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=5.0)
            return
        except asyncio.TimeoutError:
            pass
        while not stop_event.is_set():
            if stop_event.is_set():
                break
            picked_response = engine.get_next_unused_status(mode=mode)
            try:
                await message.edit(content=f"## {config.TWILIGHT_LOADING} {picked_response}")
            except discord.NotFound:
                break
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=5.0)
                break
            except asyncio.TimeoutError:
                continue

    async def handle_incoming_message(self, message: discord.Message, retry_message = None):
        if not self.client:
            return

        is_dm = message.guild is None
        is_mentioned = self.bot.user in message.mentions
        if not is_dm and not is_mentioned:
            return

        now_utc = datetime.now(timezone.utc)
        message_timestamp = now_utc.strftime("%H:%M on %d %B %Y")
        identifier = message.channel.id if is_dm else message.guild.id
        prompt = await self._replace_mentions(message.content, message.guild)

        channel_name = self.bot.get_channel(message.channel.id) or await self.bot.fetch_channel(message.channel.id)
        author_display_name = message.author.display_name
        if message.guild and not isinstance(message.author, discord.Member):
            try:
                member = message.guild.get_member(message.author.id) or await message.guild.fetch_member(message.author.id)
                if member:
                    author_display_name = member.display_name
            except Exception:
                pass

        prompt = f"USER's PROMPT (User: {author_display_name}, sent at {message_timestamp} in channel {channel_name}): {prompt.strip()}\nEND OF USER PROMPT"

        if message.reference and message.reference.resolved:
            ref_msg = message.reference.resolved
            quoted_content = await self._replace_mentions(ref_msg.content, message.guild)
            ref_time = ref_msg.created_at.astimezone(timezone.utc).strftime("%H:%M on %d %B %Y")
            prompt = f"CONTEXT (Replying to message from {ref_msg.author.display_name} at {ref_time}):\n--- QUOTE ---\n{quoted_content}\n--- END ---\n\n{prompt}"

        if not prompt and not message.attachments:
            return

        if retry_message:
            queue_msg = retry_message
            await queue_msg.edit(content=f"## {config.TWILIGHT_LOADING} Just a sec...\n\n", view=None, embed=None)
        else:
            queue_msg = await message.reply(f"## {config.TWILIGHT_LOADING} Just a sec...\n\n", mention_author=False)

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
            self._manage_history(identifier)

            uploaded_files = await self.media_service.handle_attachments(message.attachments, self.client)
            remote_files = await self.media_service.handle_remote_links(message, self.client)
            all_media = uploaded_files + remote_files

            new_user_parts = [types.Part.from_uri(file_uri=feat.uri, mime_type=feat.mime_type) for feat in all_media]
            clean_prompt = re.sub(r'(https?://\S+)', '', prompt).strip()
            new_user_parts.append(types.Part(text=clean_prompt))
            new_user_message = types.Content(role="user", parts=new_user_parts)

            if message.attachments:
                stop_event.set()
                try:
                    await worker_task
                except Exception:
                    pass
                await queue_msg.edit(content=f"## {config.TWILIGHT_LOADING} Analysing...")
                stop_event = asyncio.Event()
                worker_task = asyncio.create_task(self._personality_worker(queue_msg, stop_event, mode=3))

            config_kwargs = {"thinking_config": types.ThinkingConfig(thinking_level="minimal")}
            formatted_time = now_utc.strftime("%d %B %Y, %H:%M UTC")
            time_prompt = f"It is currently {formatted_time}."
            linethree = f"\n3. We are in Discord server {message.guild.name}, {message.guild.member_count} members." if message.guild else "3. We are in DMs."
            config_kwargs["system_instruction"] = (
                self.system_prompt
                + f"\n\nSystem Info:\n1. {time_prompt}\n2. Model: **Google Gemma 4 26B**.{linethree}"
            )
            gen_config = types.GenerateContentConfig(**config_kwargs)
            current_context = self._prepare_search_context(self.message_history[identifier] + [new_user_message])

            full_content = ""
            full_thinking = ""
            response = await self.client.aio.models.generate_content_stream(
                model=config.MAIN_MODEL,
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
                                await queue_msg.edit(content=f"## {config.TWILIGHT_LOADING} {current_step}")
                            except Exception:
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
                        cog = self.bot.get_cog("AICog")
                        if cog and hasattr(cog, "format_response"):
                            view = await cog.format_response(message.author, full_content, is_final=False)
                            try:
                                await queue_msg.edit(view=view)
                            except Exception:
                                pass
                        last_update = current_time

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
                cog = self.bot.get_cog("AICog")
                if cog and hasattr(cog, "format_response"):
                    view = await cog.format_response(
                        user=message.author,
                        text=clean_display_text,
                        is_final=True,
                        identifier=identifier,
                        message_id=queue_msg.id,
                        initial_time_str=response_time_str,
                        view_state="main"
                    )
                    await queue_msg.edit(content=None, view=view)

                self.cache_service.set(
                    message_id=queue_msg.id,
                    response_time=response_time_str,
                    model="Google Gemma 4 26B",
                    context=context_percent,
                    tokens=token_format,
                    channel_id=message.channel.id,
                    thinking_process=extracted_thinking,
                    response_text=clean_display_text
                )

            if retry_message and len(self.message_history[identifier]) >= 2:
                self.message_history[identifier].pop()
                self.message_history[identifier].pop()

            self.message_history[identifier].append(new_user_message)
            self.message_history[identifier].append(
                types.Content(role="model", parts=[types.Part(text=self._replace_markdown_separators(full_content))])
            )

            await self._compact_multimodal_history(identifier, keep_recent_turns=3)
            await self._trim_to_tokens(identifier, config.MAIN_MODEL, gen_config, max_tokens=config.MAX_CONTEXT_TOKENS)

            generation_time = time.time() - start_generation_time
            self.cooldowns[identifier] = (time.time(), (generation_time * 0.3) + 10.5)

        except Exception as e:
            try:
                await queue_msg.edit(content=f"Error processing AI request: ```{e}```")
            except Exception:
                pass
        finally:
            chat_lock.release()
            stop_event.set()
