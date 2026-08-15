# Frontend: `skip-web`

Das Frontend der SKIP-Plattform (`apps/skip-web`) ist eine moderne Webanwendung, die auf **SvelteKit 2** und **Svelte 5** basiert.

---

## 🎨 Technologie-Stack

- **Framework**: [SvelteKit 2](https://kit.svelte.dev/) mit [Svelte 5 (Runes)](https://svelte.dev/)
- **Bundler & Dev Server**: [Vite](https://vitejs.dev/)
- **Styling**: [Tailwind CSS v4](https://tailwindcss.com/)
- **UI-Komponenten**: [Bits UI](https://bits-ui.com/) & [shadcn-svelte](https://shadcn-svelte.com/)
- **Icons**: [Lucide Svelte](https://lucide.dev/guide/packages/lucide-svelte)
- **Testing**: [Vitest](https://vitest.dev/) (Unit- & Component-Tests) und [Playwright](https://playwright.dev/) (E2E-Tests)

---

## 🖥️ Hauptansichten & Features

### 1. Template-Katalog (Catalog View)
- Zeigt alle verfügbaren `AppTemplates` aus Kubernetes als interaktive Karten an.
- Filterbar nach Kategorien (z.B. `data-science`), Schlagwörtern (`python`, `notebook`) und Reifegrad (`beta`, `experimental`, `stable`).
- Detaillierte Darstellung von Name, Version, Kurzbeschreibung und Autor.

### 2. Dynamische Formular-Engine (Form Renderer)
- Das Formular zur Konfiguration einer App wird **nicht statisch programmiert**, sondern dynamisch zur Laufzeit erzeugt:
  1. Frontend ruft `GET /api/templates/{name}/schema` auf.
  2. Es erhält das OpenAPI-Schema (z.B. Datentypen, Enums, Default-Werte) und `formHints` (Reihenfolge, Labels, Advanced-Groups).
  3. Die Formular-Engine rendert automatisch passende Eingabeelemente:
     - Enums $\rightarrow$ Dropdown-Selects (z.B. Jupyter-Varianten `minimal`, `scipy`, `datascience`)
     - Strings / Numbers $\rightarrow$ Validierte Text- und Nummern-Inputs (z.B. Speichergröße `1Gi`)
     - Advanced-Felder $\rightarrow$ Einklappbare Akkordeons für Fortgeschrittene
- Frontend validiert Pflichtfelder vor dem Absenden.

### 3. Application Dashboard (Instance Management)
- Übersicht aller laufenden und bereitgestellten Anwendungen des angemeldeten Benutzers.
- **Echtzeit-Status**:
  - `Deploying`: Ressourcen werden von KRO erzeugt, Pods initialisieren sich.
  - `Running`: Deployment meldet verfügbare Replicas $\ge 1$.
  - `Failed`: Fehlermeldungen aus Kubernetes Conditions werden transparent dargestellt.
- **Aktionen**:
  - Direkter Link zur gestarteten Anwendung (z.B. Jupyter / Marimo UI).
  - Sicheres Löschen von Instanzen per Klick (triggert `DELETE /api/apps/...`).

---

## 📁 Verzeichnisstruktur

```
apps/skip-web/
├── src/
│   ├── routes/              # SvelteKit Dateibasiertes Routing
│   │   ├── +page.svelte     # Dashboard / Hauptseite
│   │   ├── +layout.svelte   # Globales Layout (Header, Navigation, Theme)
│   │   └── ...              # Template-Detail- und Deploy-Routen
│   ├── lib/
│   │   ├── components/      # UI-Komponenten (Buttons, Cards, Dialogs)
│   │   ├── api/             # API-Client für Kommunikation mit skip-api
│   │   └── utils.ts         # Hilfsfunktionen
├── static/                  # Statische Assets (Favicon, Bilder)
├── package.json             # NPM Abhängigkeiten und Skripte
├── svelte.config.js         # Svelte-Konfiguration (Adapter Node / Auto)
├── vite.config.ts           # Vite Bundler Konfiguration
└── Dockerfile               # Node.js Containerfile
```

---

## 🛠️ Lokale Frontend-Entwicklung

Falls du direkt am Frontend entwickeln möchtest:

```bash
cd apps/skip-web

# Abhängigkeiten installieren
npm install

# Entwicklungsserver starten
npm run dev
```

Der Server startet unter `http://localhost:5173`. 

### Verfügbare Skripte

| Befehl | Beschreibung |
| :--- | :--- |
| `npm run dev` | Startet den Vite Entwicklungsserver |
| `npm run build` | Erstellt das produktive Build-Bundle |
| `npm run preview` | Vorschau des erstellten Production-Builds |
| `npm run check` | Führt `svelte-check` und TypeScript-Validierung durch |
| `npm run lint` | Prüft Codeformatierung mit Prettier |
| `npm run format` | Formatiert den Code automatisch mit Prettier |
| `npm run test:unit` | Führt Unit- und Komponententests mit Vitest aus |
| `npm run test:e2e` | Führt End-to-End Tests mit Playwright aus |
