# Authentik (Identity & Access Management)

[Authentik](https://goauthentik.io/) ist der Identity Provider (IdP) und Single-Sign-On-Dienst (SSO) der SKIP-Plattform. Er authentifiziert Benutzer per **OpenID Connect (OIDC)** für das Frontend (`skip-web`) und stellt die JWT-Bearer-Tokens aus, die das Backend (`skip-api`) validiert. Zusätzlich verwaltet das Backend über die Authentik-REST-API pro App eine Gruppe, mit der Apps geteilt werden.

!!! info "Zuständigkeit"
    Wie MinIO und LiteLLM ist Authentik ein [Shared Service](services.md): Das produktive Authentik betreibt das Infrastruktur-Repository. Dieses Repository liefert nur die Integration (OIDC-Client, JWT-Validierung, Gruppenverwaltung) und eine lokale **Dev-Fixture** unter `deploy/local/dependencies/authentik/`, die `make install-authentik` in den Namespace `authentik` installiert.

---

## 🔑 Zugangsdaten & URLs (lokale Umgebung)

| Parameter | Wert |
| :--- | :--- |
| **Web-UI (Ingress)** | [http://auth.localhost:8080](http://auth.localhost:8080) |
| **Admin-Interface** | [http://auth.localhost:8080/if/admin/](http://auth.localhost:8080/if/admin/) |
| **Administrator** | `akadmin` / `AdminPw` (Gruppen `authentik Admins`, `skip-admins`) |
| **Testbenutzer** | `max.mustermann` / `Start123!` (Gruppe `team-data`) |
| **OIDC-Issuer** | `http://auth.localhost:8080/application/o/skip-platform/` |
| **Cluster-intern** | `http://authentik-server.authentik.svc.cluster.local:9000` |

Alle Benutzer, Gruppen, der OIDC-Provider und der API-Token für das Backend werden beim ersten Start automatisch per **Blueprint** angelegt – es ist keine Klickarbeit nötig.

---

## 🔄 Ablauf der Authentifizierung

```mermaid
sequenceDiagram
    autonumber
    actor User as Benutzer
    participant Web as skip-web (Frontend)
    participant Auth as Authentik (IdP)
    participant API as skip-api (Backend)
    participant K8s as Kubernetes

    User->>Web: Ruft /templates oder /deployments auf
    Note over Web: hooks.server.ts prüft die Session-Cookies
    Web->>Web: Nicht eingeloggt -> /login (oder Direkt-Redirect)
    User->>Web: Klickt "Mit Authentik anmelden"
    Web->>Auth: Redirect zu /application/o/authorize/ (client_id, scopes, state)
    User->>Auth: Meldet sich an
    Auth->>Web: Redirect zu /auth/callback?code=...&state=...
    Web->>Auth: POST /application/o/token/ (OIDC_TOKEN_URL, cluster-intern)
    Auth-->>Web: access_token & id_token (inkl. groups, email)
    Web->>Web: Session in HttpOnly-Cookies (skip_token, skip_user)

    Note over Web,API: Gesicherte API-Kommunikation
    Web->>API: Authorization: Bearer <access_token>
    API->>Auth: Lädt & cached die JWKS (OIDC_JWKS_URL)
    API->>API: Prüft RS256-Signatur, ermittelt erlaubte Namespaces
    API->>K8s: Deployt die App in user-<name> oder team-<x>
    API->>Auth: Legt Gruppe app-<ns>-<name> an, trägt den Ersteller ein
    API-->>Web: 201 Created
```

---

## 📜 Automatisches Seeding via Blueprint

`deploy/local/dependencies/authentik/blueprint.yaml` wird per Kustomize zur ConfigMap `authentik-blueprints` und in Server und Worker unter `/blueprints/custom/skip-platform.yaml` gemountet. Authentik importiert die Datei beim Start:

```mermaid
graph LR
    BP["blueprint.yaml<br/>(im Repository)"] -->|kustomize| CM["ConfigMap: authentik-blueprints"]
    CM -->|Volume-Mount| Pods["authentik-server & -worker"]
    Pods -->|Import beim Start| DB[(PostgreSQL)]
```

Inhalt des Blueprints:

1. **Gruppen**: `skip-admins` (Vollzugriff auf alle Namespaces und Apps) und `team-data` (Standard-Tenant).
2. **Scope-Mapping `groups`**: schreibt die Gruppennamen des Benutzers in den Token (`request.user.groups.all()`).
3. **OAuth2/OIDC-Provider `SKIP Platform Provider`**: `client_id`/`client_secret` per `!Env` aus `OIDC_CLIENT_ID`/`OIDC_CLIENT_SECRET`, Signatur mit dem selbstsignierten Authentik-Zertifikat (RS256), Redirect-URIs `http://localhost:8080/auth/callback` (Ingress) und `http://localhost:5173/auth/callback` (`npm run dev`).
4. **Application `skip-platform`**, mit dem Provider verknüpft.
5. **Benutzer**: `akadmin` und `max.mustermann` (Passwörter als `password_hash`).
6. **API-Token `skip-backend-api-token`** für `skip-api`, Wert per `!Env` aus `AUTHENTIK_API_TOKEN`.
7. **Proxy-Provider `SKIP Apps Provider`**: Für Traefik Forward-Auth (`mode: forward_domain`, `external_host: http://auth.apps.localhost:8080`, `cookie_domain: apps.localhost`).
8. **Application `skip-apps`**: Bündelt den Apps-Proxy-Provider für alle deployten Apps unter `*.apps.localhost:8080`.
9. **authentik Embedded Outpost**: Verknüpft den `SKIP Apps Provider` mit dem integrierten Outpost-Dienst.
10. **Expression-Policy `skip-apps-access-policy`**: Autorisierungsprüfung für `*.apps.localhost:8080` (Erlaubt Zugriff für persönliche User-Namespaces, Team-Gruppen, geteilte App-Gruppen `app-<ns>-<prefix>` sowie `skip-admins`).

Die `!Env`-Werte kommen aus `deploy/local/.env`; `make install-authentik` schreibt sie in das Secret `authentik-env`. Die Defaults im Blueprint entsprechen `.env.example`, damit alles auch ohne Anpassung zusammenpasst.

??? tip "Passwort-Hash für den Blueprint erzeugen"
    ```bash
    kubectl exec -n authentik deployment/authentik-worker -- python3 -c "
    import django, os
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'authentik.root.settings')
    django.setup()
    from django.contrib.auth.hashers import make_password
    print(make_password('MeinPasswort123!'))
    "
    ```
    `password:` (Klartext, wird beim Import gehasht) funktioniert ebenfalls; `password_hash:` übernimmt den Hash unverändert.

---

## 👥 Rollen & Namespaces

| Wer | Darf deployen nach | Sieht |
| :--- | :--- | :--- |
| Jeder Benutzer | persönlicher Namespace `user-<username>` (wird beim ersten Deploy angelegt) | eigene Apps |
| Mitglied einer Gruppe aus `ALLOWED_NAMESPACES` (z. B. `team-data`) | zusätzlich den gleichnamigen Namespace | eigene Apps |
| Mitglied einer App-Gruppe `app-<ns>-<name>` | – | die geteilte App (lesend, kein Löschen) |
| `skip-admins` | alle Namespaces | alle Apps, mit Owner-Rechten |

**App-Sharing & Rollen**: Beim Deploy legt `skip-api` in Authentik die Elterngruppe `app-<namespace>-<name>` sowie untergeordnete Rollengruppen `app-<namespace>-<name>:<role>` (z. B. `:developer`, `:user`, `:viewer`) an und weist dem Ersteller die höchste Rolle zu. Über *Teilen* in der Deployments-Ansicht kann der Besitzer weitere Benutzer mit einer spezifischen Rolle hinzufügen (`POST /api/apps/{tpl}/{ns}/{name}/members`). Beim Ändern oder Entfernen werden die Gruppenzugehörigkeiten synchronisiert; beim Löschen der App werden alle Gruppen entfernt.

---

## 🛡️ Capability: `identity` (App-spezifisches OIDC & RBAC)

Anwendungen, die ein internes Rollen- und Identitätsmanagement benötigen (z. B. `templates/identity-demo/`), fordern über ihr App-Template die Capability `identity` an:

```yaml
capabilities:
  - name: auth
    type: identity
```

### Automatische Provisionierung
Der `capability-operator` (`capabilities.authentik.AuthentikCapability`) reagiert auf den erzeugten `CapabilityClaim` und provisioniert vollautomatisch:
1. **OAuth2/OpenID-Provider** in Authentik mit Redirect-URIs für die App (`*.apps.localhost:8080/auth/callback`).
2. **Authentik Application** verknüpft mit dem Provider.
3. **Application Entitlements** für jede definierte Rolle (`developer`, `user`, `viewer`).
4. **Policy-Bindings**, die jedes Entitlement an die jeweilige Rollengruppe (`app-<ns>-<name>:<role>`) binden.
5. **Credentials Secret** `<claim>-credentials` mit den Schlüsseln `issuer`, `clientId`, `clientSecret` und `redirectUri`.

### OIDC-Token & Rollen-Claim
Über das Authentik Scope-Mapping `roles` (bzw. Entitlements) liefert das ausgestellte ID-Token der Anwendung die exakte Rolle des Benutzers:
```json
{
  "sub": "user-uuid",
  "preferred_username": "max.mustermann",
  "email": "max@example.local",
  "roles": ["developer"]
}
```

### DNS & Issuer-Harmonisierung
Sowohl der Browser des Nutzers als auch der Container im Kubernetes-Cluster greifen auf denselben Issuer zu:
- **Browser:** `http://auth.apps.localhost:8080/application/o/<slug>/`
- **In-Cluster:** CoreDNS leitet `auth.apps.localhost` intern auf den Kubernetes-Service `authentik-issuer` (Port 8080 -> 9000) um.
Dadurch stimmen `iss`-Claim und Token-Validierung ohne URL-Diskrepanzen überein.

---

## 💻 Implementierung

### Frontend (`apps/skip-web`)

- `src/hooks.server.ts`: Auth-Gate. Liest `skip_token`/`skip_user`, leitet Unangemeldete auf `/login` (oder mit `AUTH_DIRECT_REDIRECT=true` direkt zu Authentik).
- `src/lib/server/auth.ts`: `createAuthorizationUrl`, `exchangeCode` (nutzt `OIDC_TOKEN_URL`, sonst den Issuer), `extractUserProfile`, `getApiAuthHeaders` (setzt `Authorization: Bearer`, ohne Token lokal `X-User`).
- `src/routes/auth/{login,callback,logout}`: OIDC-Handshake; `src/routes/login`: SKIP-Login-Seite.
- `src/routes/deploy/[id]`: Namespace-Auswahl aus `GET /api/namespaces`; `src/routes/deployments`: Owner/Mitglied-Badges und Freigabe-Dialog.

### Backend (`apps/skip-api/auth/`)

- `oidc.py`: `get_current_user` (Bearer-JWT via JWKS, lokal `X-User`-Fallback), `OidcSettings` aus `OIDC_*`.
- `authentik.py`: REST-Client (`create_app_group`, `add_user_to_app_group`, `remove_user_from_app_group`, `get_app_group_members`, `search_users`). Fehler werden geloggt, nicht durchgereicht – ohne Authentik funktioniert die Plattform, nur ohne Sharing.
- `service.py`: `user_namespace_name`, `allowed_namespaces_for` (persönlich + Gruppen, Admins alles).
- `api.py`: `GET /api/me`, `GET /api/namespaces`, `GET /api/users?query=`.
- `deploy/service.py`: setzt die Zugriffsregeln um (Owner-Label, `skip-admins`, App-Gruppe) und bietet `list_members`/`add_member`/`remove_member`.

---

## ⚙️ Umgebungsvariablen (`deploy/local/.env`)

| Variable | Verbraucher | Bedeutung |
| :--- | :--- | :--- |
| `AUTHENTIK_SECRET_KEY`, `AUTHENTIK_POSTGRES_PASSWORD` | Authentik | Secrets der Dev-Fixture (Secret `authentik-env`) |
| `AUTHENTIK_API_URL` | `skip-api` | REST-API, cluster-intern |
| `AUTHENTIK_API_TOKEN` | `skip-api`, Blueprint | API-Token für Gruppen/Mitglieder |
| `OIDC_ISSUER_URL` | `skip-web`, `skip-api` | Issuer über den Ingress (Browser-Redirects) |
| `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET` | `skip-web`, Blueprint | OIDC-Client `SKIP Platform` |
| `OIDC_JWKS_URL` | `skip-api` | JWKS cluster-intern (leer = `<Issuer>/jwks/`) |
| `OIDC_TOKEN_URL` | `skip-web` | Token-Endpunkt cluster-intern (leer = aus dem Issuer abgeleitet) |
| `AUTH_DIRECT_REDIRECT` | `skip-web` | `false` = Login-Seite, `true` = direkter Redirect |

Alle Werte landen über Kustomize im Secret `platform-env` (`skip-api` und `skip-web` binden es per `envFrom`). Änderungen greifen nach `make install-authentik` (Fixture) bzw. einem Neustart von `make dev` (Plattform).

---

## 🛠️ Betrieb & Fehlersuche

```bash
make install-authentik                 # (neu) installieren, wartet auf den Rollout
make status                            # zeigt u. a. die Authentik-Pods
kubectl logs -n authentik deploy/authentik-worker | grep -i blueprint   # Blueprint-Import
curl -I -H "Host: auth.localhost" http://localhost:8080/               # Ingress-Test
```

| Problem | Ursache | Lösung |
| :--- | :--- | :--- |
| Login-Seite meldet „Token exchange failed“ | Authentik noch nicht bereit oder `OIDC_TOKEN_URL` falsch | `kubectl get pods -n authentik`, Werte in `.env` prüfen, `make dev` neu starten |
| Backend antwortet `401 Ungültiges Token` | JWKS nicht erreichbar (`OIDC_JWKS_URL`) oder Token abgelaufen | Backend-Logs, neu anmelden |
| Sharing schlägt fehl / keine Benutzer im Dialog | `AUTHENTIK_API_TOKEN` passt nicht zum Blueprint | `.env` prüfen, `make install-authentik` (Blueprint läuft erneut) |
| `make stop-local` / `start-local` | Cluster pausieren und fortsetzen, Daten bleiben erhalten | – |
| `make reset-local` | Cluster löschen; der Blueprint befüllt Authentik danach wieder | – |
