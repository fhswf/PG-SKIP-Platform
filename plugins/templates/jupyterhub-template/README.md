# JupyterHub KMU Workspace Template

Dieses Template erweitert den bisherigen JupyterHub-Entwurf zu einem praxistauglichen KMU-Template.

```text
plugins/templates/jupyterhub-template/
```


## Zielbild aus Nutzersicht

### Vor dem Deployment

Der KMU-Nutzer oder Plattform-Admin kann konfigurieren:

- fachlicher Einsatzzweck: Controlling, Sales Forecasting, QM/Produktion, Einkauf/Lager, Service Analytics, Machine Learning, Vision AI, Schulung
- Runtime-Image: Minimal, SciPy, DataScience, PyTorch, TensorFlow, PySpark oder eigenes Unternehmensimage
- Paket-Bundle: Excel/Data Analysis, SQL/BI, klassisches ML, Deep Learning, Vision, Optimierung, Geo, NLP, Teaching
- Quotas und Profile: maximale Nutzerzahl, parallele Server, Named Servers, CPU/RAM Requests und Limits, optional GPU
- persistenter Speicher: per-user PVC, StorageClass, Größe, optional Shared Data Volume
- Datenquellen: CSV/Excel, SQL-Datenbanken, S3-kompatibler Speicher, ERP-Platzhalter
- Auth und Sicherheit: Demo, Dummy, Plattform-SSO/OAuth, LDAP/AD-Platzhalter, Allowed Users, Admin Users
- Netzwerkzugriff: kein Internet, nur interne Quellen oder voller Internetzugriff
- Idle-Culling, Backup, Audit Logging, Git-Integration und JupyterLab Collaboration
- Notebook-Vorlagen, die der Endnutzer nach dem Start auswählen kann

### Nach dem Deployment / Endbenutzer-Nutzung

Nach dem Start der App soll der Endnutzer aus Notebook-Vorlagen wählen können, z. B.:

- Excel- und CSV-Datenanalyse
- KPI-Reporting für Geschäftsführung/Controlling
- Nachfrageprognose
- ML-Regression
- ML-Klassifikation für Qualität/Reklamation
- SQL-/ERP-Datenanalyse
- Bestands- und Nachbestelloptimierung
- Vision-AI-Bildprüfung als Prototyp
- Schulungsnotebook für Fachbereiche
- leeres Notebook

Die Vorlagen liegen als echte `.ipynb`-Dateien im Ordner `notebook_templates/` und sind zusätzlich in `notebook_templates/catalog.yaml` katalogisiert.

## Enthaltene Struktur

```text
plugins/templates/jupyterhub-template/
├── README.md
├── TEAM2_CONTRACT.md
├── pyproject.toml
├── docs/
│   └── KMU_NOTEBOOK_STRATEGY.md
├── notebook_templates/
│   ├── catalog.yaml
│   ├── blank/
│   ├── data-analysis/
│   ├── reporting/
│   ├── forecasting/
│   ├── machine-learning/
│   ├── sql/
│   ├── optimization/
│   ├── vision/
│   └── training/
├── src/
│   └── jupyterhub_template/
│       └── __init__.py
└── tests/
    └── test_jupyterhub_template.py
```

## Installation im Repo

ZIP im Root von `PG-SKIP-Platform` entpacken. Danach sollte dieser Ordner existieren:

```text
PG-SKIP-Platform/plugins/templates/jupyterhub-template/
```

Danach wie gewohnt starten:

```bash
docker compose down
docker compose up --build
```
