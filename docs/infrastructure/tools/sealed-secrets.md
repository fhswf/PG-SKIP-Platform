# Sealed Secrets

Bitnami Sealed Secrets ermöglicht das sichere Versionieren von Kubernetes-Secrets in Git-Repositories für den GitOps-Betrieb mit ArgoCD.

---

## Einsatz und Konfiguration

- Definition über `deploy/argocd/core/sealed-secrets.yaml`.
- Verschlüsselung sensitiver Konfigurationsdaten (API-Keys, Datenbankpasswörter, OIDC-Secrets) mittels `kubeseal` vor dem Commit.

*Platzhalter: Detailbeschreibung zum Erzeugen, Rotieren und Sichern des Sealing-Keys wird hier ergänzt.*
