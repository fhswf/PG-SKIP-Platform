# Capabilities: Übersicht & Entwicklung

Capabilities ermöglichen es Anwendungs-Templates, externe Plattformdienste deklarativ über `CapabilityClaim`-Ressourcen (`platform.skip.io/v1alpha1`) anzufordern. Die architektonische Funktionsweise des Operators ist im Kapitel [Capability-Operator](../../platform/capability-operator.md) beschrieben.

---

## Verfügbare Capabilities & Plattformdienste

| Typ (`spec.type`) | Plugin / Implementierung | Bereitgestellte Ressourcen | Dokumentation |
| :--- | :--- | :--- | :--- |
| `llm-access` | `plugins/capabilities/litellm` | Virtueller LiteLLM-Key als Secret (`api-key`, `endpoint`) | [LLM-Gateway (`llm-access`)](llm-access.md) |
| `vector-db` | `plugins/capabilities/qdrant` | Qdrant-Collections und beschränktes JWT (`api-key`, `endpoint`, `collection-prefix`) | [Vektordatenbank (`vector-db`)](vector-db.md) |
| S3-Objektspeicher | `skip-api` (`storage/`) | Persönlicher S3-Bereich & Presigned URLs (derzeit keine `CapabilityClaim`-CRD) | [Objektspeicher (MinIO / Silo)](storage.md) |

---

## Neue Capability anlegen

Neue Capabilities werden als eigenständige Python-Plugins gegen das `skip-capability-sdk` implementiert:

1. **Paket anlegen**: Neues Verzeichnis `plugins/capabilities/<name>/` mit `src/skip_capability_<name>/` anlegen (Vorlage: `plugins/capabilities/litellm`). Das Paket hängt ausschließlich von `skip-capability-sdk` ab, nicht von `kopf` oder dem Operator.
2. **Schnittstelle implementieren**: Eine Klasse ohne Konstruktor-Argumente implementieren, die `skip_capability_sdk.Capability` erfüllt:
   - `initialize()`: Prüft Konfiguration (lazy aus Umgebungsvariablen) und Erreichbarkeit des externen Dienstes; wirft bei Fehlern `CapabilityError`.
   - `provision(claim) -> Binding`: Idempotente Provisionierung der externen Ressourcen; wirft `InvalidClaimError` (kein Retry) oder `TransientError` (Retry).
   - `cleanup(claim)`: Entfernt bzw. widerruft die erzeugten externen Ressourcen beim Löschen des Claims.
3. **Entry Point registrieren** in `plugins/capabilities/<name>/pyproject.toml`:

```toml
[project.entry-points."skip.capabilities"]
my-type = "skip_capability_<name>:MyCapability"
```

4. **Workspace und Operator-Image aktualisieren**:
   - In der Root-`pyproject.toml` unter `[tool.uv.sources]` eintragen.
   - In `apps/capability-operator/pyproject.toml` als Extra (`<name> = ["skip-capability-<name>"]`) sowie im Extra `all` ergänzen.
   - `uv lock` ausführen.

5. **Tests ausführen**:

```bash
uv run --group dev pytest apps/capability-operator packages/skip-capability-sdk plugins/capabilities
```
