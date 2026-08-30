# Backend: `skip-api`

Das Backend der SKIP-Plattform (`apps/skip-api`) ist eine asynchrone **FastAPI**-Anwendung. Es fungiert als zentrale **Control Plane** zwischen dem Frontend (`skip-web`), Authentik (IdP) und dem Kubernetes API-Server.

---

## 🎯 Kernaufgaben

1. **Katalog-Verwaltung**: Auslesen aller clusterweit registrierten `AppTemplate`-Ressourcen (`platform.skip.de/v1alpha1`).
2. **Dynamische Schema-Extraktion**: Ermittlung der KRO OpenAPI-v3-Schemas und Verschmelzung mit `formHints` für die dynamische UI-Generierung.
3. **Provisioning & Namespace-Isolation**:
   - Prüfung von Benutzerberechtigungen auf Namespaces (eigener User-Namespace `user-<username>` oder Gruppen wie `team-data`).
   - On-Demand Erstellung von persönlichen Namespaces in Kubernetes.
   - Dry-Run-Validierung gegen Kubernetes vor der Erstellung.
   - Automatische Generierung kryptografischer Auth-Tokens (`secrets.token_hex`) mit `OwnerReferences`.
4. **Authentik REST-API Integration**:
   - Automatische Erstellung dynamischer Gruppen (`app-<namespace>-<name>`) für jede deployte App.
   - Verwaltung von Mitgliedern und Freigaben (App-Sharing).
   - Saubere Löschung der Gruppe beim Uninstall der App.
5. **Multi-Tenancy & Autorisierung**:
   - Asymmetrische JWT-Token-Validierung (RS256) gegen Authentik JWKS.
   - Schutz von Apps: Nur Owner, berechtigte Gruppenmitglieder oder `skip-admins` können Apps einsehen oder verwalten.

---

## ⚙️ Technische Details & Struktur

### Verzeichnisstruktur
```
apps/skip-api/
├── main.py              # FastAPI App, Endpoints, K8s & RBAC Logik
├── auth.py              # PyJWT / OIDC Token-Validierung & User Model
├── authentik_client.py  # Asynchroner REST-Client für Authentik v3 API
├── Dockerfile           # Python 3.13-slim Containerfile
└── pyproject.toml       # Paketdefinition & Abhängigkeiten (httpx, PyJWT, fastapi)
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
- `client.CoreV1Api`: Erstellen von Namespaces und Auth-Token `Secret`-Ressourcen.

---

## 🔌 API-Endpunkte

| Methode | Pfad | Beschreibung |
| :--- | :--- | :--- |
| `GET` | `/healthz` | Liveness / Readiness Healthcheck (`{"status": "ok"}`) |
| `GET` | `/api/me` | Profil, Rollen und erlaubte Namespaces des aktuellen Benutzers |
| `GET` | `/api/namespaces` | Liste aller für den Benutzer freigeschalteten Namespaces |
| `GET` | `/api/templates` | Liste aller verfügbaren Templates mit Metadaten |
| `GET` | `/api/templates/{name}/schema` | OpenAPI Formular-Schema + `formHints` für ein Template |
| `POST` | `/api/apps` | Neue Instanz eines Templates deployen & Authentik-Gruppe anlegen |
| `GET` | `/api/apps` | Liste aller eigenen und freigegebenen App-Instanzen |
| `GET` | `/api/apps/{template}/{ns}/{name}` | Detaillierter Status einer Instanz |
| `DELETE` | `/api/apps/{template}/{ns}/{name}` | Instanz, abhängige Secrets und Authentik-Gruppe löschen |
| `GET` | `/api/apps/{template}/{ns}/{name}/members` | Mitgliederliste der freigegebenen App abrufen |
| `POST` | `/api/apps/{template}/{ns}/{name}/members` | Neuen Benutzer zur App-Gruppe hinzufügen (Sharing) |
| `DELETE` | `/api/apps/{template}/{ns}/{name}/members/{user}` | Benutzer aus der App-Gruppe entfernen |
| `GET` | `/api/users` | Autocomplete-Suche nach aktiven Benutzern in Authentik |

---

## 🔐 Authentifizierung & Token-Workflow

### 1. OIDC & PyJWT Validierung (`auth.py`)
Das Backend validiert eingehende Requests stateless über den Bearer-Token:
1. `PyJWKClient` lädt und cached die Signaturschlüssel von Authentik (`/application/o/skip-platform/jwks/`).
2. Die RS256-Signatur und Ablaufzeit (`exp`) werden kryptografisch geprüft.
3. Extraktion von `username`, `email` und zugewiesenen `groups` in das Pydantic-Objekt `AuthenticatedUser`.

### 2. Token-Generierung und OwnerReferences
Wenn im `AppTemplate` unter `provisioning.tokenSecrets` Einträge definiert sind (z. B. für Jupyter/Marimo Login-Tokens):
1. Backend generiert ein Secret: z. B. `my-jupyter-tokensecretref` mit einem 24-Byte Zufalls-Hex-Token.
2. Das Secret erhält eine `ownerReference` auf das erzeugte KRO-Objekt.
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
