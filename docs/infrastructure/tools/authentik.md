# Authentik: Architektur, Blueprint & Konfiguration

[Authentik](https://goauthentik.io/) fungiert als Identity Provider (IdP) und Single-Sign-On-Dienst (SSO) der SKIP Plattform. Er authentifiziert Benutzer per **OpenID Connect (OIDC)** für `skip-web` und stellt signierte JWT-Bearer-Tokens für `skip-api` aus. Zudem verwaltet `skip-api` über die Authentik-REST-API dynamische App-Gruppen (App-Sharing) sowie Self-Service Teams.

!!! info "Zuständigkeit"
    Das produktive Authentik wird im Infrastruktur-Repository betrieben. Dieses Repository enthält die Plattform-Integration (OIDC-Client, JWT-Validierung, REST-Client) sowie eine lokale Dev-Fixture unter `deploy/local/dependencies/authentik/` (`make install-authentik`).

---

## Authentifizierungsablauf (OIDC & JWT)

```mermaid
sequenceDiagram
    autonumber
    actor User as Benutzer
    participant Web as skip-web (Frontend)
    participant Auth as Authentik (IdP)
    participant API as skip-api (Backend)
    participant K8s as Kubernetes

    User->>Web: Ruft /templates oder /deployments auf
    Note over Web: hooks.server.ts prüft Session-Cookies
    Web->>Web: Nicht eingeloggt -> /login (oder Direkt-Redirect)
    User->>Web: Klickt "Mit Authentik anmelden"
    Web->>Auth: Redirect zu /application/o/authorize/ (client_id, scopes, state)
    User->>Auth: Authentifizierung
    Auth->>Web: Redirect zu /auth/callback?code=...&state=...
    Web->>Auth: POST /application/o/token/ (OIDC_TOKEN_URL, cluster-intern)
    Auth-->>Web: access_token & id_token (inkl. groups, email)
    Web->>Web: Session in HttpOnly-Cookies (skip_token, skip_user)

    Note over Web,API: Gesicherte API-Kommunikation
    Web->>API: Authorization: Bearer <access_token>
    API->>Auth: Lädt & cached JWKS (OIDC_JWKS_URL)
    API->>API: Prüft RS256-Signatur, ermittelt erlaubte Namespaces
    API->>K8s: Deployt App in user-<name> oder team-<x>
    API->>Auth: Legt Gruppe app-<ns>-<name> an, trägt Ersteller ein
    API-->>Web: 201 Created
```

---

## Automatisches Seeding via Blueprint

`deploy/local/dependencies/authentik/blueprint.yaml` wird per Kustomize in die ConfigMap `authentik-blueprints` überführt und in Server sowie Worker unter `/blueprints/custom/skip-platform.yaml` eingehängt:

```mermaid
graph LR
    BP["blueprint.yaml<br/>(Repository)"] -->|kustomize| CM["ConfigMap: authentik-blueprints"]
    CM -->|Volume-Mount| Pods["authentik-server & -worker"]
    Pods -->|Import beim Start| DB[(PostgreSQL)]
```

Inhalt des Blueprints:

1. **Gruppen**: `skip-admins` (Vollzugriff auf alle Namespaces und Apps) und `team-data` (Standard-Tenant).
2. **Scope-Mapping `groups`**: Schreibt die Gruppennamen des Benutzers in das Token (`request.user.groups.all()`).
3. **OAuth2/OIDC-Provider `SKIP Platform Provider`**: `client_id` und `client_secret` via `!Env` aus `OIDC_CLIENT_ID`/`OIDC_CLIENT_SECRET`, RS256-Signatur, Redirect-URIs `http://localhost:8080/auth/callback` und `http://localhost:5173/auth/callback`.
4. **Application `skip-platform`**: Verknüpft mit dem OIDC-Provider.
5. **Benutzer**: `akadmin` und `max.mustermann` (Passwörter als `password_hash`).
6. **API-Token `skip-backend-api-token`**: Token für `skip-api`, Wert via `!Env` aus `AUTHENTIK_API_TOKEN`.

Die `!Env`-Werte stammen aus `deploy/local/.env`; `make install-authentik` überträgt sie in das Secret `authentik-env`.

??? note "Passwort-Hash für den Blueprint erzeugen"
    ```bash
    kubectl exec -n authentik deployment/authentik-worker -- python3 -c "
    import django, os
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'authentik.root.settings')
    django.setup()
    from django.contrib.auth.hashers import make_password
    print(make_password('MeinPasswort123!'))
    "
    ```

---

## Implementierung in der Plattform

### Frontend (`apps/skip-web`)
- `src/hooks.server.ts`: Auth-Gate; liest `skip_token`/`skip_user`, leitet nicht authentifizierte Anfragen auf `/login` (bzw. bei `AUTH_DIRECT_REDIRECT=true` direkt zu Authentik).
- `src/lib/server/auth.ts`: `createAuthorizationUrl`, `exchangeCode`, `extractUserProfile`, `getApiAuthHeaders` (setzt `Authorization: Bearer`, lokal Fallback auf `X-User`).
- `src/routes/auth/{login,callback,logout}`: OIDC-Handshake.
- `src/routes/teams/`: Self-Service Teams Verwaltung.

### Backend (`apps/skip-api`)
- `auth/oidc.py`: `get_current_user` (Bearer-JWT-Validierung via JWKS, lokal `X-User`-Fallback), `OidcSettings`.
- `auth/authentik.py`: REST-Client für Authentik v3 API (App-Gruppen, Self-Service Teams, Benutzersuche).
- `auth/service.py`: `user_namespace_name`, `allowed_namespaces_for`.
- `auth/api.py`: `GET /api/me`, `GET /api/namespaces`, `GET /api/users?query=`.
- `teams/`: Router und Geschäftslogik unter `/api/teams`.
- `deploy/service.py`: Durchsetzung der Zugriffsregeln (Owner-Label, `skip-admins`, App-Gruppe).

---

## Umgebungsvariablen (`deploy/local/.env`)

| Variable | Verbraucher | Bedeutung |
| :--- | :--- | :--- |
| `AUTHENTIK_SECRET_KEY`, `AUTHENTIK_POSTGRES_PASSWORD` | Authentik | Secrets der Dev-Fixture (`authentik-env`) |
| `AUTHENTIK_API_URL` | `skip-api` | Cluster-interne Authentik REST-API URL |
| `AUTHENTIK_API_TOKEN` | `skip-api`, Blueprint | API-Token für Gruppen- und Benutzeroperationen |
| `OIDC_ISSUER_URL` | `skip-web`, `skip-api` | Externer OIDC-Issuer (Browser-Redirects) |
| `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET` | `skip-web`, Blueprint | OIDC-Client-Credentials |
| `OIDC_JWKS_URL` | `skip-api` | Cluster-interne JWKS-URL (Standard: `<Issuer>/jwks/`) |
| `OIDC_TOKEN_URL` | `skip-web` | Cluster-interne Token-Endpunkt-URL |
| `AUTH_DIRECT_REDIRECT` | `skip-web` | `false` = Login-Seite, `true` = direkter IdP-Redirect |

Alle Plattform-Variablen werden per Kustomize in das Secret `platform-env` geschrieben.

---

## Betrieb und Fehlersuche

```bash
make install-authentik
make status
kubectl logs -n authentik deploy/authentik-worker | grep -i blueprint
curl -I -H "Host: auth.localhost" http://localhost:8080/
```

| Problem | Ursache | Lösung |
| :--- | :--- | :--- |
| `Token exchange failed` | Authentik nicht bereit oder `OIDC_TOKEN_URL` fehlerhaft | `kubectl get pods -n authentik`, `.env` prüfen, `make dev` neu starten |
| Backend meldet `401 Ungültiges Token` | `OIDC_JWKS_URL` nicht erreichbar oder Token abgelaufen | Backend-Logs prüfen, neu anmelden |
| Sharing / Benutzersuche fehlgeschlagen | `AUTHENTIK_API_TOKEN` stimmt nicht mit Blueprint überein | `.env` prüfen, `make install-authentik` erneut ausführen |
