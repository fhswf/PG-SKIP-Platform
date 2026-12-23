# Chart `skip-service`

Gemeinsames [Helm-Chart](https://helm.sh/docs/topics/charts/) für `skip-api`, `skip-web` und
`capability-operator`. Der Release-Name ist der Name des Dienstes und des Images.

## Ressourcen

| Template | Ressource | Bedingung |
| --- | --- | --- |
| `deployment.yaml` | Deployment | immer |
| `service.yaml` | Service | `service.enabled` |
| `ingress.yaml` | Ingress | `ingress.enabled`, derzeit von keinem Dienst genutzt |
| `configmap.yaml` | ConfigMaps | `config` oder `configFiles` gesetzt |
| `secret.yaml` | Secret | `secret.data` gesetzt und `secret.existingSecret` leer |
| `rbac.yaml` | ServiceAccount, ClusterRole(Binding), Role(Binding) je Namespace | `serviceAccount.create`, Rollen nur mit `rbac.clusterRules` bzw. `rbac.namespacedRules` |

## Werte

Alle Werte mit Standardwerten stehen in [`values.yaml`](values.yaml). Die wichtigsten:

| Wert | Bedeutung |
| --- | --- |
| `global.platform` | Domain, Port und TLS der Umgebung |
| `global.image` | Registry, Tag und Pull-Policy der Images |
| `containerPort` | Port des Containers, Name `http` |
| `config` | Umgebungsvariablen aus einer ConfigMap |
| `env`, `extraEnv` | Umgebungsvariablen direkt am Container |
| `secret.existingSecret` | Vorhandenes Secret als Umgebungsvariablen einbinden |
| `configFiles` | Konfigurationsdateien, die in den Container eingebunden werden |
| `probes` | `startup`, `readiness` und `liveness` |

- Image: `<global.image.registry>/<Release-Name>:<Tag>`. Tag in dieser Reihenfolge:
  `image.tag`, `global.image.tag`, `appVersion`.
- `config`, `env` und `configFiles` dürfen Helm-Templates enthalten. Leere Werte in `config`
  und `env` werden weggelassen.
- `skip-service.publicUrl` liefert die öffentliche URL eines Dienstes, z. B.
  `{{ include "skip-service.publicUrl" (list . "auth") }}`.
- Änderungen an ConfigMaps und Secrets des Charts starten die Pods neu. Für
  `existingSecret` gilt das nicht.

## Prüfen

Im Hauptordner des Repositorys:

```bash
helm template skip-api deploy/charts/skip-service -n control-plane \
  -f deploy/layers/control-plane/skip-api/values.yaml \
  -f deploy/environments/local.yaml
```
