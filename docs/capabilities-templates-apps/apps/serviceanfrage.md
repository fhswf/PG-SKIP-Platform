# Serviceanfrage

- **Template-Pfad**: `templates/serviceanfrage/`
- **Template-Name**: `serviceanfrage`
- **Version**: `0.1.1`
- **Kategorie**: `service`

---

## Beschreibung

Anwendung zur Erfassung, LLM-gestützten Analyse und Bearbeitung technischer Serviceanfragen inklusive Wissensbasis und Ersatzteilbestand.

### Routen
- `/anfrage`: Erfassung neuer Kundenanfragen.
- `/intern`: Interner Bearbeitungsbereich für Anfragen, Wissensbasis und Ersatzteilbestand.

Bei Ausfall des LLM-Gateways erzeugt die Anwendung einen gekennzeichneten Standardentwurf. E-Mails werden erst nach manueller Freigabe versendet.

---

## Parameter

| Parameter | Typ | Standard | Beschreibung |
| :--- | :--- | :--- | :--- |
| `llmAccess` | `boolean` | `true` | Aktiviert die LiteLLM-Capability |
| `llmModel` | `enum` | `mistral-small` | Modellalias (`mistral-small`, `mistral-large`) |
| `storageSize` | `string` | `10Gi` | Persistenter Speicher |
| `image` | `string` *(erweitert)* | `ghcr.io/fhswf/pg-skip-applications/serviceanfrage:latest` | Container-Image |
| `defaultUser` | `string` *(erweitert)* | `developer@skip.de` | Standardbenutzer |
| `smtpHost` / `smtpPort` | `string` / `integer` *(erweitert)* | `disabled` / `587` | Optionaler SMTP-Server |

---

## Zugriffshinweis

Beide Bereiche (`/anfrage` und `/intern`) sind über dieselbe App-URL ohne eigene App-Anmeldung erreichbar.
