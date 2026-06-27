from pathlib import Path
from typing import Protocol

import jinja2

from .definition import ApplicationDefinition


# ============================================================================
# ARCHITEKTUR: Protocol + konkrete Implementierung
# ============================================================================
# Dieselbe Struktur wie ApplicationStorage und TemplateProvider:
#
#   ManifestRenderer (Protocol)         ← definiert NUR das "Was"
#       └── Jinja2ManifestRenderer      ← definiert das "Wie" mit Jinja2
#
# Vorteil: Morgen kann eine HelmManifestRenderer-Klasse hinzukommen,
# ohne den restlichen Code zu verändern.
# ============================================================================


class ManifestRenderer(Protocol):
    """
    Interface für alle Manifest-Renderer.

    Nimmt eine ``ApplicationDefinition`` und gibt ein fertiges
    Kubernetes-YAML als String zurück.
    """

    def render(self, application: ApplicationDefinition) -> str:
        """Rendert alle Komponenten einer Anwendung zu Kubernetes-Manifesten."""
        ...


class Jinja2ManifestRenderer:
    """
    Konkrete Implementierung von ManifestRenderer mit Jinja2.

    Für jede Komponente einer ApplicationDefinition wird das zugehörige
    Jinja2-Template geladen und gerendert. Das Template erhält dabei
    Zugriff auf:

    - ``application`` – die ApplicationDefinition (z.B. app_name, state)
    - ``component``   – die jeweilige Komponente (z.B. port, cpu, memory)

    Warum application UND component?
    Das Kubernetes-Manifest braucht den App-Namen (aus ApplicationDefinition)
    für Namespacing und Labels, und die Component-Werte (Port, CPU, ...)
    für die Container-Konfiguration.
    """

    def __init__(self, templates_dir: Path) -> None:
        self.env = jinja2.Environment(
            loader=jinja2.FileSystemLoader(str(templates_dir)),
            autoescape=False,  # YAML braucht kein HTML-Escaping
        )

    def render(self, application: ApplicationDefinition) -> str:
        """
        Rendert alle Komponenten der ApplicationDefinition zu einem
        zusammengeführten Kubernetes-YAML.

        Mehrere Ressourcen werden mit dem Kubernetes-Trennzeichen ``---``
        verbunden. Komponenten ohne ``template_name`` werden übersprungen.
        """
        rendered_manifests = []

        for component in application.spec.components:
            if not hasattr(component, "template_name"):
                continue

            template = self.env.get_template(component.template_name)

            # Beide Kontexte ins Template übergeben:
            # {{ application.app_name }} → für k8s-Namen, Namespace, Labels
            # {{ component.port }}       → für Container-Konfiguration
            yaml_content = template.render(
                application=application,
                component=component,
            )
            rendered_manifests.append(yaml_content)

        return "\n---\n".join(rendered_manifests)