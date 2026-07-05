mkdocs_config := "mkdocs.yml"
mkdocs_addr := "127.0.0.1:8000"
site_dir := "site"

default:
    just --list

docs-start:
    uv run --group docs mkdocs serve -f "{{mkdocs_config}}" -a "{{mkdocs_addr}}"

docs-stop:
    @pkill -f 'mkdocs serve -f {{mkdocs_config}}' 2>/dev/null || true

docs-clean: docs-stop
    @rm -rf "{{site_dir}}"


# Local cluster
init-local: create-local apply-local

reset-local: delete-local init-local

create-local:
    k3d cluster create --config k3d/cluster.yaml

start-local:
    k3d cluster start skip-platform

restart-local:
    k3d cluster restart skip-platform

stop-local:
    k3d cluster stop skip-platform

delete-local:
    k3d cluster delete skip-platform

apply-local: env-local
    kubectl apply -k k8s/overlays/local

env-local:
    #!/usr/bin/env sh
    set -eu
    env_file="k8s/overlays/local/.env"
    if [ ! -f "$env_file" ]; then
        cp "$env_file.example" "$env_file"
    fi

dev-local: env-local
    skaffold dev
