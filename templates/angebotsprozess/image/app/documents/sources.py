"""Compact Excel evidence for the interface; full cell provenance stays intact."""
from __future__ import annotations

import re
from collections.abc import Mapping


_WORKBOOK = re.compile(r"\.(?:xlsx|xlsm)(?=$|[\s,;:'\"!·)])", re.IGNORECASE)
_ROW = re.compile(r"(?:extrahierte\s+)?(?:zeile|row)\s*\d", re.IGNORECASE)
_SHEET_PREFIX = re.compile(r"^(?:tabellenblatt|tabelle|worksheet|sheet)\s+", re.IGNORECASE)


def _values(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, Mapping):
        for item in value.values():
            yield from _values(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _values(item)


def _label(locator):
    match = _WORKBOOK.search(locator)
    if match is None:
        return None
    # A comma belongs to the filename until its extension has been reached.
    filename = locator[:match.end()].strip().strip("'\"")
    filename = re.split(r"[/\\]", filename)[-1]
    filename = filename.rsplit(':', 1)[-1].strip()
    if not filename or filename.lower() in {'.xlsx', '.xlsm'}:
        return None
    tail = locator[match.end():].lstrip("'\" ,·\t")
    sheet = ''
    if '!' in tail:
        sheet = tail.split('!', 1)[0]
    elif _SHEET_PREFIX.match(tail):
        sheet = tail.split(',', 1)[0]
    elif ',' in tail and _ROW.match(tail.split(',', 1)[1].strip()):
        sheet = tail.split(',', 1)[0]
    sheet = _SHEET_PREFIX.sub('', sheet).strip().strip("'\"")
    sheet = sheet.replace("''", "'")
    # A document-level Excel locator has no known sheet. Do not turn row
    # numbers, IDs or free-text annotations into an apparent worksheet name.
    if not sheet or _ROW.match(sheet) or any(char in sheet for char in '[]:*?/\\'):
        return filename
    return filename + ' · ' + sheet


def workbook_sources(value) -> list[str]:
    """Return unique workbook/sheet names from nested source locators.

    Cell addresses, extracted row numbers, non-Excel documents and internal
    identifiers are omitted from this display-only projection. The caller's
    original evidence is never modified or interpreted as instructions.
    """
    result = []
    seen = set()
    for source in _values(value):
        for locator in re.split(r'[;\r\n]+', source):
            label = _label(locator.strip())
            if label and label.casefold() not in seen:
                result.append(label)
                seen.add(label.casefold())
    return result
