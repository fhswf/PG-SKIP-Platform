# Open WebUI

- **Template-Pfad**: `templates/openwebui/`
- **Template-Name**: `open-webui`
- **Kategorie**: `ai`

---

## Beschreibung

Chat-Oberfläche für die über LiteLLM bereitgestellten Sprachmodelle der Plattform mit eigener PostgreSQL-Datenbank. Dient als Referenzbeispiel für ein **Multi-Komponenten-Template** mit verpflichtender Capability-Anbindung.

---

## Parameter

| Parameter | Typ | Standard | Beschreibung |
| :--- | :--- | :--- | :--- |
| `storageSize` | `string` | `2Gi` | Persistenter Speicher für Daten der Web-UI |
| `dbStorageSize` | `string` *(erweitert)* | `1Gi` | Persistenter Speicher für PostgreSQL |

---

## Komponenten & Capabilities

- **Komponente `open-webui`**: Web-Oberfläche auf Port `8080` (HTTP-Ingress). Verbindet sich über `${components.postgres.host}` mit der Datenbank.
- **Komponente `postgres`**: PostgreSQL-Datenbank auf Port `5432` (cluster-interner TCP-Service).
- **Capability `llm` (`llm-access`, verpflichtend)**: Fordert die Modelle `mistral-small` und `mistral-large` an und bindet `OPENAI_API_BASE_URL` sowie `OPENAI_API_KEY` aus dem Claim-Secret.
