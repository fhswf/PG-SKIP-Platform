# PG-SKIP-Platform: Entwicklung & Contribution Guide

Diese Seite richtet sich an Entwickler, die zur PG-SKIP-Platform beitragen möchten.

---

## Projektstruktur Schnelleinstieg

```
PG-SKIP-Platform/
├── apps/
│   ├── skip-api/              ← 🐍 Backend (Python/FastAPI)
│   └── skip-web/              ← 🌐 Frontend (TypeScript/SvelteKit)
├── packages/
│   └── skip-sdk/              ← 📚 Shared SDK (Python)
├── plugins/
│   └── templates/             ← 🎁 Template Plugins
│       ├── jupyter-template/
│       └── example-template/
├── k8s/                       ← ☸️ Kubernetes Manifests
├── scripts/                   ← 🔧 Automation Scripts
├── docs/                      ← 📖 Documentation
├── docker-compose.yaml
├── pyproject.toml             ← 🐍 Python Workspace Root
├── uv.lock                    ← 🔒 Python Dependencies Lock
└── justfile                   ← 📋 Commands (optional)
```

---

## 1. Entwicklungsumgebung aufsetzen

### Schritt 1: Repository klonen

```bash
git clone https://github.com/your-org/PG-SKIP-Platform.git
cd PG-SKIP-Platform
```

### Schritt 2: Python-Abhängigkeiten

```bash
# uv installieren (wenn nötig)
# macOS
brew install uv
# Linux (andere Methoden siehe: https://docs.astral.sh/uv/getting-started/installation/)

# Dependencies installieren
uv sync

# Verifizierung
uv run --package skip-api python --version
```

### Schritt 3: Frontend-Dependencies

```bash
cd apps/skip-web
npm install
cd ../..
```

### Schritt 4: Verifizierung

```bash
# Python
uv run --package skip-api uvicorn main:app --help

# Node
node --version
npm --version
```

---

## 2. Development Workflow

### Option A: Lokal (ohne Docker)

**Terminal 1: Backend**

```bash
uv run --package skip-api uvicorn main:app --app-dir apps/skip-api --reload
# → http://localhost:8000
# → Docs: http://localhost:8000/docs
```

**Terminal 2: Frontend**

```bash
cd apps/skip-web
npm run dev
# → http://localhost:5173
```

**Terminal 3: Optional - Tests**

```bash
# Backend Tests
uv run --package skip-api pytest

# Frontend Tests
cd apps/skip-web && npm run test
```

---

### Option B: Mit Docker Compose

```bash
# Start
docker compose up -d

# Logs
docker compose logs -f

# Stop
docker compose down
```

---

## 3. Typische Entwicklungsaufgaben

### Task: Neuen Backend-Endpoint hinzufügen

```python
# 1. Öffne: apps/skip-api/main.py

# 2. Füge einen neuen Endpoint hinzu:
@app.post("/api/templates/{template_id}/build", response_model=dict, tags=["Templates"])
def build_template(
    template_id: str,
    config: dict,
    service: TemplateService = Depends(get_template_service)
):
    """Build ApplicationSpec from template configuration."""
    try:
        app_spec = service.build(template_id, config)
        return {"status": "success", "spec": app_spec}
    except Exception as e:
        raise HTTPException(400, f"Build failed: {str(e)}")

# 3. Teste den Endpoint:
curl -X POST http://localhost:8000/api/templates/jupyter-template/build \
  -H "Content-Type: application/json" \
  -d '{"notebook_name": "test"}'

# 4. API Docs aktualisieren sich automatisch:
# http://localhost:8000/docs
```

---

### Task: Neuen Svelte-Component erstellen

```svelte
<!-- 1. Erstelle: src/lib/components/my-component.svelte -->
<script lang="ts">
    export let title: string = "Default Title";
    export let count: number = 0;
</script>

<div class="component">
    <h3>{title}</h3>
    <p>Count: {count}</p>
</div>

<style>
    .component {
        padding: 1rem;
        border: 1px solid #e5e7eb;
        border-radius: 0.5rem;
    }
</style>

<!-- 2. Verwende in einer Route: src/routes/+page.svelte -->
<script>
    import MyComponent from '$lib/components/my-component.svelte';
</script>

<MyComponent title="My Title" count={42} />

<!-- 3. Frontend Hot-Reload: Änderungen erscheinen sofort -->
```

---

### Task: Neues Template erstellen

```bash
# 1. Template-Package erzeugen
cd plugins/templates
uv init --lib my-awesome-template
cd my-awesome-template

# 2. SDK hinzufügen
uv add skip-sdk
uv sync

# 3. Template implementieren
cat > src/my_awesome_template/__init__.py << 'EOF'
from pydantic import BaseModel
from skip_sdk import Template, ApplicationSpec
from skip_sdk.components import JupyterNotebook

class MyConfig(BaseModel):
    name: str = "my-notebook"

class MyAwesomeTemplate(Template):
    @classmethod
    def name(cls) -> str:
        return "My Awesome Template"
    
    @classmethod
    def version(cls) -> str:
        return "1.0.0"
    
    @classmethod
    def description(cls) -> str:
        return "A template for awesome things"
    
    @classmethod
    def config_model(cls) -> type[BaseModel]:
        return MyConfig
    
    def build(self, config: MyConfig) -> ApplicationSpec:
        return ApplicationSpec(
            components=[JupyterNotebook(name=config.name)]
        )
EOF

# 4. Tests schreiben
mkdir tests
# ... test_template.py

# 5. API startet neu und erkennt das neue Template
# (oder manuell neu starten)
```

---

### Task: Bug fixen

```bash
# 1. Issue verstehen
# - Reproduziere das Problem lokal
# - Schreibe einen fehlschlagenden Test

# 2. Fix implementieren
# apps/skip-api/main.py (oder andere Datei)
# → Code ändern

# 3. Test sollte jetzt passen
uv run --package skip-api pytest tests/test_file.py

# 4. Manuell testen
# - API starten & testen
# - Frontend testen
# - Integration testen

# 5. Commit & Push
git add .
git commit -m "Fix: <kurze Beschreibung>"
git push origin feature-branch
```

---

## 4. Code Style & Conventions

### Python (Backend & SDK)

```python
# 1. Type Hints verwenden
def list_templates(self) -> list[TemplateDefinition]:
    return self.repository.list()

# 2. Docstrings
class TemplateService:
    """Service orchestrating template discovery and building."""
    
    def load_templates(self) -> None:
        """Load all templates from provider into repository."""

# 3. Error Handling
try:
    template = self.repository.get(template_id)
except KeyError:
    raise HTTPException(404, f"Template {template_id} not found")

# 4. Logging
import logging
logger = logging.getLogger(__name__)
logger.info("Template loaded: %s", template_id)

# 5. Formatting mit Ruff
uv run ruff check --fix apps/skip-api
uv run ruff format apps/skip-api
```

### TypeScript/Svelte (Frontend)

```typescript
// 1. Type Safety
interface Template {
    id: string;
    name: string;
    version: string;
    description: string;
}

// 2. Props typing
export let template: Template;

// 3. Error handling
try {
    const templates = await fetch('/api/templates');
} catch (error) {
    console.error('Failed to fetch templates', error);
}

// 4. Formatting
# npm run lint
# npm run format
```

---

## 5. Testing

### Backend Tests

```python
# apps/skip-api/tests/test_service.py

import pytest
from templates.service import TemplateService
from templates.repository import InMemoryTemplateRepository
from templates.provider import StaticTemplateProvider
from templates.definition import TemplateDefinition

def test_list_templates():
    """Test listing templates."""
    repository = InMemoryTemplateRepository()
    provider = StaticTemplateProvider([])
    service = TemplateService(provider, repository)
    
    templates = service.list_templates()
    assert templates == []

def test_get_template_not_found():
    """Test getting non-existent template."""
    repository = InMemoryTemplateRepository()
    provider = StaticTemplateProvider([])
    service = TemplateService(provider, repository)
    
    with pytest.raises(KeyError):
        service.get_template("non-existent")

# Ausführen
uv run --package skip-api pytest -v
uv run --package skip-api pytest -v tests/test_service.py::test_list_templates
```

### Frontend Tests

```typescript
// apps/skip-web/src/lib/components/my-component.svelte.spec.ts

import { render } from '@testing-library/svelte';
import MyComponent from './my-component.svelte';

describe('MyComponent', () => {
    it('renders with title', () => {
        const { getByText } = render(MyComponent, {
            props: { title: 'Test Title' }
        });
        
        expect(getByText('Test Title')).toBeInTheDocument();
    });
});

// Ausführen
npm run test
npm run test -- my-component.svelte.spec.ts
```

### Integration Tests (E2E)

```typescript
// apps/skip-web/tests/e2e/templates.spec.ts

import { test, expect } from '@playwright/test';

test('List templates', async ({ page }) => {
    await page.goto('http://localhost:5173/templates');
    
    // Warte auf Template-Karten
    const cards = await page.locator('[data-testid="template-card"]');
    expect(cards).toBeDefined();
    
    // Prüfe mindestens ein Template
    const count = await cards.count();
    expect(count).toBeGreaterThan(0);
});

// Ausführen
npm run test:e2e
```

---

## 6. Git Workflow

### Branch-Struktur

```
main (Production)
  ↑
  ├── develop (Integration Branch)
  │     ↑
  │     ├── feature/template-discovery
  │     ├── feature/api-endpoints
  │     ├── fix/validation-error
  │     └── ...
```

### Feature Branch erstellen

```bash
# 1. Von develop branchen
git checkout develop
git pull origin develop

# 2. Feature Branch erstellen
git checkout -b feature/my-feature

# 3. Änderungen machen
# ...

# 4. Commit & Push
git add .
git commit -m "feat: Add new template discovery"
git push origin feature/my-feature

# 5. Pull Request erstellen (auf GitHub)
# → Title: "feat: Add new template discovery"
# → Description: "This PR adds..."
# → Labels: "enhancement"
```

### Commit Message Format

```
<type>: <subject>

<body>

<footer>

# Types:
# feat:  neue Feature
# fix:   Bug fix
# docs:  Dokumentation
# style: Code Style (kein funktionaler Change)
# refactor: Code Refactoring
# test:  Tests hinzufügen/ändern
# chore: Build, Dependencies, etc.

# Beispiele:
feat: Add template validation endpoint
fix: Handle missing templates in repository
docs: Update deployment guide
```

---

## 7. Common Commands

### uv (Python)

```bash
# Synchronize dependencies
uv sync

# Run command in workspace
uv run --package skip-api uvicorn main:app --reload

# Run tests
uv run --package skip-api pytest

# Add dependency
uv add package-name

# Format code
uv run ruff format apps/skip-api
uv run ruff check --fix apps/skip-api

# Update lock file
uv lock
```

### npm (Frontend)

```bash
# Install dependencies
npm install

# Development server
npm run dev

# Build for production
npm run build

# Tests
npm run test
npm run test:unit
npm run test:e2e

# Linting
npm run lint

# Formatting
npm run format
```

### Docker Compose

```bash
# Start services
docker compose up -d

# Stop services
docker compose down

# View logs
docker compose logs -f

# Rebuild images
docker compose build

# Run command in container
docker compose exec skip-api bash
```

### Kubernetes (k3d)

```bash
# Create cluster
./scripts/run-local.sh --recreate

# Start with Skaffold
./scripts/run-local.sh --dev

# Check status
kubectl get pods -n skip-local
kubectl get svc -n skip-local

# View logs
kubectl logs -n skip-local deployment/skip-api -f

# Port forward
kubectl port-forward -n skip-local svc/skip-api 8000:8000

# Delete cluster
k3d cluster delete skip-local
```

---

## 8. Troubleshooting Development

### Problem: Modul nicht gefunden

```bash
# Stelle sicher, dass du in der richtigen Directory bist
cd /path/to/PG-SKIP-Platform

# uv sync erneut ausführen
uv sync

# Virtual Environment aktualisieren
uv pip list
```

### Problem: Frontend verbindet sich nicht mit API

```bash
# Prüfe dass Backend läuft
curl http://localhost:8000/healthz

# Prüfe VITE_API_URL in Frontend
# .env.local:
VITE_API_URL=http://localhost:8000

# Browser Dev Tools:
# Network Tab → API calls anschauen
# Console → Fehler anschauen
```

### Problem: Templates werden nicht entdeckt

```bash
# Prüfe dass plugins/templates/ existiert
ls -la plugins/templates/

# Prüfe dass Template-Packages __init__.py haben
ls -la plugins/templates/jupyter-template/src/jupyter_template/__init__.py

# API Logs anschauen
docker compose logs skip-api

# API neustarten
docker compose restart skip-api
```

### Problem: Tests schlagen fehl

```bash
# Nur einen Test ausführen
uv run --package skip-api pytest tests/test_file.py::test_function -v

# Mit Output
uv run --package skip-api pytest -v -s

# Spezifischen Test debuggen
uv run --package skip-api pytest --pdb tests/test_file.py::test_function
```

---

## 9. Dokumentation

### Lokale Docs bauen

```bash
# MkDocs installieren
pip install mkdocs mkdocs-material

# Server starten
mkdocs serve

# → http://localhost:8000 (Dokumentation)
```

### Docs schreiben

```
docs/
├── index.md
├── Overview/           ← Diese Docs
│   ├── 00_Einfuehrung.md
│   ├── 01_Architektur.md
│   └── ...
```

---

## 10. Release Prozess

### Neue Version erstellen

```bash
# 1. Tag erstellen
git tag v1.0.0

# 2. Push
git push origin v1.0.0

# 3. GitHub Release erstellen
# → Mit Changelog

# 4. Container Images bauen & pushen
docker build -t registry.example.com/skip-api:1.0.0 -f apps/skip-api/Dockerfile .
docker push registry.example.com/skip-api:1.0.0
```

---

## Checkliste für Contributors

- [ ] Fork & clone
- [ ] `uv sync` erfolgreich
- [ ] Feature Branch erstellt
- [ ] Code geschrieben
- [ ] Tests geschrieben & grün
- [ ] Code Style OK (ruff check)
- [ ] Docs aktualisiert (falls nötig)
- [ ] Commit Message aussagekräftig
- [ ] Pull Request erstellt
- [ ] Code Review abgewartet
- [ ] Merge in develop

---

## Nützliche Links

- **Python uv**: https://docs.astral.sh/uv/
- **FastAPI**: https://fastapi.tiangolo.com/docs/
- **SvelteKit**: https://svelte.dev/docs/kit
- **Pytest**: https://docs.pytest.org/
- **Playwright**: https://playwright.dev/docs/intro
- **Kubernetes**: https://kubernetes.io/docs/
- **MkDocs**: https://www.mkdocs.org/

---

**Siehe auch:**
- [Backend API](03_Backend_API.md)
- [Frontend Web](04_Frontend_Web.md)
- [SDK & Templates](05_SDK_Templates.md)
- [Deployment Guide](06_Deployment.md)

**Letzte Aktualisierung:** 2026-06-15
