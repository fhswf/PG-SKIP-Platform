"""DNS-checked HTTPS connections pinned to public numeric socket addresses."""

import socket
import ssl
from contextlib import AbstractContextManager
from dataclasses import dataclass, fields
from functools import partial
from http.client import HTTPResponse, HTTPSConnection
from io import BufferedReader, RawIOBase
from ipaddress import ip_address
from math import isfinite
from threading import Lock, Timer
from time import monotonic

import dns.exception
import dns.resolver

from vision_workbench.core.errors import ImportValidationError
from vision_workbench.infrastructure.http.url_policy import (
    HTTPSTarget,
    validate_public_address,
)

_TIMEOUT_MESSAGE = "Der HTTPS-Download hat sein Zeitlimit überschritten."


def _positive_timeout(value: object) -> bool:
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and isfinite(value)
        and value > 0
    )


@dataclass(frozen=True)
class DownloadLimits:
    """Operator/test budgets for each HTTPS import, including DNS and protocol metadata."""

    dns_timeout: float = 5.0
    connect_timeout: float = 10.0
    read_timeout: float = 15.0
    total_timeout: float = 120.0
    max_redirects: int = 5
    max_addresses: int = 16
    max_header_bytes: int = 65_536

    def __post_init__(self) -> None:
        for field in fields(self):
            value = getattr(self, field.name)
            if field.name.endswith("_timeout"):
                valid = _positive_timeout(value)
            else:
                minimum = 0 if field.name == "max_redirects" else 1
                valid = type(value) is int and value >= minimum
            if not valid:
                raise ValueError("Ungültige HTTPS-Downloadgrenzen.")


class DownloadDeadline(AbstractContextManager):
    """An absolute deadline that also interrupts blocked socket file reads.

    The connection retains an open socket until response disposal, including
    responses declaring Connection: close. This lets shutdown interrupt the
    makefile reader on Windows as well. The timer never closes response
    buffers or mutates TLS state from another thread.
    """

    def __init__(self, total_timeout: float) -> None:
        if not _positive_timeout(total_timeout):
            raise ValueError("Das Download-Zeitlimit muss endlich und positiv sein.")
        self._total_timeout = total_timeout
        self._lock = Lock()
        self._socket: socket.socket | None = None
        self._expires: float | None = None
        self._timer: Timer | None = None
        self._expired = False
        self._finished = False

    def __enter__(self):
        with self._lock:
            if self._expires is not None:
                raise RuntimeError(
                    "Eine Downloadfrist darf nur einmal gestartet werden."
                )
            self._expires = monotonic() + self._total_timeout
            self._timer = Timer(self._total_timeout, self._interrupt)
            self._timer.daemon = True
            self._timer.start()
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        with self._lock:
            self._finished = True
            self._socket = None
            if self._timer is not None:
                self._timer.cancel()
        return False

    def _interrupt(self) -> None:
        with self._lock:
            if self._finished:
                return
            self._expired = True
            if self._socket is not None:
                try:
                    # SSLSocket.shutdown() clears SSL state. Use the base socket
                    # operation so concurrent TLS reads only see transport EOF.
                    socket.socket.shutdown(self._socket, socket.SHUT_RDWR)
                except OSError:
                    pass

    def _remaining_locked(self) -> float:
        if self._expires is None or self._finished:
            raise RuntimeError("Die Downloadfrist ist nicht aktiv.")
        remaining = self._expires - monotonic()
        if self._expired or remaining <= 0:
            raise ImportValidationError(_TIMEOUT_MESSAGE)
        return remaining

    def remaining(self) -> float:
        """Return the remaining import budget or fail after expiry/cleanup."""
        with self._lock:
            return self._remaining_locked()

    def socket_timeout(self, cap: float) -> float:
        """Bound an individual DNS/socket wait by the remaining total download time."""
        if not _positive_timeout(cap):
            raise ValueError("Das Socket-Zeitlimit muss endlich und positiv sein.")
        return min(cap, self.remaining())

    def check(self) -> None:
        """Reject work after the import deadline without exposing the source URL."""
        self.remaining()

    def arm_socket(self, sock: socket.socket) -> None:
        """Register the single socket that the deadline timer may interrupt."""
        with self._lock:
            self._remaining_locked()
            if self._socket is not None and self._socket is not sock:
                raise RuntimeError("Es ist bereits ein Download-Socket aktiv.")
            self._socket = sock

    def wrap_socket(
        self, context: ssl.SSLContext, sock: socket.socket, hostname: str
    ) -> ssl.SSLSocket:
        # No TLS handshake inside this lock. Wrapping transfers the underlying
        # file descriptor, so the timer must see the new object atomically.
        """Transfer the watched descriptor to TLS before a separately bounded handshake."""
        with self._lock:
            self._remaining_locked()
            if self._socket is not sock:
                raise RuntimeError("Der Download-Socket ist nicht registriert.")
            wrapped = context.wrap_socket(
                sock, server_hostname=hostname, do_handshake_on_connect=False
            )
            self._socket = wrapped
        return wrapped

    def release_socket(self, sock: socket.socket) -> None:
        """Detach a disposed hop so the timer cannot interrupt a later connection."""
        with self._lock:
            if self._socket is sock:
                self._socket = None


def resolve_public_addresses(
    target: HTTPSTarget, *, limits: DownloadLimits, deadline: DownloadDeadline
) -> tuple[str, ...]:
    """Resolve once per hop and reject the complete answer on any unsafe IP."""
    deadline.check()
    try:
        literal = ip_address(target.hostname)
    except ValueError:
        literal = None
    if literal is not None:
        return (validate_public_address(str(literal)),)

    try:
        resolver = dns.resolver.Resolver()
        answer = resolver.resolve_name(
            target.hostname,
            family=socket.AF_UNSPEC,
            search=False,
            lifetime=deadline.socket_timeout(limits.dns_timeout),
        )
        deadline.check()
        addresses = []
        for address in answer.addresses():
            if len(addresses) >= limits.max_addresses:
                raise ImportValidationError("Das HTTPS-Ziel liefert zu viele Adressen.")
            addresses.append(validate_public_address(address))
        if not addresses:
            raise ImportValidationError("Das HTTPS-Ziel hat keine öffentliche Adresse.")
        # Preserve order within each family while preferring widely available
        # IPv4 connectivity. Every answer has already passed the same policy.
        return tuple(sorted(dict.fromkeys(addresses), key=lambda item: ":" in item))
    except (dns.exception.DNSException, OSError):
        deadline.check()
        raise ImportValidationError(
            "Die Adresse des HTTPS-Ziels konnte nicht aufgelöst werden."
        ) from None


class _DeadlineReader(RawIOBase):
    """Refresh the remaining total time before every actual socket receive.

    A cross-thread shutdown does not always wake a waiting receive on Windows.
    Checking at the raw IO layer also bounds each retry of a buffered readline
    or read, even if the peer keeps trickling bytes below the idle timeout.
    """

    def __init__(self, raw, sock, deadline, read_timeout):
        self._raw = raw
        self._socket = sock
        self._deadline = deadline
        self._read_timeout = read_timeout

    def readable(self):
        return True

    def readinto(self, buffer):
        """Refresh the deadline before buffered HTTP reads can retry a slow peer."""
        self._socket.settimeout(self._deadline.socket_timeout(self._read_timeout))
        try:
            result = self._raw.readinto(buffer)
        except OSError:
            self._deadline.check()
            raise
        self._deadline.check()
        return result

    def close(self):
        try:
            self._raw.close()
        finally:
            super().close()


class _DeadlineSocket:
    def __init__(self, sock, deadline, read_timeout):
        self._socket = sock
        self._deadline = deadline
        self._read_timeout = read_timeout

    def makefile(self, mode):
        raw = self._socket.makefile(mode, buffering=0)
        return BufferedReader(
            _DeadlineReader(raw, self._socket, self._deadline, self._read_timeout)
        )


class DeadlineHTTPResponse(HTTPResponse):
    """Wrap HTTP body reads with the import's absolute socket deadline."""

    def __init__(self, sock, *args, deadline, read_timeout, **kwargs):
        super().__init__(_DeadlineSocket(sock, deadline, read_timeout), *args, **kwargs)


class PinnedHTTPSConnection(HTTPSConnection):
    """Use validated numeric IPs while verifying TLS for the original hostname."""

    def __init__(
        self,
        target: HTTPSTarget,
        addresses: tuple[str, ...],
        *,
        limits: DownloadLimits,
        deadline: DownloadDeadline,
    ) -> None:
        if target.port != 443:
            raise ImportValidationError("Für HTTPS-Downloads ist nur Port 443 erlaubt.")
        if not addresses or len(addresses) > limits.max_addresses:
            raise ImportValidationError("Ungültige Anzahl von HTTPS-Zieladressen.")
        self._addresses = tuple(validate_public_address(item) for item in addresses)
        self._limits = limits
        self._deadline = deadline
        self._active_socket: socket.socket | None = None
        context = ssl.create_default_context()
        context.set_alpn_protocols(["http/1.1"])
        self.response_class = partial(
            DeadlineHTTPResponse, deadline=deadline, read_timeout=limits.read_timeout
        )
        super().__init__(
            target.hostname,
            target.port,
            timeout=deadline.socket_timeout(limits.connect_timeout),
            context=context,
        )
        self.set_debuglevel(0)

    def __repr__(self) -> str:
        return "<PinnedHTTPSConnection>"

    def connect(self) -> None:
        """Connect only to validated numeric IPs; verify TLS against the original host."""
        if self._tunnel_host:
            raise ImportValidationError(
                "HTTPS-Proxyverbindungen werden nicht unterstützt."
            )
        if self._active_socket is not None:
            raise ImportValidationError("Die HTTPS-Verbindung ist bereits geöffnet.")
        for address in self._addresses:
            self._deadline.check()
            sock = None
            try:
                family = socket.AF_INET6 if ":" in address else socket.AF_INET
                sock = socket.socket(family, socket.SOCK_STREAM)
                self._active_socket = sock
                self._deadline.arm_socket(sock)
                sock.settimeout(
                    self._deadline.socket_timeout(self._limits.connect_timeout)
                )
                endpoint = (
                    (address, self.port, 0, 0)
                    if family == socket.AF_INET6
                    else (
                        address,
                        self.port,
                    )
                )
                sock.connect(endpoint)
                self._deadline.check()
                sock = self._deadline.wrap_socket(self._context, sock, self.host)
                self._active_socket = sock
                sock.settimeout(
                    self._deadline.socket_timeout(self._limits.connect_timeout)
                )
                sock.do_handshake()
                self._deadline.check()
                sock.settimeout(
                    self._deadline.socket_timeout(self._limits.read_timeout)
                )
                self.sock = sock
                return
            except ssl.SSLCertVerificationError:
                self._discard_socket(sock)
                self._deadline.check()
                raise ImportValidationError(
                    "Das TLS-Zertifikat des HTTPS-Ziels ist ungültig."
                ) from None
            except OSError:
                self._discard_socket(sock)
                self._deadline.check()
            except BaseException:
                self._discard_socket(sock)
                raise
        raise ImportValidationError(
            "Die sichere Verbindung zum HTTPS-Ziel konnte nicht hergestellt werden."
        )

    def _discard_socket(self, sock: socket.socket | None) -> None:
        if sock is not None:
            self._deadline.release_socket(sock)
            sock.close()
        self._active_socket = None
        self.sock = None

    def send(self, data) -> None:
        """Bound each HTTP request write by the same absolute import deadline."""
        if self.sock is None:
            self.connect()
        self.sock.settimeout(self._deadline.socket_timeout(self._limits.read_timeout))
        super().send(data)
        self._deadline.check()

    def close(self) -> None:
        # getresponse() calls close() before returning Connection: close bodies.
        # On Windows even base socket.shutdown can fail once the socket object
        # is marked closed, although a makefile still owns its descriptor.
        # Reset HTTP state now, but retain the open socket until dispose().
        """Reset HTTP state while retaining the watched socket until response disposal."""
        if self.sock is self._active_socket:
            self.sock = None
        super().close()

    def dispose(self) -> None:
        """Release the socket after the caller has closed the response."""
        try:
            super().close()
        finally:
            self._discard_socket(self._active_socket)
