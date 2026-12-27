# -*- encoding: utf-8 -*-
"""QQ avatars for report cards; failures must never interrupt report generation.

Only the fixed official HTTPS endpoint is contacted. Redirects are prohibited,
response bytes are bounded, and decoded images are verified before atomic caching.
"""
from __future__ import annotations

from io import BytesIO
import os
from pathlib import Path
import re
import tempfile
import time
from urllib.request import HTTPRedirectHandler, Request, build_opener

MAX_BYTES = 2 * 1024 * 1024
CACHE_SECONDS = 7 * 24 * 3600
TIMEOUT = 4
MAX_PIXELS = 16_000_000
_ID = re.compile(r'[1-9][0-9]{0,19}\Z', re.ASCII)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class AvatarCache:
    """``get(user_id)`` returns a local 128px RGB PNG path, or an empty string.

    A stale, valid cached avatar is returned when refresh fails. All file/network/
    image failures are isolated here. No arbitrary URL or local path is accepted.
    """

    def __init__(self, cache_dir, *, timeout=TIMEOUT, alternate=False):
        self.cache_dir = Path(cache_dir)
        self.timeout = timeout
        self.host = 'q2.qlogo.cn' if alternate else 'q1.qlogo.cn'
        self._opener = build_opener(_NoRedirect())

    @staticmethod
    def _cached(path):
        try:
            from PIL import Image
            with Image.open(path) as image:
                if image.format != 'PNG' or image.mode != 'RGB' or image.size != (128, 128):
                    return False
                image.verify()
            return True
        except Exception:
            return False

    def get(self, user_id: str) -> str:
        if not isinstance(user_id, str) or not _ID.fullmatch(user_id):
            return ''
        path = self.cache_dir / (user_id + '.png')
        fallback = ''
        tmp_path = None
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            if self._cached(path):
                fallback = str(path.resolve())
                if 0 <= time.time() - path.stat().st_mtime < CACHE_SECONDS:
                    return fallback
            request = Request('https://' + self.host + '/g?b=qq&nk=' + user_id + '&s=100',
                              headers={'User-Agent': 'Yila-Daily-Report/1.0',
                                       'Accept': 'image/*'})
            with self._opener.open(request, timeout=self.timeout) as response:
                # Defense in depth: even a custom opener must not bypass the fixed URL.
                if response.geturl() != request.full_url:
                    return fallback
                declared = response.headers.get('Content-Length')
                if declared is not None and (int(declared) < 0 or int(declared) > MAX_BYTES):
                    return fallback
                chunks = []
                size = 0
                while True:
                    # One extra byte detects overflow without unbounded reads.
                    chunk = response.read(min(65536, MAX_BYTES + 1 - size))
                    if not chunk:
                        break
                    size += len(chunk)
                    if size > MAX_BYTES:
                        return fallback
                    chunks.append(chunk)
                raw = b''.join(chunks)
            from PIL import Image, ImageOps
            with Image.open(BytesIO(raw)) as image:
                if image.width * image.height > MAX_PIXELS:
                    return fallback
                image.verify()
            with Image.open(BytesIO(raw)) as image:
                if image.width * image.height > MAX_PIXELS:
                    return fallback
                avatar = ImageOps.fit(image.convert('RGB'), (128, 128),
                                      method=Image.Resampling.LANCZOS)
            with tempfile.NamedTemporaryFile(prefix=user_id + '-', suffix='.tmp',
                                             dir=self.cache_dir, delete=False) as tmp:
                tmp_path = Path(tmp.name)
                avatar.save(tmp, format='PNG')
                tmp.flush()
                os.fsync(tmp.fileno())
            os.replace(tmp_path, path)
            tmp_path = None
            return str(path.resolve())
        except Exception:
            return fallback
        finally:
            if tmp_path is not None:
                try:
                    tmp_path.unlink(missing_ok=True)
                except OSError:
                    pass
