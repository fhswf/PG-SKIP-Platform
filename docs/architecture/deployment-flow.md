# Deploy-Ablauf

Vom Klick im Formular bis zur laufenden App:

![Deploy-Sequenz](diagrams/deploy-sequence.svg)

1. **Formular absenden** — skip-web schickt `POST /api/apps` mit Template-Name,
   App-Name, Namespace und den Formularwerten.
2. **Template auflösen** — die API liest den AppTemplate-Katalogeintrag und
   ermittelt über dessen `templateRef` die von KRO generierte Instanz-CRD.
3. **Capabilities auflösen** — für jeden Eintrag in `spec.capabilities` wird
   die passende Capability-Ressource gesucht (`provides == uses`). Fehlt sie,
   schlägt der Deploy mit 422 fehl.
4. **Instanz-Spec bauen** — Formularwerte plus injizierte Felder:
   generierte Token-Secrets (`spec.provisioning.tokenSecrets`) und
   Capability-Bindings (`{baseUrl, apiKeySecretRef}`).
5. **Validieren und anlegen** — erst ein Dry-Run gegen die Instanz-CRD
   (Schema-Fehler → 422), dann das echte Create. Anschließend legt die API
   die geplanten Secrets im App-Namespace an, jeweils mit `ownerReference`
   auf die Instanz — Löschen der App räumt sie automatisch mit auf.
6. **KRO übernimmt** — der Controller sieht die neue Instanz und erzeugt die
   Ressourcen aus der RGD (Deployment, Service, PVC, …).

## Status

Die App-Übersicht (`/apps`) fragt `GET /api/apps` ab. Die API leitet die
Phase aus dem Instanz-Status ab, den KRO aus den erzeugten Ressourcen
speist (z. B. `availableReplicas`):

| Phase | Bedeutung |
| --- | --- |
| `Deploying` | Instanz angelegt, Workload noch nicht bereit |
| `Running` | mindestens ein Replica verfügbar |
| `Failed` | eine Status-Condition meldet einen Fehler |

## Berechtigungen

Nur der ServiceAccount `platform-backend` darf Instanzen anlegen; Ownership
wird über das Label `platform.skip.de/owner` erzwungen — Status und Delete
prüfen, dass die App dem anfragenden Nutzer gehört. Deploys sind auf die
per `ALLOWED_NAMESPACES` freigegebenen Tenant-Namespaces beschränkt.
