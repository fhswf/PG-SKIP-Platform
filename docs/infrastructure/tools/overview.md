# Tool-Übersicht

| Tool | Aufgabe in SKIP | Installiert durch | Offizielle Doku |
|---|---|---|---|
| [Ansible](ansible.md) | richtet Server, k3s und ArgoCD ein | manuell vom Arbeitsplatz | [docs.ansible.com](https://docs.ansible.com/) |
| [k3s](k3s.md) | Kubernetes auf einem Server | Ansible | [docs.k3s.io](https://docs.k3s.io/) |
| [Helm](helm.md) | beschreibt die Komponenten als Charts | Ansible (CLI), ArgoCD (Rendern) | [helm.sh/docs](https://helm.sh/docs/) |
| [ArgoCD](argocd.md) | gleicht den Cluster mit Git ab | Ansible | [argo-cd.readthedocs.io](https://argo-cd.readthedocs.io/) |
| [Traefik](traefik.md) | leitet HTTP-Anfragen an die Dienste | in k3s enthalten | [doc.traefik.io](https://doc.traefik.io/traefik/) |
| [Authentik](authentik.md) | Anmeldung und Benutzergruppen | ArgoCD | [docs.goauthentik.io](https://docs.goauthentik.io/) |
| [Image-Build](image-build-and-registry.md) | baut und speichert die Images | GitHub Actions | [docs.github.com](https://docs.github.com/actions) |
| [KRO](kro.md) | erzeugt Ressourcen für Apps | ArgoCD | [kro.run/docs](https://kro.run/docs/overview) |
| [LiteLLM](litellm.md) | einheitlicher Zugang zu Sprachmodellen | ArgoCD | [docs.litellm.ai](https://docs.litellm.ai/) |
| [Qdrant](qdrant.md) | Vektordatenbank | ArgoCD | [qdrant.tech/documentation](https://qdrant.tech/documentation/) |
| [PostgreSQL](postgresql.md) | Datenbank für Authentik und LiteLLM | ArgoCD | [postgresql.org/docs](https://www.postgresql.org/docs/17/) |
| [Silo](silo.md) | S3-kompatibler Objektspeicher | ArgoCD | [github.com/pgsty/silo](https://github.com/pgsty/silo) |

Das Zusammenspiel zeigt die Seite [Architektur und Zusammenspiel](../architecture.md).
