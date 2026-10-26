.PHONY: install-local delete-local nuke-local

setup-local:
	./scripts/install-local.sh

delete-local:
	k3d cluster delete skip-local

nuke-local: delete-local setup-local