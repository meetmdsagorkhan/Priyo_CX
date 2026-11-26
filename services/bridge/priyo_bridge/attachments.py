"""Attachment validation and fail-closed clamd scanning for the agent desk."""
import base64
import re
import socket
import struct
import unicodedata
from urllib.parse import quote

from fastapi import HTTPException
from pydantic import Field

from .domain import StrictModel

MAX_FILES = 3
MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_TOTAL_BYTES = 8 * 1024 * 1024
MAX_DOWNLOAD_BYTES = 25 * 1024 * 1024
ATTACHMENT_BODY_LIMIT = 12 * 1024 * 1024
ATTACHMENT_WRITE_PATH = re.compile(r'/cx/desk/tickets(?:/[^/]+/messages)?/?')


class Upload(StrictModel):
    filename: str = Field(min_length=1, max_length=180)
    data: str = Field(min_length=4, max_length=4 * ((MAX_FILE_BYTES + 2) // 3))


def safe_filename(name):
    return bool(
        name and name == name.strip() and name not in ('.', '..')
        and not any(c in '/\\:' or unicodedata.category(c).startswith('C') for c in name)
    )


def upload_mime(filename, content):
    extension = filename.rpartition('.')[2].lower()
    if extension == 'pdf' and content.startswith(b'%PDF-'):
        return 'application/pdf'
    if extension == 'png' and content.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image/png'
    if extension in ('jpg', 'jpeg') and content.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg'
    if extension == 'txt':
        try:
            text = content.decode('utf-8-sig')
            if all(c in '\r\n\t' or unicodedata.category(c) != 'Cc' for c in text):
                return 'text/plain'
        except UnicodeDecodeError:
            pass
    raise HTTPException(422, 'Use an accepted file type with matching content: PDF, PNG, JPEG or UTF-8 text.')


def prepare_uploads(uploads):
    files, total = [], 0
    for upload in uploads:
        if not safe_filename(upload.filename):
            raise HTTPException(422, 'Choose a file with a valid name.')
        try:
            content = base64.b64decode(upload.data, validate=True)
        except (ValueError, UnicodeError):
            raise HTTPException(422, 'An attachment could not be read.') from None
        total += len(content)
        if not content or len(content) > MAX_FILE_BYTES or total > MAX_TOTAL_BYTES:
            raise HTTPException(413, 'Attachments must be nonempty, at most 5 MiB each and at most 8 MiB combined.')
        files.append(({
            'filename': upload.filename,
            'mime-type': upload_mime(upload.filename, content),
            'data': base64.b64encode(content).decode('ascii'),
        }, content))
    return files


def scanner_configured(request):
    return bool(request.app.state.config.clamd_host or getattr(request.app.state, 'attachment_scanner', None))


def scan(request, content):
    local_scanner = getattr(request.app.state, 'attachment_scanner', None)
    if local_scanner is not None:
        local_scanner(content)
        return
    config = request.app.state.config
    if config.clamd_host:
        try:
            with socket.create_connection((config.clamd_host, config.clamd_port), timeout=5) as connection:
                connection.sendall(b'zINSTREAM\0')
                for offset in range(0, len(content), 65536):
                    chunk = content[offset:offset + 65536]
                    connection.sendall(struct.pack('!I', len(chunk)) + chunk)
                connection.sendall(b'\0' * 4)
                with connection.makefile('rb') as reply:
                    verdict = bytearray()
                    while len(verdict) < 1024:
                        char = reply.read(1)
                        if not char or char == b'\0':
                            break
                        verdict.extend(char)
            if char == b'\0' and verdict == b'stream: OK':
                return
            if char == b'\0' and verdict.startswith(b'stream: ') and verdict.endswith(b' FOUND'):
                raise HTTPException(422, 'The file was blocked by malware scanning.')
        except OSError:
            pass
    raise HTTPException(424, 'Attachment scanning is unavailable. Try again once scanning is restored.')


def download_headers(filename):
    if not isinstance(filename, str) or len(filename) > 180 or not safe_filename(filename):
        filename = 'attachment'
    return {'Content-Disposition': "attachment; filename*=UTF-8''" + quote(filename, safe='')}
