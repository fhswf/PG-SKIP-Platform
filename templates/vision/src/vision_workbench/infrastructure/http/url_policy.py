"""Strict, credential-free HTTPS targets and public IP address validation.

These checks do not resolve DNS. The downloader must validate every DNS answer
and pin the selected address for its connection, including every redirect.
"""

import ipaddress
import re
import unicodedata
from dataclasses import dataclass
from urllib.parse import quote, urljoin, urlsplit

from vision_workbench.core.errors import ImportValidationError

_MAX_URL_LENGTH = 8192
_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z")
_BAD_ESCAPE = re.compile(r"%(?![0-9a-fA-F]{2})")
_NUMERIC_LABEL = re.compile(r"(?:[0-9]+|0x[0-9a-f]+)\Z")
_LOCAL_SUFFIXES = {"local", "localdomain", "internal", "localhost"}
_TRANSITION_NETWORKS = tuple(
    ipaddress.IPv6Network(prefix)
    for prefix in (
        "::/96",
        "::ffff:0:0/96",
        "64:ff9b::/96",
        "64:ff9b:1::/48",
        "2002::/16",
        "2001::/32",
    )
)


@dataclass(frozen=True, repr=False)
class HTTPSTarget:
    """Canonical validated request target; repr deliberately hides signed URL contents."""

    hostname: str
    port: int
    request_target: str
    url: str

    def __repr__(self) -> str:
        return "HTTPSTarget(<vertrauliche URL>)"


def _validate_raw(value: str) -> None:
    if not isinstance(value, str) or not value or len(value) > _MAX_URL_LENGTH:
        raise ImportValidationError("Die HTTPS-Adresse ist ungueltig oder zu lang.")
    if any(
        character.isspace()
        or unicodedata.category(character) in {"Cc", "Cf", "Cs"}
        or character == "\\"
        for character in value
    ):
        raise ImportValidationError("Die HTTPS-Adresse enthaelt unzulaessige Zeichen.")
    if "#" in value:
        raise ImportValidationError(
            "URL-Fragmente sind beim HTTPS-Import nicht erlaubt."
        )
    if _BAD_ESCAPE.search(value):
        raise ImportValidationError(
            "Die HTTPS-Adresse enthaelt ungueltige URL-Escapes."
        )


def validate_public_address(value: str) -> str:
    """Return a normalized public address, rejecting tunnels and local scopes."""
    if not isinstance(value, str) or "%" in value:
        raise ImportValidationError(
            "Die Zieladresse ist keine oeffentliche IP-Adresse."
        )
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        raise ImportValidationError(
            "Die Zieladresse ist keine gueltige IP-Adresse."
        ) from None
    if (
        not address.is_global
        or address.is_private
        or address.is_reserved
        or address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_unspecified
    ):
        raise ImportValidationError(
            "Das HTTPS-Ziel muss eine oeffentliche IP-Adresse sein."
        )
    if isinstance(address, ipaddress.IPv6Address) and (
        address.is_site_local
        or any(address in network for network in _TRANSITION_NETWORKS)
    ):
        raise ImportValidationError(
            "IPv6-Uebergangs- und lokale Adressen sind gesperrt."
        )
    return str(address)


def _canonical_host(hostname: str, *, bracketed: bool) -> str:
    if not hostname or "%" in hostname:
        raise ImportValidationError("Der HTTPS-Hostname ist ungueltig.")
    if bracketed:
        try:
            address = ipaddress.IPv6Address(hostname)
        except ValueError:
            raise ImportValidationError("Das IPv6-Ziel ist ungueltig.") from None
        return validate_public_address(str(address))
    try:
        hostname = hostname.encode("idna").decode("ascii").lower()
    except UnicodeError:
        raise ImportValidationError("Der HTTPS-Hostname ist ungueltig.") from None
    if hostname.endswith("."):
        hostname = hostname[:-1]
    if not hostname or len(hostname) > 253:
        raise ImportValidationError("Der HTTPS-Hostname ist ungueltig.")
    try:
        address = ipaddress.IPv4Address(hostname)
    except ValueError:
        pass
    else:
        return validate_public_address(str(address))
    labels = hostname.split(".")
    if any(not _LABEL.fullmatch(label) for label in labels):
        raise ImportValidationError("Der HTTPS-Hostname ist ungueltig.")
    if len(labels) < 2 or labels[-1] in _LOCAL_SUFFIXES:
        raise ImportValidationError(
            "Lokale oder unvollstaendige HTTPS-Hostnamen sind gesperrt."
        )
    if _NUMERIC_LABEL.fullmatch(labels[-1]):
        raise ImportValidationError(
            "Mehrdeutige numerische HTTPS-Adressen sind gesperrt."
        )
    return hostname


def parse_https_url(value: str) -> HTTPSTarget:
    """Validate a URL without DNS, exposing no URL contents in error messages."""
    _validate_raw(value)
    try:
        parts = urlsplit(value)
    except ValueError:
        raise ImportValidationError("Die HTTPS-Adresse ist ungueltig.") from None
    if parts.scheme.lower() != "https" or not parts.netloc:
        raise ImportValidationError("Der Import benoetigt eine absolute HTTPS-Adresse.")
    authority = parts.netloc
    if "@" in authority:
        raise ImportValidationError(
            "Zugangsdaten in HTTPS-Adressen sind nicht erlaubt."
        )
    if "%" in authority:
        raise ImportValidationError("Der HTTPS-Hostname ist ungueltig.")
    bracketed = authority.startswith("[")
    if bracketed:
        match = re.fullmatch(r"\[([^\[\]]+)\](?::([0-9]+))?", authority)
        if match is None:
            raise ImportValidationError("Das HTTPS-Ziel ist ungueltig.")
        hostname, explicit_port = match.groups()
    else:
        if "[" in authority or "]" in authority or authority.count(":") > 1:
            raise ImportValidationError("Das HTTPS-Ziel ist ungueltig.")
        hostname, separator, explicit_port = authority.partition(":")
        if not separator:
            explicit_port = None
    if explicit_port is not None and (not re.fullmatch(r"0*443", explicit_port)):
        raise ImportValidationError(
            "Der HTTPS-Import erlaubt ausschliesslich Port 443."
        )
    hostname = _canonical_host(hostname, bracketed=bracketed)
    path = quote(parts.path or "/", safe="/:@!$&'()*+,;=-._~%")
    query = quote(parts.query, safe="!$&'()*+,-./:;=?@_~%")
    request_target = path + ("?" + query if query else "")
    url_host = "[" + hostname + "]" if bracketed else hostname
    canonical_url = "https://" + url_host + request_target
    if len(canonical_url) > _MAX_URL_LENGTH:
        raise ImportValidationError("Die kanonische HTTPS-Adresse ist zu lang.")
    return HTTPSTarget(hostname, 443, request_target, canonical_url)


def redirect_target(current: HTTPSTarget, location: str) -> HTTPSTarget:
    """Resolve a redirect only after checking raw text for parser normalization."""
    _validate_raw(location)
    try:
        parts = urlsplit(location)
        if parts.scheme:
            return parse_https_url(location)
        resolved = urljoin(current.url, location)
    except ValueError:
        raise ImportValidationError(
            "Das HTTPS-Weiterleitungsziel ist ungueltig."
        ) from None
    return parse_https_url(resolved)
