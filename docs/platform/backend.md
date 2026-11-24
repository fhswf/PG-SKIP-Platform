# Backend: `skip-api`

Das Backend (`apps/skip-api`) ist eine asynchrone **FastAPI**-Anwendung und fungiert als zentrale **Control Plane** zwischen Frontend (`skip-web`), Identity Provider (Authentik) und Kubernetes API-Server.

---

## Kernaufgaben

1. **Katalog-Verwaltung**: Einlesen und Validieren der `AppTemplate`-Definitionen aus lokalen Verzeichnissen oder Git-Snapshots.
2. **Schema-Generierung**: Ableitung von JSON-Schemas und `formHints` aus `spec.parameters` für die dynamische Formulargenerierung im Frontend.
3. **Provisioning & Namespace-Isolation**:
   - Prüfung der Benutzerberechtigung auf den Ziel-Namespace (`user-<username>` oder Gruppen aus `ALLOWED_NAMESPACES`).
   - On-Demand-Erstellung des persönlichen User-Namespaces in Kubernetes.
   - Dry-Run-Validierung aller `Application`-Instanzen vor dem Anlegen.
   - Generierung kryptografischer Auth-Tokens (`secrets.token_hex`) mit `ownerReferences` bei Templates mit `provisioning.tokenSecrets`.
4. **Authentik REST-API-Integration**:
   - Erstellung dynamischer App-Gruppen (`app-<namespace>-<name>`) beim Deployment.
   - Verwaltung von App-Freigaben und Self-Service Teams.
   - Bereinigung der App-Gruppe beim Löschen der Anwendung.
5. **Multi-Tenancy & Autorisierung**: Stateless JWT-Validierung (RS256) über die Authentik-JWKS; Schutz vor unbefugtem Zugriff durch Owner-, Gruppen- und Admin-Prüfung.
6. **S3-Speicher (`storage/`)**: Isolation des Benutzerbereichs (`home/<username>/`), Ausstellung von AWS SigV4 Presigned URLs und Verwaltung der Freigabe-Metadaten (`_shares/<id>.json`).
7. **Self-Service Teams (`teams/`)**: Erstellung, Mitgliederverwaltung und Auflösung von Arbeitsgruppen (`team-<name>`) über die Authentik REST-API.

---

## Verzeichnisstruktur

```text
apps/skip-api/
├── main.py              # FastAPI-App, Router-Registrierung (apps, auth, storage, teams)
├── auth/                # Authentifizierung & Autorisierung
│   ├── oidc.py          #   PyJWT/JWKS-Validierung, Dependency get_current_user
│   ├── authentik.py     #   REST-Client für Authentik v3 API
│   ├── service.py       #   Namespace-Regeln (user-<name>, Gruppen, skip-admins)
│   ├── entitlements.py  #   EntitlementProvider (Limits für Apps, CPU/RAM, Capabilities)
│   └── api.py           #   /api/me, /api/namespaces, /api/users
├── storage/             # S3-Objektspeicher & Presigned URLs
│   ├── s3.py            #   Boto3-Client & SigV4 Presigned-URL-Generierung
│   ├── dtos.py          #   Pydantic-Modelle für Dateien, Ordner und Shares
│   ├── errors.py        #   Storage-Ausnahmen
│   ├── service.py       #   Home-Isolation, Pfadvalidierung & Freigabeprüfung
│   └── api.py           #   /api/storage/*
├── teams/               # Self-Service Teams
│   ├── dtos.py          #   Pydantic-Modelle
│   ├── errors.py        #   TeamNotFound, TeamAlreadyExists, PermissionDenied
│   ├── service.py       #   Geschäftslogik & Owner-Prüfung
│   └── api.py           #   /api/teams/*
├── templates/           # TemplateLoader (lokal / GitHub) & /api/templates
├── deploy/              # /api/apps: render.py, service.py
├── tests/               # Pytest Unit- & Integrationstests
├── Dockerfile           # Python 3.13-slim
└── pyproject.toml       # Paketdefinition & Abhängigkeiten
```

---

## Kubernetes-API-Integration

`skip-api` verwendet den offiziellen `kubernetes` Python-Client:

- `client.CustomObjectsApi`: Erstellen, Lesen und Löschen von `Application`- (`kro.run/v1alpha1`) und `CapabilityClaim`-Ressourcen (`platform.skip.io/v1alpha1`).
- `client.CoreV1Api`: Erstellen von Namespaces und Token-`Secret`-Ressourcen.

Außerhalb des Clusters fällt `load_kube_config()` automatisch auf die lokale Kubeconfig (`k3d-skip-local`) zurück; innerhalb des Pods wird `load_incluster_config()` genutzt.

---

## Authentifizierung & Token-Workflow

### OIDC & PyJWT Validierung (`auth/oidc.py`)
1. `PyJWKClient` lädt und cached die öffentlichen Schlüssel von Authentik (`OIDC_JWKS_URL`, Standard: `<OIDC_ISSUER_URL>/jwks/`).
2. RS256-Signatur und Ablaufzeit (`exp`) werden validiert (`iss`/`aud` werden nicht starr geprüft, da der Issuer zwischen Ingress-URL und Cluster-DNS variiert).
3. Benutzername, E-Mail und Gruppen werden in `AuthenticatedUser` überführt.

!!! note "Lokaler Fallback"
    Bei `SKIP_ENV=local` oder leerer `OIDC_ISSUER_URL` akzeptiert das Backend ohne Bearer-Token den Header `X-User` (mit den Gruppen `team-data` und `skip-admins`). Ist Authentik nicht konfiguriert (`AUTHENTIK_API_URL`/`AUTHENTIK_API_TOKEN` leer), sind App-Sharing und Teams deaktiviert; Deployments bleiben funktionsfähig.

---

## API-Endpunkte (Übersicht)

| Methode | Pfad | Beschreibung |
| :--- | :--- | :--- |
| `GET` | `/healthz` | Healthcheck |
| `GET` | `/api/me` | Profil, Rollen und erlaubte Namespaces |
| `GET` | `/api/namespaces` | Freigeschaltete Ziel-Namespaces |
| `GET` | `/api/templates` | Liste verfügbarer Templates |
| `POST` | `/api/templates/reload` | Template-Quellen neu einlesen |
| `GET` | `/api/templates/{name}` | Vollständige Template-Metadaten und Parameter |
| `GET` | `/api/templates/{name}/schema` | JSON-Schema und `formHints` |
| `POST` | `/api/apps` | Anwendung deployen und App-Gruppe anlegen |
| `GET` | `/api/apps` | Eigene und freigegebene Anwendungen auflisten |
| `GET` | `/api/apps/{template}/{ns}/{name}` | Statusdetails einer Anwendung |
| `DELETE` | `/api/apps/{template}/{ns}/{name}` | Anwendung, Secrets und App-Gruppe löschen |
| `GET` / `POST` / `DELETE` | `/api/apps/{template}/{ns}/{name}/members` | App-Freigaben verwalten |
| `GET` | `/api/users` | Benutzersuche in Authentik |
| `GET` / `POST` | `/api/storage/*` | S3-Dateiliste, Presigned URLs, Shares |
| `GET` / `POST` / `DELETE` | `/api/teams/*` | Self-Service Teams und Mitgliederverwaltung |

Vollständige Payloads und Beispiele: [REST-API Referenz](api-reference.md).

---

## Lokale Entwicklung

```bash
TEMPLATES_DIR=templates uv run --package skip-api uvicorn main:app --app-dir apps/skip-api --reload --port 8000
```
