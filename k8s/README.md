# Kubernetes configuration

Local configuration is loaded from `overlays/local/.env` and exposed to the
workloads as the `skip-platform-env` Secret. Create the file from the committed
example before using Kustomize directly:

```sh
cp k8s/overlays/local/.env.example k8s/overlays/local/.env
```

`just init-local`, `just apply-local`, and `just dev-local` create it
automatically when it is missing.

Production does not load secrets from the repository. Create the Secret using
your secret manager, or create it manually from a protected dotenv file:

```sh
kubectl create namespace skip-platform --dry-run=client -o yaml | kubectl apply -f -
kubectl create secret generic skip-platform-env \
  --namespace skip-platform \
  --from-env-file=/path/to/production.env
kubectl apply -k k8s/overlays/prod
```

Use `overlays/prod/.env.example` as the required-variable reference. Never put
production credentials in the repository.
