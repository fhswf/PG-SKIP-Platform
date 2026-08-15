# Systemarchitektur & Plattformaufbau

Die **SKIP Plattform** (Smarte Kubernetes Integrations Plattform) folgt einer modernen, zustandslosen und deklarativen Cloud-Native-Architektur. Das System orchestriert komplexe Anwendungen direkt auf Kubernetes unter Einsatz von **KRO (Kube Resource Orchestrator)**.

---

## 🏛️ Architekturüberblick

Das System gliedert sich in vier zentrale Ebenen:

1. **Präsentationsebene (Frontend)**: Moderne Benutzeroberfläche zur Katalog-Exploration, Konfiguration und Verwaltung.
2. **Steuerungsebene (Control Plane / Backend)**: REST-API zur Mandantentrennung, dynamischen Schema-Transformation und Secret-Verwaltung.
3. **Orchestrierungsebene (KRO & Kubernetes API)**: Deklarative Verwaltung von Multi-Ressourcen-Graphen über Custom Resource Definitions.
4. **Laufzeit- und Dienstepene (Workloads & Services)**: Ausgeführte Workloads (z.B. Jupyter, Marimo) sowie geteilte Infrastrukturdienste (MinIO, LiteLLM).

```mermaid
graph TB
    subgraph Client["🖥️ Präsentationsebene"]
        User["Benutzer / Data Scientist"]
        Web["skip-web<br/>(SvelteKit + Vite + Tailwind)"]
        User -->|Browser HTTP| Web
    end

    subgraph ControlPlane["⚙️ Steuerungsebene (Namespace: platform-system)"]
        API["skip-api<br/>(FastAPI Backend)"]
        Web -->|REST API Calls<br/>X-User Header| API
    end

    subgraph CoreServices["🧰 Plattform-Dienste (platform-system)"]
        MinIO["MinIO<br/>(S3 Object Storage)"]
        LiteLLM["LiteLLM<br/>(AI/LLM Gateway)"]
    end

    subgraph K8sCore["☸️ Kubernetes Control Plane & KRO"]
        K8sAPI["Kubernetes API Server"]
        KRO["KRO Controller<br/>(kro.run)"]
        CRDCat["AppTemplates Catalog<br/>(platform.skip.de)"]
        RGD["ResourceGraphDefinitions<br/>(kro.run)"]
        
        API -->|K8s Python Client| K8sAPI
        K8sAPI --> CRDCat
        K8sAPI --> RGD
        KRO -->|Watches & Reconciles| RGD
    end

    subgraph UserWorkloads["📦 Benutzer-Workloads (z.B. Namespace: team-data)"]
        subgraph AppInstance["Instanz: my-jupyter"]
            InstanceCR["CR: JupyterNotebook<br/>(kro.run/v1alpha1)"]
            TokenSecret["Secret: Auth Token<br/>(OwnerReference -> CR)"]
            Deployment["Deployment: Pods"]
            PVC["PVC: Persistent Volume"]
            Service["Service / ClusterIP"]

            InstanceCR -.->|KRO generiert| Deployment
            InstanceCR -.->|KRO generiert| PVC
            InstanceCR -.->|KRO generiert| Service
            TokenSecret -.->|Injected as Env| Deployment
        end
    end

    API -->|1. Liest Schema & Katalog| K8sAPI
    API -->|2. Erstellt CR & Secret| K8sAPI
    KRO -->|3. Erzeugt abhängige K8s Ressourcen| UserWorkloads
    Deployment -.->|Nutzt optional| MinIO
    Deployment -.->|Nutzt optional| LiteLLM
```

---

## 🧩 Die Kernkomponenten

### 1. Frontend: `skip-web`
- **Technologie**: SvelteKit 2, Svelte 5, TypeScript, TailwindCSS, Bits UI / shadcn-svelte.
- **Funktion**:
  - Übersichtlicher Katalog aller in Kubernetes registrierten `AppTemplates`.
  - Abruf des dynamischen Formular-Schemas vom Backend.
  - Dynamisches Rendern von Formulareingabefeldern (Dropdowns, Textfelder, Optionen).
  - Dashboard mit Statusüberwachung (Phasen: `Deploying`, `Running`, `Failed`).
  - Direkter Absprung zu laufenden Anwendungen oder Löschung von Instanzen.

### 2. Control Plane Backend: `skip-api`
- **Technologie**: Python 3.13, FastAPI, Kubernetes Python Client.
- **Funktion**:
  - **Zustandslos**: Das Backend speichert keine Daten in einer separaten Datenbank; die **Single Source of Truth** ist der Kubernetes API Server.
  - **Katalog-Abfrage**: Listet `AppTemplate`-Objekte clusterweit auf.
  - **Dynamische Schema-Extraktion**: Liest das OpenAPI-v3-Schema der zugehörigen KRO-CRD aus, filtert interne/versteckte Felder (wie vom Backend generierte Token-Referenzen) anhand von `formHints` und liefert das bereinigte Schema an das Frontend.
  - **Instanziierung & Validierung**: Führt Dry-Run-Validierungen durch, wendet Namespace-Prüfungen (`ALLOWED_NAMESPACES`) an und erzeugt die KRO Custom Resource.
  - **Automatisches Token-Provisioning**: Generiert kryptografisch sichere Tokens (`secrets.token_hex`), speichert sie als Kubernetes-Secrets mit `OwnerReference` (für automatisches Garbage Collection beim Löschen der App).

### 3. Orchestrator: KRO (Kube Resource Orchestrator)
- **Funktion**: KRO ist ein Kubernetes-Controller, der es ermöglicht, komplexe Multi-Ressourcen-Graphen deklarativ zu definieren.
- Aus einer einzigen `ResourceGraphDefinition` generiert KRO zur Laufzeit eine neue Kubernetes CustomResourceDefinition (CRD) und übernimmt das automatische Erzeugen, Verknüpfen und Überwachen von untergeordneten Deployments, Services, PVCs und ConfigMaps.

### 4. Plattform-Services: MinIO & LiteLLM
- **MinIO**: Bereitstellung von S3-kompatiblem Objektspeicher für Datenanalyse, Modellgewichte und persistente Dateien.
- **LiteLLM**: Zentrales KI-Gateway zur Anbindung verschiedener Large Language Models (OpenAI, Anthropic, lokale LLMs) mit einheitlicher API und Key-Verwaltung.

---

## 🔄 Daten- und Interaktionsfluss

Ein typischer Ablauf vom Auswählen eines Templates bis zur laufenden App:

```mermaid
sequenceDiagram
    autonumber
    actor User as Benutzer
    participant Web as skip-web (UI)
    participant API as skip-api (Backend)
    participant K8s as Kubernetes API Server
    participant KRO as KRO Controller

    User->>Web: Öffnet Template-Katalog
    Web->>API: GET /api/templates
    API->>K8s: List cluster AppTemplates (platform.skip.de)
    K8s-->>API: AppTemplate Liste
    API-->>Web: Bereinigte Metadaten (Name, Category, Maturity, ...)
    
    User->>Web: Wählt Template (z.B. "jupyternotebook")
    Web->>API: GET /api/templates/jupyternotebook/schema
    API->>K8s: Get CRD schema (kro.run/v1alpha1 JupyterNotebook)
    K8s-->>API: OpenAPI v3 Schema
    API->>API: Filtert 'hidden' Felder via formHints
    API-->>Web: Formular-Schema + Hints
    
    User->>Web: Füllt Formular aus & klickt "Deploy"
    Web->>API: POST /api/apps {template, name, namespace, values}
    API->>API: Validiert Namespace & Name-Regex
    API->>API: Generiert Token-Secret & bindet SecretRef ein
    API->>K8s: Erzeugt JupyterNotebook CR (kro.run)
    API->>K8s: Erzeugt Auth Token Secret mit OwnerReference
    API-->>Web: 201 Created
    
    KRO->>K8s: Erkennt neue JupyterNotebook CR
    KRO->>K8s: Erzeugt PVC & Deployment
    K8s->>K8s: Pod startet, lädt Token aus Secret
    
    loop Status Polling
        Web->>API: GET /api/apps
        API->>K8s: List User CRs & summarize Status
        API-->>Web: Status (Phase: Deploying -> Running)
    end
```

---

## 🛡️ Mandantenfähigkeit & Sicherheit

1. **Namensraum-Isolierung**: Benutzer können Anwendungen nur in dafür freigegebenen Namespaces (z.B. `team-data`) deployen.
2. **Owner-Labels**: Jede erstellte Ressource wird mit `platform.skip.de/owner=<user>` gelabelt. Benutzer sehen und verwalten ausschließlich ihre eigenen Instanzen.
3. **OwnerReferences**: Zugehörige Secrets werden mit einer Kubernetes-`ownerReference` auf die Haupt-CR versehen. Wird die App gelöscht, räumt Kubernetes automatisch alle abhängigen Secrets und Ressourcen auf.
