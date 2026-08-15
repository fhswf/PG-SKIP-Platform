# Template-System & Verfügbare Templates

In der SKIP-Plattform ist ein **Template** eine wiederverwendbare, paketierte Blaupause für eine Kubernetes-Anwendung. Jedes Template besteht aus zwei deklarativen Dateien:

1. **`rgd.yaml`**: Die KRO **ResourceGraphDefinition**, welche die Kubernetes-Ressourcen (Deployment, Service, PVC, etc.) und das Konfigurationsschema definiert.
2. **`catalog.yaml`**: Das SKIP **AppTemplate**, welches UI-Metadaten, Kategorien, Formular-Hints und Secret-Provisioning beschreibt.

---

## 📦 Vorhandene Standard-Templates

Aktuell liefert die SKIP-Plattform folgende Templates im Verzeichnis [`templates/`](file:///home/stefan/Schreibtisch/Git/PG-SKIP-Platform/templates) mit:

### 1. 🪐 Jupyter Notebook (`templates/jupyternotebook/`)

Ein vollständiger Data-Science- und Analytics-Arbeitsplatz.

- **Kategorie**: `data-science`
- **Reifegrad**: `beta`
- **Parameter**:
  - `variant` (Enum): Auswahl des Docker-Images (`minimal`, `scipy`, `datascience`).
  - `storageSize` (String): Größe des persistenten Speicherplatzes unter `/home/jovyan/work` (Standard: `1Gi`).
- **Erzeugte Kubernetes-Ressourcen**:
  - `PersistentVolumeClaim`: Persistenter Speicher für Notebooks.
  - `Deployment`: Ausführung des Jupyter-Containers mit Ressourcenlimits (CPU: 250m, RAM: 512Mi-2Gi).
  - `Secret`: Ein 24-Byte Auth-Token (`JUPYTER_TOKEN`), das automatisch vom Backend generiert und als Umgebungsvariable eingebunden wird.

### 2. ⚡ Marimo Notebook (`templates/marimo/`)

Ein modernes, reaktives Python-Notebook für reproduzierbare Data Science und interaktive Apps.

- **Kategorie**: `data-science`
- **Reifegrad**: `experimental`
- **Parameter**:
  - `storageSize` (String): Größe des persistenten Speichers (Standard: `1Gi`).
- **Besonderheit**: Reaktivität (Änderung einer Zelle aktualisiert abhängige Zellen sofort wie in einer Tabellenkalkulation).

---

## 🏗️ Verzeichnisaufbau eines Templates

Jedes Template liegt in einem eigenen Unterverzeichnis in `templates/<name>/`:

```
templates/
├── jupyternotebook/
│   ├── catalog.yaml     # AppTemplate Metadaten für UI & Provisioning
│   └── rgd.yaml         # KRO ResourceGraphDefinition
└── marimo/
    ├── catalog.yaml
    └── rgd.yaml
```

---

## 🔄 Wie Templates geladen werden

Templates werden über den `just`-Task registriert:

```bash
just templates
```

Das Skript iteriert über alle Unterordner in `templates/`:
1. Führt `kubectl apply -f <dir>/rgd.yaml` aus.
2. Wartet mit `kubectl wait --for=condition=Ready resourcegraphdefinition/<name>` bis KRO die entsprechende CRD erstellt hat.
3. Führt `kubectl apply -f <dir>/catalog.yaml` aus, um den Eintrag im Plattform-Katalog zu veröffentlichen.
