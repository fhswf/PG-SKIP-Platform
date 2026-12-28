# Architektur und Zusammenspiel

Die SKIP-Plattform läuft auf einem einzelnen Server mit k3s. Alles, was im Cluster laufen soll, steht im Ordner `deploy/` des Platform-Repositories. ArgoCD gleicht den Cluster automatisch damit ab.

## Aufbau

```mermaid
flowchart TB
    git["GitHub: PG-SKIP-Platform<br/>(deploy/)"] -->|ArgoCD liest| argo
    ghcr["GitHub Container Registry"] -->|Images| cp

    subgraph server["Server mit k3s"]
        traefik["Traefik (Ingress)"]
        argo["ArgoCD"]
        subgraph cp["Namespace control-plane"]
            web["skip-web"]
            api["skip-api"]
            op["capability-operator"]
        end
        subgraph infra["Namespace skip-infra"]
            auth["Authentik"]
            llm["LiteLLM"]
            pg["PostgreSQL"]
            silo["Silo"]
            qdrant["Qdrant"]
        end
        kro["KRO (Namespace kro)"]
        apps["Apps der Benutzer"]
    end

    traefik --> web
    traefik --> auth
    traefik --> llm
    traefik --> apps
    web --> api
    web --> auth
    api --> silo
    api --> auth
    api -->|Application, CapabilityClaim| apps
    kro -->|erzeugt Ressourcen| apps
    op -->|beobachtet Claims| apps
    op --> llm
    op --> qdrant
    auth --> pg
    llm --> pg
```

## Namespaces

| Namespace | Inhalt |
|---|---|
| `argocd` | ArgoCD |
| `skip-infra` | PostgreSQL, Silo, Qdrant, Authentik, LiteLLM, SSO-Konfiguration |
| `kro` | KRO-Controller |
| `control-plane` | `skip-api`, `skip-web`, `capability-operator` |
| `kube-system` | Traefik und weitere Bestandteile von k3s |

## Ablauf beim Start einer App

1. Die Benutzerin oder der Benutzer meldet sich über Authentik bei `skip-web` an.
2. `skip-web` ruft `skip-api` auf. Dort steht der Template-Katalog bereit.
3. `skip-api` legt je Komponente des Templates eine Ressource vom Typ `Application` an und, falls das Template eine Fähigkeit verlangt, einen `CapabilityClaim`.
4. KRO erzeugt aus der `Application` die Kubernetes-Ressourcen (Deployment, Service, Ingress, Speicher).
5. Der `capability-operator` erfüllt den `CapabilityClaim` (`llm-access` über LiteLLM, `vector-db` über Qdrant) und legt die Zugangsdaten als Secret ab.

## Adressen

Die öffentlichen Adressen haben die Form `<name>.<domain>`. Domain, Schema und Port stehen in `deploy/global/env/prod.yaml`, die Hosts von Authentik und LiteLLM zusätzlich in deren `env/prod.yaml`.
