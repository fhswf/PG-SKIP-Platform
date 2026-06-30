import asyncio
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel
from skip_sdk.application_spec import ApplicationSpec

from .definition import (
    TemplateDefinition,
    ApplicationDefinition,
    ApplicationState,
    DeploymentDefinition,
    DeploymentState,
)
from .renderer import ManifestRenderer
from .provider import TemplateProvider
from .repository import TemplateRepository
from .storage import ApplicationRepository, DeploymentRepository


class TemplateService:
    def __init__(
        self,
        provider: TemplateProvider,
        repository: TemplateRepository,
    ) -> None:
        self.provider = provider
        self.repository = repository

    def load_templates(self) -> None:
        for template in self.provider.discover():
            self.repository.add(template)
            
    def reload_templates(self) -> None:
        self.repository.clear()
        self.load_templates()

    def list_templates(self) -> list[TemplateDefinition]:
        return self.repository.list()

    def get_template(self, template_id: str) -> TemplateDefinition:
        return self.repository.get(template_id)

    def get_config_model(self, template_id: str) -> type[BaseModel]:
        template = self.repository.get(template_id)
        return template.config_model

    def validate_config(
        self,
        template_id: str,
        raw_config: dict[str, Any],
    ) -> BaseModel:
        template = self.repository.get(template_id)
        return template.config_model.model_validate(raw_config)

    def build(
        self,
        template_id: str,
        raw_config: dict[str, Any],
    ) -> ApplicationSpec:
        template = self.repository.get(template_id)

        config = template.config_model.model_validate(raw_config)

        instance = template.template_cls()

        return instance.build(config)

class ApplicationService:
    def __init__(
        self,
        application_repository: ApplicationRepository,
    ) -> None:
        self.application_repository = application_repository

    def create_application(self, template_id: str, application_name: str, config: dict[str, Any], spec: ApplicationSpec) -> ApplicationDefinition:
        app_name = application_name
        application = ApplicationDefinition(
            app_name=app_name,
            template_id=template_id,
            config=config,
            spec=spec,
        )
        self.application_repository.add(application)
        
        return self.application_repository.get(app_name)
    
    def list_applications(self) -> list[ApplicationDefinition]:
        return self.application_repository.list()
    
    def get_application(self, app_name: str) -> ApplicationDefinition:
        return self.application_repository.get(app_name)
    
    def delete_application(self, app_name: str) -> None:
        self.application_repository.delete(app_name)
    
    def update_application(self, app_name: str, updated_application: ApplicationDefinition) -> None:
        self.application_repository.update(app_name, updated_application)


class DeploymentService:
    def __init__(
        self,
        application_service: ApplicationService,
        deployment_repository: DeploymentRepository,
        renderer: ManifestRenderer,
    ) -> None:
        self.application_service = application_service
        self.deployment_repository = deployment_repository
        self.renderer = renderer

    def list_deployments(self) -> list[DeploymentDefinition]:
        return self.deployment_repository.list()
    
    def get_deployment(self, app_name: str) -> DeploymentDefinition:
        return self.deployment_repository.get(app_name)

    async def deploy_application(self, app_name: str) -> DeploymentDefinition:
        application = self.application_service.get_application(app_name)

        manifest = application.manifest or self.renderer.render(application)
        if not manifest.strip():
            raise ValueError(f"Application '{app_name}' produced no Kubernetes manifest")

        application.manifest = manifest
        application.state = ApplicationState.RENDERED
        self.application_service.update_application(app_name, application)

        deployment = DeploymentDefinition(
            app_name=app_name,
            manifest=manifest,
            url=f"http://{app_name}.local:8080/",
        )
        self.deployment_repository.add(deployment)

        asyncio.create_task(self._run_deployment(app_name))
        return deployment

    async def delete_deployment(self, app_name: str) -> None:
        deployment = self.deployment_repository.get(app_name)
        application = self.application_service.get_application(app_name)

        try:
            return_code, output = await self._delete_manifest(deployment.manifest)
            if return_code != 0:
                raise RuntimeError(f"kubectl delete failed: {output}")

            application.state = ApplicationState.STOPPED
            self.application_service.update_application(app_name, application)
            self.deployment_repository.delete(app_name)
        except Exception as exc:
            deployment.state = DeploymentState.FAILED
            deployment.error = str(exc)
            self.deployment_repository.update(app_name, deployment)
            raise

    async def _run_deployment(self, app_name: str) -> None:
        deployment = self.deployment_repository.get(app_name)
        application = self.application_service.get_application(app_name)

        deployment.state = DeploymentState.RUNNING
        deployment.started_at = datetime.now(timezone.utc)
        self.deployment_repository.update(app_name, deployment)

        try:
            return_code, output = await self._apply_manifest(deployment.manifest)
            deployment.exit_code = return_code
            deployment.output = output
            deployment.finished_at = datetime.now(timezone.utc)

            if return_code == 0:
                deployment.state = DeploymentState.SUCCEEDED
                application.state = ApplicationState.STARTED
            else:
                deployment.state = DeploymentState.FAILED
                deployment.error = output or "kubectl apply failed"
                application.state = ApplicationState.FAILED

            self.application_service.update_application(app_name, application)
            self.deployment_repository.update(app_name, deployment)
        except Exception as exc:
            deployment.state = DeploymentState.FAILED
            deployment.finished_at = datetime.now(timezone.utc)
            deployment.error = str(exc)
            application.state = ApplicationState.FAILED
            self.application_service.update_application(app_name, application)
            self.deployment_repository.update(app_name, deployment)

    async def _apply_manifest(self, manifest: str) -> tuple[int, str]:
        process = await asyncio.create_subprocess_exec(
            "kubectl",
            "apply",
            "-f",
            "-",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        stdout, _ = await process.communicate(manifest.encode("utf-8"))
        output = stdout.decode("utf-8", errors="replace").strip()
        return process.returncode, output
    
    async def _delete_manifest(self, manifest: str) -> tuple[int, str]:
        process = await asyncio.create_subprocess_exec(
            "kubectl",
            "delete",
            "-f",
            "-",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        stdout, _ = await process.communicate(manifest.encode("utf-8"))
        output = stdout.decode("utf-8", errors="replace").strip()
        return process.returncode, output