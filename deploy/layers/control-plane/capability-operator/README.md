# capability-operator

Stellt Apps Zugänge zu Plattformdiensten bereit, z. B. einen LiteLLM-Key. Er bearbeitet
`CapabilityClaim`-Ressourcen, die `skip-api` beim Starten einer App anlegt, und schreibt die
Zugangsdaten in ein Secret. Quellcode: `services/capability-operator`.

| | |
| --- | --- |
| Chart | [`skip-service`](../../../charts/skip-service/README.md) |
| Namespace | `control-plane` |
| Deployment | `skip-capability-operator` |
| Voraussetzungen | [External Secrets](../../infra/external-secrets/README.md), [LiteLLM](../../platform/litellm/README.md) |

## Dateien

| Datei | Inhalt |
| --- | --- |
| `application.yaml` | Argo-CD-Application |
| `values.yaml` | Konfiguration und Rechte im Cluster |
| `manifests/capabilityclaims-crd.yaml` | CRD `CapabilityClaim` |
| `manifests/litellm-secret.yaml` | Kopiert den Master-Key aus `litellm/litellm-credentials` |
| `manifests/secret-access.yaml` | Leserecht auf dieses Secret |

## Konfiguration

| Wert in `values.yaml` | Bedeutung |
| --- | --- |
| `env.LITELLM_BASE_URL` | LiteLLM-Backend, über das Keys angelegt werden |
| `env.LITELLM_PUBLIC_BASE_URL` | LiteLLM-Gateway, das die Apps verwenden |
| `env.CAPABILITY_PLUGINS` | Aktive Plugins, derzeit nur `llm-access` |

Das Plugin `vector-db` ist nicht aktiv, weil Qdrant nicht installiert ist. Zum Aktivieren:

1. Qdrant installieren.
2. `CAPABILITY_PLUGINS: llm-access,vector-db`, `QDRANT_URL` und `QDRANT_PUBLIC_URL` setzen.
   `QDRANT_API_KEY` über `extraEnv` aus einem Secret einbinden.
3. `vector-db` in `CAPABILITY_TYPES` von [skip-api](../skip-api/README.md) ergänzen.

## Prüfen

```bash
kubectl get capabilityclaims -A
kubectl -n control-plane logs deploy/skip-capability-operator
```

## Hinweise

- Es darf nur eine Instanz laufen (`replicaCount: 1`, Strategie `Recreate`).
- Angeforderte Modelle müssen in LiteLLM eingerichtet sein.
- Argo CD löscht die CRD nicht automatisch (`Prune=false,Delete=false`).
- Nach einer Änderung des Master-Keys muss das Deployment neu gestartet werden.
