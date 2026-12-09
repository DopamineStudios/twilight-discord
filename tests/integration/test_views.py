import pytest
from unittest.mock import MagicMock, AsyncMock
from src.ui.views import ChatResponseView, ReportReasonModal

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
async def test_report_reason_modal():
    message = MagicMock()
    message.content = "Bad message"
    message.jump_url = "https://discord.com/channels/1/2/3"

    modal = ReportReasonModal(message_to_report=message)
    interaction = MagicMock()
    interaction.response.send_message = AsyncMock()

    mock_channel = MagicMock()
    mock_channel.send = AsyncMock()
    interaction.client.get_channel = MagicMock(return_value=mock_channel)

    await modal.on_submit(interaction)
    interaction.response.send_message.assert_called_once()
    mock_channel.send.assert_called_once()
