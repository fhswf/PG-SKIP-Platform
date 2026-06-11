import importlib
import logging
import sys
from importlib.metadata import entry_points
from inspect import getmembers, isclass
from pathlib import Path
from typing import Iterable, Protocol

from skip_sdk import Template

from .definition import TemplateDefinition
from .errors import InvalidTemplatePluginError

TEMPLATES_ENTRY_POINT_GROUP = "skip.templates"


class TemplateProvider(Protocol):
    def discover(self) -> Iterable[TemplateDefinition]: ...


class EntryPointTemplateProvider:
    def __init__(self, group: str = TEMPLATES_ENTRY_POINT_GROUP) -> None:
        self.group = group

    def discover(self) -> Iterable[TemplateDefinition]:
        for entry_point in entry_points(group=self.group):
            print(f"Found templates: {entry_point}")
            obj = entry_point.load()

            if not isclass(obj):
                raise InvalidTemplatePluginError(
                    f"Template plugin {entry_point.name!r} must point to a class"
                )

            if not issubclass(obj, Template):
                raise InvalidTemplatePluginError(
                    f"Template plugin {entry_point.name!r} must subclass Template"
                )

            yield TemplateDefinition(
                id=entry_point.name,
                template_cls=obj,
            )


class StaticTemplateProvider:
    """
    Useful for tests or built-in templates.
    """

    def __init__(self, templates: Iterable[TemplateDefinition]) -> None:
        self.templates = list(templates)

    def discover(self) -> Iterable[TemplateDefinition]:
        return self.templates


logger = logging.getLogger(__name__)


class DirectoryTemplateProvider:
    """Entdeckt Templates aus einem Ordner statt aus installierten Entry Points.

    Erwartet pro Template ein Package-Verzeichnis (mit __init__.py),
    das mindestens eine Template-Subklasse exportiert.
    """

    def __init__(self, templates_dir: Path) -> None:
        self.templates_dir = Path(templates_dir)

    def discover(self) -> Iterable[TemplateDefinition]:
        for plugin_dir in sorted(self.templates_dir.iterdir()):
            if not plugin_dir.is_dir():
                continue

            # Flat layout: plugin_dir itself is the package
            if (plugin_dir / "__init__.py").exists():
                if str(self.templates_dir) not in sys.path:
                    sys.path.insert(0, str(self.templates_dir))
                yield from self._load(plugin_dir)
                continue

            # src layout: plugin_dir/src/<package>/
            src_dir = plugin_dir / "src"
            if src_dir.is_dir():
                for pkg_dir in sorted(src_dir.iterdir()):
                    if pkg_dir.is_dir() and (pkg_dir / "__init__.py").exists():
                        if str(src_dir) not in sys.path:
                            sys.path.insert(0, str(src_dir))
                        yield from self._load(pkg_dir)

    def _load(self, pkg_dir: Path) -> Iterable[TemplateDefinition]:
        mod_name = pkg_dir.name

        # Hot-Reload: Modul samt Submodulen aus dem Cache werfen,
        # damit Code-Änderungen beim erneuten discover() greifen.
        for cached in list(sys.modules):
            if cached == mod_name or cached.startswith(mod_name + "."):
                del sys.modules[cached]

        module = importlib.import_module(mod_name)
        logger.info("Found template package: %s", mod_name)

        found = [
            obj
            for _, obj in getmembers(module, isclass)
            if issubclass(obj, Template)
            and obj is not Template
            and obj.__module__.startswith(mod_name)  # nur hier definierte Klassen
        ]
        if not found:
            raise InvalidTemplatePluginError(
                f"Template plugin {mod_name!r} contains no Template subclass"
            )

        for cls in found:
            # id stabil halten: Ordnername, bei mehreren Klassen qualifiziert
            tid = mod_name if len(found) == 1 else f"{mod_name}.{cls.__name__}"
            yield TemplateDefinition(id=tid, template_cls=cls)
