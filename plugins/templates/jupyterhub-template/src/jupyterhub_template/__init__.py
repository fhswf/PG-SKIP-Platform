"""Enhanced JupyterHub template plugin for the SKIP platform.

This plugin intentionally only contributes a template definition and starter
notebook metadata. It does not deploy Kubernetes resources itself. The platform
layer has to translate the returned ApplicationSpec into Kubernetes/JupyterHub
resources later.
"""

from __future__ import annotations

import re
from typing import ClassVar, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from skip_sdk import ApplicationSpec, Template
from skip_sdk.application_spec import CapabilityRequest
from skip_sdk.components import JupyterNotebook


EnabledDisabled = Literal["enabled", "disabled"]

BusinessUseCase = Literal[
    "controlling-reporting",
    "sales-forecasting",
    "production-quality",
    "procurement-inventory",
    "service-analytics",
    "machine-learning",
    "vision-prototype",
    "training-sandbox",
    "custom",
]

RuntimeImage = Literal[
    "quay.io/jupyter/minimal-notebook:latest",
    "quay.io/jupyter/scipy-notebook:latest",
    "quay.io/jupyter/datascience-notebook:latest",
    "quay.io/jupyter/pytorch-notebook:latest",
    "quay.io/jupyter/tensorflow-notebook:latest",
    "quay.io/jupyter/pyspark-notebook:latest",
    "custom",
]

PackageBundle = Literal[
    "minimal-python",
    "data-analysis-excel",
    "sql-bi-reporting",
    "machine-learning-classic",
    "deep-learning",
    "computer-vision",
    "optimization-operations-research",
    "geospatial-analysis",
    "nlp-text-analytics",
    "teaching",
]

UserProfilePreset = Literal[
    "xs-demo",
    "small-team",
    "standard-kmu",
    "power-users",
    "gpu-lab",
]

StorageMode = Literal[
    "per-user-pvc",
    "ephemeral",
    "shared-only",
]

StorageSize = Literal[
    "1Gi",
    "5Gi",
    "10Gi",
    "20Gi",
    "50Gi",
    "100Gi",
]

SharedStorageSize = Literal[
    "disabled",
    "10Gi",
    "50Gi",
    "100Gi",
    "250Gi",
    "500Gi",
]

AuthMode = Literal[
    "demo-no-auth",
    "dummy-password",
    "platform-sso-oauth",
    "ldap-active-directory-placeholder",
]

DataConnectorPreset = Literal[
    "none",
    "csv-excel-upload",
    "postgresql",
    "mysql-mariadb",
    "mssql",
    "s3-compatible",
    "erp-placeholder",
    "custom",
]

NetworkPolicyPreset = Literal[
    "restricted-no-internet",
    "internal-sources-only",
    "full-internet",
]

NotebookTemplateBundle = Literal[
    "recommended-for-use-case",
    "all-kmu-templates",
    "blank-only",
    "data-analysis",
    "machine-learning",
    "reporting-controlling",
    "operations-optimization",
    "vision-ai",
    "training",
]

BackupSchedule = Literal[
    "none",
    "daily",
    "weekly",
]

PodSecurityPreset = Literal[
    "baseline",
    "restricted",
]


class JupyterHubConfig(BaseModel):
    """Configuration shown to the user before deploying JupyterHub.

    The current SKIP platform can validate this Pydantic schema immediately.
    Rendering it into a rich form and converting the ApplicationSpec into real
    Kubernetes/JupyterHub resources are platform responsibilities.
    """

    # ── Basic application metadata ──────────────────────────────────────────
    app_name: str = Field(
        default="jupyterhub-kmu",
        min_length=3,
        max_length=40,
        description=(
            "Technical deployment name. Use lowercase letters, numbers and "
            "hyphens only."
        ),
        examples=["jupyterhub-kmu"],
    )
    display_name: str = Field(
        default="JupyterHub KMU Workspace",
        min_length=3,
        max_length=80,
        description="Name shown in the platform and the workspace UI.",
    )
    business_use_case: BusinessUseCase = Field(
        default="machine-learning",
        description=(
            "Primary business scenario. This presets the recommended notebook "
            "starter templates and packages."
        ),
    )

    # ── Runtime and packages ────────────────────────────────────────────────
    runtime_image: RuntimeImage = Field(
        default="quay.io/jupyter/datascience-notebook:latest",
        description="Base image for spawned JupyterLab user servers.",
    )
    custom_runtime_image: str = Field(
        default="",
        description=(
            "Optional image if runtime_image is 'custom', e.g. "
            "registry.example.local/analytics/jupyter:2026-06."
        ),
    )
    image_pull_policy: Literal["IfNotPresent", "Always"] = Field(
        default="IfNotPresent",
        description="Kubernetes imagePullPolicy for user server images.",
    )
    package_bundle: PackageBundle = Field(
        default="machine-learning-classic",
        description="Predefined Python package bundle for the notebook environment.",
    )
    extra_pip_packages: str = Field(
        default="",
        description=(
            "Optional comma-separated Python packages, e.g. "
            "plotly,xgboost,openpyxl. Heavy/system packages should be baked into "
            "a custom image instead."
        ),
    )
    startup_install_mode: Literal["image-only", "pip-on-startup-placeholder"] = Field(
        default="image-only",
        description=(
            "Recommended: image-only. The placeholder mode asks Team 2 to install "
            "additional packages during server startup for demo purposes."
        ),
    )

    # ── User/server quotas and profiles ─────────────────────────────────────
    default_user_profile: UserProfilePreset = Field(
        default="standard-kmu",
        description="Default resource profile shown to end users when they start a notebook.",
    )
    allow_user_profile_selection: EnabledDisabled = Field(
        default="enabled",
        description=(
            "If enabled, users can choose between resource profiles such as small, "
            "standard, power-user or GPU."
        ),
    )
    max_users: int = Field(
        default=25,
        ge=1,
        le=500,
        description="Soft maximum number of users for planning quotas and UI warnings.",
    )
    max_concurrent_servers: int = Field(
        default=10,
        ge=1,
        le=250,
        description="Soft maximum number of simultaneously running notebook servers.",
    )
    max_named_servers_per_user: int = Field(
        default=1,
        ge=0,
        le=5,
        description="Additional named servers per user. 0 disables named servers.",
    )
    cpu_guarantee: str = Field(
        default="1",
        description="CPU request/guarantee per default notebook server, e.g. 0.5, 1, 2.",
    )
    cpu_limit: str = Field(
        default="4",
        description="CPU limit per default notebook server, e.g. 1, 2, 4, 8.",
    )
    memory_guarantee: str = Field(
        default="2Gi",
        description="Memory request/guarantee per default notebook server.",
    )
    memory_limit: str = Field(
        default="8Gi",
        description="Memory limit per default notebook server.",
    )
    gpu_count: Literal["0", "1", "2"] = Field(
        default="0",
        description="Requested GPU count for the default profile. Requires Team 2 GPU support.",
    )

    # ── Storage and data access ─────────────────────────────────────────────
    storage_mode: StorageMode = Field(
        default="per-user-pvc",
        description="Persistent storage mode for user notebooks.",
    )
    user_storage_size: StorageSize = Field(
        default="20Gi",
        description="Persistent storage size per user if storage_mode is per-user-pvc.",
    )
    storage_class: str = Field(
        default="standard",
        description="Kubernetes StorageClass name. Team 2 maps this to cluster storage.",
    )
    shared_data_storage_size: SharedStorageSize = Field(
        default="50Gi",
        description="Optional shared data volume for read-only or team datasets.",
    )
    shared_data_mount_path: str = Field(
        default="/home/jovyan/shared",
        description="Mount path for shared company datasets.",
    )
    data_connector_preset: DataConnectorPreset = Field(
        default="csv-excel-upload",
        description="Requested data connector starter configuration.",
    )
    database_secret_name: str = Field(
        default="",
        description="Optional platform-managed secret name for database/S3 credentials.",
    )

    # ── Auth, security and network ──────────────────────────────────────────
    auth_mode: AuthMode = Field(
        default="platform-sso-oauth",
        description="Authentication mode requested from the platform.",
    )
    allowed_users: str = Field(
        default="",
        description="Optional comma-separated usernames allowed to access this workspace.",
    )
    admin_users: str = Field(
        default="",
        description="Optional comma-separated admin users for JupyterHub.",
    )
    network_policy: NetworkPolicyPreset = Field(
        default="internal-sources-only",
        description="Controls whether notebooks can reach the internet or only internal systems.",
    )
    pod_security: PodSecurityPreset = Field(
        default="restricted",
        description="Requested pod security baseline for generated Kubernetes resources.",
    )
    secrets_mode: Literal["none", "platform-managed", "external-secret-placeholder"] = Field(
        default="platform-managed",
        description="How credentials should be made available to user notebooks.",
    )

    # ── Lifecycle, collaboration and operations ─────────────────────────────
    idle_culling: EnabledDisabled = Field(
        default="enabled",
        description="Stop idle notebook servers to release CPU/RAM.",
    )
    cull_idle_timeout_minutes: int = Field(
        default=60,
        ge=10,
        le=1440,
        description="Stop servers after this many idle minutes.",
    )
    cull_max_age_hours: int = Field(
        default=0,
        ge=0,
        le=168,
        description=(
            "Optional hard runtime limit in hours. 0 disables max-age culling."
        ),
    )
    collaboration_mode: Literal["disabled", "jupyterlab-rtc"] = Field(
        default="disabled",
        description="Optional JupyterLab real-time collaboration mode.",
    )
    git_integration: EnabledDisabled = Field(
        default="enabled",
        description="Prepare Git extension/workflow metadata for notebooks.",
    )
    git_repository_url: str = Field(
        default="",
        description="Optional starter repository cloned into the workspace.",
    )
    git_branch: str = Field(
        default="main",
        description="Git branch to use for the starter repository.",
    )
    notebook_template_bundle: NotebookTemplateBundle = Field(
        default="recommended-for-use-case",
        description="Which starter notebooks end users can choose after app launch.",
    )
    sample_data_mode: Literal["none", "synthetic-demo-data", "company-upload-placeholder"] = Field(
        default="synthetic-demo-data",
        description="Whether starter notebooks should include safe demo data.",
    )
    export_formats: Literal["notebook-only", "html", "html-pdf", "html-pdf-excel"] = Field(
        default="html-pdf-excel",
        description="Requested report export formats for notebooks and dashboards.",
    )
    audit_logging: EnabledDisabled = Field(
        default="enabled",
        description="Request basic audit events for login, server start/stop and template selection.",
    )
    backup_schedule: BackupSchedule = Field(
        default="weekly",
        description="Requested backup cadence for user PVCs/shared data.",
    )
    ingress_enabled: EnabledDisabled = Field(
        default="enabled",
        description="Request external route/ingress for JupyterHub.",
    )
    ingress_host: str = Field(
        default="jupyterhub.local",
        description="Desired host name. Team 2 maps this to the platform ingress later.",
    )

    PACKAGE_PRESETS: ClassVar[dict[str, list[str]]] = {
        "minimal-python": ["ipykernel", "ipywidgets"],
        "data-analysis-excel": [
            "numpy",
            "pandas",
            "matplotlib",
            "seaborn",
            "openpyxl",
            "xlsxwriter",
            "pyarrow",
            "sqlalchemy",
            "plotly",
        ],
        "sql-bi-reporting": [
            "numpy",
            "pandas",
            "sqlalchemy",
            "psycopg2-binary",
            "pymysql",
            "pyodbc",
            "openpyxl",
            "plotly",
            "dash",
        ],
        "machine-learning-classic": [
            "numpy",
            "pandas",
            "matplotlib",
            "seaborn",
            "scikit-learn",
            "xgboost",
            "joblib",
            "shap",
            "optuna",
        ],
        "deep-learning": [
            "numpy",
            "pandas",
            "matplotlib",
            "torch",
            "torchvision",
            "tensorflow",
            "keras",
            "tensorboard",
        ],
        "computer-vision": [
            "numpy",
            "pandas",
            "matplotlib",
            "opencv-python",
            "pillow",
            "scikit-image",
            "torch",
            "torchvision",
        ],
        "optimization-operations-research": [
            "numpy",
            "pandas",
            "scipy",
            "scikit-learn",
            "ortools",
            "pulp",
            "networkx",
            "openpyxl",
        ],
        "geospatial-analysis": [
            "numpy",
            "pandas",
            "geopandas",
            "shapely",
            "folium",
            "pyproj",
            "rasterio",
        ],
        "nlp-text-analytics": [
            "numpy",
            "pandas",
            "scikit-learn",
            "nltk",
            "spacy",
            "sentence-transformers",
            "plotly",
        ],
        "teaching": [
            "numpy",
            "pandas",
            "matplotlib",
            "ipywidgets",
            "nbgrader",
            "RISE",
        ],
    }

    USE_CASE_DEFAULT_BUNDLE: ClassVar[dict[str, str]] = {
        "controlling-reporting": "reporting-controlling",
        "sales-forecasting": "data-analysis",
        "production-quality": "machine-learning",
        "procurement-inventory": "operations-optimization",
        "service-analytics": "data-analysis",
        "machine-learning": "machine-learning",
        "vision-prototype": "vision-ai",
        "training-sandbox": "training",
        "custom": "all-kmu-templates",
    }

    NOTEBOOK_TEMPLATES: ClassVar[list[dict[str, str]]] = [
        {
            "id": "blank-notebook",
            "bundle": "blank-only",
            "business_area": "Alle Bereiche",
            "label": "Leeres Notebook",
            "description": "Neutraler Startpunkt ohne Beispielcode.",
            "path": "notebook_templates/blank/blank.ipynb",
        },
        {
            "id": "excel-eda",
            "bundle": "data-analysis",
            "business_area": "Controlling / Einkauf / Vertrieb",
            "label": "Excel- und CSV-Datenanalyse",
            "description": "Daten laden, bereinigen, Kennzahlen bilden und visualisieren.",
            "path": "notebook_templates/data-analysis/excel_eda.ipynb",
        },
        {
            "id": "kpi-reporting-dashboard",
            "bundle": "reporting-controlling",
            "business_area": "Controlling / Geschäftsführung",
            "label": "KPI-Reporting und Management-Auswertung",
            "description": "Umsatz, Kosten, Marge und Abweichungen als wiederholbares Reporting.",
            "path": "notebook_templates/reporting/kpi_reporting_dashboard.ipynb",
        },
        {
            "id": "sales-demand-forecast",
            "bundle": "data-analysis",
            "business_area": "Vertrieb / Produktion / Disposition",
            "label": "Absatz- und Nachfrageprognose",
            "description": "Zeitreihen einlesen, Trends erkennen und einfache Prognosen erstellen.",
            "path": "notebook_templates/forecasting/demand_forecast.ipynb",
        },
        {
            "id": "ml-regression",
            "bundle": "machine-learning",
            "business_area": "Vertrieb / Einkauf / Kalkulation",
            "label": "Machine Learning: Regression",
            "description": "Preis-, Kosten- oder Durchlaufzeitprognose mit scikit-learn.",
            "path": "notebook_templates/machine-learning/regression.ipynb",
        },
        {
            "id": "ml-classification-quality",
            "bundle": "machine-learning",
            "business_area": "QM / Produktion / Service",
            "label": "Machine Learning: Klassifikation",
            "description": "Reklamations-, Qualitäts- oder Ausfallrisiken klassifizieren.",
            "path": "notebook_templates/machine-learning/classification_quality.ipynb",
        },
        {
            "id": "sql-erp-analysis",
            "bundle": "data-analysis",
            "business_area": "ERP / Warenwirtschaft / Einkauf",
            "label": "SQL-/ERP-Datenanalyse",
            "description": "Datenbankverbindung vorbereiten und ERP-Auszüge analysieren.",
            "path": "notebook_templates/sql/erp_database_analysis.ipynb",
        },
        {
            "id": "inventory-optimization",
            "bundle": "operations-optimization",
            "business_area": "Einkauf / Lager / Disposition",
            "label": "Bestands- und Nachbestelloptimierung",
            "description": "Meldebestand, Sicherheitsbestand und Reichweite berechnen.",
            "path": "notebook_templates/optimization/inventory_reorder.ipynb",
        },
        {
            "id": "vision-inspection",
            "bundle": "vision-ai",
            "business_area": "Produktion / QM",
            "label": "Vision AI: Bildprüfung vorbereiten",
            "description": "Bilddaten sichten, Labels strukturieren und Modelltraining vorbereiten.",
            "path": "notebook_templates/vision/image_inspection_placeholder.ipynb",
        },
        {
            "id": "training-intro-python",
            "bundle": "training",
            "business_area": "Schulung / Enablement",
            "label": "Schulungsnotebook: Python und Datenanalyse",
            "description": "Geführte Übungen für Fachbereiche ohne tiefe Programmiererfahrung.",
            "path": "notebook_templates/training/python_data_training.ipynb",
        },
    ]

    USER_PROFILE_PRESETS: ClassVar[dict[str, dict[str, object]]] = {
        "xs-demo": {
            "display_name": "XS Demo / Schulung",
            "description": "Sehr kleines Profil für Demos und kurze Schulungen.",
            "cpu_guarantee": "0.25",
            "cpu_limit": "1",
            "memory_guarantee": "512Mi",
            "memory_limit": "1Gi",
            "gpu_count": "0",
        },
        "small-team": {
            "display_name": "Small Team",
            "description": "Standardanalyse mit Excel/CSV und kleinen Datenmengen.",
            "cpu_guarantee": "0.5",
            "cpu_limit": "2",
            "memory_guarantee": "1Gi",
            "memory_limit": "4Gi",
            "gpu_count": "0",
        },
        "standard-kmu": {
            "display_name": "Standard KMU",
            "description": "Guter Default für Datenanalyse, Reporting und klassische ML-Prototypen.",
            "cpu_guarantee": "1",
            "cpu_limit": "4",
            "memory_guarantee": "2Gi",
            "memory_limit": "8Gi",
            "gpu_count": "0",
        },
        "power-users": {
            "display_name": "Power User / größere Daten",
            "description": "Mehr RAM/CPU für größere Tabellen und ML-Experimente.",
            "cpu_guarantee": "2",
            "cpu_limit": "8",
            "memory_guarantee": "4Gi",
            "memory_limit": "16Gi",
            "gpu_count": "0",
        },
        "gpu-lab": {
            "display_name": "GPU Lab / Deep Learning",
            "description": "Optionales Profil für Vision/Deep-Learning-Prototypen.",
            "cpu_guarantee": "2",
            "cpu_limit": "8",
            "memory_guarantee": "8Gi",
            "memory_limit": "32Gi",
            "gpu_count": "1",
        },
    }

    @field_validator("app_name")
    @classmethod
    def validate_app_name(cls, value: str) -> str:
        if not re.fullmatch(r"[a-z0-9]([a-z0-9-]{1,38}[a-z0-9])?", value):
            raise ValueError(
                "app_name must be DNS-safe: lowercase letters, numbers and hyphens only"
            )
        return value

    @field_validator("cpu_guarantee", "cpu_limit")
    @classmethod
    def validate_cpu_quantity(cls, value: str) -> str:
        if not re.fullmatch(r"\d+(\.\d+)?", value):
            raise ValueError("CPU values must be numeric, e.g. '0.5', '1', '2'")
        return value

    @field_validator("memory_guarantee", "memory_limit")
    @classmethod
    def validate_memory_quantity(cls, value: str) -> str:
        if not re.fullmatch(r"\d+(Mi|Gi)", value):
            raise ValueError("Memory values must use Kubernetes notation, e.g. '2Gi'")
        return value

    @field_validator("extra_pip_packages")
    @classmethod
    def validate_extra_pip_packages(cls, value: str) -> str:
        if not value:
            return value
        for package in _split_csv(value):
            if not re.fullmatch(r"[A-Za-z0-9_.-]+([<>=!~]=?.*)?", package):
                raise ValueError(f"Invalid package name/specifier: {package!r}")
        return value

    @field_validator("shared_data_mount_path")
    @classmethod
    def validate_mount_path(cls, value: str) -> str:
        if not value.startswith("/"):
            raise ValueError("Mount path must be absolute")
        return value

    @field_validator("custom_runtime_image")
    @classmethod
    def validate_custom_runtime_image(cls, value: str) -> str:
        if value and (" " in value or "://" in value):
            raise ValueError("custom_runtime_image must be a container image reference")
        return value

    @model_validator(mode="after")
    def validate_custom_image_required(self) -> "JupyterHubConfig":
        if self.runtime_image == "custom" and not self.custom_runtime_image:
            raise ValueError("custom_runtime_image is required when runtime_image is 'custom'")
        return self

    def resolved_runtime_image(self) -> str:
        return self.custom_runtime_image if self.runtime_image == "custom" else self.runtime_image

    def selected_packages(self) -> list[str]:
        packages = list(self.PACKAGE_PRESETS[self.package_bundle])
        packages.extend(_split_csv(self.extra_pip_packages))
        return sorted(dict.fromkeys(packages))

    def selected_notebook_templates(self) -> list[dict[str, str]]:
        bundle = self.notebook_template_bundle
        if bundle == "recommended-for-use-case":
            bundle = self.USE_CASE_DEFAULT_BUNDLE[self.business_use_case]  # type: ignore[assignment]

        if bundle == "all-kmu-templates":
            return list(self.NOTEBOOK_TEMPLATES)

        if bundle == "blank-only":
            return [t for t in self.NOTEBOOK_TEMPLATES if t["id"] == "blank-notebook"]

        selected = [t for t in self.NOTEBOOK_TEMPLATES if t["bundle"] == bundle]
        # Always include a blank fallback so users can start from scratch.
        blank = [t for t in self.NOTEBOOK_TEMPLATES if t["id"] == "blank-notebook"]
        return blank + selected

    def selected_profile_list(self) -> list[dict[str, object]]:
        if self.allow_user_profile_selection == "disabled":
            return [self._custom_default_profile()]

        profiles: list[dict[str, object]] = []
        for slug, preset in self.USER_PROFILE_PRESETS.items():
            profile = dict(preset)
            profile["slug"] = slug
            profile["default"] = slug == self.default_user_profile
            profile["image"] = self.resolved_runtime_image()
            profiles.append(profile)
        return profiles

    def _custom_default_profile(self) -> dict[str, object]:
        return {
            "slug": self.default_user_profile,
            "display_name": f"Fixed profile: {self.default_user_profile}",
            "description": "Single profile configured during deployment.",
            "default": True,
            "image": self.resolved_runtime_image(),
            "cpu_guarantee": self.cpu_guarantee,
            "cpu_limit": self.cpu_limit,
            "memory_guarantee": self.memory_guarantee,
            "memory_limit": self.memory_limit,
            "gpu_count": self.gpu_count,
        }

    def allowed_user_list(self) -> list[str]:
        return _split_csv(self.allowed_users)

    def admin_user_list(self) -> list[str]:
        return _split_csv(self.admin_users)


class JupyterHubTemplate(Template[JupyterHubConfig]):
    """SKIP template for a KMU-oriented JupyterHub/JupyterLab workspace."""

    @classmethod
    def name(cls) -> str:
        return "JupyterHub KMU Workspace"

    @classmethod
    def version(cls) -> str:
        return "0.2.0"

    @classmethod
    def description(cls) -> str:
        return (
            "Mehrbenutzerfähige JupyterHub/JupyterLab-Umgebung mit Quotas, "
            "Ressourcenprofilen, persistentem Speicher, Paket-Bundles, "
            "Datenquellen und KMU-Notebook-Vorlagen."
        )

    @classmethod
    def config_model(cls) -> type[JupyterHubConfig]:
        return JupyterHubConfig

    def build(self, config: JupyterHubConfig) -> ApplicationSpec:
        packages = config.selected_packages()
        notebook_templates = config.selected_notebook_templates()
        profile_list = config.selected_profile_list()

        notebook_component = JupyterNotebook(
            name=config.app_name,
            port=8888,
            packages=packages,
            cpu=config.cpu_limit,
            memory=config.memory_limit,
        )

        return ApplicationSpec(
            components=[notebook_component],
            capabilities=[
                CapabilityRequest(
                    type="jupyterhub",
                    config={
                        "display_name": config.display_name,
                        "business_use_case": config.business_use_case,
                        "base_url": f"/apps/{config.app_name}",
                        "runtime_image": config.resolved_runtime_image(),
                        "image_pull_policy": config.image_pull_policy,
                        "startup_install_mode": config.startup_install_mode,
                        "allow_named_servers": config.max_named_servers_per_user > 0,
                        "max_named_servers_per_user": config.max_named_servers_per_user,
                        "collaboration_mode": config.collaboration_mode,
                        "export_formats": config.export_formats,
                    },
                ),
                CapabilityRequest(
                    type="jupyterhub-singleuser-profiles",
                    config={
                        "enabled": config.allow_user_profile_selection == "enabled",
                        "default_profile": config.default_user_profile,
                        "profile_list": profile_list,
                        "max_users": config.max_users,
                        "max_concurrent_servers": config.max_concurrent_servers,
                        "default_resources": {
                            "cpu_guarantee": config.cpu_guarantee,
                            "cpu_limit": config.cpu_limit,
                            "memory_guarantee": config.memory_guarantee,
                            "memory_limit": config.memory_limit,
                            "gpu_count": config.gpu_count,
                        },
                    },
                ),
                CapabilityRequest(
                    type="persistent-storage",
                    config={
                        "mode": config.storage_mode,
                        "scope": "per-user" if config.storage_mode == "per-user-pvc" else config.storage_mode,
                        "size": config.user_storage_size,
                        "storage_class": config.storage_class,
                        "mount_path": "/home/jovyan/work",
                    },
                ),
                CapabilityRequest(
                    type="shared-data-volume",
                    config={
                        "enabled": config.shared_data_storage_size != "disabled",
                        "size": config.shared_data_storage_size,
                        "storage_class": config.storage_class,
                        "mount_path": config.shared_data_mount_path,
                        "recommended_access_mode": "ReadWriteMany",
                    },
                ),
                CapabilityRequest(
                    type="notebook-template-library",
                    config={
                        "bundle": config.notebook_template_bundle,
                        "business_use_case": config.business_use_case,
                        "templates": notebook_templates,
                        "sample_data_mode": config.sample_data_mode,
                        "catalog_path": "plugins/templates/jupyterhub-template/notebook_templates/catalog.yaml",
                    },
                ),
                CapabilityRequest(
                    type="python-package-bundle",
                    config={
                        "bundle": config.package_bundle,
                        "packages": packages,
                        "extra_pip_packages": _split_csv(config.extra_pip_packages),
                    },
                ),
                CapabilityRequest(
                    type="data-connectors",
                    config={
                        "preset": config.data_connector_preset,
                        "database_secret_name": config.database_secret_name,
                        "secrets_mode": config.secrets_mode,
                    },
                ),
                CapabilityRequest(
                    type="auth",
                    config={
                        "auth_mode": config.auth_mode,
                        "allowed_users": config.allowed_user_list(),
                        "admin_users": config.admin_user_list(),
                    },
                ),
                CapabilityRequest(
                    type="network-policy",
                    config={
                        "preset": config.network_policy,
                        "pod_security": config.pod_security,
                    },
                ),
                CapabilityRequest(
                    type="lifecycle-culling",
                    config={
                        "enabled": config.idle_culling == "enabled",
                        "idle_timeout_minutes": config.cull_idle_timeout_minutes,
                        "max_age_hours": config.cull_max_age_hours,
                    },
                ),
                CapabilityRequest(
                    type="git-integration",
                    config={
                        "enabled": config.git_integration == "enabled",
                        "repository_url": config.git_repository_url,
                        "branch": config.git_branch,
                    },
                ),
                CapabilityRequest(
                    type="observability",
                    config={
                        "audit_logging": config.audit_logging == "enabled",
                        "events": [
                            "login",
                            "server_start",
                            "server_stop",
                            "template_selected",
                            "profile_selected",
                        ],
                    },
                ),
                CapabilityRequest(
                    type="backup",
                    config={
                        "schedule": config.backup_schedule,
                        "targets": ["per-user-pvc", "shared-data-volume"],
                    },
                ),
                CapabilityRequest(
                    type="ingress",
                    config={
                        "enabled": config.ingress_enabled == "enabled",
                        "host": config.ingress_host,
                        "path": f"/apps/{config.app_name}",
                        "service_port": 8888,
                    },
                ),
            ],
        )


def _split_csv(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


__all__ = ["JupyterHubTemplate", "JupyterHubConfig"]
