# Authentik (Identity & Access Management)

[Authentik](https://goauthentik.io/) ist der zentrale Identity Provider (IdP) und Single-Sign-On-Dienst (SSO) der SKIP-Plattform. Er ermöglicht die einheitliche Authentifizierung und Autorisierung über **OpenID Connect (OIDC)** und **OAuth2** für das Frontend (`skip-web`), das Backend (`skip-api`) sowie für alle über Templates bereitgestellten Nutzeranwendungen (z. B. Jupyter, Marimo).

---

## 🔑 Zugangsdaten & URLs (Lokale Umgebung)

| Parameter | Wert |
| :--- | :--- |
| **Standard-Administrator** | `akadmin` (oder `admin@fh-swf.de`) |
| **Admin Initial-Passwort** | `AdminPw` |
| **Standard-Testbenutzer** | `max.mustermann` (oder `max@fh-swf.de`) |
| **Testbenutzer-Passwort** | `Start123!` |
| **Testbenutzer-Gruppe** | `team-data` |
| **Ingress Web-URL** | [http://auth.localhost:8080](http://auth.localhost:8080) |
| **Initial Setup Flow** | [http://auth.localhost:8080/if/flow/initial-setup/](http://auth.localhost:8080/if/flow/initial-setup/) |
| **Admin Interface** | [http://auth.localhost:8080/if/admin/](http://auth.localhost:8080/if/admin/) |
| **Port-Forward (Skaffold)** | `http://localhost:9002` |

!!! tip "Erstmalige Initialisierung bei frischem Cluster"
    Beim allerersten Start eines neu erstellten Clusters wird der Administrator-Account über den Initial-Setup-Flow initialisiert:  
    👉 **[http://auth.localhost:8080/if/flow/initial-setup/](http://auth.localhost:8080/if/flow/initial-setup/)**  
    Dort wird das Passwort (`AdminPw`) für `akadmin` festgelegt. Alle Anwendungen, Provider und Gruppen sind dank des **Blueprint-Seedings** bereits automatisch vorkonfiguriert!

---

## 🔄 End-to-End Funktionsweise der Authentifizierung

Das Zusammenspiel zwischen Benutzer, SvelteKit-Frontend, Authentik und FastAPI-Backend erfolgt über den standardisierten **OIDC Authorization Code Flow** und **JWT-Bearer-Tokens**:

```mermaid
sequenceDiagram
    autonumber
    actor User as Benutzer
    participant Web as skip-web (Frontend)
    participant Auth as Authentik (IdP)
    participant API as skip-api (Backend)

    User->>Web: Klickt auf "Mit Authentik anmelden"
    Web->>Auth: Redirect zu /application/o/authorize/ (mit state, client_id, scopes)
    User->>Auth: Gibt Zugangsdaten ein (admin@fh-swf.de / AdminPw)
    Auth->>Web: Redirect zurück zu /auth/callback?code=...&state=...
    Web->>Auth: POST /application/o/token/ (Tauscht Code gegen Tokens)
    Auth-->>Web: Liefert JWT access_token & id_token (inkl. groups, email)
    Web->>Web: Speichert session in HttpOnly Cookies (skip_token, skip_user)
    
    Note over Web,API: Gesicherte API-Kommunikation
    Web->>API: HTTP Request mit "Authorization: Bearer <access_token>"
    API->>Auth: Lädt & cached Public Keys (/application/o/skip-platform/jwks/)
    API->>API: Validiert RS256-Signatur mit PyJWT & extrahiert User/Groups
    API-->>Web: Liefert geschützte Daten / deployt KRO-Workloads
```

---

## 📜 Automatisches Seeding via Authentik Blueprints

Damit Entwickler und Kollegen nach einem `just create-local` oder `just reset-local` **keine manuelle Klickarbeit** in Authentik leisten müssen, nutzt die SKIP-Plattform das deklarative **Blueprint-System** von Authentik.

### Wie funktioniert das Blueprint-System?

```mermaid
graph LR
    BP["blueprint.yaml<br/>(im Git-Repo)"] -->|kustomize| CM["ConfigMap: authentik-blueprints"]
    CM -->|Volume Mount| Pods["Authentik Server & Worker<br/>/blueprints/custom/skip-platform.yaml"]
    Pods -->|Automatischer Import beim Start| DB[(PostgreSQL Datenbank)]
```

### Was ist in [`blueprint.yaml`](file:///home/stefan/Schreibtisch/Git/PG-SKIP-Platform/infra/deploy/services/authentik/blueprint.yaml) definiert?

Die Datei [`infra/deploy/services/authentik/blueprint.yaml`](file:///home/stefan/Schreibtisch/Git/PG-SKIP-Platform/infra/deploy/services/authentik/blueprint.yaml) beschreibt die gesamte Authentik-Infrastruktur als Code:

1. **Gruppen (`authentik_core.group`)**:
   - `skip-admins`: Administratoren mit vollem Zugriff.
   - `team-data`: Standard-Nutzergruppe für Data Scientists.
2. **Scope-Mapping (`authentik_providers_oauth2.scopemapping`)**:
   - Name: `Scope: groups`
   - Bereichsname: `groups`
   - Python-Ausdruck: Übergibt die zugewiesenen Gruppennamen des Nutzers automatisch im JWT-Token (`request.user.groups.all()`).
3. **OAuth2/OpenID Provider (`authentik_providers_oauth2.oauth2provider`)**:
   - Name: `SKIP Platform Provider`
   - Feste `client_id` & `client_secret` (aus `.env.example`).
   - Signatur mit dem `authentik Self-signed Certificate` (RS256).
   - Erlaubte Redirect-URIs: `http://localhost:5173/auth/callback` und `http://localhost:8080/auth/callback`.
   - Zuweisung der Scopes `openid`, `email`, `profile` und `groups`.
4. **Application (`authentik_core.application`)**:
   - Name: `SKIP Platform`
   - Slug: `skip-platform`
   - Verknüpfung mit dem OAuth2-Provider.
5. **Standard-Benutzer (`authentik_core.user`)**:
   - `akadmin`: Administrator (`admin@fh-swf.de`) in den Gruppen `authentik Admins` und `skip-admins`.
   - `max.mustermann`: Testbenutzer (`max@fh-swf.de`) in der Gruppe `team-data`.

### 🔐 Passwort-Hashes für Blueprints generieren

Um Passwörter im Blueprint sicher als Hash (`password_hash`) statt im Klartext zu hinterlegen, kann der Django-PBKDF2-Hash direkt über den Authentik-Worker erzeugt werden:

```bash
kubectl exec -n platform-system deployment/authentik-worker -- python3 -c "
import django, os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'authentik.root.settings')
django.setup()
from django.contrib.auth.hashers import make_password
print(make_password('MeinPasswort123!'))
"
```

**Verwendung im Blueprint:**
```yaml
  - model: authentik_core.user
    identifiers:
      username: max.mustermann
    attrs:
      name: Max Mustermann
      email: max@fh-swf.de
      is_active: true
      password_hash: "pbkdf2_sha256$1000000$..."
      groups:
        - !Find [authentik_core.group, [name, "team-data"]]
    state: present
```

!!! note "Unterschied zwischen `password` und `password_hash`"
    * **`password:`** Erwartet Klartext (z. B. `"MeinPw"`) ➔ Authentik hasht das Passwort beim Blueprint-Import automatisch.
    * **`password_hash:`** Erwartet einen fertigen Hash (z. B. `"pbkdf2_sha256$..."`) ➔ Authentik übernimmt den Hash direkt ohne erneutes Hashen.

---

## 💻 Technische Implementierung in der Plattform

### 1. Frontend: `apps/skip-web` (SvelteKit)

* **OIDC Helper ([`apps/skip-web/src/lib/server/auth.ts`](file:///home/stefan/Schreibtisch/Git/PG-SKIP-Platform/apps/skip-web/src/lib/server/auth.ts))**:
  * `createAuthorizationUrl`: Baut die Login-URL zu Authentik auf.
  * `exchangeCode`: Tauscht den Authorization Code serverseitig gegen Tokens ein.
  * `extractUserProfile`: Parst das JWT-Token und liefert Name, E-Mail und Gruppen.
  * `getApiAuthHeaders`: Fügt bei API-Aufrufen automatisch den Header `Authorization: Bearer <token>` an.
* **Auth-Endpunkte**:
  * `/auth/login`: Initiator mit CSRF-State-Cookie.
  * `/auth/callback`: Empfängt den Code, setzt sichere Session-Cookies (`skip_token`, `skip_user`) und leitet weiter.
  * `/auth/logout`: Löscht alle Session-Cookies.
* **Hooks & Layout**:
  * [`hooks.server.ts`](file:///home/stefan/Schreibtisch/Git/PG-SKIP-Platform/apps/skip-web/src/hooks.server.ts): Extrahiert das Cookie und setzt `locals.user` & `locals.token`.
  * [`nav-user.svelte`](file:///home/stefan/Schreibtisch/Git/PG-SKIP-Platform/apps/skip-web/src/lib/components/nav-user.svelte): Zeigt den Login-Button bzw. Avatar, Benutzername und Gruppen-Badges in der Sidebar an.

---

### 2. Backend: `apps/skip-api` (FastAPI)

* **JWT-Validierung ([`apps/skip-api/auth.py`](file:///home/stefan/Schreibtisch/Git/PG-SKIP-Platform/apps/skip-api/auth.py))**:
  * Nutzt **PyJWT** (`jwt.PyJWKClient`) zum automatischen Abrufen und Cachen der Signaturschlüssel von Authentik (`/jwks/`).
  * **Intelligente DNS-Auflösung**:
    * Im Kubernetes-Cluster: Fragt die Schlüssel direkt über Cluster-DNS ab (`http://authentik-server:9000/.../jwks/`).
    * Außerhalb des Clusters: Nutzt die Ingress-URL (`http://auth.localhost:8080/.../jwks/`).
  * **Benutzermodell**:
    ```python
    class AuthenticatedUser(BaseModel):
        username: str
        email: str | None = None
        groups: list[str] = Field(default_factory=list)
        sub: str | None = None
    ```
* **Dependency Injection in [`apps/skip-api/main.py`](file:///home/stefan/Schreibtisch/Git/PG-SKIP-Platform/apps/skip-api/main.py)**:
  * `current_user`: Liest den Benutzernamen aus dem verifizierten JWT-Token.
  * `GET /api/me`: Gibt das Profil und die Gruppen des angemeldeten Benutzers zurück.
  * **Dev-Fallback**: Solange `SKIP_ENV=local` aktiv ist und kein Bearer-Token mitgesendet wird, wird weiterhin der Header `X-User: <username>` akzeptiert.

---

## ⚙️ Umgebungsvariablen (`.env.example`)

In `infra/deploy/overlays/local/.env` und `apps/skip-web/.env`:

```dotenv
# Authentik Secrets
AUTHENTIK_SECRET_KEY=oBCCJASp5zbkniNmeapEZEfKwvKs6KsJPh3eEA7SkO9esISRsn1/yMl3bZlYYt+Y9UVOlM9yjKE5uX+B
AUTHENTIK_POSTGRES_PASSWORD=bjFb0WKE3uZTtUtmMOT9KiPuxzvAeKpHI7bTUM+Kh69OrUbu

# OIDC Client Konfiguration
OIDC_ISSUER_URL=http://auth.localhost:8080/application/o/skip-platform/
OIDC_CLIENT_ID=kTR1jMV4yE1AauRard9rMBoD0yBs1yQN8TEczVjh
OIDC_CLIENT_SECRET=K32Ch9QIxp6RKZ4cqgMnSUgT2axdO25iHGYT8INefiYHCN7F1a8sWSC0yQwvnYin845sxVDNIPhkVjNysbRY4FQ1omGiEv5kuWESQJmgzuleYTtYMzfGN5XK7t7P2wbs
```

---

## 🧪 Entwickler-Tests & cURL

### 1. Token per cURL abrufen (Client Credentials)
```bash
TOKEN=$(curl -s -X POST http://auth.localhost:8080/application/o/token/ \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "grant_type=client_credentials" \
  -d "client_id=kTR1jMV4yE1AauRard9rMBoD0yBs1yQN8TEczVjh" \
  -d "client_secret=K32Ch9QIxp6RKZ4cqgMnSUgT2axdO25iHGYT8INefiYHCN7F1a8sWSC0yQwvnYin845sxVDNIPhkVjNysbRY4FQ1omGiEv5kuWESQJmgzuleYTtYMzfGN5XK7t7P2wbs" \
  -d "scope=openid profile email groups" | jq -r .access_token)
```

### 2. Backend `/api/me` mit Bearer Token testen
```bash
curl -H "Authorization: Bearer $TOKEN" http://localhost:8000/api/me
```

---

## 💡 Cluster stoppen vs. zurücksetzen

| Befehl | Auswirkung | Wann nutzen? |
| :--- | :--- | :--- |
| `just stop-local` | Pausiert den k3d-Cluster. Alle Docker-Volumes und gesetzten Passwörter bleiben **100 % erhalten**. | Feierabend, PC-Neustart |
| `just start-local` | Setzt den pausierten Cluster nahtlos fort. | Weiterarbeiten am nächsten Tag |
| `just reset-local` | Löscht den Cluster komplett. Dank **Blueprint** wird Authentik beim anschließenden `create-local` automatisch wieder frisch befüllt. | Kompletter Reset / Fehlersuche |
