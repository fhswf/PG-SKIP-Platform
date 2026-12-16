# KRO

## Link zur offiziellen Doku

<https://kro.run/docs/overview>

## Allgemeine Information

KRO (Kube Resource Orchestrator) definiert eigene Kubernetes-Ressourcentypen. Eine `ResourceGraphDefinition` legt fest, welche Ressourcen aus einem solchen Typ entstehen.

## Aufgabe innerhalb der SKIP-Plattform

Die Plattform nutzt den Typ `Application`. Er beschreibt eine Komponente einer App. KRO erzeugt daraus:

- ServiceAccount
- Deployment
- PersistentVolumeClaim (nur wenn Speicher verlangt ist)
- Service (nur wenn Ports angegeben sind)
- Ingress (nur wenn die Komponente veröffentlicht wird)

## Einbindung und Zusammenspiel

`skip-api` rendert jede Komponente eines Templates in eine `Application` mit dem Namen `<app>-<komponente>`. KRO setzt sie um.

## Konfiguration im Repository

| Pfad | Inhalt |
|---|---|
| `deploy/infra/kro/` | Installation (Chart 0.4.1, Namespace `kro`) |
| `deploy/charts/platform-config/templates/application-rgd.yaml` | Definition von `Application` |

!!! warning "Version nicht anheben"
    Neuere KRO-Versionen lehnen die vorhandene Definition wegen strengerer Typprüfung ab. Vor einem Upgrade muss sie umgebaut werden.

## Betrieb und Fehlerdiagnose

```bash
kubectl get resourcegraphdefinition application      # STATE: Active
kubectl get applications.kro.run -A
kubectl -n kro logs deploy/kro
```

ArgoCD hat ebenfalls einen Typ `Application`. Mit `applications.kro.run` ist der von KRO gemeint.
