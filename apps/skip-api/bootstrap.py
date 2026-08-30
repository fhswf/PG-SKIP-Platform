# import os
# from pathlib import Path
#
# from templates.provider import DirectoryTemplateProvider, EntryPointTemplateProvider
# from templates.renderer import Jinja2ManifestRenderer
# from templates.repository import InMemoryTemplateRepository
# from templates.service import TemplateService, ApplicationService, DeploymentService
# from templates.storage import InMemoryApplicationRepository, InMemoryDeploymentRepository
#
#
# _application_repository = InMemoryApplicationRepository()
# _application_service = ApplicationService(
#     application_repository=_application_repository,
# )
# _deployment_repository = InMemoryDeploymentRepository()
# _deployment_service: DeploymentService | None = None
#
#
# def get_template_service() -> TemplateService:
#     templates_dir = Path(
#         os.environ.get(
#             "TEMPLATES_DIR",
#             Path(__file__).resolve().parents[2] / "plugins" / "templates",
#         )
#     )
#     service = TemplateService(
#         repository=InMemoryTemplateRepository(),
#         provider=DirectoryTemplateProvider(templates_dir)
#     )
#     service.load_templates()
#     return service
#
# def get_application_service() -> ApplicationService:
#     return _application_service
#
# def get_manifest_renderer() -> Jinja2ManifestRenderer:
#     templates_dir = Path(__file__).parent / "manifest_templates"
#     return Jinja2ManifestRenderer(templates_dir=templates_dir)
#
# def get_deployment_service() -> DeploymentService:
#     global _deployment_service
#
#     if _deployment_service is None:
#         _deployment_service = DeploymentService(
#             application_service=_application_service,
#             deployment_repository=_deployment_repository,
#             renderer=get_manifest_renderer(),
#         )
#
#     return _deployment_service
