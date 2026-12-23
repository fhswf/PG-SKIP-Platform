# skip-controller

Kopf-Controller fuer `CapabilityClaim`-Ressourcen. Prueft `spec.capability` und
`spec.parameters` gegen die Definition, ruft den Provider auf und schreibt
`phase`, `message`, `observedGeneration` und `outputs` in den Status.

```
kopf run -m skip_controller.main --standalone --all-namespaces
```

| Datei | Inhalt |
|---|---|
| `main.py` | Einstiegspunkt fuer `kopf run` |
| `handlers.py` | Kopf-Handler (`reconcile_claim`, `delete_claim`) |
| `dependencies.py` | Registry: Definitionen und Provider mit ihren Clients |

## Umgebungsvariablen

| Variable | Bedeutung |
|---|---|
| `CAPABILITY_TYPES` | Capabilities mit Provider, kommagetrennt; leer = alle |
| `HTTP_EXPOSURE_BASE_DOMAIN` | Pflicht fuer `http-exposure`; Hosts `<app>.apps.<domain>` |
| `HTTP_EXPOSURE_INGRESS_CLASS` | Ingress-Klasse; leer = Cluster-Standard |
| `HTTP_EXPOSURE_SCHEME` | Schema der URL in `outputs.url`; Standard `https` |
| `LITELLM_BASE_URL`, `LITELLM_MASTER_KEY` | Pflicht fuer `llm-inference` |
| `LITELLM_PUBLIC_BASE_URL` | Endpoint fuer Workloads; Standard `LITELLM_BASE_URL` |
| `POSTGRESQL_CLUSTER`, `POSTGRESQL_NAMESPACE` | CloudNativePG-Cluster fuer `postgresql`; Standard `platform-postgres` in `db` |
| `API_GROUP`, `API_VERSION` | Gruppe und Version der CRD (`platform.skip.io/v1alpha1`) |

Fehlt einem Provider Konfiguration, protokolliert der Controller das beim Start
und die Capability bleibt ohne Provider.

## Status

| `phase` | Bedeutung | Retry |
|---|---|---|
| `Pending` | Provider meldet `ready=False`; `message` = dessen `reason` | alle 10 s |
| `Ready` | `outputs` gesetzt, `message` entfernt | – |
| `Failed` | `spec` ungueltig, Capability unbekannt oder ohne Provider; Ursache in `message` | erst nach Aenderung an `spec` |

Fehler im Provider wiederholt Kopf mit seinem Standard-Backoff; `phase` bleibt dabei unveraendert.

Beispiele: `examples/`.
