# PG-SKIP-Platform: Frontend Web - Detaillierte Dokumentation

Diese Seite dokumentiert die Skip-Web Frontend-Komponente im Detail: Architektur, Struktur, Komponenten und Kommunikation mit der Backend-API.

---

## Frontend-Architektur Übersicht

```mermaid
graph TB
    subgraph UI["UI Layer"]
        Browser["Web Browser<br/>(localhost:5173)"]
    end
    
    subgraph App["SvelteKit Application"]
        Root["+layout.svelte<br/>(Root Layout)"]
        Pages["Routes<br/>+page.svelte"]
        Components["UI Components<br/>(Svelte)"]
        Hooks["Stores & Hooks"]
    end
    
    subgraph API_Client["API Integration"]
        Fetch["Fetch API<br/>(HTTP Client)"]
        Types["TypeScript Types"]
    end
    
    subgraph Backend["Backend"]
        FastAPI["FastAPI<br/>(localhost:8000)"]
    end
    
    Browser -->|HTTP Requests| Root
    Root -->|renders| Pages
    Pages -->|uses| Components
    Components -->|manages| Hooks
    Components -->|HTTP Calls| Fetch
    Fetch -->|REST API| FastAPI
    FastAPI -->|JSON Response| Fetch
    Fetch -->|Update State| Hooks
    Fetch -->|Re-render| Components
    
    style Browser fill:#0ea5e9
    style Root fill:#06b6d4
    style Components fill:#10b981
    style Fetch fill:#f59e0b
    style FastAPI fill:#3b82f6
```

---

## 1. Projektstruktur

### Verzeichnisbaum

```
apps/skip-web/
├── src/
│   ├── routes/                    # 🛣️ SvelteKit Routes (File-based Routing)
│   │   ├── +layout.svelte        # Root Layout (alle Seiten umgeben)
│   │   ├── +page.svelte          # Home Page (/)
│   │   ├── +page.server.ts       # Server-side load/action (Home)
│   │   │
│   │   ├── deployments/          # Deployments Section (/deployments)
│   │   │   ├── +page.svelte      # Deployments List
│   │   │   ├── +page.server.ts   # Server-side data
│   │   │   └── [id]/             # Dynamic Route (/deployments/:id)
│   │   │
│   │   └── templates/            # Templates Section (/templates)
│   │       ├── +page.svelte      # Templates List
│   │       ├── +page.server.ts
│   │       ├── [id]/             # Template Detail (/templates/:id)
│   │       └── template-card.svelte
│   │
│   ├── lib/                       # 📚 Shared Code
│   │   ├── index.ts              # Main exports
│   │   ├── utils.ts              # Helper functions
│   │   ├── components/           # 🧩 Reusable Components
│   │   │   ├── app-sidebar.svelte
│   │   │   ├── nav.svelte
│   │   │   ├── nav-secondary.svelte
│   │   │   ├── nav-user.svelte
│   │   │   ├── search-form.svelte
│   │   │   ├── version-switcher.svelte
│   │   │   └── ui/               # Base UI Components
│   │   │       ├── avatar/
│   │   │       ├── badge/
│   │   │       ├── button/
│   │   │       ├── card/
│   │   │       ├── dialog/
│   │   │       ├── dropdown/
│   │   │       ├── input/
│   │   │       └── ...
│   │   │
│   │   ├── hooks/                # 🪝 Svelte Stores & Custom Hooks
│   │   │   └── is-mobile.svelte.ts
│   │   │
│   │   ├── assets/               # 🎨 Static Assets
│   │   │   ├── icons/
│   │   │   ├── fonts/
│   │   │   └── images/
│   │   │
│   │   └── vitest-examples/      # ✅ Example Tests
│   │       ├── greet.ts
│   │       ├── Welcome.svelte
│   │       └── Welcome.svelte.spec.ts
│   │
│   ├── app.d.ts                   # 📝 TypeScript Type Definitions
│   ├── app.html                   # 🌐 HTML Entry Point
│   └── styles/                    # 🎨 Global Styles
│
├── static/                        # 📦 Static Files
│   └── robots.txt
│
├── Dockerfile                     # 🐳 Container Image
├── svelte.config.js              # ⚙️ Svelte Configuration
├── vite.config.ts                # 🚀 Vite Build Configuration
├── tsconfig.json                 # 📘 TypeScript Configuration
├── playwright.config.ts          # 🧪 E2E Tests Configuration
├── package.json                  # 📦 NPM Dependencies
└── README.md
```

---

## 2. Routing & Pages

SvelteKit verwendet **File-based Routing**: Die Verzeichnisstruktur definiert die URL-Struktur.

### Route-Mapping

| Datei | URL | Zweck |
|------|-----|-------|
| `+layout.svelte` | (alle) | Root Layout |
| `+page.svelte` | `/` | Home Page |
| `deployments/+page.svelte` | `/deployments` | Deployments List |
| `deployments/[id]/+page.svelte` | `/deployments/:id` | Deployment Detail |
| `templates/+page.svelte` | `/templates` | Templates List |
| `templates/[id]/+page.svelte` | `/templates/:id` | Template Detail |

---

### +layout.svelte (Root Layout)

```svelte
<script>
    import { page } from '$app/stores';
    import Sidebar from '$lib/components/app-sidebar.svelte';
    import Nav from '$lib/components/nav.svelte';
    
    let sidebarOpen = false;
</script>

<div class="flex h-screen">
    <!-- Sidebar Navigation -->
    <Sidebar bind:open={sidebarOpen} />
    
    <!-- Main Content -->
    <div class="flex-1 flex flex-col">
        <!-- Top Navigation -->
        <Nav bind:sidebarOpen={sidebarOpen} />
        
        <!-- Page Content -->
        <main class="flex-1 overflow-y-auto p-6">
            <slot />
        </main>
    </div>
</div>

<style>
    :global(body) {
        @apply m-0 p-0;
    }
</style>
```

**Verantwortlichkeiten:**
- Layout um alle Seiten
- Navigation & Sidebar
- Global CSS

---

### +page.svelte (Templates)

```svelte
<script lang="ts">
    import { onMount } from 'svelte';
    import type { TemplateResponse } from '$lib/types';
    
    let templates: TemplateResponse[] = [];
    let loading = true;
    let error: string | null = null;
    
    onMount(async () => {
        try {
            const response = await fetch(
                `${import.meta.env.VITE_API_URL}/api/templates`
            );
            
            if (!response.ok) throw new Error('Failed to fetch templates');
            
            templates = await response.json();
        } catch (err) {
            error = err instanceof Error ? err.message : 'Unknown error';
        } finally {
            loading = false;
        }
    });
</script>

<div class="container">
    <h1>Verfügbare Templates</h1>
    
    {#if loading}
        <p>Laden...</p>
    {:else if error}
        <div class="error">Fehler: {error}</div>
    {:else if templates.length === 0}
        <p>Keine Templates gefunden.</p>
    {:else}
        <div class="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
            {#each templates as template (template.id)}
                <a href={`/templates/${template.id}`}>
                    <TemplateCard {template} />
                </a>
            {/each}
        </div>
    {/if}
</div>

<style>
    .container {
        max-width: 1200px;
        margin: 0 auto;
    }
    
    .error {
        color: #ef4444;
        padding: 1rem;
        background-color: #fee2e2;
        border-radius: 0.375rem;
    }
</style>
```

**Funktionalität:**
1. Component mounted → API-Call
2. Templates werden geladen
3. UI aktualisiert sich basierend auf Zustand
4. Template-Karten werden in Grid gerendert

---

### +page.server.ts (Server-Side Load)

SvelteKit ermöglicht Server-side Data Loading:

```typescript
// routes/templates/+page.server.ts

import type { PageServerLoad } from './$types';

export const load: PageServerLoad = async ({ fetch }) => {
    const response = await fetch(
        `${import.meta.env.VITE_API_URL}/api/templates`
    );
    
    if (!response.ok) {
        throw error(response.status, 'Failed to fetch templates');
    }
    
    return {
        templates: await response.json()
    };
};
```

**Vorteil:** Daten sind sofort verfügbar, kein Loading-State nötig.

---

## 3. UI Components

### App-Sidebar (app-sidebar.svelte)

```svelte
<script>
    export let open = false;
    
    const navigationItems = [
        { label: 'Home', href: '/' },
        { label: 'Templates', href: '/templates' },
        { label: 'Deployments', href: '/deployments' },
        { label: 'Settings', href: '/settings' }
    ];
</script>

<aside class:open>
    <nav>
        {#each navigationItems as item}
            <a href={item.href}>{item.label}</a>
        {/each}
    </nav>
</aside>

<style>
    aside {
        width: 250px;
        background-color: #1f2937;
        color: white;
        padding: 1rem;
        overflow-y: auto;
    }
    
    nav {
        display: flex;
        flex-direction: column;
        gap: 0.5rem;
    }
    
    a {
        padding: 0.5rem;
        border-radius: 0.375rem;
        text-decoration: none;
        transition: background-color 0.2s;
    }
    
    a:hover {
        background-color: #374151;
    }
</style>
```

---

### Template Card (template-card.svelte)

```svelte
<script lang="ts">
    import type { TemplateResponse } from '$lib/types';
    
    export let template: TemplateResponse;
</script>

<div class="card">
    <div class="card-header">
        <h3>{template.name}</h3>
        <span class="version">{template.version}</span>
    </div>
    
    <p class="description">{template.description}</p>
    
    <div class="card-footer">
        <span class="id">{template.id}</span>
    </div>
</div>

<style>
    .card {
        border: 1px solid #e5e7eb;
        border-radius: 0.5rem;
        padding: 1rem;
        transition: box-shadow 0.2s;
    }
    
    .card:hover {
        box-shadow: 0 4px 6px rgba(0, 0, 0, 0.1);
    }
    
    .card-header {
        display: flex;
        justify-content: space-between;
        align-items: center;
        margin-bottom: 0.5rem;
    }
    
    h3 {
        margin: 0;
        font-size: 1.125rem;
    }
    
    .version {
        font-size: 0.75rem;
        background-color: #e0e7ff;
        padding: 0.25rem 0.5rem;
        border-radius: 0.25rem;
        color: #4f46e5;
    }
    
    .description {
        color: #6b7280;
        font-size: 0.875rem;
        margin: 0.5rem 0;
    }
    
    .card-footer {
        margin-top: 0.5rem;
        padding-top: 0.5rem;
        border-top: 1px solid #f3f4f6;
    }
    
    .id {
        font-size: 0.75rem;
        color: #9ca3af;
    }
</style>
```

---

## 4. API Integration

### Types Definition

```typescript
// lib/types.ts

export interface TemplateResponse {
    id: string;
    name: string;
    version: string;
    description: string;
}

export interface TemplateConfig {
    [key: string]: unknown;
}

export interface Deployment {
    id: string;
    templateId: string;
    status: 'pending' | 'running' | 'completed' | 'failed';
    createdAt: string;
    updatedAt: string;
}
```

---

### API Client Utils

```typescript
// lib/utils.ts

const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000';

export async function getTemplates(): Promise<TemplateResponse[]> {
    const response = await fetch(`${API_URL}/api/templates`);
    if (!response.ok) throw new Error('Failed to fetch templates');
    return response.json();
}

export async function getTemplate(id: string): Promise<TemplateResponse> {
    const response = await fetch(`${API_URL}/api/templates/${id}`);
    if (!response.ok) throw new Error('Template not found');
    return response.json();
}

export async function deployTemplate(
    id: string,
    config: TemplateConfig
): Promise<Deployment> {
    const response = await fetch(`${API_URL}/api/deploy`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ templateId: id, config })
    });
    
    if (!response.ok) throw new Error('Deployment failed');
    return response.json();
}
```

---

### Fetch Integration Pattern

```svelte
<script>
    import { getTemplates } from '$lib/utils';
    
    let templates = [];
    let loading = true;
    let error = null;
    
    async function loadTemplates() {
        loading = true;
        try {
            templates = await getTemplates();
        } catch (err) {
            error = err.message;
        } finally {
            loading = false;
        }
    }
    
    onMount(loadTemplates);
</script>
```

---

## 5. Stores & State Management

### Custom Hooks (is-mobile.svelte.ts)

```typescript
// lib/hooks/is-mobile.svelte.ts

import { writable } from 'svelte/store';
import { browser } from '$app/environment';

function createMobileStore() {
    const { subscribe, set } = writable(false);
    
    if (browser) {
        // Initial check
        set(window.innerWidth < 768);
        
        // Listen to resize
        const handleResize = () => {
            set(window.innerWidth < 768);
        };
        
        window.addEventListener('resize', handleResize);
        
        return {
            subscribe,
            destroy: () => window.removeEventListener('resize', handleResize)
        };
    }
    
    return { subscribe };
}

export const isMobile = createMobileStore();
```

**Verwendung:**
```svelte
<script>
    import { isMobile } from '$lib/hooks/is-mobile.svelte.ts';
</script>

{#if $isMobile}
    <MobileLayout />
{:else}
    <DesktopLayout />
{/if}
```

---

## 6. Testing

### Example Test (Welcome.svelte.spec.ts)

```typescript
import { render } from '@testing-library/svelte';
import Welcome from './Welcome.svelte';

describe('Welcome component', () => {
    it('renders welcome message', () => {
        const { getByText } = render(Welcome);
        expect(getByText(/welcome/i)).toBeInTheDocument();
    });
    
    it('renders correctly', () => {
        const { container } = render(Welcome);
        expect(container.firstChild).toHaveClass('welcome');
    });
});
```

**Framework:** Vitest + Testing Library

---

## 7. Configuration

### svelte.config.js

```javascript
import { mdsvex } from 'mdsvex';
import adapter from '@sveltejs/adapter-node';

export default {
    compilerOptions: {
        runes: ({ filename }) => 
            (filename.split(/[/\\]/).includes('node_modules') ? undefined : true)
    },
    kit: {
        adapter: adapter()
    },
    preprocess: [mdsvex({ extensions: ['.svx', '.md'] })],
    extensions: ['.svelte', '.svx', '.md']
};
```

---

### vite.config.ts

```typescript
import { defineConfig } from 'vite';
import { svelte } from 'vite-plugin-svelte';

export default defineConfig({
    plugins: [svelte()],
    server: {
        proxy: {
            '/api': {
                target: process.env.API_URL || 'http://localhost:8000',
                changeOrigin: true,
                rewrite: (path) => path
            }
        }
    }
});
```

---

### tsconfig.json

```json
{
    "compilerOptions": {
        "target": "ES2020",
        "useDefineForClassFields": true,
        "lib": ["ES2020", "DOM"],
        "module": "ESNext",
        "skipLibCheck": true,
        "esModuleInterop": true,
        "allowSyntheticDefaultImports": true,
        "strict": true,
        "resolveJsonModule": true,
        "moduleResolution": "bundler",
        "allowImportingTsExtensions": true,
        "noEmit": true,
        "isolatedModules": true,
        "paths": {
            "$lib": ["./src/lib"],
            "$lib/*": ["./src/lib/*"]
        }
    }
}
```

---

## 8. Dependencies

```json
{
    "dependencies": {
        "svelte": "^5.0.0",
        "@sveltejs/kit": "^2.0.0",
        "vite": "^5.0.0",
        "tailwindcss": "^3.0.0",
        "typescript": "^5.0.0"
    },
    "devDependencies": {
        "@sveltejs/adapter-node": "^2.0.0",
        "svelte-check": "^3.0.0",
        "tailwind-merge": "^2.0.0",
        "clsx": "^2.0.0",
        "mdsvex": "^0.10.0",
        "playwright": "^1.40.0",
        "vitest": "^1.0.0",
        "@testing-library/svelte": "^4.0.0"
    }
}
```

---

## 9. Environment Variables

```bash
# .env (lokal)
VITE_API_URL=http://localhost:8000

# docker-compose.yaml
environment:
    - API_URL=http://skip-api:8000
    - VITE_API_URL=http://localhost:8000
```

---

## 10. Development Workflow

### Start Dev Server

```bash
cd apps/skip-web
npm install
npm run dev
# → http://localhost:5173
```

### Build for Production

```bash
npm run build
npm run preview
```

### Run Tests

```bash
npm run test
npm run test:unit
npm run test:e2e
```

---

## Request/Response Cycle

```mermaid
sequenceDiagram
    participant User as 👤 User
    participant Browser as 🖥️ Browser
    participant Component as 📱 Svelte Component
    participant Fetch as 📡 Fetch API
    participant API as ⚙️ FastAPI

    User->>Browser: Klick auf "Templates"
    Browser->>Component: Route zu /templates
    Component->>Component: onMount()
    Component->>Fetch: fetch(/api/templates)
    Fetch->>API: GET /api/templates
    API->>API: TemplateService.list()
    API->>Fetch: [{...}] (200 OK)
    Fetch->>Component: JSON Response
    Component->>Component: templates = data
    Component->>Component: Rerender UI
    Component->>Browser: Template-Karten anzeigen
    Browser->>User: ✓ Seite sichtbar
```

---

## Performance-Optimierungen

| Technik | Verwendung |
|--------|-----------|
| **Code Splitting** | SvelteKit (automatic) |
| **Server-side Rendering** | +page.server.ts |
| **Image Optimization** | Static Assets |
| **CSS Purging** | Tailwind |
| **Component Lazy Loading** | Dynamic Imports |

---

**Siehe auch:**
- [Komponenten-Übersicht](02_Komponenten.md)
- [Backend API](03_Backend_API.md)
- [Deployment Guide](06_Deployment.md)

**Letzte Aktualisierung:** 2026-06-15
