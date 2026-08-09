mkdocs_config := "mkdocs.yml"
mkdocs_addr := "127.0.0.1:8000"
site_dir := "site"

local_cluster_name := "skip-local"
k3d_cluster_dir := "infra/k3d"
bootstrap_dir := "infra/bootstrap"
deploy_dir := "infra/deploy"
templates_dir := "templates"

default:
    just --list

# Docs

docs-start:
    uv run --group docs mkdocs serve -f "{{mkdocs_config}}" -a "{{mkdocs_addr}}"

docs-stop:
    @pkill -f 'mkdocs serve -f {{mkdocs_config}}' 2>/dev/null || true

docs-clean: docs-stop
    @rm -rf "{{site_dir}}"

# Lokaler Cluster

create-local: _create-cluster setup

reset-local: delete-local create-local

_create-cluster:
    k3d cluster create -c {{k3d_cluster_dir}}/cluster.yaml

start-local:
    k3d cluster start {{local_cluster_name}}

restart-local:
    k3d cluster restart {{local_cluster_name}}

stop-local:
    k3d cluster stop {{local_cluster_name}}

delete-local:
    k3d cluster delete {{local_cluster_name}}

deploy-local: env-local
    skaffold run

env-local:
    #!/usr/bin/env sh
    set -eu
    env_file="{{deploy_dir}}/overlays/local/.env"
    if [ ! -f "$env_file" ]; then
        cp "$env_file.example" "$env_file"
    fi

dev-local: env-local
    skaffold dev

setup: bootstrap deploy-local templates

bootstrap:
    helm upgrade --install kro oci://ghcr.io/kro-run/kro/kro \
        --namespace kro --create-namespace
    kubectl apply -f {{bootstrap_dir}}/rbac/
    kubectl apply -f {{bootstrap_dir}}/crds/
    kubectl wait crd/apptemplates.platform.skip.de \
        --for=condition=Established --timeout=60s
    @echo "--- Bootstrap fertig ---"

nuke: reset-local

templates:
    #!/usr/bin/env bash
    set -euo pipefail
    for dir in {{templates_dir}}/*/; do
        name=$(basename "$dir")
        echo "--- Template: $name"
        kubectl apply -f "${dir}/rgd.yaml"
        kubectl wait --for=condition=Ready \
            "resourcegraphdefinition/${name}" --timeout=120s
        kubectl apply -f "${dir}/catalog.yaml"
    done
    kubectl get resourcegraphdefinitions
    kubectl get apptemplates

# Util

status:
    @echo "--- KRO Pods:"; kubectl get pods -n kro
    @echo "--- Resource Graph Definitions:"; kubectl get resourcegraphdefinitions
    @echo "--- Katalog:"; kubectl get apptemplates
