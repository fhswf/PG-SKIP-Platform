# ArgoCD (GitOps)

ArgoCD dient als GitOps-Controller für das deklarative Deployment der Infrastruktur- und Plattformkomponenten.

---

## Einsatz in der SKIP Plattform

Die zentralen ArgoCD-Applikationsdefinitionen liegen unter `deploy/argocd/` (`core-apps.yaml` sowie `deploy/argocd/core/`):

- `argocd.yaml`: Selbstverwaltung der ArgoCD-Instanz
- `control-planes.yaml`: Deployment der Plattform-Control-Planes (`skip-api`, `skip-web`, `capability-operator`)
- `infrastructure.yaml`: Infrastruktur-Basisdienste (`deploy/infrastructure/`)
- `kro.yaml`: KRO-Controller und ResourceGraphDefinitions
- `harbor.yaml`: Container-Registry
- `sealed-secrets.yaml`: Verschlüsselte Secrets im GitOps-Workflow

---

## Konfiguration und Synchronisation

*Platzhalter: Detailbeschreibung der App-of-Apps-Struktur, Sync-Policies, Repository-Anbindung und Rollout-Verhalten wird hier ergänzt.*
