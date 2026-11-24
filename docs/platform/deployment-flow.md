# Deploy-Ablauf

Ablauf vom Absenden des Konfigurationsformulars bis zur laufenden Anwendung im Kubernetes-Cluster:

![Deploy-Sequenz](diagrams/deploy-sequence.svg)

1. **Formular absenden**: `skip-web` sendet `POST /api/apps` mit Template-Name, App-Name, Ziel-Namespace und Formularwerten.
2. **Template rendern**: `skip-api` liest das `AppTemplate`, validiert die Eingaben gegen `spec.parameters` (Typen, Enum-Werte, Regex-Muster; unbekannte Felder liefern HTTP `422`) und löst `${parameters.…}`-Referenzen auf (`apps/skip-api/deploy/render.py`).
3. **Berechtigungen prüfen**: Validierung des Ziel-Namespaces gegen die Authentik-Gruppen sowie Prüfung von App-Anzahl, CPU-/Memory-Limits und erlaubten Capability-Klassen über `EntitlementProvider`.
4. **Instanz-Specs erzeugen**: Je Komponente entsteht ein `Application`-Spec mit `image`, `command`/`args`, `ports`, `servicePorts`, `resources`, `storage`/`volumes` und `env` (inklusive `secretKeyRef`-Bindings auf `<app>-<capability>-credentials`).
5. **Validieren und anlegen**:
   - Dry-Run aller `Application`-Instanzen gegen die `Application`-CRD (Schemafehler liefern HTTP `422`).
   - Persistentes Anlegen der `Application`-Instanzen (`<app>-<komponente>`).
   - Anlegen der `CapabilityClaim`s mit `ownerReferences` auf alle Instanzen der App. Bei Fehlern werden bereits angelegte Instanzen zurückgerollt.
6. **KRO und Operator**: KRO erzeugt `ServiceAccount`, `Service`, `PVC`, `Ingress` und `Deployment`; der `capability-operator` provisioniert die angeforderten Capabilities und erstellt die benötigten Secrets.

---

## Status-Aggregation

`GET /api/apps` gruppiert alle Instanzen anhand des Labels `platform.skip.de/app` zu einer Anwendung mit `components[]` und aggregiert deren Zustand:

| Phase | Bedeutung |
| :--- | :--- |
| `Deploying` | Instanzen sind angelegt; mindestens eine Komponente ist noch nicht bereit. |
| `Running` | Alle Komponenten melden verfügbare Replicas $\ge 1$. |
| `Failed` | Mindestens eine Status-Condition meldet einen Fehler. |

---

## Berechtigungsdurchsetzung

Ausschließlich der ServiceAccount `platform-backend` besitzt Kubernetes-Schreibrechte für `Application`- und `CapabilityClaim`-Ressourcen. Ownership wird über das Label `platform.skip.de/owner` und Authentik-App-Gruppen (`app-<namespace>-<name>`) erzwungen.
