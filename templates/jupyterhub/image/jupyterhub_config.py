import os
import re
import shlex
import sys

from kubespawner import KubeSpawner
from oauthenticator.generic import GenericOAuthenticator


PROFILE_DEFINITIONS = {
    "python-basic": {
        "display_name": "Python Basic",
        "description": "Kleine Python-Umgebung für Notebooks und Skripte",
        "image": "jupyterhub-singleuser-basic:0.2.1",
        "collaboration_image": "jupyterhub-singleuser-basic-collaboration:0.3.0",
        "cpu_limit": 1,
        "mem_limit": "2G",
    },
    "data-analysis": {
        "display_name": "Data Analysis",
        "description": "Datenanalyse mit pandas, NumPy und SciPy",
        "image": "jupyterhub-singleuser-analytics:0.2.1",
        "collaboration_image": "jupyterhub-singleuser-analytics-collaboration:0.3.0",
        "cpu_limit": 2,
        "mem_limit": "4G",
    },
    "machine-learning": {
        "display_name": "Machine Learning",
        "description": "Data-Science-Umgebung für klassische ML-Prototypen",
        "image": "jupyterhub-singleuser-ml:0.2.1",
        "collaboration_image": "jupyterhub-singleuser-ml-collaboration:0.3.0",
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

# Samples werden nur beim ersten Start kopiert und nie ueberschrieben.
# Hier kann pro Runtime-Profil festgelegt werden, welche Dateien Benutzer erhalten.
SAMPLE_FILES_BY_PROFILE = {
    "python-basic": ["Kalkulation.py"],
    "data-analysis": ["Kalkulation.py", "Analyse.py"],
    "machine-learning": ["Analyse.py"],
}
auth_mode = os.getenv("AUTH_MODE", "dummy").strip().lower()
if auth_mode not in {"dummy", "authentik"}:
    raise ValueError(f"Unknown AUTH_MODE {auth_mode!r}")
collaboration_enabled_raw = os.getenv("COLLABORATION_ENABLED", "false").strip().lower()
if collaboration_enabled_raw not in {"true", "false"}:
    raise ValueError("COLLABORATION_ENABLED must be true or false")
collaboration_enabled = collaboration_enabled_raw == "true"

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

c.Authenticator.admin_users = admin_users

if auth_mode == "authentik":
    authentik_url = os.environ["AUTHENTIK_URL"].rstrip("/")
    public_url = os.environ["JUPYTERHUB_PUBLIC_URL"].rstrip("/")
    application_slug = os.getenv("AUTHENTIK_APPLICATION_SLUG", "jupyterhub")
    allowed_groups = {
        group.strip()
        for group in os.getenv("AUTHENTIK_ALLOWED_GROUPS", "").split(",")
        if group.strip()
    }
    admin_groups = {
        group.strip()
        for group in os.getenv("AUTHENTIK_ADMIN_GROUPS", "").split(",")
        if group.strip()
    }

    c.JupyterHub.authenticator_class = GenericOAuthenticator
    c.GenericOAuthenticator.client_id = os.environ["AUTHENTIK_CLIENT_ID"]
    c.GenericOAuthenticator.client_secret = os.environ["AUTHENTIK_CLIENT_SECRET"]
    c.GenericOAuthenticator.oauth_callback_url = (
        f"{public_url}{base_url}hub/oauth_callback"
    )
    c.GenericOAuthenticator.authorize_url = f"{authentik_url}/application/o/authorize/"
    c.GenericOAuthenticator.token_url = f"{authentik_url}/application/o/token/"
    c.GenericOAuthenticator.userdata_url = f"{authentik_url}/application/o/userinfo/"
    c.GenericOAuthenticator.username_claim = "preferred_username"
    c.GenericOAuthenticator.scope = ["openid", "profile", "email"]
    c.GenericOAuthenticator.login_service = "authentik"
    c.GenericOAuthenticator.auto_login = True
    c.GenericOAuthenticator.manage_groups = True
    c.GenericOAuthenticator.auth_state_groups_key = "oauth_user.groups"
    c.GenericOAuthenticator.admin_groups = admin_groups
    c.GenericOAuthenticator.allowed_groups = allowed_groups
    c.GenericOAuthenticator.allow_all = not allowed_groups
    c.GenericOAuthenticator.logout_redirect_url = (
        f"{authentik_url}/application/o/{application_slug}/end-session/"
    )
else:
    from jupyterhub.auth import DummyAuthenticator

    c.JupyterHub.authenticator_class = DummyAuthenticator
    c.Authenticator.allow_all = True
    c.DummyAuthenticator.password = os.getenv(
        "JUPYTERHUB_SHARED_PASSWORD", "changeme"
    )

c.KubeSpawner.namespace = namespace
c.KubeSpawner.service_account = f"{release_name}-user"
c.KubeSpawner.automount_service_account_token = False
c.KubeSpawner.pod_security_context = {"fsGroup": 100, "runAsNonRoot": True}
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
    {"name": "home", "mountPath": "/home/jovyan/work"},
    {"name": "demo-content", "mountPath": "/opt/skip-demo", "readOnly": True},
]
c.KubeSpawner.volumes.append(
    {"name": "demo-content", "configMap": {"name": f"{release_name}-demo"}}
)
c.KubeSpawner.environment = {
    "LANG": "de_DE.UTF-8",
    "LC_ALL": "de_DE.UTF-8",
    "JUPYTERLAB_SETTINGS_DIR": "/home/jovyan/work/.jupyterlab-settings",
}


def runtime_image(profile_slug: str) -> str:
    image_key = "collaboration_image" if collaboration_enabled else "image"
    return PROFILE_DEFINITIONS[profile_slug][image_key]


def workspace_init_containers(profile_slug: str) -> list[dict]:
    sample_copies = " ".join(
        f"test -e /home/jovyan/work/{shlex.quote(filename)} || "
        f"cp /opt/skip-samples/{shlex.quote(filename)} "
        f"/home/jovyan/work/{shlex.quote(filename)};"
        for filename in SAMPLE_FILES_BY_PROFILE[profile_slug]
    )
    return [{
        "name": "initialize-workspace",
        "image": runtime_image(profile_slug),
        "imagePullPolicy": "IfNotPresent",
        "command": ["sh", "-c"],
        "args": [
            "set -eu; "
            "mkdir -p /home/jovyan/work/.jupyterlab-settings/@jupyterlab/translation-extension; "
            "test -e /home/jovyan/work/Willkommen.ipynb || "
            "cp /opt/skip-demo/Willkommen.ipynb /home/jovyan/work/Willkommen.ipynb; "
            "language_settings=/home/jovyan/work/.jupyterlab-settings/@jupyterlab/translation-extension/plugin.jupyterlab-settings; "
            "if test ! -e \"$language_settings\" || grep -q '\"locale\": \"de-DE\"' \"$language_settings\"; then "
            "cp /opt/skip-demo/de_DE.jupyterlab-settings \"$language_settings\"; fi; "
            + sample_copies
        ],
        "volumeMounts": c.KubeSpawner.volume_mounts,
        "resources": {
            "requests": {"cpu": "1m", "memory": "2Mi"},
        },
        "securityContext": {
            "runAsUser": 1000,
            "runAsGroup": 100,
            "runAsNonRoot": True,
            "allowPrivilegeEscalation": False,
            "capabilities": {"drop": ["ALL"]},
        },
    }]


c.KubeSpawner.profile_list = [
    {
        "display_name": PROFILE_DEFINITIONS[slug]["display_name"],
        "description": PROFILE_DEFINITIONS[slug]["description"],
        "slug": slug,
        "kubespawner_override": {
            "image": runtime_image(slug),
            "cpu_limit": PROFILE_DEFINITIONS[slug]["cpu_limit"],
            "mem_limit": PROFILE_DEFINITIONS[slug]["mem_limit"],
            "init_containers": workspace_init_containers(slug),
            "args": (
                ["--YDocExtension.disable_rtc=False"]
                if collaboration_enabled
                else []
            ),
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
