"""Common RGB export for snapshots and inference."""

from io import BytesIO

from PIL import Image

from vision_workbench.datasets.limits import ImportLimits

MAX_ARTIFACT_BYTES = 128 * 1024**2


def export_png(raw: bytes, width: int, height: int) -> bytes:
    """Produce training/inference RGB pixels with white alpha background and no EXIF rotation."""
    limits = ImportLimits()
    with Image.open(BytesIO(raw), formats=("PNG", "JPEG")) as decoded:
        if (
            decoded.size != (width, height)
            or width * height > limits.max_pixels
            or max(width, height) > limits.max_dimension
        ):
            raise ValueError("Die gespeicherten Bildabmessungen stimmen nicht überein.")
        if getattr(decoded, "n_frames", 1) != 1:
            raise ValueError("Mehrere Bildframes sind nicht erlaubt.")
        # Keep the raw pixel coordinate system used by the editor and masks.
        # Fresh RGB pixels strip EXIF orientation and all other source metadata.
        with (
            decoded.convert("RGBA") as rgba,
            Image.new("RGB", decoded.size, "white") as clean,
        ):
            clean.paste(rgba, mask=rgba.getchannel("A"))
            with BytesIO() as output:
                clean.save(output, format="PNG", compress_level=6)
                result = output.getvalue()
    if len(result) > MAX_ARTIFACT_BYTES:
        raise ValueError("Ein exportiertes Bild überschreitet die erlaubte Größe.")
    return result
