# Vertrag an Team 2 / Plattformebene

Dieses Dokument beschreibt, was die Plattform aus dem erweiterten JupyterHub-KMU-Template interpretieren muss.

## Vom Template gelieferte ApplicationSpec

Das Template erzeugt eine `ApplicationSpec` mit einer `JupyterNotebook`-Komponente und mehreren fachlichen Capabilities:

```python
ApplicationSpec(
    components=[JupyterNotebook(...)],
    capabilities=[
        CapabilityRequest(type="jupyterhub", config={...}),
        CapabilityRequest(type="jupyterhub-singleuser-profiles", config={...}),
        CapabilityRequest(type="persistent-storage", config={...}),
        CapabilityRequest(type="shared-data-volume", config={...}),
        CapabilityRequest(type="notebook-template-library", config={...}),
        CapabilityRequest(type="python-package-bundle", config={...}),
        CapabilityRequest(type="data-connectors", config={...}),
        CapabilityRequest(type="auth", config={...}),
        CapabilityRequest(type="network-policy", config={...}),
        CapabilityRequest(type="lifecycle-culling", config={...}),
        CapabilityRequest(type="git-integration", config={...}),
        CapabilityRequest(type="observability", config={...}),
        CapabilityRequest(type="backup", config={...}),
        CapabilityRequest(type="ingress", config={...}),
    ],
)
```

## Erwartete Plattformumsetzung

### 1. JupyterHub Renderer

Die Capability `jupyterhub` muss in eine lauffähige JupyterHub/JupyterLab-Instanz übersetzt werden.

Minimal notwendig:

- JupyterHub Hub-Prozess
- Proxy/Service
- Singleuser-Notebook-Server
- KubeSpawner oder vergleichbarer Spawner
- Runtime-Image aus `runtime_image`
- `imagePullPolicy`
- Base URL `/apps/<app_name>`
- optionale JupyterLab RTC-Konfiguration
- Exportformat-Unterstützung, soweit möglich

### 2. User-Profile / KubeSpawner profile_list

Die Capability `jupyterhub-singleuser-profiles` liefert:

- `profile_list`
- `default_profile`
- CPU/RAM Requests und Limits
- optional GPU-Anforderung
- Soft Limits für Nutzer und parallele Server

Erwartung:

- Team 2 rendert daraus eine Profile-Auswahl beim Notebook-Start.
- Alternativ wird bei deaktivierter Auswahl ein festes Profil verwendet.
- GPU-Profile dürfen nur angezeigt werden, wenn der Cluster GPU-fähig ist.

### 3. Storage

`persistent-storage`:

- per-user PVC
- `storage_class`
- `size`
- Mount nach `/home/jovyan/work`

`shared-data-volume`:

- optionales Team-/Firmendaten-Volume
- empfohlener AccessMode: `ReadWriteMany`
- Mount nach z. B. `/home/jovyan/shared`

### 4. Notebook-Template-Library

Die Capability `notebook-template-library` liefert:

- ausgewähltes Bundle
- Liste der Notebook-Vorlagen
- Pfade zu `.ipynb`-Dateien
- Sample-Data-Modus

Erwartung:

- Nach Start der App kann der Endnutzer eine Vorlage auswählen.
- Die Vorlage wird in den persönlichen Workspace kopiert.
- Die Metadaten aus `catalog.yaml` können für Karten/Filter genutzt werden.

### 5. Python Package Bundle / Images

`python-package-bundle` liefert:

- Paket-Bundle
- Paketliste
- zusätzliche Pip-Pakete

Empfehlung:

- Für produktive Nutzung bevorzugt eigene Images bauen.
- `pip-on-startup-placeholder` nur als Demo-/PoC-Modus verwenden.

### 6. Datenquellen und Secrets

`data-connectors` liefert:

- Data Connector Preset
- optionalen Secret-Namen
- Secrets-Modus

Erwartung:

- Zugangsdaten nicht im Template speichern.
- Secrets über Plattform, Kubernetes Secrets oder External Secrets bereitstellen.

### 7. Auth und Sicherheit

`auth` liefert:

- Auth-Modus
- allowed_users
- admin_users

`network-policy` liefert:

- Netzwerkzugriffsmodell
- Pod Security Preset

Erwartung:

- Finaler OAuth/SSO/LDAP/AD-Flow liegt bei Team 2.
- Netzwerkzugriff und Secret-Zugriff müssen policy-basiert umgesetzt werden.

### 8. Lifecycle, Backup und Observability

`lifecycle-culling`:

- Idle-Culling aktiv/inaktiv
- Timeout
- optional Max-Age

`backup`:

- Backup-Frequenz
- Ziele PVC/shared volume

`observability`:

- Audit Events für Login, Server Start/Stop, Template-Auswahl, Profil-Auswahl

### 9. Ingress / Start-URL

`ingress` liefert:

- enabled
- host
- path
- service_port

Erwartung:

- App wird in Deployments als klickbare Start-URL angezeigt.
- `/apps/<app_name>` muss auf den JupyterHub/JupyterLab-Dienst routen.
