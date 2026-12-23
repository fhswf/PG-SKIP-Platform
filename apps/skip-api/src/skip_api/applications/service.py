from uuid import UUID

from ..catalog.service import CatalogService
from .dtos import CreateApplicationRequest
from .claims import ClaimReader, ClaimStatus, NoClaimReader
from .models import AppInstance, ApplicationStatus, ApplicationView, release_name
from .provisioner import ApplicationProvisioner, ProvisioningError
from .repository import ApplicationRepository


class ApplicationNameConflictError(Exception):
    """Der Name ist schon vergeben; er bestimmt den Hostnamen der App."""


class ApplicationService:

    def __init__(
        self,
        catalog: CatalogService,
        repository: ApplicationRepository,
        provisioner: ApplicationProvisioner,
        claims: ClaimReader | None = None,
    ):
        self.catalog = catalog
        self.repository = repository
        self.provisioner = provisioner
        self.claims = claims or NoClaimReader()

    async def create_application(
        self,
        request: CreateApplicationRequest,
    ) -> AppInstance | None:

        if any(
            existing.name == request.name
            for existing in await self.repository.list()
        ):
            raise ApplicationNameConflictError(request.name)

        plan = await self.catalog.create_instantiation_plan(
            template_id=request.template_id,
            values=request.values,
        )

        if plan is None:
            return None

        application = AppInstance(
            name=request.name,
            plan=plan,
        )

        await self.repository.save(application)

        return application

    async def provision_application(self, application_id: UUID) -> None:

        application = await self.repository.get(application_id)

        if application is None:
            return

        await self._set_status(application, ApplicationStatus.PROVISIONING)

        try:
            await self.provisioner.provision(application)
        except ProvisioningError as error:
            await self._set_status(
                application,
                ApplicationStatus.FAILED,
                error=str(error),
            )
            return

        await self._set_status(application, ApplicationStatus.DEPLOYED)

    async def delete_application(self, application_id: UUID) -> bool:

        application = await self.repository.get(application_id)

        if application is None:
            return False

        await self.provisioner.deprovision(application)
        await self.repository.delete(application_id)

        return True

    async def list_applications(self) -> list[AppInstance]:
        return await self.repository.list()

    async def get_application(
        self,
        application_id: UUID,
    ) -> AppInstance | None:
        return await self.repository.get(application_id)

    async def describe_applications(self) -> list[ApplicationView]:
        applications = await self.repository.list()
        claims = await self.claims.claims_by_release() if applications else {}

        return [self._view(a, claims.get(release_name(a), [])) for a in applications]

    async def describe_application(
        self,
        application_id: UUID,
    ) -> ApplicationView | None:
        application = await self.repository.get(application_id)

        if application is None:
            return None

        claims = await self.claims.claims_by_release()

        return self._view(application, claims.get(release_name(application), []))

    @staticmethod
    def _view(application: AppInstance, claims: list[ClaimStatus]) -> ApplicationView:
        url = next(
            (
                claim.outputs.get("url")
                for claim in claims
                if claim.capability == "http-exposure" and claim.phase == "Ready"
            ),
            None,
        )

        return ApplicationView(**application.model_dump(), claims=claims, url=url)

    async def _set_status(
        self,
        application: AppInstance,
        status: ApplicationStatus,
        error: str | None = None,
    ) -> None:

        await self.repository.save(
            application.model_copy(update={"status": status, "error": error})
        )
