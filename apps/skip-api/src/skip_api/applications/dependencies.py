import os
from functools import lru_cache

from ..catalog.dependencies import DEFAULT_CHARTS_DIR, get_catalog_service
from .claims import KubernetesClaimReader
from .provisioner import HelmApplicationProvisioner
from .repository import InMemoryApplicationRepository
from .service import ApplicationService


@lru_cache(maxsize=1)
def get_application_service() -> ApplicationService:

    namespace = os.environ.get("APPLICATIONS_NAMESPACE", "default")

    return ApplicationService(
        catalog=get_catalog_service(),
        repository=InMemoryApplicationRepository(),
        provisioner=HelmApplicationProvisioner(
            charts_directory=DEFAULT_CHARTS_DIR,
            namespace=namespace,
        ),
        claims=KubernetesClaimReader(namespace),
    )
