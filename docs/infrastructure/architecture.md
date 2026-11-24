# Infrastrukturarchitektur & Zusammenspiel

## Drei-Repository-Architektur

Die SKIP Plattform ist in drei klar abgegrenzte Repositories aufgeteilt. Die gesamte Dokumentation aller drei Bereiche wird zentral im MkDocs von `PG-SKIP-Platform` gepflegt.

```mermaid
graph LR
    Infra["PG-SKIP-Infrastructure<br/>(Cluster, Ansible, ArgoCD,<br/>Ingress, Shared Services)"]
    Platform["PG-SKIP-Platform<br/>(skip-api, skip-web,<br/>capability-operator, CRDs)"]
    Apps["PG-SKIP-Applications<br/>(App-Quellcode, Images,<br/>AppTemplates)"]

    Platform -- "Helm-Charts / Images<br/>(GitOps-Rollout)" --> Infra
    Apps -- "Container-Images &<br/>Template-Quellen" --> Platform
    Infra -- "Stellt Cluster &<br/>Shared Services bereit" --> Platform
```

| Repository | URL | Verantwortungsbereich |
| :--- | :--- | :--- |
| **PG-SKIP-Infrastructure** | [github.com/fhswf/PG-SKIP-Infrastructure](https://github.com/fhswf/PG-SKIP-Infrastructure) | Betriebsumgebung: Server-Provisionierung, Kubernetes-Cluster, GitOps (ArgoCD), Ingress/DNS/TLS, Secret Management, Shared Services |
| **PG-SKIP-Platform** | [github.com/fhswf/PG-SKIP-Platform](https://github.com/fhswf/PG-SKIP-Platform) | Plattform-Software: `skip-api`, `skip-web`, `capability-operator`, `skip-capability-sdk`, Capability-Plugins, anwendungseigene CRDs/RGDs, lokale Dev-Umgebung, zentrale Dokumentation |
| **PG-SKIP-Applications** | [github.com/fhswf/PG-SKIP-Applications](https://github.com/fhswf/PG-SKIP-Applications) | Fachliche Anwendungen: Quellcode, Dockerfiles, Container-Images (z. B. `ghcr.io/fhswf/pg-skip-applications/*`) sowie zugehörige `AppTemplate`-Definitionen |

> Grundregel: `PG-SKIP-Platform` verantwortet die Plattformlogik und Verträge (*was* die Plattform benötigt), `PG-SKIP-Infrastructure` verantwortet den Betrieb (*wo und wie* Cluster und Basisdienste laufen) und `PG-SKIP-Applications` liefert die darauf laufenden fachlichen Anwendungen.

---

## Zuständigkeiten im Detail

### 1. `PG-SKIP-Infrastructure`
- Ansible-Playbooks, Rollen, Inventories und Host-Konfiguration
- Bereitstellung und Konfiguration der Kubernetes-Cluster (`k3s`)
- Produktive und Staging-spezifische Namespaces, Quotas und Policies
- Ingress-Controller, DNS, TLS und `cert-manager`
- StorageClasses, Persistenz, Monitoring, Logging, Alerting und Backups
- Gemeinsam genutzte Basisdienste: Authentik, MinIO/Silo, LiteLLM, Qdrant, PostgreSQL, Harbor
- Secret Management (Sealed Secrets / `ExternalSecret`)
- GitOps-Konfiguration via ArgoCD (`deploy/argocd/`)
- Installation und Versionsfestlegung von KRO und Drittkomponenten

### 2. `PG-SKIP-Platform`
- Quellcode und Container-Builds von `skip-api`, `skip-web` und `capability-operator`
- Capability-SDK (`packages/skip-capability-sdk/`) und Capability-Plugins (`plugins/capabilities/`)
- Fachliche RBAC-Verträge (`Role`, `ClusterRole`)
- Plattformeigene CRDs und KRO-Definitionen (`Application`-RGD, `CapabilityClaim`-CRD)
- Umgebungsneutrale Kubernetes-Manifeste / Helm-Charts sowie lokale Entwicklungs-Fixtures (`k3d`, `Tilt`/`Skaffold`)
- Zentrale MkDocs-Dokumentation aller drei Repositories

### 3. `PG-SKIP-Applications`
- Anwendungsquellcode und Dockerfiles fachlicher Apps (z. B. *Angebotsprozess*, *Serviceanfrage*, *Vision Quality Workbench*)
- CI-Pipelines zum Bauen und Veröffentlichen versionierter Container-Images
- `AppTemplate`-Definitionen (`template.yaml`, `README.md`, `logo.svg`), die über [Template-Quellen](../capabilities-templates-apps/templates/sources.md) in die Plattform eingebunden werden

---

## Aufteilung mehrdeutiger Ressourcen

### RBAC
Fachlich benötigte Kubernetes-Berechtigungen (`Role`, `ClusterRole`) werden nahe am Anwendungscode in `PG-SKIP-Platform` definiert. Ziel-Namespaces, produktive ServiceAccount-Identitäten und Tenant-Bindings konfiguriert `PG-SKIP-Infrastructure`.

### CRDs und ResourceGraphDefinitions
- Plattform-definierte Verträge (`Application`-RGD, `CapabilityClaim`-CRD) gehören zu `PG-SKIP-Platform`.
- Drittanbieter-CRDs (z. B. KRO, Sealed Secrets, cert-manager) werden über `PG-SKIP-Infrastructure` installiert und versioniert.

### Ingress & Lokale Dev-Fixtures
Lokale `localhost`-Ingress-Manifeste sowie leichtgewichtige Dev-Fixtures (Authentik, LiteLLM, Silo) verbleiben für die eigenständige lokale Entwicklung in `PG-SKIP-Platform`. Produktive Domains, TLS-Zertifikate und produktive Shared-Service-Instanzen liegen ausschließlich in `PG-SKIP-Infrastructure`.

---

## Release- und Deployment-Ablauf über die Repositories

1. **Anwendungen (`PG-SKIP-Applications`)**: CI testet und baut versionierte App-Images und stellt aktualisierte Templates bereit.
2. **Plattform (`PG-SKIP-Platform`)**: CI testet Code, Plugins und Templates, baut unveränderlich versionierte Images (`skip-api`, `skip-web`, `capability-operator`) und veröffentlicht ein versioniertes Deployment-Artefakt (Helm-Chart).
3. **Infrastruktur (`PG-SKIP-Infrastructure`)**: Referenziert die versionierten Chart- und Image-Tags in den Umgebungs-Overlays und rollt Änderungen deklarativ über **ArgoCD** in die Zielcluster aus.
