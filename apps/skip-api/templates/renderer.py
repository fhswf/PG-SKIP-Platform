from pathlib import Path
import jinja2
from skip_sdk.application_spec import ApplicationSpec

# ============================================================================
# ERKLÄRUNG: Was macht diese Datei?
# ============================================================================
# Die renderer.py ist ein "Template-Rendering-System" für Kubernetes-Manifeste.
# 
# Workflow:
# 1. Du definierst Komponenten mit Defaultwerten (z.B. JupyterNotebook)
# 2. Diese Klasse nimmt diese Komponenten und passt Template-Dateien 
#    (jupyter.yaml.j2, etc.) mit den aktuellen Werten an
# 3. Das Ergebnis ist ein fertiges Kubernetes-YAML, das du deployen kannst
#
# Analoge: Wie ein Briefvordruckservice:
# - Template: "Hallo {{vorname}}, willkommen bei {{firma}}"
# - Komponente: {vorname: "Max", firma: "ACME"}
# - Resultat: "Hallo Max, willkommen bei ACME"
#
# IST DAS SINNVOLL? JA! 
# - Wiederverwendbar: Ein Template kann für viele verschiedene Komponenten genutzt werden
# - Wartbar: Wenn du die K8s-Manifest-Struktur änderst, änderst du nur das Template
# - Modular: Neue Komponenten-Typen kannst du einfach hinzufügen (z.B. PostgreSQL)
# ============================================================================

class ManifestRenderer:
    def __init__(self, templates_dir: Path) -> None:
        """
        Initialisiert den Jinja2-Template-Motor.
        
        templates_dir: Das Verzeichnis, in dem alle .j2 Template-Dateien liegen
                       (z.B. ./manifest_templates/)
        
        Jinja2 ist eine Template-Engine, die es ermöglicht,
        Platzhalter wie {{ component.name }} durch echte Werte zu ersetzen.
        """
        self.env = jinja2.Environment(
            # FileSystemLoader: Sucht Templates in einem bestimmten Verzeichnis
            loader=jinja2.FileSystemLoader(str(templates_dir)),
            # autoescape=False: Deaktiviert HTML-Escaping, weil wir YAML rendern, kein HTML
            # (In YAML brauchen wir keine &amp; Konvertierungen wie in HTML)
            autoescape=False
        )

    def render(self, app_spec: ApplicationSpec) -> str:
        """
        Hauptmethode: Konvertiert eine ApplicationSpec in echte Kubernetes-YAML-Manifeste.
        
        Prozess:
        1. Für jede Komponente in app_spec
        2. Nimm das zugehörige Template (z.B. jupyter.yaml.j2)
        3. Ersetze Platzhalter durch echte Werte
        4. Kombiniere alle Manifeste mit dem K8s-Trennzeichen "---"
        """
        rendered_manifests = []

        # Iterate über alle Komponenten (z.B. JupyterNotebook, PostgreSQL, etc.)
        for component in app_spec.components:
            # Sicherheit: Prüfe, ob die Komponente überhaupt ein Template hat
            # (Manche Komponenten könnten nur Config sein und kein K8s-Manifest brauchen)
            if not hasattr(component, "template_name"):
                continue
                
            # Schritt 1: Template laden
            # z.B. wenn component.template_name = "jupyter.yaml.j2"
            # wird ./manifest_templates/jupyter.yaml.j2 geladen
            template = self.env.get_template(component.template_name)
            
            # Schritt 2: Template rendern
            # Übergib die ganze Komponente als 'component' Variable ins Template
            # Das Template kann dann auf component.name, component.port, etc. zugreifen
            # und ersetzt {{ component.name }} mit dem echten Namen
            yaml_content = template.render(component=component)
            
            # Schritt 3: Ergebnis speichern
            rendered_manifests.append(yaml_content)

        # Schritt 4: Alle Manifeste zusammenführen
        # In Kubernetes werden mehrere Ressourcen durch "---" getrennt
        # Daher joinen wir mit "\n---\n" um ein vollständiges Multi-Manifest-YAML zu erstellen
        # Beispiel-Output:
        # apiVersion: apps/v1
        # kind: Deployment
        # metadata:
        #   name: jupyter-1
        # ---
        # apiVersion: v1
        # kind: Service
        # metadata:
        #   name: jupyter-1
        return "\n---\n".join(rendered_manifests)