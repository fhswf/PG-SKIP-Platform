# SKIP Plattform Dokumentation

Dokumentation der **SKIP Plattform** der FH Südwestfalen.

SKIP ist eine Kubernetes-basierte Plattform zur deklarativen Bereitstellung, Konfiguration und Verwaltung von Anwendungs-Templates (wie Jupyter Notebooks, Marimo Notebooks, Open WebUI und fachspezifische KI-Anwendungen) sowie zugehörigen Plattformdiensten.

Dieses Portal bildet die zentrale Gesamtdokumentation aller drei Projekt-Repositories der SKIP Plattform ab:

| Repository | Zuständigkeit | Dokumentationsbereich |
| :--- | :--- | :--- |
| [PG-SKIP-Infrastructure](https://github.com/fhswf/PG-SKIP-Infrastructure) | Cluster-Betrieb, Ansible, ArgoCD, Netzwerk, Shared Services | [Architektur, Komponenten und Deployment](infrastructure/architecture.md) |
| [PG-SKIP-Platform](https://github.com/fhswf/PG-SKIP-Platform) | Control Plane (`skip-api`), Web-UI (`skip-web`), `capability-operator`, KRO-CRDs, zentrale MkDocs-Doku | [Plattformarchitektur](platform/architecture.md) |
| [PG-SKIP-Applications](https://github.com/fhswf/PG-SKIP-Applications) | Anwendungsquellcode, Container-Images, fachliche Templates | [Capabilities, Templates und Apps](capabilities-templates-apps/apps/index.md) |

---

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

Grundregel: `PG-SKIP-Platform` verantwortet die Plattformlogik und Verträge (*was* die Plattform benötigt), `PG-SKIP-Infrastructure` verantwortet den Betrieb (*wo und wie* Cluster und Basisdienste laufen) und `PG-SKIP-Applications` liefert die darauf laufenden fachlichen Anwendungen.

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

---

## Funktionsumfang

- **Deklarative Templates**: Anwendungen werden als `AppTemplate` definiert und über den **KRO (Kube Resource Orchestrator)** in Kubernetes-Ressourcen (`Application` CRs) überführt.
- **Web-Oberfläche (`skip-web`)**: Zentrales Portal für Template-Katalog, Deployment-Verwaltung, S3-Dateimanager und Team-Administration.
- **Dynamische Formulargenerierung**: Eingabeformulare für das Deployment werden zur Laufzeit aus den Parametern und OpenAPI-Schemas der Templates erzeugt.
- **Automatisiertes Provisioning**: Auth-Tokens, persistente Volumes, Secrets und Ingress-Routen werden durch das Backend (`skip-api`) und KRO verwaltet.
- **Capability-Operator**: Templates fordern Plattformdienste (z. B. LLM-Gateway oder Vektordatenbank) deklarativ über `CapabilityClaim`-Ressourcen an. Der `capability-operator` provisioniert die Zugangsdaten über Plugins.
- **Shared Services**: Integration von Authentik (Identity & SSO), MinIO/Silo (S3-Objektspeicher), LiteLLM (LLM-Gateway) und Qdrant (Vektordatenbank) aus dem Infrastruktur-Repository (siehe [Infrastrukturarchitektur](infrastructure/architecture.md)).

---

## Schnellstart: Neuen Server einrichten

Hier findest du die Befehle zur Einrichtung eines neuen Servers mit kurzen Erläuterungen. Eine ausführliche Beschreibung der Voraussetzungen, Konfiguration und einzelnen Schritte bietet die [Deployment-Anleitung](user-manual/deployment.md).

### Repository vorbereiten

```bash
git clone https://github.com/fhswf/PG-SKIP-Platform.git
cd PG-SKIP-Platform
cp ansible/inventory.example.ini ansible/inventory.ini
```

Trage in `ansible/inventory.ini` die IP-Adresse oder den Hostnamen
des Zielservers bei `ansible_host` und den SSH-Benutzernamen bei
`ansible_user` ein. Die Gruppe `[server]` bleibt unverändert.

### Installation starten

```bash
ansible-playbook -i ansible/inventory.ini ansible/site.yml
```

Falls sudo ein Passwort benötigt, ergänze `--ask-become-pass`.

### Erstzugriff einrichten

```bash
export KUBECONFIG="$PWD/kubeconfig"
kubectl get nodes

# Initiales Argo-CD-Passwort für den Benutzer admin auslesen
kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' | base64 -d
echo
```

### Oberflächen öffnen

Nach der Bereitstellung sind die Dienste unter den konfigurierten
Adressen erreichbar. Bei Verwendung von `<Server-IP>.nip.io`:

| Dienst | Adresse |
| :--- | :--- |
| SKIP-Plattform | `http://skip.<Server-IP>.nip.io` |
| Argo CD | `http://argocd.<Server-IP>.nip.io` |
| Authentik | `http://auth.<Server-IP>.nip.io` |
| LiteLLM | `http://litellm.<Server-IP>.nip.io/ui` |

---

## Schnellstart: Lokale Entwicklungsumgebung

```bash
# 1. Lokalen k3d-Cluster erstellen, KRO installieren, Images bauen und Dev-Loop starten
make init-local

# 2. Wiedereinstieg bei bestehendem Cluster
make dev
```

Erreichbare Endpunkte über den Traefik-Ingress (Port 8080):

- **Web-Oberfläche**: [http://localhost:8080](http://localhost:8080)
- **Platform API**: [http://api.localhost:8080](http://api.localhost:8080) (OpenAPI / Swagger UI: [http://api.localhost:8080/docs](http://api.localhost:8080/docs))
- **Authentik (lokale Dev-Fixture)**: [http://auth.localhost:8080](http://auth.localhost:8080)

Detaillierte Anleitung: [Deployment der Plattform](user-manual/deployment.md).

---

## Gliederung der Dokumentation

```mermaid
graph TD
    A[SKIP Dokumentation] --> B[Übersicht]
    A --> C[User Manual]
    A --> D[Architektur, Komponenten und Deployment]
    A --> E[Plattformarchitektur]
    A --> F[Capabilities, Templates und Apps]

    C --> C1[Start der Plattform]
    C --> C2[Oberfläche und Bedienung]
    C --> C3[Benutzerkonfiguration]

    D --> D1[Infrastruktur & Repository-Grenze]
    D --> D2[Softwaretools & Toolchain]
    D --> D3[Server-Installation & ArgoCD]
    D --> D4[Lokales Deployment & Ingress]

    E --> E1[Systemarchitektur & Diagramme]
    E --> E2[KRO & CRD-Modell]
    E --> E3[Backend & Frontend]
    E --> E4[REST-API Referenz]

    F --> F1[Capability-Operator & SDK]
    F --> F2[Integration von Plattformservices]
    F --> F3[Template-Modell & Erstellung]
    F --> F4[Bestehende Apps & Templates]
```

### Bereiche im Überblick

1. **Übersicht**: Projektbeschreibung, Systemüberblick und Einstiegspunkte.
2. **User Manual**: Inbetriebnahme aus Anwendersicht, Bedienung der Web-Oberfläche (`skip-web`) sowie Benutzer- und Rollenkonfiguration in Authentik.
3. **Architektur, Komponenten und Deployment**: Eingesetzte Softwaretools (ArgoCD, Authentik, k3d/k3s, Skaffold, Helm, Kustomize), Server-Installation, lokaler Deployment-Ablauf, Ingress-Routing und Befehlsreferenz.
4. **Plattformarchitektur**: Systemaufbau, Architekturdiagramme, Abstraktionsebenen (KRO & CRDs), Deploy-Ablauf, Backend (`skip-api`), Frontend (`skip-web`) und REST-API.
5. **Capabilities, Templates und Apps**: Capability-Operator, Anbindung der Plattformservices (MinIO/Silo, LiteLLM, Qdrant), Erstellung und Konfiguration von Templates sowie Dokumentation der bestehenden Anwendungen.
