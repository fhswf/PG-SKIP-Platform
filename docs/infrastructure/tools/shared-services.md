# Infrastruktur-Konfiguration: S3, LiteLLM, Qdrant & PostgreSQL

Dieses Kapitel beschreibt den infrastrukturseitigen Betrieb der gemeinsam genutzten Basisdienste (Deployment, Persistenz, Secrets und Netzwerk-Exposition). Die fachliche Einbindung in Anwendungen und Templates ist im Kapitel [Capabilities, Templates und Apps](../../capabilities-templates-apps/capabilities/index.md) dokumentiert.

---

## Betriebene Dienste (`deploy/infrastructure/`)

- **PostgreSQL** (`deploy/infrastructure/postgres/`): Relationale Datenbank für Authentik und LiteLLM.
- **Silo / MinIO** (`deploy/infrastructure/silo/`): S3-kompatibler Objektspeicher.
- **Qdrant** (`deploy/infrastructure/qdrant/`): Vektordatenbank mit aktiviertem JWT-RBAC.
- **LiteLLM**: OpenAI-kompatibles LLM-Gateway.

*Platzhalter: Konfigurationsdetails zu Helm-Values, PersistentVolumes, Backup-Strategien und Secrets werden hier ergänzt.*
