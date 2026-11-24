# Template-Konzept & KRO-Modell

Dieses Kapitel beschreibt die konzeptionelle Idee hinter dem Template-System der SKIP Plattform, die Gründe für den Einsatz von **KRO (Kube Resource Orchestrator)** sowie die zugrunde liegenden Abstraktionsebenen. Der konkrete syntaktische Aufbau einer `template.yaml`-Datei ist im Kapitel [Aufbau & Schema (AppTemplate)](../capabilities-templates-apps/templates/structure.md) dokumentiert.

---

## Motivation: Warum Templates?

Das direkte Bereitstellen von Anwendungen auf Kubernetes erfordert Kenntnisse über `Deployments`, `Services`, `PersistentVolumeClaims`, `Ingresses`, `ServiceAccounts`, RBAC und Secret-Management.

Das Template-Konzept abstrahiert diese Komplexität in zwei Richtungen:

- **Für Anwender**: Konfiguration erfolgt über ein dynamisch generiertes Web-Formular mit fachlichen Parametern (z. B. Ressourcenprofil, Speichergröße, optionaler LLM-Zugang) ohne Kubernetes-Zugriff.
- **Für Template-Autoren**: Anwendungen werden deklarativ in einer einzigen YAML-Datei (`AppTemplate`) beschrieben, ohne pro Anwendung ein eigenes Helm-Chart, einen Kubernetes-Operator oder eine eigene CRD pflegen zu müssen.

---

## Technologie: KRO (Kube Resource Orchestrator)

Anstelle prozeduraler Deployment-Logik im Backend definiert die Plattform eine einzige generische `ResourceGraphDefinition` (RGD) für KRO (`deploy/crds/application-rgd.yaml`):

- KRO erzeugt daraus automatisch die Custom Resource Definition `applications.kro.run`.
- Jede Komponenten-Instanz einer deployten Anwendung wird durch `skip-api` in eine `Application`-CR übersetzt.
- KRO übernimmt im Cluster die Erstellung der abhängigen Ressourcen (`ServiceAccount`, `PVC`, `Service`, `Ingress`, `Deployment`) sowie die kontinuierliche Statusaggregation (`availableReplicas`, `readyReplicas`).

---

## Die drei Abstraktionsebenen

```mermaid
classDiagram
    class AppTemplate {
        <<Datei templates/name/template.yaml>>
        +List~Parameter~ parameters
        +List~Capability~ capabilities
        +List~Component~ components
    }

    class Application_CR {
        <<kro.run/v1alpha1, generiert aus der RGD>>
        +String image
        +int port
        +List~EnvVar~ env
        +Resources resources
        +Storage storage
        +Status status
    }

    class CapabilityClaim_CR {
        <<platform.skip.io/v1alpha1>>
        +String type
        +Map properties
        +Binding status.binding
    }

    AppTemplate ..> Application_CR : skip-api rendert
    AppTemplate ..> CapabilityClaim_CR : skip-api legt an (Owner: Application)
    CapabilityClaim_CR ..> Application_CR : Secret per secretKeyRef in env
```

| Ebene | Ressource | Speicherort | Erzeuger |
| :--- | :--- | :--- | :--- |
| **1. Katalog (Deklaration)** | `AppTemplate` (YAML-Datei) | `templates/<name>/template.yaml` oder Git-Quelle | Template-Autor |
| **2. Workload-Instanz** | `Application` (`kro.run/v1alpha1`) | Ziel-Namespace (`user-*` / `team-*`) | `skip-api` beim Deployment |
| **3. Plattformdienst-Anforderung** | `CapabilityClaim` (`platform.skip.io/v1alpha1`) | Ziel-Namespace | `skip-api` beim Deployment; verarbeitet durch `capability-operator` |

---

## Die generische `Application`-RGD

`deploy/crds/application-rgd.yaml` modelliert eine generische Anwendungskomponente:

- **Typisierte Listen**: Da KRO in CEL-Ausdrücken keine neuen Objekte konstruieren kann, rendert `skip-api` Listen wie `env`, `ports` und `volumes` bereits im Kubernetes-Format und übergibt sie 1:1 an die RGD.
- **Bedingte Ressourcen (`includeWhen`)**: `PVC` (nur bei `storage.enabled`), `Service` (nur bei vorhandenen `servicePorts`) und `Ingress` (nur bei `ingress.enabled`) werden nur bei Bedarf erzeugt.
- **Leere Listen auslassen**: Über `size(x) > 0 ? x : null` werden permanente Reconciliation-Deltas vermieden.
- **Optionale Status-Zugriffe**: `?` und `orValue(0)` verhindern Fehler, solange `availableReplicas` vor dem ersten Pod-Start nicht gesetzt ist.
- **Labels**: Alle erzeugten Ressourcen tragen `app.kubernetes.io/part-of: <app>` und `app.kubernetes.io/component: <komponente>` zur Gruppierung durch `skip-api`.

---

## Zusammenspiel von Backend, KRO und Operator

1. **Bootstrap**: `make bootstrap` (bzw. ArgoCD) installiert die `Application`-RGD und die `CapabilityClaim`-CRD.
2. **Deploy**: `skip-api` validiert die Parameter, prüft alle `Application`-Instanzen per Dry-Run, legt sie an und erstellt die `CapabilityClaim`s mit `ownerReferences` auf alle Instanzen der App.
3. **KRO-Reconciliation**: KRO erzeugt die Kubernetes-Workloads. Pods warten in `CreateContainerConfigError`, bis benötigte Claim-Secrets existieren.
4. **Operator-Provisioning**: Der `capability-operator` legt externe Ressourcen und Secrets an; die Pods starten automatisch.
5. **Löschen**: Das Entfernen der `Application`-Instanzen löst über Kubernetes Garbage Collection automatisch das Löschen der `CapabilityClaim`s, Secrets und externen Credentials aus.
