# Angebotsprozess

- **Template-Pfad**: `templates/angebotsprozess/`
- **Template-Name**: `angebotsprozess`
- **Version**: `1.3.1`
- **Kategorie**: `sales`

---

## Beschreibung

Fachliche Anwendung zur Analyse von Kundendokumenten und zur automatisierten Erstellung von Angebotsentwürfen und technischen Beschreibungen (DOCX) sowie internen Kalkulationen (XLSX).

### Arbeitsablauf
1. Material- und Kalkulationsdateien unter **Interne Dokumente** importieren.
2. Kundenunterlagen hochladen und **Dokumente verarbeiten** auslösen.
3. Generierte Ergebnisse prüfen und DOCX/XLSX-Dateien herunterladen.

Bei deaktiviertem LLM-Zugang arbeitet die Anwendung mit lokalen Regeln und Dokumentensuche.

---

## Parameter

| Parameter | Typ | Standard | Beschreibung |
| :--- | :--- | :--- | :--- |
| `llmAccess` | `boolean` | `true` | Aktiviert die LiteLLM-Capability |
| `llmModel` | `enum` | `mistral-small` | Modellalias (`mistral-small`, `mistral-large`) |
| `storageSize` | `string` | `20Gi` | Persistenter Speicher |
| `image` | `string` *(erweitert)* | `ghcr.io/fhswf/pg-skip-applications/angebotsprozess:latest` | Container-Image |
| `defaultUser` | `string` *(erweitert)* | `developer@skip.de` | Standardbenutzer ohne vorgeschaltete App-Anmeldung |
| `smtpHost` / `smtpPort` | `string` / `integer` *(erweitert)* | `disabled` / `587` | Optionaler SMTP-Server |

---

## Zugriffshinweis

Die Anwendung verfügt über keine eigene Benutzeranmeldung; alle Besucher arbeiten als der konfigurierte `defaultUser`.
