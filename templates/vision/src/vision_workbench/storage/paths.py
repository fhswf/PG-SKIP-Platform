"""Confine dataset and model paths to their data root."""

from pathlib import Path


def confined_path(root: Path, relative: Path) -> Path:
    """Confine dataset/model artifacts to the data root and reject symlinks/junctions."""
    path = root / relative
    if (
        relative.is_absolute()
        or ".." in relative.parts
        or not path.resolve().is_relative_to(root.resolve())
    ):
        raise ValueError("Ungültiger Datensatzpfad.")
    for part in (path, *path.parents):
        if part == root:
            break
        if part.is_symlink() or part.is_junction():
            raise ValueError("Verknüpfungen sind in Datensätzen nicht erlaubt.")
    return path
