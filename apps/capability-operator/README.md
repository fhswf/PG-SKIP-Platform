# Capability-Operator

Kopf-Operator, der `CapabilityClaim`-Ressourcen bearbeitet und pro
Capability-Typ einen Provisioner aufruft. Aktuell unterstützt:

| `spec.type`  | Provisioner                                | Ergebnis                                       |
| ------------ | ------------------------------------------ | ---------------------------------------------- |
| `llm-access` | `capabilities.litellm.LiteLLMCapability`   | Virtueller LiteLLM-Key als Secret `<claim>-credentials` (Schlüssel `api-key` und `endpoint`) im Namespace |
| `identity`   | `capabilities.authentik.AuthentikCapability` | Authentik Application, OAuth2/OIDC Provider, Entitlements & Policy-Bindings, Secret `<claim>-credentials` (`issuer`, `clientId`, `clientSecret`, `redirectUri`) im Namespace |

## Aufbau

```
apps/capability-operator/
├── main.py                 Kopf-Handler: Registry, Statusschreiben, Fehler-Mapping
├── capabilities/
│   ├── __init__.py         Capability-Protocol, Claim, Binding, Fehlertypen
│   ├── litellm/            Provisioner fuer `llm-access` + LiteLLM-HTTP-Client
│   └── authentik/          Provisioner fuer `identity` + Authentik-REST-Client
├── examples/               Beispiel-Claim und Open-WebUI-Beispiel
└── tests/
```

Eine Capability implementiert `provision(claim) -> Binding` und
`cleanup(claim)`. `provision` ist idempotent und wird bei create, update und
resume gleichermaßen aufgerufen. Sie wirft `InvalidClaimError` (kein Retry)
oder `TransientError` (Retry); `main.py` übersetzt beides in Kopf-Fehler und
schreibt die `Ready`-Condition.

## CRD installieren

Die CRD liegt zusammen mit dem Application-RGD unter `deploy/crds/` und wird
per `make bootstrap` angewendet. Manuell:

```sh
kubectl apply -f deploy/crds/capabilityclaims-crd.yaml
kubectl wait --for=condition=Established crd/capabilityclaims.platform.skip.io --timeout=60s
```

## Operator lokal starten (ohne Cluster-Deployment)

```sh
export LITELLM_MASTER_KEY=sk-...
export LITELLM_BASE_URL=http://localhost:4000          # intern, für den Operator
export LITELLM_PUBLIC_BASE_URL=https://llm.example.org # optional, landet in .status.binding.endpoint

# aus dem Repo-Root
uv run --package capability-operator kopf run apps/capability-operator/main.py --standalone --verbose
```

Ohne In-Cluster-Konfiguration verwendet der Operator die lokale Kubeconfig.

## Beispiel

```sh
kubectl create namespace capability-test
kubectl apply -f apps/capability-operator/examples/llm-access-claim.yaml
kubectl get claims -n capability-test
kubectl get secret my-llm-credentials -n capability-test -o jsonpath='{.data.api-key}' | base64 -d
```

### Anwendung an LiteLLM binden

Der normale Weg ist ein AppTemplate mit `capabilities` und `bindings`
(`templates/openwebui/template.yaml`): `skip-api` legt den Claim beim Deploy an
und verdrahtet `endpoint`/`api-key` aus dem Secret per `secretKeyRef`.

`examples/openwebui/` zeigt dieselbe Anbindung von Hand: Claim, Deployment und
Service für Open WebUI, das Endpoint und Key aus dem Secret liest.

```sh
kubectl apply -k apps/capability-operator/examples/openwebui
kubectl -n team-data port-forward svc/openwebui 3000:8080   # http://localhost:3000
```

Details in `apps/capability-operator/examples/openwebui/README.md`.

## Tests

```sh
uv run --group dev pytest apps/capability-operator
```

## Konfiguration

| Variable                    | Standard                                               | Bedeutung                                   |
| --------------------------- | ------------------------------------------------------ | ------------------------------------------- |
| `API_GROUP`                 | `platform.skip.io`                                     | API-Gruppe der CRD                          |
| `API_VERSION`               | `v1alpha1`                                             | Version der CRD                             |
| `LITELLM_MASTER_KEY`        | –                                                      | Master-Key des LiteLLM-Proxys (Pflicht)     |
| `LITELLM_BASE_URL`          | `http://litellm.platform.svc:4000`                     | URL, über die der Operator LiteLLM erreicht |
| `LITELLM_PUBLIC_BASE_URL`   | Wert von `LITELLM_BASE_URL`                            | Endpunkt, der Anwendungen mitgeteilt wird   |
| `AUTHENTIK_API_URL`         | `http://authentik-server.authentik.svc.cluster.local:9000` | URL der Authentik-REST-API             |
| `AUTHENTIK_API_TOKEN`       | –                                                      | API-Token für Authentik-API                 |
| `AUTHENTIK_ISSUER_BASE_URL` | `http://auth.apps.localhost:8080`                      | Basis-URL für OIDC-Issuer & Ingress-Links   |
