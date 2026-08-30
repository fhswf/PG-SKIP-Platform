# Skip LiteLLM controller

The controller watches the namespaced `LiteLLMKey` custom resource and keeps a
LiteLLM virtual key and its Kubernetes Secret in sync.

## Run locally

Start the local cluster and bootstrap it before running the controller. In
particular, Kopf cannot watch `LiteLLMKey` objects until their CRD exists.

```sh
make start-local
kubectl wait --for=condition=Ready nodes --all --timeout=120s
kubectl apply -f infra/bootstrap/crds/litellmkeys-crd.yaml
kubectl wait --for=condition=Established \
  crd/litellmkeys.platform.skip.io --timeout=60s

cd packages/skip-controller
export LITELLM_URL=http://localhost:4000
export LITELLM_MASTER_KEY=sk-test-master-1234
uv sync
uv run kopf run --all-namespaces litellm_operator.py
```

`--all-namespaces` is intentional: the CRD is namespaced, but the development
controller watches all tenant namespaces. It also avoids Kopf's deprecated
implicit cluster-wide fallback. To restrict development to one namespace, use
`--namespace <name>` instead.

An API server response such as `429 storage is (re)initializing` immediately
after starting or restarting k3d is transient. Wait for the node to become
Ready as above; Kopf will also retry while the API server finishes starting.
