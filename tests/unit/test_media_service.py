from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.twilight_discord.services.media_service import MediaService


@pytest.mark.asyncio
async def test_media_service_handle_attachments():
    service = MediaService()
    att = MagicMock()
    att.content_type = "image/png"
    att.filename = "test.png"
    att.url = "https://example.com/test.png"

    mock_resp = AsyncMock()
    mock_resp.status = 200
    mock_resp.read = AsyncMock(return_value=b"fake-image-bytes")
    mock_resp.__aenter__ = AsyncMock(return_value=mock_resp)
    mock_resp.__aexit__ = AsyncMock(return_value=None)

    mock_session = MagicMock()
    mock_session.__aenter__ = AsyncMock(return_value=mock_session)
    mock_session.__aexit__ = AsyncMock(return_value=None)
    mock_session.get.return_value = mock_resp

    with patch("aiohttp.ClientSession", return_value=mock_session):
        parts = await service.handle_attachments([att])

    assert len(parts) == 1
    assert parts[0]["type"] == "image_url"
    assert "data:image/png;base64," in parts[0]["image_url"]["url"]

@pytest.mark.asyncio
async def test_media_service_handle_remote_links():
    service = MediaService()
    message = MagicMock()
    message.content = "Check out this image https://example.com/photo.jpg and tenor https://tenor.com/view/cat-gif"

    mock_resp = AsyncMock()
    mock_resp.status = 200
    mock_resp.content_type = "image/jpeg"
    mock_resp.read = AsyncMock(return_value=b"jpeg-bytes")
    mock_resp.__aenter__ = AsyncMock(return_value=mock_resp)
    mock_resp.__aexit__ = AsyncMock(return_value=None)

    mock_session = MagicMock()
    mock_session.__aenter__ = AsyncMock(return_value=mock_session)
    mock_session.__aexit__ = AsyncMock(return_value=None)
    mock_session.get.return_value = mock_resp

    with patch("aiohttp.ClientSession", return_value=mock_session):
        parts = await service.handle_remote_links(message)

    assert len(parts) == 2
    assert parts[0]["type"] == "image_url"
    assert parts[1]["type"] == "image_url"

@pytest.mark.asyncio
async def test_media_service_handle_remote_links_no_links():
    service = MediaService()
    message = MagicMock()
    message.content = "Hello world with no links"

    parts = await service.handle_remote_links(message)
    assert parts == []
