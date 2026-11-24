# Capability-Operator (Architektur & Funktionsweise)

Der **Capability-Operator** (`apps/capability-operator/`) ist ein Kubernetes-Operator auf Basis von [Kopf](https://kopf.readthedocs.io). Er entkoppelt Anwendungs-Templates von der konkreten Provisionierung externer Plattformdienste.

Die Anleitung zum Anlegen neuer Capabilities sowie die Detailbeschreibung der vorhandenen Capabilities (`llm-access`, `vector-db`) befinden sich im Kapitel [Capabilities](../capabilities-templates-apps/capabilities/index.md).

---

## Zweck und Motivation

Anwendungen benötigen häufig externe Dienste wie ein LLM-Gateway oder eine Vektordatenbank. Ohne einen Operator müssten Administratoren Zugangsdaten manuell erzeugen und als Secrets in Namespaces verteilen oder `skip-api` müsste dienstspezifische Logik direkt im Request-Pfad ausführen.

Der Capability-Operator löst dies nach dem Kubernetes-Operator-Muster:

- **Deklarative Anforderung**: Templates fordern Dienste abstrakt über `CapabilityClaim`-Ressourcen (`platform.skip.io/v1alpha1`) an.
- **Asynchrone Provisionierung**: Der Operator reagiert ereignisgesteuert auf Erstellen, Aktualisieren und Löschen von Claims, inklusive automatischer Wiederholungen bei temporären Fehlern (`TransientError`).
- **Standardisierte Übergabe**: Unabhängig vom Zielsystem schreibt der Operator Endpunkt und Zugangsdaten in ein Kubernetes-Secret (`<claim>-credentials`) im App-Namespace und aktualisiert `.status.binding` sowie die `Ready`-Condition.
- **Automatisches Aufräumen**: Durch `ownerReferences` auf die zugehörigen `Application`-Instanzen löscht Kubernetes den Claim beim Entfernen einer App; der Operator widerruft daraufhin die externen Credentials (z. B. virtuelle LiteLLM-Keys).

---

## Architektur & Plugin-Mechanismus

```mermaid
graph LR
    API["skip-api"] -->|erstellt| Claim["CapabilityClaim<br/>(platform.skip.io/v1alpha1)"]
    Claim -->|Kopf Watch| Op["capability-operator<br/>(main.py)"]
    Op -->|Entry Points:<br/>skip.capabilities| P1["Plugin: llm-access<br/>(LiteLLM)"]
    Op -->|Entry Points:<br/>skip.capabilities| P2["Plugin: vector-db<br/>(Qdrant)"]
    P1 -->|Provision & Cleanup| Ext1["LiteLLM Gateway"]
    P2 -->|Provision & Cleanup| Ext2["Qdrant"]
    Op -->|erstellt| Sec["Secret<br/>&lt;claim&gt;-credentials"]
    Sec -.->|secretKeyRef| Pod["App-Pod"]
```

### Komponentenstruktur
- **`apps/capability-operator/`**: Kern-Operator (`main.py`, Plugin-Loader `plugins.py`, Condition-Handling `conditions.py`). Enthält keine dienstspezifische Logik.
- **`packages/skip-capability-sdk/`**: Definiert die gemeinsame Schnittstelle (`Capability`-Protocol, `Claim`, `Binding`, `InvalidClaimError`, `TransientError`).
- **`plugins/capabilities/<name>/`**: Eigenständige Python-Pakete, die beim Start des Operators über die Python-Entry-Point-Gruppe `skip.capabilities` geladen werden. Der Name des Entry Points entspricht `spec.type` des Claims.

---

## Lebenszyklus eines `CapabilityClaim`

1. **Initialisierung (`initialize()`)**: Beim Start prüft jedes geladene Plugin seine Konfiguration und die Erreichbarkeit des externen Dienstes. Schlägt dies fehl, bleibt das Plugin registriert; betroffene Claims erhalten `Ready=False` (`CapabilityUnavailable`) und werden erneut versucht.
2. **Provisionierung (`provision(claim) -> Binding`)**: Idempotente Methode, die bei `create`, `update` und `resume` ausgeführt wird. Sie legt die externen Ressourcen an und liefert das `Binding` für das Secret `<claim>-credentials`.
3. **Fehlerbehandlung**:
   - `InvalidClaimError`: Dauerhafter Konfigurationsfehler im Claim (kein Retry).
   - `TransientError`: Temporärer Fehler (z. B. Netzwerk/Dienst nicht erreichbar; automatischer Retry durch Kopf).
   - Unbekannter `spec.type`: Claim erhält `Ready=False` mit Grund `UnsupportedCapability`.
4. **Bereinigung (`cleanup(claim)`)**: Beim Löschen des Claims entfernt das Plugin die zugehörigen externen Ressourcen (z. B. Widerruf des virtuellen API-Keys).

---

## Konfiguration des Operators

| Umgebungsvariable | Standard | Bedeutung |
| :--- | :--- | :--- |
| `API_GROUP` | `platform.skip.io` | API-Gruppe der `CapabilityClaim`-CRD |
| `API_VERSION` | `v1alpha1` | Version der CRD |
| `CAPABILITY_PLUGINS` | *(alle installierten)* | Optionale kommagetrennte Filterliste zu ladender Plugins |
