# Frontend (`skip-web`)

Das Web-Frontend `skip-web` (`apps/skip-web/`) ist eine **SvelteKit 2**-Anwendung auf Basis von **Svelte 5 (Runes)** und TypeScript. Es fungiert als zentrale Benutzerschnittstelle der Plattform und setzt auf serverseitiges Rendering (SSR) sowie SvelteKit Server Actions, um sämtliche API-Aufrufe gegen `skip-api` sicher auf dem Server auszuführen.

*(Hinweis: Dieses Kapitel beschreibt den technischen Aufbau der Frontend-Anwendung. Die Bedienung der Oberfläche aus Sicht der Endnutzer ist im Kapitel [Oberfläche und Bedienung](../user-manual/ui-and-usage.md) beschrieben.)*

---

## Technologie-Stack

- **Applikations-Framework**: SvelteKit 2 mit Node-Adapter (`@sveltejs/adapter-node`) für den Betrieb als Container im Kubernetes-Cluster
- **Reaktivitätsmodell**: Svelte 5 Runes (`$state`, `$derived`, `$effect`, `$props`)
- **Styling & Design-System**: Tailwind CSS v4 in Kombination mit Komponenten auf Basis von Bits UI / shadcn-svelte und Lucide-Icons
- **Authentifizierung**: Serverseitiger OpenID Connect (OIDC) Authorization Code Flow gegen Authentik mit `HttpOnly`-Cookies

---

## Architektur & Datenfluss (Backend-for-Frontend)

`skip-web` folgt dem **Backend-for-Frontend (BFF)**-Muster: Der Browser des Benutzers kommuniziert für Plattformoperationen nicht direkt mit `skip-api` oder Authentik-APIs, sondern ruft die SvelteKit-Serverrouten (`+page.server.ts` und `+server.ts`) auf.

```mermaid
sequenceDiagram
    autonumber
    participant Browser as Browser (Svelte 5 UI)
    participant Hook as SvelteKit Server<br/>(hooks.server.ts & +page.server.ts)
    participant Auth as Authentik (OIDC)
    participant API as skip-api (FastAPI)

    Browser->>Hook: HTTP-Request auf geschützte Route
    Hook->>Hook: Prüfe HttpOnly-Cookies (skip_token, skip_user)

    alt Nicht angemeldet
        Hook-->>Browser: HTTP 303 Redirect auf /login (bzw. /auth/login)
        Browser->>Auth: OIDC Login (/application/o/authorize/)
        Auth-->>Hook: Redirect auf /auth/callback?code=...
        Hook->>Auth: POST /application/o/token/ (Code gegen JWT tauschen)
        Auth-->>Hook: access_token & id_token
        Hook-->>Browser: Setze HttpOnly-Cookies & Redirect auf Zielseite
    else Angemeldet
        Hook->>API: Server-to-Server Request (Authorization: Bearer <skip_token>)
        API-->>Hook: JSON-Antwort
        Hook-->>Browser: Gerenderte Seite / Action-Ergebnis
    end
```

Dieses Architekturmuster bietet drei wesentliche Vorteile:

1. **Kein Token-Zugriff durch Client-JavaScript**: Das OIDC-Zugriffstoken (`skip_token`) wird als `HttpOnly`-Cookie gespeichert und ist dadurch vor dem Auslesen über Cross-Site-Scripting (XSS) geschützt.
2. **Interne Cluster-Kommunikation**: Alle Aufrufe an `skip-api` erfolgen vom SvelteKit-Node-Server über das interne Cluster-Netzwerk (`BACKEND_URL`), sodass das Backend nicht zwingend öffentlich im Browser exponiert werden muss.
3. **Einheitliche Netzwerkpfade für OIDC**: Über getrennte Konfigurationsvariablen nutzt das Frontend für Browser-Weiterleitungen die öffentliche Authentik-URL (`OIDC_PUBLIC_URL`), während der Token-Austausch im Callback direkt über den internen Cluster-DNS-Namen (`OIDC_INTERNAL_URL`) abläuft.

---

## Authentifizierungs- und Session-Handling

### 1. Zentrales Auth-Gate (`src/hooks.server.ts`)
Der globale Request-Hook `handle` wird vor jedem Seitenaufruf auf dem SvelteKit-Server ausgeführt:

- Er liest die Cookies `skip_token` und `skip_user` aus und hinterlegt sie in `event.locals.token` und `event.locals.user`.
- Öffentliche Pfade (`/login`, `/auth/login`, `/auth/callback`, `/auth/logout`) sowie statische Assets sind ohne Sitzung erreichbar.
- Ruft ein bereits angemeldeter Benutzer `/login` auf, leitet der Hook direkt auf `/templates` weiter.
- Ruft ein unangemeldeter Benutzer eine geschützte Route auf, leitet der Hook – abhängig von `AUTH_DIRECT_REDIRECT` – entweder auf die Login-Landingpage `/login` oder unmittelbar auf `/auth/login` weiter und übergibt die ursprünglich angeforderte URL als `redirect`-Parameter.

### 2. OIDC-Hilfsmodul (`src/lib/server/auth.ts`)
Das Servermodul kapselt die gesamte OIDC-Protokolllogik:

- **`createAuthorizationUrl(redirectUri, state)`**: Erzeugt die Authentik-Autorisierungs-URL mit `response_type=code` und `scope="openid profile email"`.
- **`exchangeCode(code, redirectUri)`**: Tauscht den erhaltenen Autorisierungscode per HTTP-POST gegen `access_token` und `id_token` ein.
- **`extractUserProfile(tokens)`**: Dekodiert den Payload des JWTs und extrahiert `username`, `email`, `name` und `groups` für die Sitzungsdaten.
- **`getApiAuthHeaders(locals)`**: Erzeugt für Aufrufe an `skip-api` den Header `Authorization: Bearer <token>` (oder im lokalen Entwicklungsmodus ohne Token den Fallback-Header `X-User`).

---

## Modul- und Routenarchitektur

Jeder Funktionsbereich der Plattform ist als eigene SvelteKit-Route unter `src/routes/` implementiert:

| Route | Server-Modul (`+page.server.ts` / `+server.ts`) | Backend-Anbindung (`skip-api`) | Technische Funktion |
| :--- | :--- | :--- | :--- |
| `/` | `+page.server.ts` | – | Leitet auf den Template-Katalog (`/templates`) weiter |
| `/login` | `login/+page.server.ts` | – | Öffentliche Anmeldeseite und Einstieg in den OIDC-Flow |
| `/auth/*` | `auth/{login,callback,logout}/+server.ts` | – | Durchführung des OIDC-Handshakes, Cookie-Verwaltung und Single Logout |
| `/templates` | `templates/+page.server.ts` | `GET /api/templates`, `POST /api/templates/reload`, `GET /api/me` | Lädt den Template-Katalog, Benutzerrechte und leitet Logo-Requests an das Backend weiter |
| `/templates/sources` | `templates/sources/+page.server.ts` | `GET / POST / PUT / DELETE /api/template-sources` | Verwaltung externer GitHub-Template-Quellen (nur für `skip-admins`) |
| `/deploy/[id]` | `deploy/[id]/+page.server.ts` | `GET /api/templates/{id}`, `GET /api/namespaces`, `POST /api/apps` | Lädt Template-Details, JSON-Schema, `formHints` und erlaubte Namespaces; sendet Deploy-Requests ab |
| `/deployments` | `deployments/+page.server.ts` | `GET / DELETE /api/apps/*`, `GET / POST / DELETE .../members`, `GET /api/users` | Ruft den Laufzeitstatus aller eigenen und geteilten Instanzen ab und steuert App-Sharing sowie Löschvorgänge |
| `/storage` | `storage/+page.server.ts`, `storage/download/+server.ts` | `GET / POST / DELETE /api/storage/*`, `GET /api/users`, `GET /api/groups` | Verwaltet Dateien, Ordner und Freigaben im S3-Home-Verzeichnis und wickelt Datei-Downloads über Presigned URLs ab |
| `/teams` | `teams/+page.server.ts` | `GET / POST / DELETE /api/teams/*`, `GET /api/users` | Erstellt und verwaltet Self-Service-Teams sowie deren Mitgliederlisten |

---

## Dynamische Formular-Engine (`/deploy/[id]`)

Eine zentrale architektonische Eigenschaft von `skip-web` ist, dass für neue Anwendungsvorlagen kein neuer Frontend-Code geschrieben werden muss. Die Route `/deploy/[id]` generiert das Konfigurationsformular vollständig zur Laufzeit aus den Metadaten von `skip-api`:

```mermaid
flowchart LR
    API["GET /api/templates/{id}"] --> Schema["configurationSchema<br/>(JSON Schema)"]
    API --> Hints["formHints<br/>(order, labels, advanced)"]
    API --> Caps["capabilities[]<br/>(Pflicht & Optional)"]
    NS["GET /api/namespaces"] --> NSDropdown["Namespace-Auswahl"]

    Schema --> Engine["Dynamischer Formular-Renderer<br/>(deploy/[id]/+page.svelte)"]
    Hints --> Engine
    Caps --> Engine
    NSDropdown --> Engine
```

- **Feldtypen-Mapping**: Abhängig vom Parametertyp im Schema rendert die Komponente automatisch Auswahlfelder (`enum` mit `x-enumLabels` und Beschreibungen), Schalter (`boolean`), numerische Eingabefelder (`integer` / `number` mit `minimum`/`maximum`) oder Textfelder (`string` mit Regex-`pattern`).
- **Standard- vs. Expertenparameter**: Parameter, die in `formHints.advanced` gelistet sind, werden vom Hauptformular getrennt in einem ausklappbaren Bereich gruppiert, während `formHints.order` die exakte Reihenfolge vorgibt.
- **Serverseitige Typkonvertierung**: Beim Absenden des Formulars liest die SvelteKit Server Action die `FormData`-Werte anhand der Parameterdefinitionen des Templates aus, wandelt Booleans und Zahlen in die passenden JSON-Datentypen um und sendet den `DeployRequest` an `POST /api/apps`.

---

## Verzeichnisstruktur

```text
apps/skip-web/
├── src/
│   ├── app.d.ts                          # Globale TypeScript-Typen (App.Locals für User & Token)
│   ├── app.html                          # HTML-Grundgerüst
│   ├── hooks.server.ts                   # Serverseitiges Auth-Gate und Session-Extraktion
│   ├── lib/
│   │   ├── components/                   # Wiederverwendbare Layout- und Navigationskomponenten
│   │   │   ├── app-sidebar.svelte        #   Hauptnavigation und Bereichsumschaltung
│   │   │   ├── nav.svelte                #   Primäre Navigationslinks
│   │   │   └── nav-user.svelte           #   Benutzerprofil-Menü und Abmeldefunktion
│   │   ├── hooks/                        # Reaktive Viewport- und UI-Hooks
│   │   ├── server/
│   │   │   └── auth.ts                   # OIDC Token-Exchange, JWT-Dekodierung, API-Header
│   │   ├── types/
│   │   │   └── templates.ts              # TypeScript-Interfaces für Templates und Parameter
│   │   └── utils.ts                      # Hilfsfunktionen (Klassen-Merging)
│   └── routes/
│       ├── +layout.server.ts             # Übergibt Benutzer- und Kontingentdaten an das Layout
│       ├── +layout.svelte                # Rahmenlayout mit Sidebar und Hauptinhaltsbereich
│       ├── +page.server.ts               # Startseiten-Weiterleitung
│       ├── auth/                         # OIDC-Endpunkte (/login, /callback, /logout)
│       ├── login/                        # Öffentliche Login-Ansicht
│       ├── templates/                    # Template-Katalog und Unterroute /templates/sources
│       ├── deploy/[id]/                  # Dynamischer Formular-Generator für AppTemplates
│       ├── deployments/                  # Laufzeitübersicht, Status-Polling und App-Sharing
│       ├── storage/                      # S3-Dateiverwaltung, Freigaben und Download-Handler
│       └── teams/                        # Self-Service Teamverwaltung
├── static/                               # Statische Dateien
├── Dockerfile                            # Multi-Stage Node.js Container-Build
├── package.json                          # Abhängigkeiten und Build-Skripte
├── svelte.config.js                      # SvelteKit-Konfiguration (adapter-node)
└── vite.config.ts                        # Vite-Bundler-Konfiguration
```

---

## Konfiguration (Umgebungsvariablen)

| Umgebungsvariable | Standardwert | Beschreibung |
| :--- | :--- | :--- |
| `BACKEND_URL` | `http://localhost:8000` | Interne URL von `skip-api` für Server-to-Server-Anfragen |
| `OIDC_PUBLIC_URL` | `http://auth.localhost:8080` | Öffentliche Basis-URL von Authentik für Browser-Weiterleitungen |
| `OIDC_INTERNAL_URL` | `<OIDC_PUBLIC_URL>` | Clusterinterne Basis-URL von Authentik für den serverseitigen Code-Exchange |
| `OIDC_CLIENT_ID` | `skip-platform` | OIDC Client-ID der Plattform in Authentik |
| `OIDC_CLIENT_SECRET` | `skip-platform-secret` | OIDC Client-Secret für den Authorization Code Flow |
| `OIDC_SLUG` | `skip-platform` | Applikations-Slug in Authentik (für End-Session-/Logout-URL) |
| `PUBLIC_APP_URL` | *(aus Request ermittelt)* | Öffentliche Basis-URL von `skip-web` zum Aufbau der OIDC-Callback-URL |
| `AUTH_DIRECT_REDIRECT` | `false` | Bei `true` werden unangemeldete Zugriffe ohne Zwischenseite direkt an Authentik weitergeleitet |
| `DEV_USER` | `dev` | Fallback-Benutzername für den Header `X-User` in lokalen Entwicklungsumgebungen |
