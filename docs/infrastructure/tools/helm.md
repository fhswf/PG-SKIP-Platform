# Helm

## Link zur offiziellen Doku

<https://helm.sh/docs/>

## Allgemeine Information

Helm fasst Kubernetes-Manifeste zu Charts zusammen. Werte-Dateien passen ein Chart an eine Umgebung an.

## Aufgabe innerhalb der SKIP-Plattform

Jede Komponente ist ein eigenes Release. Es gibt kein übergreifendes Umbrella-Chart.

## Einbindung und Zusammenspiel

ArgoCD rendert die Charts und wendet das Ergebnis an. Lokal (k3d) installiert `scripts/helm-component.sh` dieselben Komponenten mit Helm.

## Konfiguration im Repository

| Pfad | Inhalt |
|---|---|
| `deploy/charts/skip-service/` | gemeinsames Chart für `skip-api`, `skip-web`, `capability-operator` |
| `deploy/charts/{postgres,silo,qdrant,platform-config}/` | eigene Charts |
| `deploy/infra/<name>/app.yaml` | Quelle des Charts (eigen oder fremd) und Namespace |
| `deploy/global/`, `…/values.yaml`, `…/env/<env>.yaml` | Werte |

Spätere Dateien überschreiben frühere: erst die globalen Werte (nur eigene Charts), dann `values.yaml` der Komponente, dann `env/<env>.yaml`.

## Betrieb und Fehlerdiagnose

Ergebnis eines Charts ansehen, ohne etwas zu installieren (braucht die Variablen aus `.env`, Vorlage `example.env`):

```bash
scripts/helm-component.sh infra postgres template
```

Ohne `.env`, mit den Produktionswerten:

```bash
helm template skip-web deploy/charts/skip-service \
  -f deploy/global/values.yaml -f deploy/global/env/prod.yaml \
  -f deploy/services/skip-web/values.yaml -f deploy/services/skip-web/env/prod.yaml
```

!!! note "Erzeugte Passwörter"
    Die Charts für PostgreSQL, Silo und Qdrant erzeugen Passwörter beim ersten Anlegen. ArgoCD rendert ohne Zugriff auf den Cluster und würde dabei jedes Mal neue erzeugen. Deshalb ignoriert ArgoCD bei den Infrastruktur-Komponenten Änderungen an den Secret-Daten.
