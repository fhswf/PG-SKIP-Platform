import os
import re
import sys

from jupyterhub.auth import DummyAuthenticator
from kubespawner import KubeSpawner


PROFILE_DEFINITIONS = {
    "python-basic": {
        "display_name": "Python Basic",
        "description": "Kleine Python-Umgebung für Notebooks und Skripte",
        "image": "quay.io/jupyter/minimal-notebook:latest",
        "cpu_limit": 1,
        "mem_limit": "2G",
    },
    "data-analysis": {
        "display_name": "Data Analysis",
        "description": "Datenanalyse mit pandas, NumPy und SciPy",
        "image": "quay.io/jupyter/scipy-notebook:latest",
        "cpu_limit": 2,
        "mem_limit": "4G",
    },
    "machine-learning": {
        "display_name": "Machine Learning",
        "description": "Data-Science-Umgebung für klassische ML-Prototypen",
        "image": "quay.io/jupyter/datascience-notebook:latest",
        "cpu_limit": 4,
        "mem_limit": "8G",
    },
}

PROFILE_SETS = {
    "basic": ["python-basic"],
    "analytics": ["python-basic", "data-analysis"],
    "all": ["python-basic", "data-analysis", "machine-learning"],
}


def env_int(name: str, default: int, minimum: int = 0) -> int:
    raw = os.getenv(name, str(default)).strip()
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer, got {raw!r}") from exc
    if value < minimum:
        raise ValueError(f"{name} must be at least {minimum}, got {value}")
    return value


profile_set = os.getenv("PROFILE_SET", "basic")
if profile_set not in PROFILE_SETS:
    raise ValueError(f"Unknown PROFILE_SET {profile_set!r}")

storage_size = os.getenv("STORAGE_SIZE", "10Gi")
if not re.fullmatch(r"[1-9][0-9]*(Mi|Gi|Ti)", storage_size):
    raise ValueError(f"Invalid STORAGE_SIZE {storage_size!r}")

namespace = os.getenv("POD_NAMESPACE", "default")
release_name = os.getenv("RELEASE_NAME", "jupyterhub")
base_url = os.getenv("JUPYTERHUB_BASE_URL", f"/apps/{release_name}/")
idle_timeout = env_int("IDLE_TIMEOUT_MINUTES", 60)
max_active_servers = env_int("MAX_ACTIVE_SERVERS", 10)
start_timeout_seconds = env_int("START_TIMEOUT_SECONDS", 300, 30)
admin_users = {
    user.strip()
    for user in os.getenv("JUPYTERHUB_ADMIN_USERS", "admin").split(",")
    if user.strip()
}

c.JupyterHub.bind_url = "http://:8000"
c.JupyterHub.base_url = base_url
c.JupyterHub.hub_bind_url = "http://0.0.0.0:8081"
c.JupyterHub.hub_connect_url = os.getenv(
    "HUB_CONNECT_URL", f"http://{release_name}-hub:8081"
)
c.JupyterHub.cookie_secret_file = "/data/jupyterhub_cookie_secret"
c.JupyterHub.db_url = "sqlite:////data/jupyterhub.sqlite"
c.JupyterHub.spawner_class = KubeSpawner
c.JupyterHub.active_server_limit = max_active_servers

c.JupyterHub.authenticator_class = DummyAuthenticator
c.Authenticator.allow_all = True
c.Authenticator.admin_users = admin_users
c.DummyAuthenticator.password = os.environ["JUPYTERHUB_DUMMY_PASSWORD"]

c.KubeSpawner.namespace = namespace
c.KubeSpawner.service_account = f"{release_name}-hub"
c.KubeSpawner.default_url = "/lab"
c.KubeSpawner.http_timeout = min(120, max(30, start_timeout_seconds))
c.KubeSpawner.start_timeout = start_timeout_seconds
c.KubeSpawner.delete_stopped_pods = True
c.KubeSpawner.storage_pvc_ensure = True
c.KubeSpawner.storage_capacity = storage_size
c.KubeSpawner.pvc_name_template = f"{release_name}-user-{{username}}"
c.KubeSpawner.volumes = [
    {
        "name": "home",
        "persistentVolumeClaim": {"claimName": f"{release_name}-user-{{username}}"},
    }
]
c.KubeSpawner.volume_mounts = [
    {"name": "home", "mountPath": "/home/jovyan/work"}
]
c.KubeSpawner.profile_list = [
    {
        "display_name": PROFILE_DEFINITIONS[slug]["display_name"],
        "description": PROFILE_DEFINITIONS[slug]["description"],
        "slug": slug,
        "kubespawner_override": {
            "image": PROFILE_DEFINITIONS[slug]["image"],
            "cpu_limit": PROFILE_DEFINITIONS[slug]["cpu_limit"],
            "mem_limit": PROFILE_DEFINITIONS[slug]["mem_limit"],
        },
    }
    for slug in PROFILE_SETS[profile_set]
]

if idle_timeout > 0:
    c.JupyterHub.services = [
        {
            "name": "idle-culler",
            "admin": True,
            "command": [
                sys.executable,
                "-m",
                "jupyterhub_idle_culler",
                f"--timeout={idle_timeout * 60}",
                "--cull-every=60",
                "--cull-users=False",
            ],
        }
    ]
