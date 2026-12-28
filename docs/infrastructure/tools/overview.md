# Tool-Übersicht

| Tool | Aufgabe in SKIP | Installiert durch |
|---|---|---|
| [Ansible](ansible.md) | richtet Server, k3s und ArgoCD ein | manuell vom Arbeitsplatz |
| [k3s](k3s.md) | Kubernetes auf einem Server | Ansible |
| [Helm](helm.md) | beschreibt die Komponenten als Charts | Ansible (CLI), ArgoCD (Rendern) |
| [ArgoCD](argocd.md) | gleicht den Cluster mit Git ab | Ansible |
| [Traefik](traefik.md) | leitet HTTP-Anfragen an die Dienste | in k3s enthalten |
| [Authentik](authentik.md) | Anmeldung und Benutzergruppen | ArgoCD |
| [Image-Build](image-build-and-registry.md) | baut und speichert die Images | GitHub Actions |
| [KRO](kro.md) | erzeugt Ressourcen für Apps | ArgoCD |
| [LiteLLM](litellm.md) | einheitlicher Zugang zu Sprachmodellen | ArgoCD |
| [Qdrant](qdrant.md) | Vektordatenbank | ArgoCD |
| [PostgreSQL](postgresql.md) | Datenbank für Authentik und LiteLLM | ArgoCD |
| [Silo](silo.md) | S3-kompatibler Objektspeicher | ArgoCD |

Das Zusammenspiel zeigt die Seite [Architektur und Zusammenspiel](../architecture.md).
