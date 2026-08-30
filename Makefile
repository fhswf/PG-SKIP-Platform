MKDOCS_CONFIG := mkdocs.yml
MKDOCS_ADDR   := 127.0.0.1:8001
SITE_DIR      := site

LOCAL_CLUSTER_NAME := skip-local
K3D_CLUSTER_DIR    := infra/k3d
BOOTSTRAP_DIR      := infra/bootstrap
DEPLOY_DIR         := infra/deploy
TEMPLATES_DIR      := templates

ENV_FILE := $(DEPLOY_DIR)/overlays/local/.env

.DEFAULT_GOAL := help

.PHONY: help \
	docs-start docs-stop docs-clean \
	create-cluster start-local restart-local stop-local delete-local \
	init-local reset-local dev nuke load-env install-services bootstrap \
	status

help: ## Alle Targets auflisten
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}'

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

create-cluster: ## k3d-Cluster laut infra/k3d/cluster.yaml erstellen
	k3d cluster create -c $(K3D_CLUSTER_DIR)/cluster.yaml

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

init-local: create-cluster install-services bootstrap dev ## Cluster erstellen, bootstrappen und Dev-Loop starten

reset-local: delete-local init-local ## Cluster loeschen und komplett neu aufsetzen

# Dev-Loop: baut Images, deployt das local-Overlay und synct Codeaenderungen live.
# Laeuft im Vordergrund (Logs); Ctrl-C stoppt und raeumt die Deployments weg.
# Wird von init-local automatisch gestartet; danach reicht `make dev` zum Wiedereinstieg.
dev: ## skaffold dev (Build, Deploy, Live-Sync)
	skaffold dev

nuke: reset-local ## Alias fuer reset-local

load-env: ## .env aus .env.example anlegen, falls nicht vorhanden
	@if [ ! -f "$(ENV_FILE)" ]; then cp "$(ENV_FILE).example" "$(ENV_FILE)"; fi

install-services: load-env ## Shared Services vorbereiten

bootstrap: ## KRO installieren, RBAC und CRDs anwenden
	helm upgrade --install kro oci://ghcr.io/kro-run/kro/kro \
		--namespace kro --create-namespace
	kubectl apply -f $(BOOTSTRAP_DIR)/rbac/
	kubectl apply -f $(BOOTSTRAP_DIR)/crds/
	@echo "--- Bootstrap fertig ---"

# ------------------------------------------
# Util
# ------------------------------------------

status: ## KRO-Pods und ResourceGraphDefinitions anzeigen
	@echo "--- KRO Pods:"; kubectl get pods -n kro
	@echo "--- Resource Graph Definitions:"; kubectl get resourcegraphdefinitions
