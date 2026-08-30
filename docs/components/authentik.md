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
    Dort wird das Passwort (`AdminPw`) für `akadmin` festgelegt. Alle Anwendungen, Provider, Gruppen und Tokens sind dank des **Blueprint-Seedings** bereits automatisch vorkonfiguriert!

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
    participant K8s as Kubernetes

    User->>Web: Ruft /templates oder /deployments auf
    Note over Web: 1. Auth-Gate prüft Session
    Web->>Web: Nicht eingeloggt -> Zeigt /login Page (Option A)
    User->>Web: Klickt "Mit Authentik anmelden"
    Web->>Auth: Redirect zu /application/o/authorize/ (mit state, client_id, scopes)
    User->>Auth: Gibt Zugangsdaten ein (admin@fh-swf.de / AdminPw)
    Auth->>Web: Redirect zurück zu /auth/callback?code=...&state=...
    Web->>Auth: POST /application/o/token/ (Tauscht Code gegen Tokens)
    Auth-->>Web: Liefert JWT access_token & id_token (inkl. groups, email)
    Web->>Web: Speichert Session in HttpOnly Cookies (skip_token, skip_user)
    
    Note over Web,API: 2. Gesicherte API-Kommunikation & RBAC
    Web->>API: HTTP Request mit "Authorization: Bearer <access_token>"
    API->>Auth: Lädt & cached Public Keys (/application/o/skip-platform/jwks/)
    API->>API: Validiert RS256-Signatur mit PyJWT & ermittelt Namespace-Rechte
    API->>K8s: Deployt App in User- oder Gruppen-Namespace
    API->>Auth: Erstellt automatisch Gruppe app-<ns>-<name> und ordnet Ersteller zu
    API-->>Web: Liefert geschützte Daten / 201 Created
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
   - `skip-admins`: Administratoren mit vollem Plattform- und Clusterzugriff.
   - `team-data`: Standard-Tenantgruppe für Data Science Teams.
2. **Scope-Mapping (`authentik_providers_oauth2.scopemapping`)**:
   - Name: `Scope: groups`
   - Bereichsname: `groups`
   - Python-Ausdruck: Übergibt die zugewiesenen Gruppennamen des Nutzers automatisch im JWT-Token (`request.user.groups.all()`).
3. **OAuth2/OpenID Provider (`authentik_providers_oauth2.oauth2provider`)**:
   - Name: `SKIP Platform Provider`
   - Dynamisches Secret: `client_secret: !Env [OIDC_CLIENT_SECRET, ...]` (aus `.env`).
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
6. **Backend API-Token (`authentik_core.token`)**:
   - Identifier: `skip-backend-api-token`
   - Dynamischer Key: `key: !Env [AUTHENTIK_API_TOKEN, ...]`
   - Ermöglicht dem Backend (`skip-api`) die automatische Verwaltung von App-Gruppen und Mitgliedern über die Authentik REST-API.

---

## 👥 Rollenkonzept & Namespace-Isolation (RBAC)

### 1. Benutzer- und Gruppen-Namespaces
* **Persönlicher Namespace (`user-<username>`):** Jeder Benutzer erhält beim ersten Deployment automatisch einen eigenen, isolierten Kubernetes-Namespace (z. B. `user-max-mustermann` oder `user-akadmin`), der on-demand erstellt wird.
* **Team-Namespaces (`team-data`, `team-ki`):** Benutzer können in Namespaces deployen, für die sie in Authentik Mitglied der gleichnamigen Gruppe sind.
* **Admins (`skip-admins`):** Haben Zugriff auf alle registrierten Namespaces im Cluster.

### 2. Dynamische App-Gruppen & Sharing (Collaboration)
* Für jedes Deployment erstellt das Backend in Authentik automatisch eine Gruppe nach dem Muster **`app-<namespace>-<name>`** (z. B. `app-team-data-my-jupyter`).
* **Ersteller (Owner):** Wird beim Deployment automatisch als Mitglied eingetragen und erhält Owner-Rechte.
* **App-Sharing:** Über die Deployments-Ansicht im Frontend können Besitzer weitere Benutzer (z. B. Studierende oder Projektkollegen) zur App-Gruppe hinzufügen. Freigeschaltete Mitglieder sehen die App sofort in ihrer eigenen Deployments-Liste.
* **Automatisches Cleanup:** Wird die App gelöscht, wird die zugehörige Authentik-Gruppe automatisch über die REST-API gelöscht.

---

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

### 1. Frontend: `apps/skip-web` (SvelteKit 2 & Svelte 5)

* **Auth-Gate & Login-Page ([`src/routes/login/+page.svelte`](file:///home/stefan/Schreibtisch/Git/PG-SKIP-Platform/apps/skip-web/src/routes/login/+page.svelte))**:
  * Unangemeldete Besucher werden automatisch auf `/login` umgeleitet.
  * Umschaltbar auf Direkt-Redirect zu Authentik via `AUTH_DIRECT_REDIRECT=true` in `.env`.
* **OIDC Helper ([`src/lib/server/auth.ts`](file:///home/stefan/Schreibtisch/Git/PG-SKIP-Platform/apps/skip-web/src/lib/server/auth.ts))**:
  * `createAuthorizationUrl`: Baut die Login-URL zu Authentik auf.
  * `exchangeCode`: Tauscht den Authorization Code serverseitig gegen Tokens ein.
  * `extractUserProfile`: Parst das JWT-Token und liefert Name, E-Mail und Gruppen.
  * `getApiAuthHeaders`: Fügt bei API-Aufrufen automatisch den Header `Authorization: Bearer <token>` an.
* **Dynamisches Deployment ([`src/routes/deploy/[id]`](file:///home/stefan/Schreibtisch/Git/PG-SKIP-Platform/apps/skip-web/src/routes/deploy/[id]))**:
  * Namespace-Dropdown zeigt nur die für den angemeldeten Benutzer freigegebenen Namespaces.
* **Deployments & Sharing ([`src/routes/deployments`](file:///home/stefan/Schreibtisch/Git/PG-SKIP-Platform/apps/skip-web/src/routes/deployments))**:
  * Zeigt Rollen-Badges (`Owner` vs. `Mitglied`) und Erfolgsmeldungen.
  * Integriertes Freigabe-Modal zum Teilen von Apps mit anderen Benutzern.

---

### 2. Backend: `apps/skip-api` (FastAPI)

* **Authentik REST-API Client ([`authentik_client.py`](file:///home/stefan/Schreibtisch/Git/PG-SKIP-Platform/apps/skip-api/authentik_client.py))**:
  * `create_app_group` / `delete_app_group`: Verwaltet Lebenszyklus der Gruppen `app-<ns>-<name>`.
  * `add_user_to_app_group` / `remove_user_from_app_group`: Verwaltet Mitglieder.
  * `search_users`: Liefert Autocomplete-Suchergebnisse für aktive Benutzer.
* **JWT-Validierung ([`auth.py`](file:///home/stefan/Schreibtisch/Git/PG-SKIP-Platform/apps/skip-api/auth.py))**:
  * Validiert Bearer-Tokens asymmetrisch via **RS256** und **JWKS** gegen Authentik.
  * Extrahiert `username`, `email` und `groups`.
* **Namespace- & Ressourcen-Absicherung ([`main.py`](file:///home/stefan/Schreibtisch/Git/PG-SKIP-Platform/apps/skip-api/main.py))**:
  * `GET /api/namespaces`: Gibt erlaubte Namespaces des Benutzers zurück.
  * `POST /api/apps`: Validiert Namespace-Rechte und legt den persönlichen Namespace bei Bedarf automatisch an.
  * `GET /api/apps`: Multi-Tenancy Filterung nach Owner und Gruppenmitgliedschaft.
  * `GET/POST/DELETE /api/apps/{tpl}/{ns}/{name}/members`: Endpunkte für das App-Sharing.

---

## ⚙️ Umgebungsvariablen (`.env.example`)

```dotenv
# Authentik Secrets
AUTHENTIK_SECRET_KEY=oBCCJASp5zbkniNmeapEZEfKwvKs6KsJPh3eEA7SkO9esISRsn1/yMl3bZlYYt+Y9UVOlM9yjKE5uX+B
AUTHENTIK_POSTGRES_PASSWORD=bjFb0WKE3uZTtUtmMOT9KiPuxzvAeKpHI7bTUM+Kh69OrUbu

# Authentik REST API & Token
AUTHENTIK_API_URL=http://authentik-server:9000
AUTHENTIK_API_TOKEN=skip-backend-api-token-secret-local-dev-12345

# OIDC Client Konfiguration
OIDC_ISSUER_URL=http://auth.localhost:8080/application/o/skip-platform/
OIDC_CLIENT_ID=kTR1jMV4yE1AauRard9rMBoD0yBs1yQN8TEczVjh
OIDC_CLIENT_SECRET=K32Ch9QIxp6RKZ4cqgMnSUgT2axdO25iHGYT8INefiYHCN7F1a8sWSC0yQwvnYin845sxVDNIPhkVjNysbRY4FQ1omGiEv5kuWESQJmgzuleYTtYMzfGN5XK7t7P2wbs

# Frontend Auth Gate (false = Login-Page, true = Direkt-Redirect)
AUTH_DIRECT_REDIRECT=false
```

---

## 💡 Cluster stoppen vs. zurücksetzen

| Befehl | Auswirkung | Wann nutzen? |
| :--- | :--- | :--- |
| `just stop-local` | Pausiert den k3d-Cluster. Alle Docker-Volumes und gesetzten Passwörter bleiben **100 % erhalten**. | Feierabend, PC-Neustart |
| `just start-local` | Setzt den pausierten Cluster nahtlos fort. | Weiterarbeiten am nächsten Tag |
| `just reset-local` | Löscht den Cluster komplett. Dank **Blueprint** wird Authentik beim anschließenden `create-local` automatisch wieder frisch befüllt. | Kompletter Reset / Fehlersuche |
