# ApplicationSets

Ein [ApplicationSet](https://argo-cd.readthedocs.io/en/stable/operator-manual/applicationset/)
je Layer. Jedes erzeugt eine
[Application](https://argo-cd.readthedocs.io/en/stable/operator-manual/declarative-setup/#applications)
pro gefundener `application.yaml` im Branch `main`.

Die ApplicationSets werden von der Application `root` verwaltet
([`bootstrap/root-app.yaml`](../bootstrap/root-app.yaml)). Jede weitere YAML-Datei in diesem
Ordner wird ebenfalls angewendet, entfernte Dateien werden im Cluster gelöscht.

| Datei | Quelle | Applications |
| --- | --- | --- |
| `skip-infra.yaml` | `deploy/layers/infra/*/application.yaml` | `cloudnative-pg`, `external-secrets`, `db`, `kro` |
| `skip-platform.yaml` | `deploy/layers/platform/*/application.yaml` | `authentik`, `litellm`, `silo` |
| `skip-control-plane.yaml` | `deploy/layers/control-plane/*/application.yaml` | `skip-api`, `skip-web`, `capability-operator` |

Für die lokale Entwicklung gibt es `local-dev/skip-local-dev.yaml`, siehe [unten](#lokale-entwicklung).

## Verhalten

- Chart-Version, Werte, Namespace und Sync-Regeln stehen in der `application.yaml`
  der Komponente, nicht im ApplicationSet.
- Namen von Applications müssen über alle Layer hinweg eindeutig sein.
- Die Reihenfolge der Layer und Komponenten wird nicht erzwungen.
- Beim Löschen eines ApplicationSets oder einer erzeugten Application bleiben die
  Ressourcen im Cluster erhalten (`preserveResourcesOnDeletion`).
- Die erzeugten Applications dürfen nicht zusätzlich anderweitig verwaltet werden.

## Voraussetzungen

- Argo CD 2.10 oder neuer (wegen `templatePatch`)
- Domain in [`environments/prod.yaml`](../environments/prod.yaml)
- Für `skip-control-plane`: OIDC-Client und Secret in Authentik, siehe
  [skip-web](../layers/control-plane/skip-web/README.md#oidc-client)

## Installation in Produktion

Befehle im Hauptordner des Repositorys ausführen. `scripts/bootstrap.sh` ist nur für die
lokale Entwicklung und wird hier nicht verwendet.

```bash
kubectl apply -f deploy/bootstrap/root-app.yaml
kubectl -n argocd get applicationsets,applications
```

Das Ansible-Playbook (`ansible/site.yml`) installiert Argo CD und führt diesen Schritt
automatisch aus.

Alle Layer starten gleichzeitig. Auf einem neuen Cluster können Applications fehlschlagen,
solange ihre Voraussetzungen fehlen, z. B. `db` ohne die Operatoren. Diese Applications dann
in Argo CD erneut synchronisieren.

## Lokale Entwicklung

`make setup-local-dev` installiert Argo CD im lokalen Cluster und legt das ApplicationSet
`skip-local-dev` an. Es installiert `infra` und `platform` aus dem Branch `dev`. Den Layer
`control-plane` startet weiterhin `tilt up`. `root` liest den Ordner `local-dev/` nicht.

Das ApplicationSet verwendet dieselben `application.yaml`-Dateien mit diesen Abweichungen:

- Branch `dev` statt `main`
- `environments/local.yaml` statt `environments/prod.yaml`
- Authentik zusätzlich mit [`local/`](../layers/platform/authentik/README.md#lokale-entwicklung)
- Fehlgeschlagene Synchronisierungen werden automatisch wiederholt

Argo CD ist unter `http://argocd.localhost:8080` erreichbar, Benutzer `admin`:

```bash
kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' | base64 -d
```

Änderungen an `skip-local-dev.yaml` selbst werden erst mit erneutem `make setup-local-dev`
übernommen.
