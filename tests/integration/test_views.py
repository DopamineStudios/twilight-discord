import time
from unittest.mock import MagicMock, AsyncMock

import pytest

from src.twilight_discord.ui.views import ChatResponseView, ReportModal


def test_chat_response_view_initialization(mock_author):
    cog = MagicMock()
    cache = MagicMock()
    view = ChatResponseView(
        cog=cog,
        identifier=123,
        message_id=None,
        cache=cache,
        user=mock_author,
        text="Test response",
        is_final=True,
        view_state="main"
    )
    assert view.user == mock_author
    assert view.text == "Test response"
    assert view.view_state == "main"

@pytest.mark.asyncio
async def test_report_modal():
    message = MagicMock()
    message.content = "Bad message"
    message.jump_url = "https://discord.com/channels/1/2/3"

    cog = MagicMock()
    cog.ai_service.extract_full_message_context = AsyncMock(return_value="Full untruncated context")

    modal = ReportModal(cog=cog, message_to_report=message)
    modal.reason._value = "Inappropriate content"
    interaction = MagicMock()
    interaction.user = MagicMock()
    interaction.channel.mention = "#general"
    interaction.guild = True
    interaction.response.send_message = AsyncMock()

    mock_channel = MagicMock()
    mock_channel.send = AsyncMock()
    interaction.client.get_channel = MagicMock(return_value=mock_channel)

    await modal.on_submit(interaction)
    interaction.response.send_message.assert_called_once()
    mock_channel.send.assert_called_once()

@pytest.mark.asyncio
async def test_report_modal_missing_channel():
    message = MagicMock()
    message.content = "A" * 1200  # test truncation > 1000
    message.jump_url = "https://discord.com/channels/1/2/3"

    cog = MagicMock()
    cog.ai_service.extract_full_message_context = AsyncMock(return_value="Full untruncated context")

    modal = ReportModal(cog=cog, message_to_report=message)
    modal.reason._value = "Test reason"
    interaction = MagicMock()
    interaction.user = MagicMock()
    interaction.channel = MagicMock()
    interaction.guild = None
    interaction.response.send_message = AsyncMock()
    interaction.client.get_channel = MagicMock(return_value=None)
    interaction.client.fetch_channel = AsyncMock(return_value=None)

    await modal.on_submit(interaction)
    interaction.response.send_message.assert_called_once()

@pytest.mark.asyncio
async def test_chat_response_view_callbacks(mock_author):
    cog = MagicMock()
    cog.format_response = AsyncMock(return_value=MagicMock(spec=ChatResponseView))
    cog.ai_service = MagicMock()
    cog.ai_service._active_responses = {123: 999}

    cache = MagicMock()
    metadata = MagicMock()
    metadata.timestamp = time.time()
    metadata.response_time_str = "1.0s"
    metadata.response_text = "response text"
    metadata.thinking_process = "short thinking"
    cache.get = MagicMock(return_value=metadata)

    view = ChatResponseView(
        cog=cog,
        identifier=123,
        message_id=999,
        cache=cache,
        user=mock_author,
        text="Test",
        is_final=True,
        view_state="main"
    )

    # Test overflow callback
    interaction = MagicMock()
    interaction.message.id = 999
    interaction.user = mock_author
    interaction.response.edit_message = AsyncMock()
    await view.overflow_callback(interaction)
    interaction.response.edit_message.assert_called_once()

    # Test back callback
    interaction.response.edit_message.reset_mock()
    await view.back_callback(interaction)
    interaction.response.edit_message.assert_called_once()

    # Test thinking callback (short text)
    interaction.response.send_message = AsyncMock()
    await view.thinking_callback(interaction)
    interaction.response.send_message.assert_called_once()

    # Test thinking callback (long text > 1990 chars)
    metadata.thinking_process = "A" * 2000
    await view.thinking_callback(interaction)
    assert interaction.response.send_message.call_count == 2

    # Test thinking callback with no thinking process
    metadata.thinking_process = ""
    await view.thinking_callback(interaction)
    assert interaction.response.send_message.call_count == 3

@pytest.mark.asyncio
async def test_retry_callback_edge_cases(mock_author):
    cog = MagicMock()
    cog.ai_service = MagicMock()
    cog.ai_service._active_responses = {123: 999}

    cache = MagicMock()
    metadata = MagicMock()
    # expired (> 300s)
    metadata.timestamp = time.time() - 400
    cache.get = MagicMock(return_value=metadata)

    view = ChatResponseView(
        cog=cog,
        identifier=123,
        message_id=999,
        cache=cache,
        user=mock_author,
        text="Test",
        is_final=True,
        view_state="main"
    )

    interaction = MagicMock()
    interaction.message.id = 999
    interaction.response.send_message = AsyncMock()

    # Not latest or expired
    await view.retry_callback(interaction)
    interaction.response.send_message.assert_called_once()

    # Test not latest
    metadata.timestamp = time.time()
    cog.ai_service._active_responses = {123: 888} # different active id
    await view.retry_callback(interaction)

    # Test successful retry path check with missing reference
    cog.ai_service._active_responses = {123: 999}
    interaction.response.send_message.reset_mock()
    interaction.response.edit_message = AsyncMock()
    interaction.message.reference = None
    interaction.followup.send = AsyncMock()

    await view.retry_callback(interaction)
    interaction.followup.send.assert_called_once()

    # Test retry with fetch_message exception
    interaction.message.reference = MagicMock()
    interaction.channel.fetch_message = AsyncMock(side_effect=Exception("Fetch error"))
    await view.retry_callback(interaction)
    assert interaction.followup.send.call_count == 2
