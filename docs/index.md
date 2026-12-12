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
