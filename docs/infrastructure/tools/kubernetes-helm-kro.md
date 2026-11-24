# Kubernetes, Helm & KRO

Grundlegende Cluster- und Paketierungswerkzeuge für den Betrieb der Infrastruktur- und Plattformdienste.

---

## Themenbereiche

- **Kubernetes (`k3s` / `k3d`)**: Cluster-Topologie, Namespaces, StorageClasses und ResourceQuotas.
- **Helm**: Struktur des Umbrella-Charts `deploy/infrastructure/` und der App-Charts unter `deploy/apps/`.
- **KRO-Controller**: Installation und Betrieb des Controllers im Namespace `kro` (`deploy/argocd/core/kro.yaml`).
- **Lokale Entwicklung (`Tilt` / `Skaffold`)**: Konfiguration des lokalen Build- und Sync-Loops (`Tiltfile`, `scripts/install-local.sh`).

*Platzhalter: Technische Detailkonfigurationen zu Cluster-Parametern, Helm-Values und Upgrade-Abläufen werden hier ergänzt.*
