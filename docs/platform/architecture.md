# Systemarchitektur & Komponenten

Die SKIP Plattform stellt eine Self-Service-Umgebung für datengetriebene und KI-gestützte Anwendungen auf Kubernetes bereit. Die Architektur trennt strikt zwischen der Benutzerschnittstelle, der zentralen Steuerlogik (Control Plane) und der Ausführungsschicht im Kubernetes-Cluster.

Endnutzer interagieren ausschließlich über das Web-Frontend (`skip-web`) oder die REST-API (`skip-api`). Sie benötigen keinen direkten Zugriff auf die Kubernetes-API und müssen keine Kubernetes-Manifeste verwalten.

---

## Architekturprinzipien

- **Entkoppelte Control Plane**: Alle Zugriffe auf den Kubernetes-Cluster laufen kontrolliert über das Backend `skip-api`. Nur der ServiceAccount des Backends besitzt die Berechtigung, Anwendungsinstanzen und Dienst-Anforderungen im Cluster anzulegen.
- **Deklarative Orchestrierung**: Anstatt einzelne Kubernetes-Ressourcen (`Deployment`, `Service`, `Ingress`, `PersistentVolumeClaim`) prozedural aus dem Backend heraus zu verwalten, erzeugt `skip-api` deklarative Custom Resources. Der **Kube Resource Orchestrator (KRO)** setzt diese im Cluster in native Kubernetes-Ressourcen um.
- **Asynchrone Dienst-Anbindung**: Externe Plattformdienste wie das LLM-Gateway (LiteLLM) oder die Vektordatenbank (Qdrant) werden über `CapabilityClaim`-Ressourcen angefordert. Der **Capability-Operator** provisioniert die benötigten Zugangsdaten asynchron und legt sie als Kubernetes-Secret im Ziel-Namespace ab.
- **Zentrale Identitäts- und Gruppenverwaltung**: Authentifizierung, Team-Zugehörigkeiten und Anwendungsfreigaben basieren durchgängig auf OpenID Connect (OIDC) und Gruppen in **Authentik**.

---

## Schichtenmodell und Systemkontext

Die Plattform gliedert sich in vier logische Schichten:

1. **Präsentationsschicht (`skip-web`)**: Nimmt Anfragen im Browser entgegen, führt die OIDC-Anmeldung durch und kommuniziert serverseitig mit dem Backend.
2. **Steuerschicht (`skip-api`)**: Prüft Identitäten und Berechtigungen, liest Anwendungsvorlagen (`AppTemplate`), verwaltet den S3-Dateispeicher sowie Teams und übersetzt Bereitstellungsanfragen in Custom Resources.
3. **Orchestrierungsschicht (KRO & `capability-operator`)**: Überwacht die Custom Resources im Cluster und erzeugt daraus Pods, Netzwerkrouten, Speicher-Volumes sowie Zugangsdaten für externe Dienste.
4. **Basisdienste & Workloads**: Umfasst die zentralen Plattformdienste (Authentik, LiteLLM, Qdrant, S3-Objektspeicher, PostgreSQL) sowie die isolierten Anwendungsinstanzen der Benutzer.

```mermaid
flowchart TB
    User["Benutzer (Browser)"]

    subgraph ControlPlane["Plattform Control Plane (Namespace: platform-system)"]
        Web["skip-web (SvelteKit Frontend)"]
        API["skip-api (FastAPI Backend)"]
        CapOp["capability-operator (Kopf Operator)"]
    end

    subgraph Orchestration["Cluster-Orchestrierung"]
        K8sAPI["Kubernetes API-Server"]
        KRO["KRO Controller (Application RGD)"]
    end

    subgraph SharedServices["Zentrale Plattformdienste"]
        Auth["Authentik (OIDC & Gruppen)"]
        LiteLLM["LiteLLM (LLM-Gateway)"]
        Qdrant["Qdrant (Vektordatenbank)"]
        S3["S3 / MinIO (Objektspeicher)"]
    end

    subgraph Workloads["Mandanten-Namespaces (user-* / team-*)"]
        AppCR["Application CR"]
        ClaimCR["CapabilityClaim CR"]
        Secret["Credentials Secret"]
        Pods["Anwendungs-Pods, Service, Ingress, PVC"]
    end

    User -->|HTTPS| Web
    Web -->|OIDC Flow| Auth
    Web -->|REST + Bearer JWT| API
    API -->|JWKS & REST API| Auth
    API -->|S3 API & Presigned URLs| S3
    API -->|Erstellt Application & Claim| K8sAPI

    K8sAPI -->|Watch| KRO
    K8sAPI -->|Watch| CapOp

    KRO -->|Reconcile| AppCR
    AppCR -->|Erzeugt| Pods

    CapOp -->|Reconcile| ClaimCR
    CapOp -->|Provisioniert Key / Token| LiteLLM
    CapOp -->|Provisioniert Collection / Token| Qdrant
    CapOp -->|Schreibt Zugangsdaten| Secret
    Secret -.->|Umgebungsvariablen| Pods
```

---

## Komponentenübersicht

| Komponente | Technologie | Namespace | Hauptaufgabe |
| :--- | :--- | :--- | :--- |
| **`skip-web`** | SvelteKit 2, Svelte 5, Node.js | `platform-system` | Web-Oberfläche für Template-Katalog, Bereitstellungsformulare, Instanzübersicht, Dateispeicher und Teams |
| **`skip-api`** | Python 3.13, FastAPI | `platform-system` | Zentrale REST-API, Template-Rendering, Berechtigungsprüfung, S3-Dateiverwaltung und Team-Management |
| **`capability-operator`** | Python 3.13, Kopf | `platform-system` | Kubernetes-Operator zur Provisionierung und Bereinigung externer Dienste über Capability-Plugins |
| **KRO Controller** | Go, Helm-Chart | `kro` | Generiert die `Application`-CRD aus der `ResourceGraphDefinition` und verwaltet die abgeleiteten Workload-Ressourcen |
| **Authentik** | Authentik (OIDC / REST v3) | `authentik` / `infrastructure` | Identity Provider für Single Sign-On, Ausstellung von JWTs und Verwaltung von Team- sowie App-Gruppen |
| **LiteLLM** | LiteLLM Proxy | `litellm` / `infrastructure` | Zentrales Gateway zu Sprachmodellen; stellt isolierte virtuelle API-Keys pro Anwendung bereit |
| **Qdrant** | Qdrant | `qdrant` / `infrastructure` | Vektordatenbank für Embeddings und Retrieval-Augmented-Generation-Anwendungen (RAG) |
| **S3-Speicher (MinIO / Silo)** | S3-kompatibler Dienst | `minio` / `infrastructure` | Zentraler Objektspeicher für persönliche Benutzerdateien (`home/<username>/`) und Dateifreigaben (`_shares/`) |

---

## Mandantenfähigkeit und Sicherheitsmodell

Die Plattform setzt ein mehrstufiges Isolations- und Berechtigungsmodell um, damit mehrere Benutzer und Teams denselben Cluster sicher gemeinsam nutzen können.

### 1. Namespace-Isolation

Anwendungen werden niemals in System-Namespaces bereitgestellt, sondern ausschließlich in dedizierten Mandanten-Namespaces:

- **Persönlicher Namespace (`user-<username>`)**: Jeder authentifizierte Benutzer erhält automatisch das Recht, in seinen eigenen Namespace zu deployen. Existiert dieser Namespace beim ersten Deployment noch nicht, legt `skip-api` ihn automatisch mit den Labels `platform.skip.de/managed-by: skip-platform` und `platform.skip.de/owner: <username>` an.
- **Team-Namespaces (`team-<name>`)**: Gruppen und Projektteams arbeiten in gemeinsamen Namespaces. Ein Benutzer darf in einen Team-Namespace deployen, sofern er Mitglied der gleichnamigen Authentik-Gruppe ist und der Namespace für die Plattform freigeschaltet wurde.
- **Administratoren (`skip-admins`)**: Mitglieder der Gruppe `skip-admins` haben Lese- und Schreibzugriff auf alle verwalteten Anwendungen, Namespaces, Teams und Template-Quellen.

### 2. Besitzrechte und Anwendungsfreigaben (App-Sharing)

Jede bereitgestellte Anwendung besitzt definierte Zugriffsregeln, die von `skip-api` bei jedem Aufruf geprüft werden:

```mermaid
flowchart LR
    Req["API-Anfrage auf App"] --> CheckAdmin{"In Gruppe skip-admins?"}
    CheckAdmin -->|Ja| FullAccess["Vollzugriff (Owner-Rechte)"]
    CheckAdmin -->|Nein| CheckOwner{"Label platform.skip.de/owner == Benutzer?"}
    CheckOwner -->|Ja| FullAccess
    CheckOwner -->|Nein| CheckGroup{"Mitglied in Gruppe app-<namespace>-<name>?"}
    CheckGroup -->|Ja| ReadAccess["Lesezugriff (Status & App-URL)"]
    CheckGroup -->|Nein| Denied["Zugriff verweigert (HTTP 403)"]
```

- **Ersteller (Owner)**: Wird im Label `platform.skip.de/owner` der `Application`-Ressourcen hinterlegt. Nur der Owner (oder ein Administrator) darf die Anwendung löschen oder weitere Benutzer zur Anwendung einladen.
- **Freigabe-Mitglieder**: Beim Deployment legt `skip-api` in Authentik die Gruppe `app-<namespace>-<name>` an. Fügt der Owner weitere Benutzer hinzu, erhalten diese Lesezugriff auf den Bereitstellungsstatus und die Zugriffs-URL der Anwendung.

### 3. Ressourcenkontingente (Entitlements)

Vor jeder Bereitstellung prüft `skip-api` über den `EntitlementProvider`, ob die Anfrage innerhalb der erlaubten Grenzen des Benutzers liegt:

- Maximale Anzahl eigener Anwendungen pro Benutzer (Standard: `10`, konfigurierbar über `MAX_APPS_PER_USER`)
- Maximales CPU-Limit pro Anwendung über alle Komponenten hinweg (Standard: `8` Kerne, `MAX_CPU_PER_APP`)
- Maximales Arbeitsspeicher-Limit pro Anwendung (Standard: `32Gi`, `MAX_MEMORY_PER_APP`)
- Erlaubte Capability-Klassen (optional einschränkbar über `ALLOWED_CAPABILITY_CLASSES`)

Mitglieder der Gruppe `skip-admins` unterliegen keinen Kontingentbeschränkungen.

---

## Zusammenspiel in den vier Kernprozessen

### 1. Bereitstellung einer Anwendung
1. `skip-web` ruft die verfügbaren Vorlagen (`GET /api/templates`) und das Formularschema (`GET /api/templates/{name}/schema`) von `skip-api` ab.
2. Nach dem Absenden der Parameter validiert `skip-api` die Eingaben, ersetzt Platzhalter im Template und führt einen Kubernetes Dry-Run für alle Komponenten durch.
3. `skip-api` erzeugt pro Komponente eine `Application`-Ressource sowie für angeforderte Zusatzdienste je einen `CapabilityClaim`.
4. KRO erstellt die zugehörigen Kubernetes-Workloads (`Deployment`, `Service`, `Ingress`, `PVC`), während der `capability-operator` die Verbindungsdaten in Secrets bereitstellt.

### 2. Anbindung externer Plattformdienste (Capabilities)
1. Jeder `CapabilityClaim` enthält eine `ownerReference` auf alle `Application`-Instanzen der zugehörigen Anwendung.
2. Der `capability-operator` erkennt den neuen Claim und ruft das passende Plugin (`llm-access` oder `vector-db`) auf.
3. Das Plugin erzeugt isolierte Zugangsdaten im Zielsystem (beispielsweise einen virtuellen API-Key in LiteLLM oder ein eingeschränktes JWT-Token samt Collection in Qdrant) und speichert diese im Secret `<claim-name>-credentials`.
4. Die Anwendungs-Pods beziehen den Endpunkt und den Schlüssel automatisch über `secretKeyRef`-Umgebungsvariablen.

### 3. Dateispeicher und Freigaben (S3 Storage)
1. Alle Benutzerdaten liegen in einem zentralen S3-Bucket (Standard: `skip-storage`).
2. `skip-api` isoliert jeden Benutzer auf das Präfix `home/<username>/`.
3. Gibt ein Benutzer einen Pfad für andere Benutzer oder Gruppen frei, speichert `skip-api` einen Freigabeeintrag als JSON-Dokument unter `_shares/<share_id>.json`.
4. Für große Dateiübertragungen oder direkte Downloads erzeugt `skip-api` nach erfolgter Berechtigungsprüfung zeitlich begrenzte AWS-SigV4-Presigned-URLs, sodass der Datentransfer direkt mit dem S3-Endpunkt erfolgen kann.

### 4. Self-Service Teams
1. Benutzer können eigenständig Teams anlegen (`POST /api/teams`).
2. `skip-api` bildet jedes Team als Authentik-Gruppe mit dem Präfix `team-` und den Gruppenattributen `managed_by: skip-platform`, `type: team` sowie `owner: <username>` ab.
3. Team-Gruppen können anschließend sowohl für gemeinsame Dateifreigaben im S3-Speicher als auch für die Berechtigung auf gemeinsame Team-Namespaces genutzt werden.

---

## Weiterführende Kapitel

- [Template-Konzept & KRO-Modell](template-concept.md): Aufbau der Abstraktionsebenen und Details zur generischen `Application`-ResourceGraphDefinition.
- [Capability-Operator](capability-operator.md): Funktionsweise des Operators, des SDKs und der Plugin-Architektur.
- [Deploy-Ablauf](deployment-flow.md): Schrittweise Darstellung des Bereitstellungs- und Löschprozesses.
- [Backend (`skip-api`)](backend.md): Modulaufbau, Authentifizierung, Template-Loader und Service-Schichten.
- [Frontend (`skip-web`)](frontend.md): Architektur der SvelteKit-Anwendung, SSR-Datenfluss und OIDC-Session-Handling.
- [REST-API Referenz](api-reference.md): Vollständige Dokumentation aller HTTP-Endpunkte und Datenstrukturen.
