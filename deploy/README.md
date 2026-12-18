# Deployment

Dieser Ordner beschreibt, was im Kubernetes-Cluster der SKIP-Plattform läuft.
In Produktion liest [Argo CD](https://argo-cd.readthedocs.io/en/stable/) diese
Dateien aus dem Branch `main` und gleicht den Cluster damit ab
([GitOps](https://opengitops.dev/)). Änderungen wirken dort also erst, wenn sie in
`main` sind.

## Ordnerstruktur

```text
deploy/
├── bootstrap/        Einstiegspunkt für Argo CD: die Root-Application
├── appsets/          Ein ApplicationSet je Layer
├── layers/           Alle Komponenten, aufgeteilt in drei Layer
│   ├── infra/            Grundlagen: Operatoren und Datenbank
│   ├── platform/         Gemeinsame Dienste: Login, LLM-Gateway, Objektspeicher
│   └── control-plane/    Eigene SKIP-Dienste
├── charts/           Eigene, wiederverwendbare Helm-Charts
└── environments/     Werte je Umgebung, z. B. Domain und Image-Tag
```

## Aufbau

[`bootstrap/root-app.yaml`](bootstrap/root-app.yaml) legt die ApplicationSets aus `appsets/`
an ([App of Apps](https://argo-cd.readthedocs.io/en/stable/operator-manual/cluster-bootstrapping/)).
Je Layer erzeugt ein
[ApplicationSet](https://argo-cd.readthedocs.io/en/stable/operator-manual/applicationset/)
aus jeder `layers/<layer>/<name>/application.yaml` eine
[Application](https://argo-cd.readthedocs.io/en/stable/operator-manual/declarative-setup/#applications).
Diese installiert ein [Helm-Chart](https://helm.sh/docs/topics/charts/), zusätzliche
Manifeste oder beides.

## Layer

Die Layer bauen aufeinander auf. Die Reihenfolge ist `infra`, `platform`,
`control-plane`. Argo CD erzwingt sie nicht, siehe [appsets/README.md](appsets/README.md).

| Layer | Komponente | Aufgabe |
| --- | --- | --- |
| `infra` | [`external-secrets`](layers/infra/external-secrets/README.md) | Erzeugt Secrets und kopiert sie zwischen Namespaces ([External Secrets](https://external-secrets.io/latest/)) |
| | [`cloudnative-pg`](layers/infra/cloudnative-pg/README.md) | Operator für PostgreSQL ([CloudNativePG](https://cloudnative-pg.io/)) |
| | [`db`](layers/infra/db/README.md) | Gemeinsamer PostgreSQL-Cluster für Authentik und LiteLLM |
| | [`kro`](layers/infra/kro/README.md) | Macht aus einer `Application` von SKIP Deployment, Service usw. ([KRO](https://kro.run/)) |
| `platform` | [`authentik`](layers/platform/authentik/README.md) | Login und Benutzerverwaltung |
| | [`litellm`](layers/platform/litellm/README.md) | Gateway für Sprachmodelle |
| | [`silo`](layers/platform/silo/README.md) | S3-kompatibler Objektspeicher |
| `control-plane` | [`skip-api`](layers/control-plane/skip-api/README.md) | Backend der Plattform |
| | [`skip-web`](layers/control-plane/skip-web/README.md) | Weboberfläche |
| | [`capability-operator`](layers/control-plane/capability-operator/README.md) | Stellt Apps Zugänge bereit, z. B. LLM-Keys |

> **Achtung, gleicher Name:** Die `Application` von KRO (`kro.run`) ist eine
> App, die Nutzer über SKIP starten. Die `Application` von Argo CD (`argoproj.io`)
> installiert eine Komponente der Plattform.

## Dateien einer Komponente

Jede Komponente hat einen eigenen Ordner `layers/<layer>/<name>/`:

| Datei | Zweck |
| --- | --- |
| `application.yaml` | Argo-CD-Application: Quelle, Chart-Version, Namespace und Sync-Regeln. Immer vorhanden. |
| `values.yaml` | Werte für das Helm-Chart. Fehlt, wenn es kein Chart gibt (`db`). |
| `manifests/` | Zusätzliche Kubernetes-Ressourcen ohne Helm, z. B. Secrets und Zugriffsrechte. |
| `README.md` | Voraussetzungen und Besonderheiten der Komponente. |

Zwei Sonderfälle: `litellm/ingress.yaml` enthält die Routen für LiteLLM.
`authentik/local/` gilt nur für die lokale Entwicklung.

## Charts und Umgebungen

| Pfad | Zweck |
| --- | --- |
| [`charts/skip-service/`](charts/skip-service/README.md) | Gemeinsames Chart für `skip-api`, `skip-web` und `capability-operator` |
| [`charts/ingress/`](charts/ingress/README.md) | Macht einen Dienst unter `<name>.<domain>` erreichbar ([Ingress](https://kubernetes.io/docs/concepts/services-networking/ingress/)) |
| `environments/local.yaml` | Werte für den lokalen Cluster |
| `environments/prod.yaml` | Werte für Produktion. Hier muss die Domain eingetragen werden. |

Die Dateien in `environments/` gelten nur für diese beiden eigenen Charts. Sie werden
nach der `values.yaml` geladen und überschreiben gleiche Werte.

## Installation

**Lokal**, aus dem Hauptordner des Repositorys:

```bash
make setup-local       # Cluster mit infra und platform
tilt up                # control-plane mit Hot-Reload
```

Statt `make setup-local` kann Argo CD die beiden Layer installieren:

| Befehl | `infra` und `platform` | Änderungen übernehmen |
| --- | --- | --- |
| `make setup-local` | Aus dem Arbeitsverzeichnis, per Helm | Befehl erneut ausführen |
| `make setup-local-dev` | Aus dem Branch `dev`, per Argo CD | Nach `dev` pushen |

Beide verwenden denselben Cluster und `environments/local.yaml`. Zum Wechseln muss der
Cluster neu erstellt werden: `make nuke-local` oder `make nuke-local-dev`. Dabei gehen alle
lokalen Daten verloren.

[Tilt](https://docs.tilt.dev/) überträgt Codeänderungen direkt in die laufenden Pods.

**Produktion:** Die Schritte stehen in [appsets/README.md](appsets/README.md).

## Neue Komponente hinzufügen

1. Ordner `layers/<layer>/<name>/` anlegen.
2. `application.yaml` und bei Bedarf `values.yaml` und `manifests/` hinzufügen.
   Der Name der Application muss über alle Layer hinweg eindeutig sein.
3. Für den lokalen Cluster zusätzlich eintragen: `infra` und `platform` in
   `scripts/bootstrap.sh`, `control-plane` im `Tiltfile`.
4. Änderung nach `main` bringen. Das ApplicationSet findet die Komponente dann selbst.

**Keine Passwörter oder Schlüssel in Git speichern.** Secrets erzeugt oder kopiert
External Secrets direkt im Cluster.
