import re
import os
import tempfile
import mimetypes
import aiohttp
from google.genai import types

MEDIA_REGEX = re.compile(r'(https?://\S+)', re.IGNORECASE)
IMAGE_MEDIA_PATTERNS = [
    r"giphy\.com",
    r"tenor\.com",
    r"imgur\.com",
    r"pinimg\.com",
    r"media\.giphy\.com",
    r"i\.giphy\.com"
]
IMAGE_MEDIA_RE_PATTERNS = [re.compile(p, re.IGNORECASE) for p in IMAGE_MEDIA_PATTERNS]

class MediaService:
    def __init__(self):
        pass

    async def handle_attachments(self, attachments, client):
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

    async def handle_remote_links(self, message, client):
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
                                    guessed_mime, _ = mimetypes.guess_type(url_path)
                                    mime_type = guessed_mime if guessed_mime and guessed_mime.startswith(('image/', 'video/')) else "image/gif"
                                else:
                                    mime_type = content_type

                                ext = mimetypes.guess_extension(mime_type) or ".bin"
                                with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as temp_file:
                                    temp_file.write(data)
                                temp_path = temp_file.name

                                try:
                                    gemini_file = client.files.upload(
                                        file=temp_path,
                                        config={'display_name': url.split('/')[-1], 'mime_type': mime_type}
                                    )
                                    uploaded_parts.append(gemini_file)
                                finally:
                                    if os.path.exists(temp_path):
                                        os.remove(temp_path)
                except Exception:
                    pass
        return uploaded_parts
