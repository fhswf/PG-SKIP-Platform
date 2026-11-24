# Aufbau & Schema (`AppTemplate`)

Ein **AppTemplate** wird als YAML-Datei (`template.yaml`, `apiVersion: platform.skip.io/v1alpha1`, `kind: AppTemplate`) in einem eigenen Verzeichnis unter `templates/<name>/` definiert. Das architektonische Zusammenspiel mit KRO ist im Kapitel [Template-Konzept & KRO-Modell](../../platform/template-concept.md) beschrieben.

---

## Verzeichnisstruktur eines Templates

```text
templates/<name>/
├── template.yaml   # Pflicht: AppTemplate-Definition
├── README.md       # Optional: Markdown-Beschreibung für den Katalog
├── logo.svg        # Optional: SVG-Logo für den Katalog
└── image/          # Optional: Dockerfile für ein eigenes Container-Image
```

---

## Abschnitte von `template.yaml`

| Abschnitt | Bedeutung |
| :--- | :--- |
| `metadata.name` | Eindeutiger technischer Bezeichner des Templates im Katalog. |
| `spec.displayName`, `summary`, `version`, `author`, `categories`, `tags` | Katalog-Metadaten für Anzeige und Filterung in `skip-web`. |
| `spec.description` / `spec.logo` | Beschreibung (`format: markdown` mit `file:` oder `inline:`) und Logo (`file:`). |
| `spec.parameters` | Nutzereingaben zur dynamischen Formulargenerierung. Unterstützte Typen: `string` (mit `pattern`), `integer`/`number` (mit `minimum`/`maximum`), `boolean`, `enum` (mit `values` und beliebigen Zusatzfeldern wie `cpu`/`memory`). `advanced: true` gruppiert das Feld unter *Erweiterte Einstellungen*. |
| `spec.capabilities` | Angeforderte Plattformdienste; erzeugt je aktivem Eintrag einen `CapabilityClaim` `<app>-<name>`. Über `when` optional an einen Boolean-Parameter koppelbar. |
| `spec.components` | Laufzeitkomponenten der App. Jede Komponente erzeugt eine eigene `Application`-Instanz `<app>-<komponente>` (Name: Kleinbuchstaben, max. 16 Zeichen). |
| `components[].expose` | Veröffentlicht Container-Ports als Kubernetes-Service (`type: http` erzeugt zusätzlich einen Ingress; `type: tcp` bleibt cluster-intern). |
| `components[].bindings` | Verdrahtet das Secret eines `CapabilityClaim` (`<app>-<capability>-credentials`) per `secretKeyRef` als Umgebungsvariablen (`endpoint`, `credential`, `collectionPrefix`). |

---

## Referenzen (`${...}`)

Innerhalb von `capabilities` und `components` stehen folgende Ausdrücke zur Verfügung:

- `${parameters.<name>}`: Eingegebener Parameterwert (bei Enums der Name des gewählten Eintrags).
- `${parameters.<name>.<feld>}`: Zusatzfeld eines gewählten Enum-Werts (z. B. `${parameters.size.cpu}`).
- `${app.name}` / `${app.namespace}`: Name und Ziel-Namespace der Instanz.
- `${components.<name>.host}` / `${components.<name>.ports.<port>}`: Service-DNS-Name (`<app>-<name>`) und Portnummer einer anderen Komponente derselben App.

Referenzen können in Strings eingebettet werden (`"size-${parameters.size}"`). Besteht ein Feld ausschließlich aus einer Referenz, bleibt der ursprüngliche Datentyp erhalten.

---

## Validierung und Limits (`EntitlementProvider`)

Beim Deployment validiert `apps/skip-api/deploy/render.py` alle Benutzereingaben gegen `spec.parameters` (Defaults, Typen, Enum-Werte, Regex-Muster, Wertebereiche) und lehnt unbekannte Felder ab. `apps/skip-api/auth/entitlements.py` prüft zusätzlich die pro Benutzer zulässigen Grenzen (`MAX_APPS_PER_USER`, `MAX_CPU_PER_APP`, `MAX_MEMORY_PER_APP`, `ALLOWED_CAPABILITY_CLASSES`).
