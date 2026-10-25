"""Process-local compatibility adapter for kagglehub 1.0.2.

Use its official dataset_download API, but retain the downloaded ZIP for our
bounded importer instead of kagglehub's unrestricted automatic extraction.
Only this disposable process changes library hooks; the Streamlit process does
not import kagglehub or change shared credentials, environment or log handlers.
"""

import json
import logging
import os
import shutil
import sys
from importlib.metadata import version
from pathlib import Path


class DownloadTooLarge(Exception):
    """Signal a safe size-limit status to the parent without SDK exception details."""

    pass


class InsufficientStorage(Exception):
    """Signal a storage shortage without exposing private paths."""


def download(handle: str, root: Path, maximum: int) -> None:
    """Use pinned SDK hooks inside this disposable worker to retain a bounded ZIP."""
    if version("kagglehub") != "1.0.2" or version("kagglesdk") != "0.1.37":
        raise RuntimeError("Unsupported Kagglehub adapter version")
    import kagglehub
    from kagglehub import clients, http_resolver
    from kagglehub.config import KaggleApiCredentials
    from kagglesdk import kaggle_http_client

    logging.disable(logging.CRITICAL)
    token = os.environ.get("KAGGLE_API_TOKEN") or None
    # Neither user home files nor legacy credentials are an implicit login.
    credentials = KaggleApiCredentials(api_key=token) if token else None
    clients.get_kaggle_credentials = lambda: credentials
    kaggle_http_client.get_access_token_from_env = lambda: (token, "environment")
    kaggle_http_client._get_apikey_creds = lambda: None

    original_download = http_resolver.download_file
    resolved = None
    downloaded = None
    captured = False
    output = root / "download"

    def bounded_download(response, out_file, resource_handle, *args, **kwargs):
        nonlocal resolved, downloaded
        path = Path(out_file).resolve()
        if downloaded is not None or path.parent != output or path.exists():
            raise RuntimeError("Unexpected download path")
        resolved = str(resource_handle)
        downloaded = path
        original_chunks = response.iter_content
        total = 0
        next_space_check = 0

        def chunks(*chunk_args, **chunk_kwargs):
            nonlocal total, next_space_check
            for chunk in original_chunks(*chunk_args, **chunk_kwargs):
                total += len(chunk)
                if total > maximum:
                    raise DownloadTooLarge
                if total >= next_space_check:
                    if shutil.disk_usage(root).free < 256 * 1024**2 + len(chunk):
                        raise InsufficientStorage
                    next_space_check = total + 16 * 1024**2
                yield chunk

        try:
            declared = response.headers.get("Content-Length")
            if declared is not None and int(declared) > maximum:
                raise DownloadTooLarge
            response.iter_content = chunks
            return original_download(
                response, out_file, resource_handle, *args, **kwargs
            )
        finally:
            response.close()

    def retain_archive(archive_path, out_path):
        nonlocal captured
        path = Path(archive_path).resolve()
        if captured or path != downloaded or Path(out_path).resolve() != output:
            raise RuntimeError("Unexpected extraction")
        if path.stat().st_size > maximum:
            raise DownloadTooLarge
        with path.open("rb") as source:
            if source.read(4) != b"PK\x03\x04":
                raise RuntimeError("Not a dataset ZIP")
        os.link(path, root / "dataset.zip")
        captured = True

    http_resolver.download_file = bounded_download
    http_resolver._extract_archive = retain_archive
    # No path=, model, notebook, package or load/evaluate API is used.
    result = kagglehub.dataset_download(handle, output_dir=str(output))
    if not captured or not resolved or Path(result).resolve() != output:
        raise RuntimeError("Dataset download did not produce an archive")
    (root / "result.json").write_text(
        json.dumps({"reference": resolved}), encoding="utf-8"
    )


def main() -> int:
    """Translate private SDK errors into parent-readable exit codes without logging URLs."""
    try:
        handle, directory, maximum = sys.argv[1:]
        download(handle, Path(directory).resolve(), int(maximum))
    except DownloadTooLarge:
        return 2
    except InsufficientStorage:
        return 3
    except Exception:
        # Raw SDK exceptions can contain signed URLs or credentials. The parent
        # receives only a status code; stdout/stderr are also discarded there.
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
