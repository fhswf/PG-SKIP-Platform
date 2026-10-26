"""Process boundaries shared by the queue worker and its isolated training job."""

import os
import signal
import subprocess
from pathlib import Path
from threading import Thread
from time import sleep

import psutil


def worker_environment(data_dir: Path) -> dict[str, str]:
    """Build a credential-free child environment, retaining device visibility and policy."""
    allowed = {
        "path",
        "systemroot",
        "windir",
        "comspec",
        "pathext",
        "temp",
        "tmp",
        "lang",
        "lc_all",
        "ld_library_path",
        "vision_device",
        "vision_storage_size",
        "cuda_visible_devices",
        "nvidia_visible_devices",
        "nvidia_driver_capabilities",
    }
    environment = {
        key: value for key, value in os.environ.items() if key.lower() in allowed
    }
    environment.update(
        {
            "USER": "vision-worker",
            "USERNAME": "vision-worker",
            "LOGNAME": "vision-worker",
            "HOME": str(data_dir),
            "USERPROFILE": str(data_dir),
            "PYTHONUNBUFFERED": "1",
            "PYTHONIOENCODING": "utf-8",
            "YOLO_AUTOINSTALL": "false",
            "YOLO_OFFLINE": "true",
        }
    )
    return environment


def stop_process(process: subprocess.Popen) -> None:
    """Terminate an owned process group/tree and wait so jobs cannot outlive their owner."""
    if process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            timeout=10,
        )
    else:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            return
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        if os.name != "nt":
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        else:
            process.kill()
        process.wait(timeout=5)


def watch_parent(pid: int, created: float) -> None:
    """A crashed queue worker must not leave an unowned training process alive."""

    def watch() -> None:
        while True:
            try:
                parent = psutil.Process(pid)
                alive = parent.create_time() == created and parent.is_running()
            except psutil.Error:
                alive = False
            if not alive:
                if os.name != "nt":
                    os.killpg(os.getpgrp(), signal.SIGKILL)
                else:
                    for child in psutil.Process().children(recursive=True):
                        try:
                            child.kill()
                        except psutil.Error:
                            pass
                    os._exit(1)
            sleep(1)

    Thread(target=watch, daemon=True, name="training-parent-watch").start()
