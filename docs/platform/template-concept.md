# Template-Konzept & KRO-Modell

Dieses Kapitel beschreibt die konzeptionelle Architektur des Template-Systems der SKIP Plattform, die Aufgaben des **Kube Resource Orchestrator (KRO)** sowie das Zusammenspiel der Custom Resources im Kubernetes-Cluster.

*(Hinweis: Das vollständige YAML-Schema zum Schreiben eigener Vorlagen ist im Kapitel [Aufbau & Schema (AppTemplate)](../capabilities-templates-apps/templates/structure.md) beschrieben.)*

---

## Problemstellung und Zielsetzung

Das direkte Ausrollen einer Anwendung auf Kubernetes erfordert das koordinierte Erstellen und Verknüpfen zahlreicher Einzelressourcen:

- `Deployment` für Container-Image, Startbefehle, Umgebungsvariablen und Ressourcenlimits
- `Service` für die clusterinterne Erreichbarkeit und Namensauflösung (DNS)
- `Ingress` für das externe HTTP-Routing über den Reverse Proxy (Traefik)
- `PersistentVolumeClaim` (PVC) für zustandsbehaftete Daten
- `ServiceAccount` und `Secret`-Ressourcen für Identitäten und Zugangsdaten

Würde das Plattform-Backend (`skip-api`) alle diese Einzelressourcen direkt über die Kubernetes-API verwalten, müsste die gesamte Orchestrierungs-, Reihenfolge- und Statuslogik im Backend-Code gepflegt werden.

Das Template-Konzept der SKIP Plattform löst diese Herausforderung durch eine klare Aufgabenteilung:

- **Für Endnutzer**: Anwendungen werden über einfache, fachliche Parameter (wie Modellvariante, Speichergröße oder Ressourcenprofil) konfiguriert.
- **Für Template-Autoren**: Eine Anwendung wird deklarativ in einer einzigen `template.yaml`-Datei (`kind: AppTemplate`) beschrieben, ohne Helm-Charts oder eigene Operatoren entwickeln zu müssen.
- **Für die Plattform**: `skip-api` übersetzt ein `AppTemplate` in wenige standardisierte Custom Resources, während KRO und der `capability-operator` die Umsetzung im Cluster übernehmen.

---

## Die drei Abstraktionsebenen

Die Plattform trennt die statische Vorlage im Katalog von den dynamischen Laufzeitressourcen im Kubernetes-Cluster in drei Ebenen:

```mermaid
flowchart TB
    subgraph Layer1["Ebene 1: Katalog-Vorlage (Dateisystem / Git)"]
        Template["AppTemplate (skip.io/v1alpha1)<br/>templates/&lt;name&gt;/template.yaml"]
    end

    subgraph Layer2["Ebene 2: Plattform-Custom-Resources (Kubernetes API)"]
        AppCR["Application CR (kro.run/v1alpha1)<br/>&lt;app&gt;-&lt;komponente&gt;"]
        ClaimCR["CapabilityClaim CR (platform.skip.io/v1alpha1)<br/>&lt;app&gt;-&lt;capability&gt;"]
    end

    subgraph Layer3["Ebene 3: Native Kubernetes-Ressourcen (Ziel-Namespace)"]
        SA["ServiceAccount"]
        PVC["PersistentVolumeClaim (optional)"]
        Svc["Service (optional)"]
        Ing["Ingress (optional)"]
        Dep["Deployment (Pod)"]
        Sec["Secret &lt;claim&gt;-credentials"]
    end

    Template -->|skip-api rendert je Komponente| AppCR
    Template -->|skip-api erzeugt je aktivierter Capability| ClaimCR
    AppCR -.->|ownerReference| ClaimCR

    AppCR -->|KRO Controller erzeugt| SA
    AppCR -->|KRO Controller erzeugt| PVC
    AppCR -->|KRO Controller erzeugt| Svc
    AppCR -->|KRO Controller erzeugt| Ing
    AppCR -->|KRO Controller erzeugt| Dep

    ClaimCR -->|capability-operator erzeugt| Sec
    Sec -.->|secretKeyRef in env| Dep
```

| Ebene | Ressource & API-Gruppe | Speicherort | Verantwortliche Komponente |
| :--- | :--- | :--- | :--- |
| **1. Vorlage** | `AppTemplate` (`skip.io/v1alpha1`) | Lokales Verzeichnis (`templates/`) oder GitHub-Repository | Template-Autor; eingelesen durch `skip-api` |
| **2a. Workload-Instanz** | `Application` (`kro.run/v1alpha1`) | Mandanten-Namespace (`user-*` / `team-*`) | Erstellt durch `skip-api`; überwacht durch KRO |
| **2b. Dienstanforderung** | `CapabilityClaim` (`platform.skip.io/v1alpha1`) | Mandanten-Namespace (`user-*` / `team-*`) | Erstellt durch `skip-api`; verarbeitet durch `capability-operator` |
| **3. Laufzeitressourcen** | `Deployment`, `Service`, `Ingress`, `PVC`, `ServiceAccount`, `Secret` | Mandanten-Namespace (`user-*` / `team-*`) | Erstellt durch KRO bzw. `capability-operator` |

---

## Funktionsweise von KRO (Kube Resource Orchestrator)

**KRO** ist ein Kubernetes-Controller, der es ermöglicht, eigene zusammengesetzte Ressourcen über eine `ResourceGraphDefinition` (RGD) zu definieren.

In der SKIP Plattform gibt es genau eine zentrale RGD: `application` (`deploy/infrastructure/templates/application-rgd.yaml`).

1. **CRD-Generierung**: Sobald die `ResourceGraphDefinition` mit dem Namen `application` im Cluster installiert wird, generiert und registriert KRO automatisch die Custom Resource Definition `applications.kro.run` (`apiVersion: kro.run/v1alpha1`, `kind: Application`).
2. **Abhängigkeitsgraph (DAG)**: KRO analysiert die CEL-Ausdrücke (Common Expression Language) innerhalb der RGD und ermittelt daraus automatisch die Erstellungsreihenfolge der abhängigen Ressourcen.
3. **Kontinuierliche Reconciliation**: Ändert sich eine `Application`-Ressource oder weicht eine untergeordnete Ressource vom Sollzustand ab, gleicht KRO den Zustand im Cluster selbstständig ab.
4. **Status-Rückführung**: KRO liest Laufzeitinformationen aus dem erzeugten `Deployment` (wie `availableReplicas` und `readyReplicas`) aus und schreibt sie in das `.status`-Feld der `Application`-Ressource zurück.

---

## Aufbau der generischen `Application`-RGD

Jede Komponente eines `AppTemplate` (zum Beispiel ein Web-Server, ein Worker oder eine lokale Datenbank) wird beim Deployment in eine eigene `Application`-Instanz mit dem Namen `<app>-<komponente>` übersetzt.

### Schema der `Application`-Ressource

Die `Application`-RGD definiert im Abschnitt `spec.schema` die Eingabefelder, die `skip-api` beim Rendern befüllt:

- **Gruppierungsfelder**: `app` (Name der Gesamtanwendung) und `component` (Name der Komponente innerhalb des Templates).
- **Container-Definition**: `image` (Pflichtfeld), `command` (`[]string`), `args` (`[]string`), `ports` (`[]ContainerPort`) und `env` (`[]EnvVar` inklusive `valueFrom.secretKeyRef`).
- **Ressourcenlimits**: `resources.requests` und `resources.limits` für `cpu` und `memory`.
- **Persistenter Speicher**: `storage.enabled` (`boolean`), `storage.size` (`string`) sowie die zugehörigen `volumes` und `volumeMounts`.
- **Netzwerk & Routing**: `servicePorts` (`[]ServicePort`) für den Kubernetes-Service sowie `ingress.enabled`, `ingress.host`, `ingress.className` und `ingress.portName` für den externen HTTP-Zugriff.

### Erzeugte Zielressourcen und Bedingungen

Aus einer `Application`-Instanz erzeugt KRO bis zu fünf Kubernetes-Ressourcen:

```mermaid
flowchart LR
    App["Application CR<br/>&lt;app&gt;-&lt;komponente&gt;"]

    SA["1. ServiceAccount<br/>(immer)"]
    PVC["2. PersistentVolumeClaim<br/>(includeWhen: storage.enabled)"]
    Svc["3. Service<br/>(includeWhen: size(servicePorts) > 0)"]
    Ing["4. Ingress<br/>(includeWhen: ingress.enabled)"]
    Dep["5. Deployment<br/>(referenziert ServiceAccount)"]

    App --> SA
    App --> PVC
    App --> Svc
    App --> Ing
    App --> Dep
    SA -->|serviceAccountName| Dep
    PVC -.->|claimName| Dep
    Svc -.->|backend.service| Ing
```

| Ressourcen-ID | Kubernetes Kind | Bedingung (`includeWhen`) | Beschreibung |
| :--- | :--- | :--- | :--- |
| `serviceAccount` | `ServiceAccount` | *(immer)* | Dedizierter ServiceAccount für den Pod der Komponente |
| `storage` | `PersistentVolumeClaim` | `${schema.spec.storage.enabled}` | Fordert ein `ReadWriteOnce`-Volume in der Größe `storage.size` an |
| `service` | `Service` | `${size(schema.spec.servicePorts) > 0}` | ClusterIP-Service unter dem DNS-Namen `<app>-<komponente>` |
| `ingress` | `Ingress` | `${schema.spec.ingress.enabled}` | Routet HTTP-Traffic für `ingress.host` über Traefik auf den Service |
| `deployment` | `Deployment` | *(immer)* | Startet den Anwendungs-Container (`replicas: 1`) mit allen Mounts und Umgebungsvariablen |

---

## Technische Entwurfsentscheidungen in der RGD

Beim Entwurf der `Application`-RGD (`deploy/infrastructure/templates/application-rgd.yaml`) wurden vier technische Besonderheiten von KRO und Kubernetes berücksichtigt:

### 1. Vorab gerenderte, typisierte Listen
KRO unterstützt in CEL-Ausdrücken keine dynamische Konstruktion verschachtelter Listenobjekte zur Laufzeit. Deshalb definiert die RGD eigene Datentypen (`EnvVar`, `ContainerPort`, `ServicePort`, `Volume`, `VolumeMount`). Das Backend `skip-api` erzeugt diese Listen beim Rendern bereits exakt im Kubernetes-Format und übergibt sie 1:1 an die `Application`-Ressource.

### 2. Vermeidung von Endlos-Reconciliation bei leeren Listen
Der Kubernetes API-Server verwirft leere Listenfelder (wie `command: []` oder `env: []`) beim Speichern eines `Deployment`-Manifests. Würde die RGD eine leere Liste direkt übergeben, würde KRO bei jedem Abgleich einen Unterschied zwischen Soll- und Ist-Zustand feststellen und die Ressource permanent aktualisieren (`resource update in progress`).
In der RGD werden leere Listen daher explizit durch `null` ersetzt:

```yaml
command: '${size(schema.spec.command) > 0 ? schema.spec.command : null}'
args: '${size(schema.spec.args) > 0 ? schema.spec.args : null}'
ports: '${size(schema.spec.ports) > 0 ? schema.spec.ports : null}'
env: '${size(schema.spec.env) > 0 ? schema.spec.env : null}'
```

### 3. Definition des `Service` vor dem `Deployment`
Das `Deployment` enthält in der RGD eine `readyWhen`-Bedingung:

```yaml
readyWhen:
  - ${deployment.status.?availableReplicas.orValue(0) == deployment.spec.replicas}
```

Da KRO Ressourcen entsprechend ihrer Reihenfolge und Abhängigkeiten abarbeitet, ist der `Service` vor dem `Deployment` definiert. Dadurch existiert der DNS-Eintrag (`<app>-<komponente>`) bereits im Cluster, während die Container einer Multi-Komponenten-Anwendung starten und sich gegenseitig über ihre Hostnamen verbinden.

### 4. Abgesicherte Status-Ausdrücke (`?` und `orValue(0)`)
Solange ein `Deployment` neu angelegt ist und noch kein Pod den Zustand `Ready` erreicht hat, fehlt das Feld `status.availableReplicas` im Kubernetes-Objekt. Über den optionalen CEL-Zugriffsoperator `?` in Kombination mit `.orValue(0)` liefert die Statusberechnung in dieser Startphase zuverlässig den Wert `0`, ohne einen Auswertungsfehler in KRO auszulösen:

```yaml
status:
  availableReplicas: ${deployment.status.?availableReplicas.orValue(0)}
  readyReplicas: ${deployment.status.?readyReplicas.orValue(0)}
  desiredReplicas: ${deployment.spec.replicas}
```

---

## Zusammenspiel von `Application` und `CapabilityClaim`

Benötigt ein `AppTemplate` externe Plattformdienste (definiert unter `spec.capabilities`), verbindet `skip-api` das KRO-Modell nahtlos mit dem `capability-operator`:

1. **Namenskonvention**: Für eine Anwendung `my-app` und eine Capability `llm` plant `skip-api` einen `CapabilityClaim` mit dem Namen `my-app-llm` sowie das zugehörige Ziel-Secret `my-app-llm-credentials`.
2. **Injektion über `secretKeyRef`**: In allen Komponenten, die ein `binding` auf diese Capability deklarieren, ergänzt `skip-api` automatisch Umgebungsvariablen, die auf die Schlüssel `endpoint`, `api-key` oder `collection-prefix` im Secret `my-app-llm-credentials` verweisen.
3. **Synchronisation beim Start**: KRO legt das `Deployment` sofort an. Der Kubernetes-Kubelet wartet mit dem Start des Containers automatisch so lange, bis der `capability-operator` den Claim verarbeitet und das referenzierte Secret im Namespace erstellt hat.
4. **Kaskadierendes Löschen (`ownerReferences`)**: `skip-api` trägt alle `Application`-Instanzen einer Anwendung als `ownerReferences` im `CapabilityClaim` ein. Wird die Anwendung gelöscht, entfernt die Kubernetes Garbage Collection zunächst die von KRO erzeugten Ressourcen und anschließend automatisch den `CapabilityClaim`. Der `capability-operator` widerruft daraufhin die externen Zugangsdaten und löscht das Secret.
