# Template-Quellen (Lokal & Git)

Das Backend (`skip-api`) lädt `AppTemplate`-Definitionen über austauschbare `TemplateLoader` (`apps/skip-api/templates/sources.py`) aus lokalen Verzeichnissen oder GitHub-Repositories.

```mermaid
graph LR
    CFG["template-sources.yaml"] --> L1["LocalTemplateLoader"]
    CFG --> L2["GitHubTemplateLoader"]
    L2 -->|"commits/{ref} → SHA<br/>tarball/{sha}"| GH["GitHub API"]
    L2 --> C["Cache<br/>&lt;cache&gt;/&lt;quelle&gt;/&lt;sha&gt;/"]
    L1 --> S["FileSystemTemplateService<br/>(reload)"]
    C --> S
```

---

## Aufbau eines Template-Repositories

- Enthält der konfigurierte `path` selbst eine `template.yaml`, wird er als **einzelnes Template** geladen.
- Andernfalls wird jeder Unterordner mit einer `template.yaml` als Template geladen (**Sammlung**).
- Assets (`README.md`, `logo.svg`) werden relativ zum Template-Ordner aufgelöst und dürfen diesen nicht verlassen.

---

## Konfiguration

Die Quellen werden über `TEMPLATE_SOURCES_FILE` (YAML-Datei, im Cluster ConfigMap `skip-api-template-sources`) oder über die Umgebungsvariable `TEMPLATE_SOURCES` definiert:

```yaml
sources:
  - name: builtin
    type: local
    path: /app/templates
  - name: fhswf
    type: github
    repository: fhswf/skip-templates
    ref: v1.3.0
    path: templates
    tokenEnv: GITHUB_TEMPLATES_TOKEN
```

Kurzform über `TEMPLATE_SOURCES`:

```bash
TEMPLATE_SOURCES="github:fhswf/skip-templates@v1.3.0#templates,local:/srv/extra"
```

| Variable | Bedeutung |
| :--- | :--- |
| `TEMPLATE_SOURCES_FILE` | Pfad zur Quellen-YAML (höchste Priorität) |
| `TEMPLATE_SOURCES` | Kommagetrennte Kurzform |
| `TEMPLATES_DIR` | Fallback auf ein einzelnes lokales Verzeichnis (Standard: `templates/`) |
| `TEMPLATES_CACHE_DIR` | Cache-Verzeichnis für entpackte Git-Snapshots |
| `GITHUB_TEMPLATES_TOKEN` | Token für private GitHub-Repositories und höhere Rate-Limits |

---

## Ladeverhalten

- `ref` wird bei jedem Reload auf einen Commit-SHA aufgelöst; bereits gecachte Snapshots werden nicht erneut geladen.
- Archive sind auf 100 MiB begrenzt und werden mit dem `data`-Filter von `tarfile` sicher entpackt.
- Bei Ausfall von GitHub bleibt der zuletzt geladene Snapshot aktiv; Fehler in einer Quelle blockieren nicht das Laden anderer Quellen.
- `POST /api/templates/reload` stößt ein manuelles Neuladen an.
