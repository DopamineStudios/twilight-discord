import asyncio
import functools
import re
import time
from datetime import datetime, timezone

import discord
from openai import AsyncOpenAI

from languages.english.statuses import StatusEngine, THINKING_STEP_CONVERSIONS
from src.twilight_discord.core import config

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

    def __init__(self, bot, cache_service, media_service, latex_service=None):
        self.bot = bot
        self.cache_service = cache_service
        self.media_service = media_service
        self.latex_service = latex_service
        
        self.client = AsyncOpenAI(
            api_key=config.OPENAI_API_KEY,
            base_url=config.OPENAI_BASE_URL
        ) if config.OPENAI_API_KEY else None
        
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

    def _truncate_text(self, text: str, max_len: int = 500) -> str:
        if not text or len(text) <= max_len:
            return text
        indicator = "\n...[truncated]...\n"
        target_len = max_len - len(indicator)
        if target_len <= 0:
            return text[:max_len]
        half = target_len // 2
        return text[:half] + indicator + text[-half:]

    def _extract_embed_texts(self, embeds: list) -> list[str]:
        texts = []
        if not embeds:
            return texts
        for embed in embeds:
            parts = []
            if embed.title:
                parts.append(embed.title)
            if embed.description:
                parts.append(embed.description)
            if embed.author and embed.author.name:
                parts.append(embed.author.name)
            if embed.footer and embed.footer.text:
                parts.append(embed.footer.text)
            for field in embed.fields:
                if field.name:
                    parts.append(field.name)
                if field.value:
                    parts.append(field.value)
            if parts:
                embed_text = " ".join(parts)
                texts.append(self._truncate_text(embed_text, 500))
        return texts

    def _extract_component_texts(self, components) -> list[str]:
        texts = []
        if not components:
            return texts
        for comp in components:
            if isinstance(comp, discord.TextDisplay) and getattr(comp, 'content', None):
                texts.append(self._truncate_text(comp.content, 500))
            elif hasattr(comp, 'children') and comp.children:
                texts.extend(self._extract_component_texts(comp.children))
            elif hasattr(comp, 'accessory') and comp.accessory:
                texts.extend(self._extract_component_texts([comp.accessory]))
        return texts

    async def extract_full_message_context(self, message: discord.Message) -> str:
        msg_parts = []
        content_text = await self._replace_mentions(message.content, message.guild) if message.content else ""
        if content_text:
            msg_parts.append(f"Content:\n{content_text}")

        embed_texts = []
        if message.embeds:
            for embed in message.embeds:
                parts = []
                if embed.title: parts.append(embed.title)
                if embed.description: parts.append(embed.description)
                if embed.author and embed.author.name: parts.append(embed.author.name)
                if embed.footer and embed.footer.text: parts.append(embed.footer.text)
                for field in embed.fields:
                    if field.name: parts.append(field.name)
                    if field.value: parts.append(field.value)
                if parts:
                    embed_texts.append(" ".join(parts))
        if embed_texts:
            msg_parts.append("Embeds:\n" + "\n---\n".join(embed_texts))

        def _extract_comps_untruncated(comps):
            t = []
            if not comps:
                return t
            for comp in comps:
                if isinstance(comp, discord.TextDisplay) and getattr(comp, 'content', None):
                    t.append(comp.content)
                elif hasattr(comp, 'children') and comp.children:
                    t.extend(_extract_comps_untruncated(comp.children))
                elif hasattr(comp, 'accessory') and comp.accessory:
                    t.extend(_extract_comps_untruncated([comp.accessory]))
            return t

        comp_texts = _extract_comps_untruncated(message.components)
        if comp_texts:
            msg_parts.append("Components:\n" + "\n".join(comp_texts))

        if message.reference:
            ref_msg = message.reference.resolved
            if not ref_msg and message.reference.message_id:
                try:
                    ref_msg = await message.channel.fetch_message(message.reference.message_id)
                except Exception:
                    pass
            if ref_msg:
                ref_parts = []
                if ref_msg.content:
                    ref_parts.append(await self._replace_mentions(ref_msg.content, message.guild))
                if ref_msg.embeds:
                    for embed in ref_msg.embeds:
                        parts = []
                        if embed.title: parts.append(embed.title)
                        if embed.description: parts.append(embed.description)
                        if embed.author and embed.author.name: parts.append(embed.author.name)
                        if embed.footer and embed.footer.text: parts.append(embed.footer.text)
                        for field in embed.fields:
                            if field.name: parts.append(field.name)
                            if field.value: parts.append(field.value)
                        if parts:
                            ref_parts.append(" ".join(parts))
                ref_comps = _extract_comps_untruncated(ref_msg.components)
                if ref_comps:
                    ref_parts.extend(ref_comps)
                if ref_parts:
                    msg_parts.append("Quoted Context:\n" + "\n".join(ref_parts))

        return "\n\n".join(msg_parts)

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
                    user_mention_type = "you, i.e. Twilight." if user == self.bot.user else "a Discord Bot" if user.bot else "a Normal Non-Bot Discord User"
                    replacement = f"@{'Twilight' if user == self.bot.user else user.display_name} [User is using the Discord @ mention feature to mention {user_mention_type}]" if user else text[start:end]
                elif m_type == "channel":
                    channel = guild.get_channel(int(m_id)) or await guild.fetch_channel(int(m_id))
                    replacement = f"#{channel.name} [User is using the Discord @ mention feature to mention a Discord channel]" if channel else text[start:end]
                elif m_type == "role":
                    role = guild.get_role(int(m_id)) or await guild.fetch_role(int(m_id))
                    replacement = f"@{role.name} [User is using the Discord @ mention feature to mention a Discord role]" if role else text[start:end]
            except Exception as e:
                if hasattr(self.bot, 'logger') and self.bot.logger:
                    self.bot.logger.error(f"Error replacing mention: {e}", exc_info=True)
                replacement = text[start:end]
            new_text += replacement
            last_idx = end
        new_text += text[last_idx:]
        return new_text

    async def _calculate_token_metrics(self, prompt_text: str, history_list: list, response_text: str) -> tuple[str, str]:
        total_tokens = len(prompt_text + response_text + "".join([str(msg) for msg in history_list])) // 4
        max_context = config.MAX_CONTEXT_TOKENS
        token_format = f"{total_tokens}/{max_context // 1000}k"
        calculated_percentage = (total_tokens / max_context) * 100
        context_percent = f"{min(100, calculated_percentage):.1f}%"
        return token_format, context_percent

    def _estimate_tokens(self, messages: list) -> int:
        total_chars = 0
        for msg in messages:
            content = msg.get("content", "")
            if isinstance(content, str):
                total_chars += len(content)
            elif isinstance(content, list):
                for part in content:
                    if isinstance(part, dict) and "text" in part:
                        total_chars += len(part["text"])
                    elif isinstance(part, str):
                        total_chars += len(part)
        return total_chars // 4

    async def _personality_worker(self, message: discord.Message, stop_event: asyncio.Event, cog, identifier, user, mode: int = 0):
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
                view = await cog.format_response(
                    user=user,
                    text="",
                    is_final=False,
                    identifier=identifier,
                    message_id=message.id,
                    view_state="main",
                    loading_text=picked_response
                )
                await message.edit(view=view, allowed_mentions=discord.AllowedMentions.none())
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

        msg_parts = []
        content_text = await self._replace_mentions(message.content, message.guild) if message.content else ""
        if content_text:
            msg_parts.append(content_text)

        embed_texts = self._extract_embed_texts(message.embeds)
        if embed_texts:
            msg_parts.extend(embed_texts)

        comp_texts = self._extract_component_texts(message.components)
        if comp_texts:
            msg_parts.extend(comp_texts)

        base_prompt = "\n".join(msg_parts).strip()

        channel_name = self.bot.get_channel(message.channel.id) or await self.bot.fetch_channel(message.channel.id)
        author_display_name = message.author.display_name
        if message.guild and not isinstance(message.author, discord.Member):
            try:
                member = message.guild.get_member(message.author.id) or await message.guild.fetch_member(message.author.id)
                if member:
                    author_display_name = member.display_name
            except Exception as e:
                if hasattr(self.bot, 'logger') and self.bot.logger:
                    self.bot.logger.error(f"Error fetching member {message.author.id}: {e}", exc_info=True)
                pass

        author_label = 'YOU' if message.author == self.bot.user else author_display_name
        prompt = f"USER's PROMPT (User with the name: {author_label}, sent at {message_timestamp} in channel {channel_name}): {base_prompt}\nEND OF USER PROMPT"

        if message.reference:
            ref_msg = message.reference.resolved
            if not ref_msg and message.reference.message_id:
                try:
                    ref_msg = await message.channel.fetch_message(message.reference.message_id)
                except Exception:
                    pass
            if ref_msg:
                quoted_parts = []
                if ref_msg.content:
                    quoted_parts.append(await self._replace_mentions(ref_msg.content, message.guild))

                ref_embed_texts = self._extract_embed_texts(ref_msg.embeds)
                if ref_embed_texts:
                    quoted_parts.extend(ref_embed_texts)

                ref_comp_texts = self._extract_component_texts(ref_msg.components)
                if ref_comp_texts:
                    quoted_parts.extend(ref_comp_texts)

                combined_quote = "\n".join(quoted_parts).strip()
                quoted_content = self._truncate_text(combined_quote, 500)
                ref_time = ref_msg.created_at.astimezone(timezone.utc).strftime("%H:%M on %d %B %Y")
                ref_author_label = 'YOU' if ref_msg.author == self.bot.user else ref_msg.author.display_name
                prompt = f"CONTEXT (Replying to message from {ref_author_label} at {ref_time}):\n--- QUOTE ---\n{quoted_content}\n--- END ---\n\n{prompt}"

        if not prompt and not message.attachments:
            return

        cog = self.bot.get_cog("AICog")
        initial_view = await cog.format_response(
            user=message.author,
            text="",
            is_final=False,
            identifier=identifier,
            message_id=None,
            view_state="main",
            loading_text="Just a sec..."
        )

        if retry_message:
            queue_msg = retry_message
            await queue_msg.edit(content=None, view=initial_view, embed=None, allowed_mentions=discord.AllowedMentions.none())
        else:
            queue_msg = await message.reply(view=initial_view, mention_author=False, allowed_mentions=discord.AllowedMentions.none())

        initial_view.message_id = queue_msg.id

        stop_event = asyncio.Event()
        worker_task = asyncio.create_task(
            self._personality_worker(queue_msg, stop_event, cog, identifier, message.author, mode=0)
        )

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

            uploaded_files = await self.media_service.handle_attachments(message.attachments)
            remote_files = await self.media_service.handle_remote_links(message)
            all_media = uploaded_files + remote_files

            clean_prompt = re.sub(r'(https?://\S+)', '', prompt).strip()
            
            user_content_payload = []
            if all_media:
                user_content_payload.extend(all_media)
            user_content_payload.append({"type": "text", "text": clean_prompt})

            new_user_message = {"role": "user", "content": user_content_payload}

            if message.attachments:
                stop_event.set()
                try:
                    await worker_task
                except Exception as e:
                    if hasattr(self.bot, 'logger') and self.bot.logger:
                        self.bot.logger.error(f"Error awaiting worker task for attachments: {e}", exc_info=True)
                    pass
                
                analysing_view = await cog.format_response(
                    user=message.author,
                    text="",
                    is_final=False,
                    identifier=identifier,
                    message_id=queue_msg.id,
                    view_state="main",
                    loading_text="Analysing..."
                )
                await queue_msg.edit(view=analysing_view, allowed_mentions=discord.AllowedMentions.none())
                stop_event = asyncio.Event()
                worker_task = asyncio.create_task(
                    self._personality_worker(queue_msg, stop_event, cog, identifier, message.author, mode=3)
                )

            formatted_time = now_utc.strftime("%d %B %Y, %H:%M UTC")
            time_prompt = f"It is currently {formatted_time}."
            linethree = f"\n2. We are in a Discord server called {message.guild.name}, with {message.guild.member_count} members." if message.guild else "3. We are in DMs."
            system_instruction = (
                self.system_prompt
                + f"\n\nSystem Info:\n1. {time_prompt}{linethree}\n3. YOUR NAME IS TWILIGHT."
            )

            messages_payload = [{"role": "system", "content": system_instruction}]
            if identifier in self.message_history:
                messages_payload.extend(self.message_history[identifier])
            messages_payload.append(new_user_message)

            max_tokens = getattr(config, "MAX_CONTEXT_TOKENS", 64000)
            safety_limit = max_tokens - 2000 if max_tokens > 4000 else max_tokens - 256
            if safety_limit < 512:
                safety_limit = max_tokens

            while identifier in self.message_history and self.message_history[identifier]:
                test_payload = [{"role": "system", "content": system_instruction}]
                test_payload.extend(self.message_history[identifier])
                test_payload.append(new_user_message)
                if self._estimate_tokens(test_payload) <= safety_limit:
                    break
                self.message_history[identifier].pop(0)
                if len(self.message_history[identifier]) > 0 and self.message_history[identifier][0].get("role") == "assistant":
                    self.message_history[identifier].pop(0)

            messages_payload = [{"role": "system", "content": system_instruction}]
            if identifier in self.message_history:
                messages_payload.extend(self.message_history[identifier])
            messages_payload.append(new_user_message)

            while self._estimate_tokens(messages_payload) > max_tokens and len(new_user_message["content"]) > 100:
                if isinstance(new_user_message["content"], str):
                    new_user_message["content"] = new_user_message["content"][:-500]
                elif isinstance(new_user_message["content"], list):
                    for part in new_user_message["content"]:
                        if isinstance(part, dict) and "text" in part:
                            part["text"] = part["text"][:-500]
                messages_payload[-1] = new_user_message

            full_content = ""
            full_thinking = ""
            
            response = await self.client.chat.completions.create(
                model=config.MAIN_MODEL,
                messages=messages_payload,
                stream=True,
                extra_body={"chat_template_kwargs": {"enable_thinking": False}}
            )

            first_chunk_received = False
            last_update = time.time()
            last_thinking_update = time.time()
            last_thinking_step = ""

            async for chunk in response:
                delta = chunk.choices[0].delta if chunk.choices else None
                if not delta:
                    continue
                content_chunk = getattr(delta, "content", None)
                reasoning_chunk = getattr(delta, "reasoning_content", None) or getattr(delta, "reasoning", None)
                
                if reasoning_chunk:
                    full_thinking += reasoning_chunk
                if content_chunk:
                    full_content += content_chunk

                current_time = time.time()
                if not full_content.strip() and full_thinking.strip():
                    if not stop_event.is_set():
                        stop_event.set()
                        try:
                            await worker_task
                        except Exception as e:
                            if hasattr(self.bot, 'logger') and self.bot.logger:
                                self.bot.logger.error(f"Error awaiting worker task (thinking): {e}", exc_info=True)
                            pass
                    if current_time - last_thinking_update >= 2:
                        current_step = self._derive_thinking_step(full_thinking)
                        if current_step != last_thinking_step:
                            last_thinking_step = current_step
                            if cog and hasattr(cog, "format_response"):
                                view = await cog.format_response(
                                    user=message.author,
                                    text="",
                                    is_final=False,
                                    identifier=identifier,
                                    message_id=queue_msg.id,
                                    view_state="main",
                                    loading_text=current_step
                                )
                                try:
                                    await queue_msg.edit(view=view, allowed_mentions=discord.AllowedMentions.none())
                                except Exception as e:
                                    if hasattr(self.bot, 'logger') and self.bot.logger:
                                        self.bot.logger.error(f"Error editing message view (thinking): {e}", exc_info=True)
                                    pass
                        last_thinking_update = current_time
                elif full_content.strip():
                    if not first_chunk_received:
                        first_chunk_received = True
                        stop_event.set()
                        try:
                            await worker_task
                        except Exception as e:
                            if hasattr(self.bot, 'logger') and self.bot.logger:
                                self.bot.logger.error(f"Error awaiting worker task (first chunk): {e}", exc_info=True)
                            pass
                    if current_time - last_update >= 2:
                        if cog and hasattr(cog, "format_response"):
                            view = await cog.format_response(
                                user=message.author,
                                text=full_content,
                                is_final=False,
                                identifier=identifier,
                                message_id=queue_msg.id,
                                view_state="main"
                            )
                            try:
                                await queue_msg.edit(view=view, allowed_mentions=discord.AllowedMentions.none())
                            except Exception as e:
                                if hasattr(self.bot, 'logger') and self.bot.logger:
                                    self.bot.logger.error(f"Error editing message view (streaming): {e}", exc_info=True)
                                pass
                        last_update = current_time

            if full_content:
                response_time_str = f"{time.time() - start_generation_time:.1f}s"
                clean_display_text, extracted_thinking = self._extract_thinking_content(full_content)
                if not extracted_thinking and full_thinking:
                    extracted_thinking = full_thinking.strip()

                if self.latex_service:
                    clean_display_text = self.latex_service.convert_to_unicode(clean_display_text)

                token_format, context_percent = await self._calculate_token_metrics(
                    prompt_text=prompt,
                    history_list=messages_payload,
                    response_text=clean_display_text
                )

                prev_message_id = self._active_responses.get(identifier)
                if prev_message_id and prev_message_id != queue_msg.id:
                    try:
                        prev_msg = await message.channel.fetch_message(prev_message_id)
                        metadata = self.cache_service.get(prev_message_id)
                        prev_text = metadata.response_text if metadata else prev_msg.content or ""
                        prev_time = metadata.response_time_str if metadata else "0.0s"
                        if cog and hasattr(cog, "format_response"):
                            expired_view = await cog.format_response(
                                user=message.author,
                                text=prev_text,
                                is_final=True,
                                identifier=identifier,
                                message_id=prev_message_id,
                                initial_time_str=prev_time,
                                view_state="expired"
                            )
                            await prev_msg.edit(view=expired_view, allowed_mentions=discord.AllowedMentions.none())
                    except Exception as exp_e:
                        if hasattr(self.bot, 'logger') and self.bot.logger:
                            self.bot.logger.error(f"Error expiring previous message {prev_message_id}: {exp_e}", exc_info=True)
                        pass

                self._active_responses[identifier] = queue_msg.id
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
                    await queue_msg.edit(view=view, allowed_mentions=discord.AllowedMentions.none())

                self.cache_service.set(
                    message_id=queue_msg.id,
                    response_time=response_time_str,
                    model=config.MAIN_MODEL,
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
            assistant_content = clean_display_text if self.latex_service else full_content
            self.message_history[identifier].append(
                {"role": "assistant", "content": self._replace_markdown_separators(assistant_content)}
            )

            generation_time = time.time() - start_generation_time
            self.cooldowns[identifier] = (time.time(), (generation_time * 0.3) + 10.5)

        except Exception as e:
            if hasattr(self.bot, 'logger') and self.bot.logger:
                self.bot.logger.error(f"Error processing AI request: {e}", exc_info=True)
            try:
                error_text = f"Error processing AI request: ```{e}```"
                if cog and hasattr(cog, "format_response"):
                    error_view = await cog.format_response(
                        user=message.author,
                        text=error_text,
                        is_final=True,
                        identifier=identifier,
                        message_id=queue_msg.id,
                        view_state="expired"
                    )
                    await queue_msg.edit(content=None, view=error_view, embed=None, allowed_mentions=discord.AllowedMentions.none())
                else:
                    await queue_msg.edit(content=None, view=None, embed=None, allowed_mentions=discord.AllowedMentions.none())
            except Exception as inner_e:
                if hasattr(self.bot, 'logger') and self.bot.logger:
                    self.bot.logger.error(f"Error updating error message in chat: {inner_e}", exc_info=True)
                pass
        finally:
            chat_lock.release()
            stop_event.set()
