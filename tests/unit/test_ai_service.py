import pytest
from unittest.mock import MagicMock, AsyncMock
from src.services.ai_service import AIService, MD_SEPARATOR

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
