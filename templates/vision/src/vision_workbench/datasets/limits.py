"""Shared resource budgets for a local import, including archive expansion."""

from dataclasses import dataclass, fields
from math import isfinite


@dataclass(frozen=True)
class ImportLimits:
    """Validated per-preview budgets shared by uploads, ZIPs and dataset adapters."""

    max_files: int = 10_000
    max_archive_entries: int = 20_000
    max_file_bytes: int = 25 * 1024 * 1024
    max_upload_bytes: int = 8 * 1024 * 1024 * 1024
    max_total_bytes: int = 8 * 1024 * 1024 * 1024
    max_pixels: int = 25_000_000
    max_dimension: int = 16_384
    thumbnail_edge: int = 256
    max_compression_ratio: float = 200.0
    max_annotation_bytes: int = 8 * 1024 * 1024
    max_annotation_boxes: int = 100_000

    def __post_init__(self) -> None:
        for field in fields(self):
            value = getattr(self, field.name)
            if field.name == "max_compression_ratio":
                if (
                    isinstance(value, bool)
                    or not isinstance(value, (int, float))
                    or not isfinite(value)
                    or value <= 0
                ):
                    raise ValueError(
                        "Das Kompressionslimit muss endlich und positiv sein."
                    )
            elif type(value) is not int or value <= 0:
                raise ValueError("Importgrenzen müssen positive Ganzzahlen sein.")
