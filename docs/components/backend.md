# Backend: `skip-api`

Das Backend der SKIP-Plattform (`apps/skip-api`) ist eine schlanke, asynchrone **FastAPI**-Anwendung. Es fungiert als **Control Plane** zwischen dem Frontend (`skip-web`) und dem Kubernetes API-Server.

---

## 🎯 Kernaufgaben

1. **Katalog-Verwaltung**: Auslesen aller clusterweit registrierten `AppTemplate`-Ressourcen (`platform.skip.de/v1alpha1`).
2. **Dynamische Schema-Extraktion**: Ermittlung der KRO OpenAPI-v3-Schemas und Verschmelzung mit `formHints` für die dynamische UI-Generierung.
3. **Provisioning & Validierung**:
   - Prüfung von Namensräumen (`ALLOWED_NAMESPACES`) und Namens-Konventionen (`^[a-z0-9]([-a-z0-9]{0,44}[a-z0-9])?$`).
   - Dry-Run-Validierung gegen Kubernetes vor der Erstellung.
   - Automatische Generierung kryptografischer Auth-Tokens (`secrets.token_hex`).
   - Anlegen von Kubernetes `Secret`-Ressourcen mit `OwnerReferences`.
4. **Instanz-Lifecycle**: Erstellen, Abfragen, Statusaggregieren und Löschen von KRO-Instanzen.
5. **Mandanten-Filterung**: Zuordnung und Filterung von Ressourcen über den Header `X-User` und Kubernetes-Labels (`platform.skip.de/owner`).

---

## ⚙️ Technische Details & Struktur

### Verzeichnisstruktur
```
apps/skip-api/
├── main.py            # FastAPI App, Endpoints, K8s Client Logik
├── bootstrap.py       # Bootstrap Hilfslogik
├── Dockerfile         # Python 3.13-slim Containerfile
└── pyproject.toml     # Paketdefinition & Abhängigkeiten
```

### Kubernetes API Integration
`skip-api` verwendet den offiziellen `kubernetes` Python-Client und initialisiert die Konfiguration automatisch:
```python
def _load_kubernetes_config() -> None:
    try:
        config.load_incluster_config()  # Im Pod (Production/Local Cluster)
    except config.ConfigException:
        config.load_kube_config()      # Lokale Entwicklung außerhalb des Clusters
```

Verwendete Kubernetes-APIs:
- `client.CustomObjectsApi`: Abfrage von `AppTemplate` und Erzeugen von KRO-Custom-Resources (`kro.run`).
- `client.ApiextensionsV1Api`: Auslesen von `CustomResourceDefinition`-Schemas.
- `client.CoreV1Api`: Erstellen von Auth-Token `Secret`-Ressourcen.

---

## 🔌 API-Endpunkte

| Methode | Pfad | Beschreibung |
| :--- | :--- | :--- |
| `GET` | `/healthz` | Liveness / Readiness Healthcheck (`{"status": "ok"}`) |
| `GET` | `/api/templates` | Liste aller verfügbaren Templates mit Metadaten |
| `GET` | `/api/templates/{name}/schema` | OpenAPI Formular-Schema + `formHints` für ein Template |
| `POST` | `/api/apps` | Neue Instanz eines Templates deployen |
| `GET` | `/api/apps` | Liste aller eigenen laufenden App-Instanzen |
| `GET` | `/api/apps/{template}/{ns}/{name}` | Detaillierter Status einer Instanz |
| `DELETE` | `/api/apps/{template}/{ns}/{name}` | Instanz und abhängige Ressourcen löschen |

---

## 🔐 Auth & Secret-Provisioning Workflow

### 1. Authentifizierung (Development Stub)
Aktuell wird der Benutzer über den HTTP-Header `X-User` übergeben:
```python
def current_user(x_user: str = Header(...)) -> str:
    """Development auth stub; production will derive this from OIDC."""
    return x_user
```
Jede erstellte Custom Resource erhält ein Label:
`platform.skip.de/owner: <sanitized_user_name>`

### 2. Token-Generierung und OwnerReferences
Wenn im `AppTemplate` unter `provisioning.tokenSecrets` Einträge definiert sind (z.B. für Jupyter/Marimo Login-Tokens):
1. Backend generiert ein Secret: z.B. `my-jupyter-tokensecretref` mit einem 24-Byte Zufalls-Hex-Token.
2. Das Secret erhält eine `ownerReference` auf das erzeugte KRO-Objekt:
   ```python
   owner_reference = client.V1OwnerReference(
       api_version=created["apiVersion"],
       kind=created["kind"],
       name=created["metadata"]["name"],
       uid=created["metadata"]["uid"],
   )
   ```
3. Das Backend trägt den Secret-Namen in die `spec.tokenSecretRef` der KRO-Instanz ein.
4. **Vorteil**: Wird die App gelöscht, löscht Kubernetes das Token-Secret dank Cascading Deletion automatisch mit!

---

## 🧪 Lokale Entwicklung des Backends

Um das Backend lokal (ohne Container) zu starten:

```bash
cd apps/skip-api
uv run uvicorn main:app --reload --port 8000
```

!!! note
    Wenn `skip-api` außerhalb des Clusters läuft, muss `kubectl` auf den laufenden k3d-Cluster (`k3d-skip-local`) zeigen, damit `config.load_kube_config()` funktioniert.
