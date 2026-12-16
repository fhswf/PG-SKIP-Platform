# ArgoCD (GitOps)

## Link zur offiziellen Doku

<https://argo-cd.readthedocs.io/>

## Allgemeine Information

ArgoCD vergleicht den Cluster laufend mit dem Stand in Git und gleicht Abweichungen aus.

## Aufgabe innerhalb der SKIP-Plattform

Der Branch `main` des Platform-Repositories beschreibt den Soll-Zustand. Änderungen kommen über Git in den Cluster.

!!! warning "Merge gleich Rollout"
    Synchronisation, `prune` und `selfHeal` sind eingeschaltet. Was auf `main` landet, wird ausgerollt. Was aus Git entfernt wird, wird gelöscht. Manuelle Änderungen im Cluster werden zurückgesetzt.

## Einbindung und Zusammenspiel

```mermaid
flowchart LR
    root["Application root<br/>(deploy/bootstrap/root.yaml)"] --> sets["ApplicationSets<br/>(deploy/appsets)"]
    sets -->|infra.yaml| infra["eine Application je<br/>deploy/infra/NAME"]
    sets -->|services.yaml| svc["eine Application je<br/>deploy/services/NAME"]
```

Ansible installiert ArgoCD per Helm und wendet `root.yaml` einmalig an.

## Konfiguration im Repository

| Datei | Inhalt |
|---|---|
| `deploy/bootstrap/root.yaml` | Root-Application (App-of-Apps) |
| `deploy/appsets/infra.yaml` | Infrastruktur-Komponenten |
| `deploy/appsets/services.yaml` | eigene Dienste |
| `ansible/tasks/install-argocd.yml` | Installation |

Neue Komponente: Ordner unter `deploy/infra/` (mit `app.yaml` und `values.yaml`) oder `deploy/services/` (mit `values.yaml`) anlegen. Das ApplicationSet erzeugt die Application selbst.

Fehlgeschlagene Synchronisationen werden bis zu zehnmal wiederholt, weil die Komponenten voneinander abhängen und gleichzeitig angelegt werden.

## Betrieb und Fehlerdiagnose

Oberfläche: `http://argocd.<platform_host>`, Benutzer `admin`. Das Startpasswort:

```bash
kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' | base64 -d
```

```bash
kubectl -n argocd get applications,applicationsets
kubectl -n argocd describe application <name>
```

| Anzeige | Bedeutung |
|---|---|
| `OutOfSync` | Cluster weicht von Git ab |
| `Unknown` | ArgoCD kann den Soll-Zustand nicht erzeugen, etwa weil ein Pfad fehlt |
| `Degraded` | Ressourcen laufen nicht richtig |

`Healthy` allein reicht nicht: Bei `Unknown` laufen die alten Pods weiter, Änderungen kommen aber nicht an.
