MKDOCS_CONFIG := mkdocs.yml
MKDOCS_ADDR   := 127.0.0.1:8001
SITE_DIR      := site

LOCAL_CLUSTER_NAME := skip-local
DEPLOY_DIR := deploy
LOCAL_DIR  := $(DEPLOY_DIR)/local
CRDS_DIR   := $(DEPLOY_DIR)/crds
K3D_CONFIG := $(LOCAL_DIR)/k3d-cluster.yaml
ENV_FILE   := $(LOCAL_DIR)/.env

PYTHON_APPS := apps/skip-api apps/capability-operator

.DEFAULT_GOAL := help

.PHONY: help \
	lint test check render \
	docs-start docs-stop docs-clean \
	create-cluster start-local restart-local stop-local delete-local \
	init-local reset-local dev nuke load-env bootstrap \
	status

help: ## Alle Targets auflisten
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}'

# ------------------------------------------
# Code-Qualitaet
# ------------------------------------------

lint: ## ruff ueber alle Python-Apps
	uv run --group dev ruff check apps

test: ## pytest fuer skip-api und capability-operator
	uv run --group dev pytest $(PYTHON_APPS)

check: lint test ## Lint + Tests

render: ## Lokales Kustomize-Overlay rendern (Fehlersuche)
	kubectl kustomize $(LOCAL_DIR)

# ------------------------------------------
# Docs
# ------------------------------------------

docs-start: ## MkDocs-Server starten
	uv run --group docs mkdocs serve -f "$(MKDOCS_CONFIG)" -a "$(MKDOCS_ADDR)"

docs-stop: ## MkDocs-Server stoppen
	@pkill -f 'mkdocs serve -f $(MKDOCS_CONFIG)' 2>/dev/null || true

docs-clean: docs-stop ## MkDocs stoppen und site/ loeschen
	@rm -rf "$(SITE_DIR)"

# ------------------------------------------
# k3d
# ------------------------------------------

create-cluster: ## k3d-Cluster laut deploy/local/k3d-cluster.yaml erstellen
	k3d cluster create -c $(K3D_CONFIG)

start-local: ## Lokalen Cluster starten
	k3d cluster start $(LOCAL_CLUSTER_NAME)

restart-local: ## Lokalen Cluster neu starten
	k3d cluster restart $(LOCAL_CLUSTER_NAME)

stop-local: ## Lokalen Cluster anhalten
	k3d cluster stop $(LOCAL_CLUSTER_NAME)

delete-local: ## Lokalen Cluster loeschen
	k3d cluster delete $(LOCAL_CLUSTER_NAME)

# ------------------------------------------
# Lokales Setup
# ------------------------------------------

init-local: create-cluster load-env bootstrap dev ## Cluster erstellen, bootstrappen und Dev-Loop starten

reset-local: delete-local init-local ## Cluster loeschen und komplett neu aufsetzen

# Dev-Loop: baut Images, deployt deploy/local und synct Codeaenderungen live.
# Laeuft im Vordergrund (Logs); Ctrl-C stoppt und raeumt die Deployments weg.
# Wird von init-local automatisch gestartet; danach reicht `make dev` zum Wiedereinstieg.
dev: ## skaffold dev (Build, Deploy, Live-Sync)
	skaffold dev

nuke: reset-local ## Alias fuer reset-local

load-env: ## deploy/local/.env aus .env.example anlegen, falls nicht vorhanden
	@if [ ! -f "$(ENV_FILE)" ]; then cp "$(ENV_FILE).example" "$(ENV_FILE)"; fi

bootstrap: ## KRO installieren, CRDs/RGDs und lokale Tenant-Fixtures anwenden
	helm upgrade --install kro oci://ghcr.io/kro-run/kro/kro \
		--namespace kro --create-namespace
	kubectl apply -f $(CRDS_DIR)/
	kubectl wait --for=condition=Established crd/capabilityclaims.platform.skip.io --timeout=60s
	kubectl apply -f $(LOCAL_DIR)/bootstrap/
	@echo "--- Bootstrap fertig ---"

# ------------------------------------------
# Util
# ------------------------------------------

status: ## KRO-Pods, ResourceGraphDefinitions und CapabilityClaims anzeigen
	@echo "--- KRO Pods:"; kubectl get pods -n kro
	@echo "--- Resource Graph Definitions:"; kubectl get resourcegraphdefinitions
	@echo "--- CapabilityClaims:"; kubectl get claims -A
