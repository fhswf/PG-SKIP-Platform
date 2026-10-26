"""Bounded HTTPS downloads into the existing image/ZIP import pipeline.

No proxy, cookies, credentials or URL-derived filenames are used. URL values
stay in memory; only generic error messages cross the download boundary.
"""

from __future__ import annotations

import re
from contextlib import contextmanager
from functools import partial
from http.client import HTTPException, HTTPResponse
from typing import Iterator

from vision_workbench.core.errors import ImportValidationError
from vision_workbench.infrastructure.http.transport import (
    DeadlineHTTPResponse,
    DownloadDeadline,
    DownloadLimits,
    PinnedHTTPSConnection,
    resolve_public_addresses,
)
from vision_workbench.infrastructure.http.url_policy import (
    parse_https_url,
    redirect_target,
)

_REDIRECTS = frozenset({301, 302, 303, 307, 308})
_HEADER_NAME = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+", re.ASCII)
_LENGTH = re.compile(r"[0-9]{1,20}", re.ASCII)
_NETWORK_ERROR = "Der HTTPS-Download ist fehlgeschlagen."


class _FramingReader:
    """Bound protocol lines before http.client/email allocate parsed headers.

    The same cumulative budget also covers informational responses, chunk-size
    lines and trailers. Body read()/readinto() are limited by DownloadStream.
    """

    def __init__(self, stream, budget: int):
        self._stream = stream
        self._remaining = budget

    def readline(self, size: int = -1) -> bytes:
        """Charge HTTP metadata bytes before the standard-library parser allocates them."""
        cap = self._remaining + 1
        line = self._stream.readline(cap if size < 0 else min(size, cap))
        self._remaining -= len(line)
        if self._remaining < 0:
            raise ImportValidationError(
                "Die HTTP-Protokolldaten überschreiten das Größenlimit."
            )
        return line

    def __getattr__(self, name):
        return getattr(self._stream, name)


class _LimitedHTTPResponse(DeadlineHTTPResponse):
    def __init__(self, *args, max_line_bytes: int, **kwargs):
        super().__init__(*args, **kwargs)
        self.fp = _FramingReader(self.fp, max_line_bytes)


def _response_length(response: HTTPResponse, max_bytes: int) -> int | None:
    headers = response.headers
    if headers.defects:
        raise ImportValidationError("Ungültige HTTP-Antwortheader.")
    for name, value in headers.items():
        if not _HEADER_NAME.fullmatch(name) or any(
            ord(char) < 32 and char != "\t" or ord(char) == 127 for char in value
        ):
            raise ImportValidationError("Ungültige HTTP-Antwortheader.")
    lengths = headers.get_all("Content-Length", [])
    encodings = headers.get_all("Transfer-Encoding", [])
    if len(lengths) > 1 or len(encodings) > 1 or lengths and encodings:
        raise ImportValidationError("Mehrdeutige HTTP-Längenangaben.")
    if encodings and (
        encodings[0].strip().lower() != "chunked" or not response.chunked
    ):
        raise ImportValidationError("Diese HTTP-Übertragung wird nicht unterstützt.")
    content_encodings = headers.get_all("Content-Encoding", [])
    if len(content_encodings) > 1 or (
        content_encodings and content_encodings[0].strip().lower() != "identity"
    ):
        raise ImportValidationError("Komprimierte HTTP-Antworten sind nicht erlaubt.")
    if headers.get_all("Content-Range", []):
        raise ImportValidationError("Unvollständige HTTP-Downloads sind nicht erlaubt.")
    if not lengths:
        return None
    value = lengths[0].strip()
    if not _LENGTH.fullmatch(value):
        raise ImportValidationError("Ungültige HTTP-Längenangabe.")
    length = int(value)
    if length > max_bytes:
        raise ImportValidationError("Der Download überschreitet das Größenlimit.")
    return length


class DownloadStream:
    """A short-lived, bounded binary reader; never exposes the source URL."""

    def __init__(
        self,
        response: HTTPResponse,
        deadline: DownloadDeadline,
        *,
        max_bytes: int,
        expected_length: int | None,
    ):
        self._response = response
        self._deadline = deadline
        self._max_bytes = max_bytes
        self._expected_length = expected_length
        self._received = 0
        self._eof = False

    def read(self, size: int) -> bytes:
        """Consume bounded body bytes and reject incomplete or over-budget responses."""
        if type(size) is not int or size < 0:
            raise ImportValidationError("Download-Lesezugriffe müssen begrenzt sein.")
        self._deadline.check()
        if size == 0 or self._eof:
            return b""
        count = min(size, 64 * 1024, self._max_bytes - self._received + 1)
        try:
            block = self._response.read(count)
        except ImportValidationError:
            raise
        except (OSError, HTTPException, ValueError):
            self._deadline.check()
            raise ImportValidationError(_NETWORK_ERROR) from None
        self._deadline.check()
        self._received += len(block)
        if self._received > self._max_bytes:
            raise ImportValidationError("Der Download überschreitet das Größenlimit.")
        if not block:
            if (
                self._expected_length is not None
                and self._received != self._expected_length
            ):
                raise ImportValidationError("Der HTTPS-Download ist unvollständig.")
            self._eof = True
        return block


class HTTPSDownloader:
    """Short-lived import transport; each open call owns its deadline and sockets."""

    def __init__(self, *, limits: DownloadLimits | None = None):
        self.limits = limits or DownloadLimits()

    @contextmanager
    def open(self, url: str, *, max_bytes: int) -> Iterator[DownloadStream]:
        """Yield a bounded reader after URL/DNS/TLS checks; close all hops on exit."""
        if type(max_bytes) is not int or max_bytes <= 0:
            raise ValueError("Das Downloadlimit muss eine positive Ganzzahl sein.")
        target = parse_https_url(url)
        with DownloadDeadline(self.limits.total_timeout) as deadline:
            for redirects in range(self.limits.max_redirects + 1):
                connection = response = None
                try:
                    try:
                        addresses = resolve_public_addresses(
                            target, limits=self.limits, deadline=deadline
                        )
                        connection = PinnedHTTPSConnection(
                            target, addresses, limits=self.limits, deadline=deadline
                        )
                    except ImportValidationError:
                        raise
                    except (OSError, HTTPException, ValueError):
                        deadline.check()
                        raise ImportValidationError(_NETWORK_ERROR) from None
                    connection.response_class = partial(
                        _LimitedHTTPResponse,
                        max_line_bytes=self.limits.max_header_bytes,
                        deadline=deadline,
                        read_timeout=self.limits.read_timeout,
                    )
                    host = (
                        f"[{target.hostname}]"
                        if ":" in target.hostname
                        else target.hostname
                    )
                    try:
                        connection.request(
                            "GET",
                            target.request_target,
                            headers={
                                "Host": host,
                                "Accept-Encoding": "identity",
                                "Connection": "close",
                                "User-Agent": "SKIP-Vision-Workbench/0.1",
                            },
                        )
                        response = connection.getresponse()
                        deadline.check()
                        length = _response_length(response, max_bytes)
                    except ImportValidationError:
                        raise
                    except (OSError, HTTPException, ValueError):
                        deadline.check()
                        raise ImportValidationError(_NETWORK_ERROR) from None
                    if response.status in _REDIRECTS:
                        if redirects == self.limits.max_redirects:
                            raise ImportValidationError(
                                "Zu viele HTTPS-Weiterleitungen."
                            )
                        locations = response.headers.get_all("Location", [])
                        if len(locations) != 1:
                            raise ImportValidationError(
                                "Ungültige HTTPS-Weiterleitung."
                            )
                        target = redirect_target(target, locations[0])
                        continue
                    if response.status != 200:
                        raise ImportValidationError(
                            "Der Server liefert keinen vollständigen Download."
                        )
                    yield DownloadStream(
                        response,
                        deadline,
                        max_bytes=max_bytes,
                        expected_length=length,
                    )
                    return
                finally:
                    try:
                        if response is not None:
                            response.close()
                    finally:
                        if connection is not None:
                            connection.dispose()
