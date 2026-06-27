from pathlib import Path

from templates.provider import DirectoryTemplateProvider, EntryPointTemplateProvider
from templates.renderer import Jinja2ManifestRenderer
from templates.repository import InMemoryTemplateRepository
from templates.service import TemplateService, ApplicationService
from templates.storage import InMemoryApplicationStorage


def get_template_service() -> TemplateService:
    templates_dir = Path(__file__).resolve().parents[2] / "plugins" / "templates"
    service = TemplateService(
        repository=InMemoryTemplateRepository(),
        provider=DirectoryTemplateProvider(templates_dir)
    )
    service.load_templates()
    return service

def get_application_service() -> ApplicationService:
    service = ApplicationService(
        application_storage=InMemoryApplicationStorage(),
    )
    return service

def get_manifest_renderer() -> Jinja2ManifestRenderer:
    templates_dir = Path(__file__).parent / "manifest_templates"
    return Jinja2ManifestRenderer(templates_dir=templates_dir)