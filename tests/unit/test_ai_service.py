from unittest.mock import MagicMock

import discord

from src.twilight_discord.services.ai_service import AIService, MD_SEPARATOR


def test_replace_markdown_separators():
    ai = AIService(bot=MagicMock(), cache_service=MagicMock(), media_service=MagicMock())
    
    text = "\n---\n"
    res = ai._replace_markdown_separators(text)
    assert MD_SEPARATOR in res

    text_no_sep = "Hello World"
    assert ai._replace_markdown_separators(text_no_sep) == text_no_sep

def test_extract_thinking_content():
    ai = AIService(bot=MagicMock(), cache_service=MagicMock(), media_service=MagicMock())
    
    raw = "<think>Planning response...</think>Hello there!"
    clean, thinking = ai._extract_thinking_content(raw)
    assert clean == "Hello there!"
    assert thinking == "Planning response..."

    raw_no_think = "Just text"
    clean2, thinking2 = ai._extract_thinking_content(raw_no_think)
    assert clean2 == "Just text"
    assert thinking2 == ""

def test_derive_thinking_step():
    ai = AIService(bot=MagicMock(), cache_service=MagicMock(), media_service=MagicMock())
    
    step = ai._derive_thinking_step("Analyzing the user prompt and query...")
    assert isinstance(step, str)
    assert len(step) > 0

    empty_step = ai._derive_thinking_step("")
    assert empty_step == "Thinking..."

def test_estimate_tokens():
    ai = AIService(bot=MagicMock(), cache_service=MagicMock(), media_service=MagicMock())
    messages = [
        {"role": "user", "content": "12345678"},
        {"role": "assistant", "content": "12345678"}
    ]
    tokens = ai._estimate_tokens(messages)
    assert tokens == 4 # 16 chars / 4

def test_truncate_text():
    ai = AIService(bot=MagicMock(), cache_service=MagicMock(), media_service=MagicMock())
    short_text = "Hello"
    assert ai._truncate_text(short_text, 500) == "Hello"

    long_text = "A" * 600
    truncated = ai._truncate_text(long_text, 500)
    assert len(truncated) < 500
    assert "...[truncated]..." in truncated

def test_extract_embed_texts():
    ai = AIService(bot=MagicMock(), cache_service=MagicMock(), media_service=MagicMock())
    embed = MagicMock()
    embed.title = "Embed Title"
    embed.description = "Embed Description"
    embed.author.name = "Author Name"
    embed.footer.text = "Footer Text"
    embed.fields = []
    
    texts = ai._extract_embed_texts([embed])
    assert len(texts) == 1
    assert "Embed Title" in texts[0]
    assert "Embed Description" in texts[0]

def test_extract_component_texts():
    ai = AIService(bot=MagicMock(), cache_service=MagicMock(), media_service=MagicMock())
    comp = MagicMock(spec=discord.TextDisplay)
    comp.content = "Component V2 TextDisplay Content"
    
    texts = ai._extract_component_texts([comp])
    assert len(texts) == 1
    assert texts[0] == "Component V2 TextDisplay Content"
