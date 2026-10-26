"""Supervise Streamlit and the single training worker as one deployed app."""

import os
import signal
import subprocess
import sys
from pathlib import Path
from threading import Event

from filelock import FileLock, Timeout

from vision_workbench.auth.config import (
    AuthenticationConfigurationError,
    prepare_authentication,
)
from vision_workbench.core.config import Settings
from vision_workbench.inference.service import clean_inference_storage
from vision_workbench.infrastructure.processes import stop_process, worker_environment


def main() -> None:
    """Prepare authentication, supervise UI/worker children and stop both when either exits."""
    settings = Settings.from_env()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    try:
        with FileLock(str(settings.data_dir / ".inference.lock"), timeout=0):
            clean_inference_storage(settings.data_dir)
    except Timeout:
        pass
    try:
        auth_path = prepare_authentication(settings)
    except AuthenticationConfigurationError as exc:
        # Only our fixed, credential-free configuration messages are exposed.
        print(f"Anmeldungsstart abgebrochen: {exc}", file=sys.stderr)
        raise SystemExit(1) from None
    except (OSError, Timeout):
        print(
            "Authentication startup configuration unavailable; app access remains closed.",
            file=sys.stderr,
        )
        raise SystemExit(1) from None
    stopped = Event()
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda *_: stopped.set())
    children = []
    exit_code = 0
    try:
        children.append(
            subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "vision_workbench.training.worker",
                    str(settings.data_dir),
                ],
                env=worker_environment(settings.data_dir),
                start_new_session=os.name != "nt",
            )
        )
        app = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/app/app.py")
        children.append(
            subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "streamlit",
                    "run",
                    str(app),
                    "--server.address=0.0.0.0",
                    "--server.port=8501",
                    "--server.headless=true",
                    "--server.maxUploadSize=512",
                    "--browser.gatherUsageStats=false",
                    *(["--secrets.files", str(auth_path)] if auth_path else []),
                ],
                start_new_session=os.name != "nt",
            )
        )
        while not stopped.wait(0.5):
            if any(child.poll() is not None for child in children):
                exit_code = 1
                break
    finally:
        for child in reversed(children):
            stop_process(child)
        if auth_path is not None:
            auth_path.unlink(missing_ok=True)
            auth_path.parent.rmdir()
    raise SystemExit(exit_code)


if __name__ == "__main__":
    main()
