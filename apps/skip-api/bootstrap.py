from pathlib import Path

from templates.provider import DirectoryTemplateProvider, EntryPointTemplateProvider
from templates.repository import InMemoryTemplateRepository
from templates.service import TemplateService


def get_template_service() -> TemplateService:
    templates_dir = Path(__file__).resolve().parents[2] / "plugins" / "templates"
    service = TemplateService(
        repository=InMemoryTemplateRepository(),
        provider=DirectoryTemplateProvider(templates_dir),
    )
    service.load_templates()
    return service
