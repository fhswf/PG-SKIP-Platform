# Frontend: `skip-web`

Das Frontend der SKIP Plattform (`apps/skip-web`) ist eine **SvelteKit 2**-Webanwendung auf Basis von **Svelte 5 (Runes)**.

---

## Technologie-Stack

- **Framework**: SvelteKit 2 mit Svelte 5 (`$state`, `$derived`, `$effect`)
- **Bundler & Dev-Server**: Vite
- **Styling**: Tailwind CSS v4
- **UI-Komponenten**: Bits UI, shadcn-svelte, Lucide Svelte
- **Authentifizierung**: OIDC / OAuth2-Integration mit Authentik und serverseitigem Auth-Gate

---

## Architektur & Routen

### Serverseitiges Auth-Gate (`src/hooks.server.ts`)
- Prüft bei jedem Request die `HttpOnly`-Session-Cookies (`skip_token`, `skip_user`).
- Unangemeldete Anfragen werden auf `/login` umgeleitet (bzw. bei `AUTH_DIRECT_REDIRECT=true` direkt an Authentik).
- `src/lib/server/auth.ts` kapselt den OIDC Authorization Code Flow (`createAuthorizationUrl`, `exchangeCode`), das JWT-Parsing (`extractUserProfile`) sowie das Erzeugen der Backend-Header (`getApiAuthHeaders`).

### Hauptrouten
- `/login`: Login-Landingpage mit Plattformstatus und OIDC-Weiterleitung.
- `/auth/{login,callback,logout}`: Serverseitige Endpunkte für den OIDC-Handshake.
- `/templates`: Katalogansicht mit Filterung nach Kategorien, Tags und Reifegrad.
- `/deploy/[id]`: Dynamische Formular-Engine (rendert Eingabefelder für Enums, Strings, Zahlen, Booleans und `advanced`-Akkordeons aus der Template-Definition; Namespace-Dropdown über `GET /api/namespaces`).
- `/deployments`: Workspace-Dashboard mit Status-Polling (`Deploying`, `Running`, `Failed`), Owner-/Mitglied-Badges, App-Sharing-Modal und Deinstallation.
- `/storage`: S3-Dateimanager mit Breadcrumb-Navigation, direktem Browser-Up-/Download über Presigned URLs sowie Freigabe-Dialogen für Benutzer und Teams.
- `/teams`: Self-Service Teams Dashboard mit Mitglieder-Autocomplete (`GET /api/users`).

---

## Verzeichnisstruktur

```text
apps/skip-web/
├── src/
│   ├── routes/
│   │   ├── +layout.svelte        # Globales Layout (Sidebar, Theme, Auth-Header)
│   │   ├── +page.svelte          # Startseite (Redirect zu /templates)
│   │   ├── login/                # Login-Landingpage
│   │   ├── templates/            # Template-Katalog
│   │   ├── deploy/[id]/          # Dynamisches Deployment-Formular
│   │   ├── deployments/          # Deployments-Dashboard & App-Sharing
│   │   ├── storage/              # S3-Dateimanager & Freigaben
│   │   ├── teams/                # Self-Service Teams
│   │   └── auth/                 # OIDC-Handshake (/login, /callback, /logout)
│   ├── lib/
│   │   ├── components/           # UI-Komponenten (Sidebar, Cards, Modals, Tables)
│   │   ├── server/auth.ts        # OIDC Token-Exchange & JWT-Parsing
│   │   └── utils.ts              # Hilfsfunktionen
│   └── hooks.server.ts           # Globaler Auth-Gate-Hook
├── static/                       # Statische Assets
├── package.json                  # NPM-Abhängigkeiten und Skripte
├── svelte.config.js              # SvelteKit-Konfiguration (Adapter Node)
└── vite.config.ts                # Vite-Konfiguration
```

---

## Lokale Frontend-Entwicklung

```bash
cd apps/skip-web
npm install
npm run dev
```

Der Entwicklungsserver startet auf `http://localhost:5173`.

| Befehl | Beschreibung |
| :--- | :--- |
| `npm run dev` | Startet den Vite-Entwicklungsserver |
| `npm run build` | Erstellt das Production-Build-Bundle |
| `npm run preview` | Vorschau des Production-Builds |
| `npm run check` | Führt `svelte-check` und TypeScript-Prüfung aus |
| `npm run lint` | Prüft Codeformatierung mit Prettier |
| `npm run format` | Formatiert Code mit Prettier |
