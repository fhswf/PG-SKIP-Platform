.PHONY: setup-local setup-local-dev delete-local nuke-local nuke-local-dev

# infra und platform aus dem Arbeitsverzeichnis (Helm)
setup-local:
	./scripts/install-local.sh

# infra und platform aus dem Branch dev (Argo CD)
setup-local-dev:
	./scripts/install-local.sh argocd

delete-local:
	k3d cluster delete skip-local

nuke-local: delete-local setup-local

nuke-local-dev: delete-local setup-local-dev
