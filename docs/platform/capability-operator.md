# Capability-Operator (Architektur & Funktionsweise)

Der **Capability-Operator** (`apps/capability-operator/`) ist ein in Python entwickelter Kubernetes-Operator auf Basis des Frameworks [Kopf](https://kopf.readthedocs.io). Er bildet die Brücke zwischen bereitgestellten Anwendungen im Cluster und externen Plattformdiensten wie dem LLM-Gateway (LiteLLM) oder der Vektordatenbank (Qdrant).

*(Hinweis: Eine Anleitung zur Nutzung vorhandener Capabilities in Templates sowie zur Entwicklung eigener Plugins befindet sich im Kapitel [Capabilities](../capabilities-templates-apps/capabilities/index.md).)*

---

## Motivation und Entwurfsziele

Anwendungen auf der SKIP Plattform benötigen häufig Zugriff auf zentrale Infrastrukturdienste. Dabei gelten folgende Anforderungen:

- **Mandantentrennung**: Jede Anwendungsinstanz soll eigene, isolierte Zugangsdaten (beispielsweise einen eigenen virtuellen API-Key oder einen abgetrennten Namensraum in der Vektordatenbank) erhalten.
- **Entkopplung vom Backend**: Das Plattform-Backend (`skip-api`) soll keine dienstspezifischen API-Aufrufe gegen LiteLLM oder Qdrant im synchronen HTTP-Request-Pfad ausführen müssen.
- **Fehlertoleranz**: Ist ein externer Dienst beim Deployment kurzzeitig nicht erreichbar, soll die Provisionierung automatisch im Hintergrund wiederholt werden, sobald der Dienst wieder verfügbar ist.
- **Vollständige Bereinigung**: Wird eine Anwendung gelöscht, müssen alle für sie ausgestellten API-Keys und Tokens im Zielsystem zuverlässig widerrufen werden.

Der Capability-Operator setzt diese Anforderungen über die Custom Resource `CapabilityClaim` (`platform.skip.io/v1alpha1`) und eine erweiterbare Plugin-Architektur um.

---

## Modul- und Paketarchitektur

Die Implementierung ist im Repository in drei klar getrennte Schichten unterteilt:

```mermaid
flowchart TB
    subgraph OperatorCore["1. Kern-Operator (apps/capability-operator)"]
        Main["main.py<br/>(Kopf-Handler & Lifecycle)"]
        Loader["plugins.py<br/>(Entry-Point Discovery)"]
        Cond["conditions.py<br/>(Status & Ready-Conditions)"]
    end

    subgraph SDK["2. Gemeinsames SDK (packages/skip-capability-sdk)"]
        Protocol["Capability Protocol<br/>initialize() / provision() / cleanup()"]
        Models["Datenmodelle & Fehlerklassen<br/>Claim, Binding, SecretRef,<br/>TransientError, InvalidClaimError"]
    end

    subgraph Plugins["3. Capability-Plugins (plugins/capabilities/*)"]
        LiteLLMPlugin["skip-capability-litellm<br/>Entry Point: llm-access"]
        QdrantPlugin["skip-capability-qdrant<br/>Entry Point: vector-db"]
    end

    Main --> Loader
    Main --> Cond
    Main --> Protocol
    Loader -->|importlib.metadata<br/>Gruppe: skip.capabilities| Plugins
    LiteLLMPlugin -.->|implementiert| Protocol
    QdrantPlugin -.->|implementiert| Protocol
    Plugins --> Models
```

### 1. Kern-Operator (`apps/capability-operator/`)
Der Kern-Operator enthält keinerlei Wissen über konkrete Dienste wie LiteLLM oder Qdrant. Seine Aufgaben beschränken sich auf:

- das Überwachen von `CapabilityClaim`-Ressourcen im gesamten Cluster über Kopf-Handler (`on.create`, `on.update`, `on.resume`, `on.delete`),
- das Entdecken und Laden installierter Plugins beim Start (`plugins.py`),
- das Übersetzen der Plugin-Rückgaben und Ausnahmen in standardisierte Kubernetes-Statusfelder (`.status.binding` und `.status.conditions`).

### 2. Capability-SDK (`packages/skip-capability-sdk/`)
Das SDK definiert den Schnittstellenvertrag zwischen dem Kern-Operator und den einzelnen Plugins:

- **`Capability` (Protocol)**: Jedes Plugin muss die drei Methoden `initialize() -> None`, `provision(claim: Claim) -> Binding` und `cleanup(claim: Claim) -> None` bereitstellen.
- **`Claim`**: Kapselt die Metadaten (`name`, `namespace`, `uid`, `api_version`, `kind`) sowie `spec.type` und `spec.properties` der Custom Resource.
- **`Binding` und `SecretRef`**: Beschreiben das Ergebnis einer erfolgreichen Provisionierung (`endpoint`, `secret_ref.name`, `secret_ref.key`), das der Operator in den Status des Claims schreibt.
- **`TransientError`**: Signalisiert einen vorübergehenden Fehler (z. B. Netzwerk-Timeout); der Operator plant automatisch einen erneuten Versuch ein.
- **`InvalidClaimError`**: Signalisiert einen dauerhaften Konfigurationsfehler im Claim (z. B. ungültige Parameter in `spec.properties`); der Operator bricht die Verarbeitung für diese Generation ohne weitere Retries ab.

### 3. Capability-Plugins (`plugins/capabilities/*`)
Jedes Plugin ist ein eigenständiges Python-Paket, das sich in seiner `pyproject.toml` unter der Entry-Point-Gruppe `skip.capabilities` registriert:

| Entry Point (`spec.type`) | Paket | Zielsystem | Aufgabe bei `provision()` |
| :--- | :--- | :--- | :--- |
| `llm-access` | `skip-capability-litellm` | LiteLLM Proxy | Erzeugt einen virtuellen API-Key (optional beschränkt auf `properties.models`) und speichert `endpoint` sowie `api-key` im Secret `<claim>-credentials`. |
| `vector-db` | `skip-capability-qdrant` | Qdrant | Erzeugt die unter `properties.collections` angeforderten Collections mit dem Präfix `<namespace>_<claim>_`, generiert ein auf diese Collections beschränktes JWT-Zugriffstoken und speichert `endpoint`, `api-key` sowie `collection-prefix` im Secret `<claim>-credentials`. |

---

## Struktur der `CapabilityClaim`-CRD

Die Custom Resource Definition (`deploy/apps/capability-operator/crds/capabilityclaims.yaml`) gehört zur API-Gruppe `platform.skip.io/v1alpha1` und ist auf Namespace-Ebene (`Namespaced`) angesiedelt.

```yaml
apiVersion: platform.skip.io/v1alpha1
kind: CapabilityClaim
metadata:
  name: my-app-llm
  namespace: user-max
spec:
  type: llm-access
  properties:
    models:
      - mistral-small-latest
status:
  binding:
    endpoint: http://litellm.infrastructure.svc.cluster.local:4000
    secretRef:
      name: my-app-llm-credentials
      key: api-key
  conditions:
    - type: Ready
      status: "True"
      reason: Provisioned
      message: llm-access capability is ready
      lastTransitionTime: "2026-11-24T12:00:00Z"
      observedGeneration: 1
```

Wichtige Eigenschaften des Schemas:

- **Unveränderlicher Typ**: Das Feld `spec.type` ist über eine Kubernetes-CEL-Validierungsregel (`self == oldSelf`) gegen nachträgliche Änderungen geschützt.
- **Flexible Properties**: Unter `spec.properties` werden dienstspezifische Parameter (wie `models` für `llm-access` oder `collections` für `vector-db`) übergeben.
- **Status-Subressource**: Der Operator aktualisiert ausschließlich die `status`-Subressource (`.status.binding` und `.status.conditions`).

---

## Lebenszyklus und Reconciliation-Ablauf

Das folgende Diagramm zeigt den vollständigen Ablauf von der Erstellung eines `CapabilityClaim` bis zur Bereinigung beim Löschen:

```mermaid
sequenceDiagram
    autonumber
    participant K8s as Kubernetes API
    participant Op as capability-operator
    participant Plugin as Capability-Plugin
    participant Ext as Externer Dienst (LiteLLM / Qdrant)

    Note over Op,Plugin: Startphase (@kopf.on.startup)
    Op->>Plugin: Lade Entry Points (skip.capabilities)
    Op->>Plugin: initialize()
    Plugin->>Ext: Konfiguration & Erreichbarkeit prüfen

    Note over K8s,Ext: Provisionierung (@kopf.on.create / update / resume)
    K8s->>Op: Event: CapabilityClaim angelegt / geändert
    Op->>Op: Prüfe ob spec.type registriert & initialisiert
    Op->>Plugin: provision(claim)
    Plugin->>Ext: Ressource / Key / Token idempotent anlegen
    Ext-->>Plugin: Zugangsdaten (Endpoint, Key)
    Plugin->>K8s: Secret <claim>-credentials im App-Namespace erstellen/aktualisieren
    Plugin-->>Op: Binding(endpoint, SecretRef)
    Op->>K8s: Patch status.binding & Condition Ready=True (Provisioned)

    Note over K8s,Ext: Bereinigung (@kopf.on.delete)
    K8s->>Op: Event: CapabilityClaim wird gelöscht (Finalizer aktiv)
    Op->>Plugin: cleanup(claim)
    Plugin->>Ext: Key / Token / Collections widerrufen
    Op->>K8s: Kopf-Finalizer entfernen -> Claim und Secret werden gelöscht
```

### Verzögerte Initialisierung (Lazy Initialization)
Beim Start des Operators (`load_capability_plugins`) wird für jedes geladene Plugin `initialize()` aufgerufen. Ist ein externer Dienst zu diesem Zeitpunkt noch nicht erreichbar (wirft `TransientError`), bricht der Operator den Start **nicht** ab. Das Plugin bleibt registriert, und `ensure_initialized()` versucht die Initialisierung automatisch erneut, sobald der nächste `CapabilityClaim` dieses Typs verarbeitet wird.

### Fehlerbehandlung und Status-Conditions
Der Operator bildet jeden Verarbeitungszustand über die Condition `Ready` im Status des Claims ab:

| `Ready`-Status | `reason` | Auslöser | Verhalten des Operators |
| :--- | :--- | :--- | :--- |
| `True` | `Provisioned` | `provision()` war erfolgreich | `.status.binding` wird gesetzt; Reconciliation abgeschlossen. |
| `False` | `UnsupportedCapability` | `spec.type` ist keinem geladenen Plugin zugeordnet | `kopf.PermanentError` (kein erneuter Versuch). |
| `False` | `InvalidClaim` | Plugin wirft `InvalidClaimError` | `kopf.PermanentError` (kein Retry, bis `spec` korrigiert wird). |
| `False` | `CapabilityUnavailable` | `initialize()` wirft `TransientError` | `kopf.TemporaryError` (automatischer Retry nach 10 Sekunden). |
| `False` | `ProvisioningFailed` | `provision()` wirft `TransientError` | `kopf.TemporaryError` (automatischer Retry nach 10 Sekunden). |

### Sicheres Aufräumen über Finalizer
Sobald Kopf einen `CapabilityClaim` verwaltet, versieht es die Ressource mit einem Kubernetes-Finalizer. Wird der Claim gelöscht (direkt oder über die Garbage Collection der übergeordneten `Application`), bleibt das Objekt so lange im Zustand `Terminating`, bis `cleanup(claim)` erfolgreich durchgelaufen ist. Schlägt die Bereinigung wegen eines temporären Verbindungsfehlers fehl (`TransientError`), behält Kopf den Finalizer bei und wiederholt `cleanup()` nach 10 Sekunden, damit keine verwaisten API-Keys im Zielsystem zurückbleiben.

---

## Konfiguration des Operators

Der Operator wird über folgende Umgebungsvariablen gesteuert:

| Umgebungsvariable | Standardwert | Beschreibung |
| :--- | :--- | :--- |
| `API_GROUP` | `platform.skip.io` | Kubernetes API-Gruppe der überwachten `CapabilityClaim`-CRD |
| `API_VERSION` | `v1alpha1` | API-Version der `CapabilityClaim`-CRD |
| `CAPABILITY_PLUGINS` | *(leer = alle)* | Optionale kommagetrennte Liste der zu aktivierenden Plugin-Namen (z. B. `llm-access,vector-db`) |
| `LITELLM_BASE_URL` | *(vom Plugin gelesen)* | Interne Basis-URL des LiteLLM-Gateways für das `llm-access`-Plugin |
| `LITELLM_MASTER_KEY` | *(vom Plugin gelesen)* | Master-Key zur Verwaltung virtueller Schlüssel in LiteLLM |
| `QDRANT_URL` | *(vom Plugin gelesen)* | Interne URL der Qdrant-Instanz für das `vector-db`-Plugin |
| `QDRANT_API_KEY` | *(vom Plugin gelesen)* | Master-API-Key zur Collection-Verwaltung und JWT-Signierung in Qdrant |
