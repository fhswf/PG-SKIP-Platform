# skip-platform

Gemeinsame Bausteine fuer `skip-api` und `skip-controller`.

| Modul | Inhalt |
|---|---|
| `capabilities.models` | `CapabilityClaimSpec`, `ClaimContext`, `ReconcileResult`, `CapabilityDefinition` |
| `capabilities.provider` | Schnittstelle `CapabilityProvider` (`reconcile`, `delete`, async) |
| `capabilities.registry` | `CapabilityRegistry` (Definitionen, optional mit Provider) |
| `capabilities.<name>.models` | Parameter und Definition (`HTTP_EXPOSURE`, `LLM_INFERENCE`, `POSTGRESQL`) |
| `capabilities.<name>.provider` | Provider je Capability |
| `kubernetes.client` | Kubernetes-Clients und Secret-Hilfsfunktionen |
| `kubernetes.ingress` | `IngressGatewayClient` fuer `http-exposure` |
| `kubernetes.cloudnative_pg` | `CloudNativePGClient` fuer `postgresql` |

## Vertrag

- `reconcile` ist idempotent und liefert `ReconcileResult`; `outputs` landet in `.status.outputs`.
- `ready=False` heisst: noch nicht bereit, der Controller versucht es erneut; `reason` nennt den Grund.
- Ungueltige Parameter: `pydantic.ValidationError`. Jede andere Exception gilt als voruebergehend.

## Capabilities

| Name | Provider | Outputs |
|---|---|---|
| `llm-inference` | virtueller LiteLLM-Key im Secret `<claim>-credentials` | `endpoint`, `secretName`, `secretKey` |
| `http-exposure` | Ingress `exposure-<uid>` fuer `<applicationName>.apps.<domain>`, nur `access: public` | `url` |
| `postgresql` | CloudNativePG-`DatabaseRole` und -`Database` `c_<uid>`, Zugangsdaten im Secret `<claim>-postgresql` | `host`, `port`, `database`, `secretName` |

Konfiguration der Clients: `apps/skip-controller/README.md`.
