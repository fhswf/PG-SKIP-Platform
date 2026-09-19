# JupyterHub

Das Template paketiert die Funktionen als Kubernetes-native SKIP-Anwendung. JupyterHub verwendet `KubeSpawner`
Jeder Benutzer erhaelt einen eigenen JupyterLab-Pod und einen persistenten PVC.

## Enthaltene Funktionen

- drei Runtime-Profile
- als Set freigegebene Profilauswahl (`basic`, `analytics`, `all`)
- CPU- und RAM-Limits je Profil
- persistenter Speicher pro Benutzer unter `/home/jovyan/work`
- globales Limit gleichzeitig aktiver Benutzer-Server (`0` deaktiviert es)
- optionales Idle-Culling (`0` deaktiviert es)
- konfigurierbarer Start-Timeout für grosse Image-Pulls
- gemeinsames Demo-Passwort und konfigurierbare Admin-Benutzer
- Traefik-Ingress unter `/apps/<deployment-name>/`
- KRO-Statusaggregation für die Deployment-Uebersicht

## Runtime-Profile

| Profil | Image | Ressourcen |
| --- | --- | --- |
| `python-basic` | `quay.io/jupyter/minimal-notebook:latest` | 1 CPU, 2 GiB RAM |
| `data-analysis` | `quay.io/jupyter/scipy-notebook:latest` | 2 CPU, 4 GiB RAM |
| `machine-learning` | `quay.io/jupyter/datascience-notebook:latest` | 4 CPU, 8 GiB RAM |

Die Images verwenden aktuell `latest`. Für produktive, reproduzierbare Deployments müssen sie
später auf feste Tags umgestellt werden.

## Lokale Plattforminstallation

Die Plattformdokumentation sieht den k3d-Cluster `skip-local` mit Traefik vor:

```powershell
make init-local
docker build -t jupyterhub:0.1.0 templates/jupyterhub/image
k3d image import jupyterhub:0.1.0 -c skip-local
kubectl apply -f templates/jupyterhub/rgd.yaml
```

Eine als `my-jupyterhub` deployte Instanz ist danach erreichbar unter:

```text
http://localhost:8080/apps/my-jupyterhub/
```

## Todo für V 0.2
- Unterschiedliche Serviceaccounts für Benutzer-Notebook-Pods und Hub
- Authentifizierung und Autorisierung durch Plattform / Kubernetes Secret statt Passwort (Passwort noch als Klartext)
- Demo-Notebooks einbinden
- deutsches Sprachpaket installieren und als default übernehmen
- Images im Vorfeld laden (bei Start der App oder beim deployen)


