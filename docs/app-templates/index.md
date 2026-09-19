# Template-System & Verfügbare Templates

In der SKIP-Plattform ist ein **Template** eine wiederverwendbare, paketierte Blaupause für eine Kubernetes-Anwendung. Jedes Template ist ein Verzeichnis unter `templates/<name>/` und besteht aus:

1. **`template.yaml`** (Pflicht): Das SKIP **AppTemplate** (`skip.io/v1alpha1`) – Katalog-Metadaten, Konfigurations-Schema für das Formular, Varianten, angeforderte Capabilities sowie Beschreibung und Logo. Nur diese Datei liest das Backend für den Katalog.
2. **`rgd.yaml`** (optional): Eine eigene KRO **ResourceGraphDefinition**, wenn das Template mehr braucht als die generische `Application`-RGD aus `deploy/crds/application-rgd.yaml` (Image, Port, Ressourcen, Volume).
3. **`README.md`, `logo.svg`, `image/`** (optional): Katalog-Beschreibung, Logo und ein eigenes Docker-Image.

Das Modell ist im [Template-Modell](../architecture/template-model.md) beschrieben.

---

## 📦 Vorhandene Standard-Templates

Aktuell liefert die SKIP-Plattform folgende Templates im Verzeichnis `templates/` mit:

### 1. 🪐 Jupyter Notebook (`templates/jupyter/`, Name `jupyter-notebook`)

Ein vollständiger Data-Science- und Analytics-Arbeitsplatz.

- **Kategorien**: `development`, `data-science`, `ai`
- **Version**: `1.0.0`
- **Parameter**:
  - `variant` (Enum): Auswahl des Docker-Images (`minimal`, `scipy`, `datascience` → `quay.io/jupyter/*-notebook`).
  - `storageSize` (String): Größe des persistenten Speicherplatzes unter `/home/jovyan/work` (Standard: `5Gi`).
  - `cpu` (Enum): CPU-Limit (`500m` bis `4`, Standard: `1`).
  - `memory` (Enum): Arbeitsspeicher (`1Gi` bis `8Gi`, Standard: `2Gi`).
- **Erzeugte Kubernetes-Ressourcen** (über die generische `Application`-RGD): `ServiceAccount`, `PersistentVolumeClaim`, `Deployment` mit den gewählten Ressourcenlimits und `Service`.

### 2. ⚡ Marimo Notebook (`templates/marimo/`, Name `marimo`)

Ein modernes, reaktives Python-Notebook für reproduzierbare Data Science und interaktive Apps.

- **Kategorien**: `development`, `data-science`
- **Version**: `0.1.0`
- **Parameter**:
  - `storageSize` (String): Größe des persistenten Speichers unter `/home/marimo/work` (Standard: `1Gi`).
  - `cpu` (Enum): CPU-Limit (`250m` bis `2`, Standard: `500m`).
  - `memory` (Enum): Arbeitsspeicher (`512Mi` bis `4Gi`, Standard: `1Gi`).
- **Image**: Eigenes Image aus `templates/marimo/image/`.
- **Besonderheit**: Reaktivität (Änderung einer Zelle aktualisiert abhängige Zellen sofort wie in einer Tabellenkalkulation).

### 3. 💬 Open WebUI (`templates/openwebui/`, Name `open-webui`)

Eine Chat-Oberfläche für die Sprachmodelle der Plattform.

- **Kategorie**: `ai`
- **Parameter**:
  - `storageSize` (String): Größe des persistenten Datenverzeichnisses (Standard: `2Gi`).
- **Besonderheit**: Bringt eine eigene `rgd.yaml` mit (Kind `OpenWebUI`) und fordert die Capability `llm` an. Das Backend injiziert beim Deploy Gateway-URL und API-Key in das Instanz-Feld `llm`; der Zugang wird über einen `CapabilityClaim` provisioniert (siehe [Shared Services](../components/services.md)).

!!! note "Weitere Verzeichnisse"
    `templates/angebotsprozess/`, `templates/jupyterhub/` und `templates/serviceanfrage/` enthalten noch das ältere Format (`catalog.yaml` + `rgd.yaml`) ohne `template.yaml` und erscheinen deshalb derzeit nicht im Katalog.

---

## 🏗️ Verzeichnisaufbau eines Templates

Jedes Template liegt in einem eigenen Unterverzeichnis in `templates/<name>/`:

```
templates/
├── jupyter/
│   ├── template.yaml    # AppTemplate: Metadaten, Schema, Varianten, spec.application
│   ├── README.md        # Katalog-Beschreibung (Markdown)
│   └── logo.svg         # Logo im Katalog
├── marimo/
│   ├── template.yaml
│   ├── rgd.yaml
│   └── image/           # eigenes Docker-Image
└── openwebui/
    ├── template.yaml    # fordert Capability `llm` an, verweist auf rgd.yaml
    ├── rgd.yaml         # eigene KRO ResourceGraphDefinition
    └── README.md
```

---

## 🔄 Wie Templates geladen werden

Es gibt keinen Apply-Schritt für den Katalog. `templates/` wird beim Erstellen des k3d-Clusters als `/templates` in die Nodes gemountet; das Backend bekommt im lokalen Overlay `TEMPLATES_DIR=/templates` (`deploy/local/api-reload-patch.yaml`) und liest beim Start jede `template.yaml` von dort. Neue oder geänderte Templates brauchen deshalb keinen Neustart, sondern nur ein erneutes Einlesen:

```bash
# Katalog neu einlesen und anzeigen (alle Endpunkte außer /healthz erwarten X-User)
curl -X POST -H 'X-User: dev@skip.de' http://api.localhost:8080/api/templates/reload
curl -H 'X-User: dev@skip.de' http://api.localhost:8080/api/templates
```

Ob ein Template korrekt geparst wird, prüft auch `make test` – die Backend-Tests laden die echten Templates aus `templates/`.

Beim Deploy entscheidet der Inhalt der `template.yaml`, welche KRO-Instanz das Backend anlegt:

- Templates mit `spec.application` (Jupyter, Marimo) werden zu einer Instanz der generischen `Application`-RGD, die `make bootstrap` aus `deploy/crds/` installiert.
- Templates mit eigener `rgd.yaml` (Open WebUI) brauchen ihre RGD im Cluster. Diese Dateien werden derzeit **nicht automatisch angewendet** (offener Punkt); bis dahin gilt:

```bash
kubectl apply -f templates/<name>/rgd.yaml
kubectl wait --for=condition=Ready resourcegraphdefinition/<name> --timeout=60s
```

Wie ein eigenes Template entsteht, zeigt die [Anleitung zur Template-Erstellung](authoring.md).
