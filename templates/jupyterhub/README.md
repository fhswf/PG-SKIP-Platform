# JupyterHub

Das Template paketiert die Funktionen als Kubernetes-native SKIP-Anwendung. JupyterHub verwendet `KubeSpawner`.
Jeder Benutzer erhält einen eigenen JupyterLab-Pod und einen persistenten PVC.

## Enthaltene Funktionen

- drei Runtime-Profile
- als Set freigegebene Profilauswahl (`basic`, `analytics`, `all`)
- CPU- und RAM-Limits je Profil
- persistenter Speicher pro Benutzer unter `/home/jovyan/work`
- globales Limit gleichzeitig aktiver Benutzer-Server (`0` deaktiviert es)
- optionales Idle-Culling (`0` deaktiviert es)
- konfigurierbarer Start-Timeout für große Image-Pulls
- getrennte ServiceAccounts für Hub und Benutzer-Pods
- Authentik/OIDC mit Client-Zugangsdaten aus einem Kubernetes Secret
- beim Deployment festlegbares Shared Password ausschließlich für lokale Tests
- Demo-Notebook in neuen Benutzer-Arbeitsverzeichnissen
- profilabhängige Python-Samples aus `image/sample/`
- optionales JupyterLab Real-Time Collaboration (RTC)
- deutsches JupyterLab-Sprachpaket und deutsche Standardsprache
- Image-Prepuller auf allen Kubernetes-Nodes
- Traefik-Ingress unter `/apps/<deployment-name>/`
- KRO-Statusaggregation für die Deployment-Übersicht

## Runtime-Profile

| Profil | Image | Ressourcen |
| --- | --- | --- |
| `python-basic` | `jupyterhub-singleuser-basic:0.2.1` | 1 CPU, 2 GiB RAM |
| `data-analysis` | `jupyterhub-singleuser-analytics:0.2.1` | 2 CPU, 4 GiB RAM |
| `machine-learning` | `jupyterhub-singleuser-ml:0.2.1` | 4 CPU, 8 GiB RAM |

Die lokalen Images erweitern die offiziellen Jupyter Docker Stacks um das deutsche
JupyterLab-Sprachpaket. Für eine nicht-lokale Installation müssen sie in eine
erreichbare Registry übertragen und die Image-Namen in `rgd.yaml` und
`jupyterhub_config.py` angepasst werden.

## Lokale Plattforminstallation

Die Plattformdokumentation sieht den k3d-Cluster `skip-local` mit Traefik vor:

```powershell
make create-cluster
make install-services
make bootstrap
docker build -t jupyterhub:0.2.4 templates/jupyterhub/image
docker build -f templates/jupyterhub/image/singleuser/Dockerfile --build-arg BASE_IMAGE=quay.io/jupyter/minimal-notebook:latest -t jupyterhub-singleuser-basic:0.2.1 templates/jupyterhub/image
docker build -f templates/jupyterhub/image/singleuser/Dockerfile --build-arg BASE_IMAGE=quay.io/jupyter/scipy-notebook:latest -t jupyterhub-singleuser-analytics:0.2.1 templates/jupyterhub/image
docker build -f templates/jupyterhub/image/singleuser/Dockerfile --build-arg BASE_IMAGE=quay.io/jupyter/datascience-notebook:latest -t jupyterhub-singleuser-ml:0.2.1 templates/jupyterhub/image
docker build -f templates/jupyterhub/image/singleuser/Dockerfile --build-arg BASE_IMAGE=quay.io/jupyter/minimal-notebook:latest --build-arg INSTALL_COLLABORATION=true -t jupyterhub-singleuser-basic-collaboration:0.3.0 templates/jupyterhub/image
docker build -f templates/jupyterhub/image/singleuser/Dockerfile --build-arg BASE_IMAGE=quay.io/jupyter/scipy-notebook:latest --build-arg INSTALL_COLLABORATION=true -t jupyterhub-singleuser-analytics-collaboration:0.3.0 templates/jupyterhub/image
docker build -f templates/jupyterhub/image/singleuser/Dockerfile --build-arg BASE_IMAGE=quay.io/jupyter/datascience-notebook:latest --build-arg INSTALL_COLLABORATION=true -t jupyterhub-singleuser-ml-collaboration:0.3.0 templates/jupyterhub/image
k3d image import jupyterhub:0.2.4 jupyterhub-singleuser-basic:0.2.1 jupyterhub-singleuser-analytics:0.2.1 jupyterhub-singleuser-ml:0.2.1 jupyterhub-singleuser-basic-collaboration:0.3.0 jupyterhub-singleuser-analytics-collaboration:0.3.0 jupyterhub-singleuser-ml-collaboration:0.3.0 -c skip-local
kubectl apply -f templates/jupyterhub/rgd.yaml
kubectl get crd apptemplates.platform.skip.de 2>$null
if ($LASTEXITCODE -ne 0) { kubectl apply -f templates/jupyterhub/apptemplate-crd.yaml }
kubectl apply -f templates/jupyterhub/catalog.yaml
make dev
```


Der Import muss nach jedem Neuaufbau des k3d-Clusters wiederholt werden. Der vom
Template erzeugte DaemonSet sorgt anschließend dafür, dass alle drei
Single-User-Images auf jedem Node verfügbar sind.

## Profilabhängige Samples

Sample-Dateien liegen unter `image/sample/`. Welche Dateien bei welchem Profil
in `/home/jovyan/work` bereitgestellt werden, bestimmt die Liste
`SAMPLE_FILES_BY_PROFILE` in `image/jupyterhub_config.py`. Beim ersten Start
werden die ausgewählten Dateien kopiert; bereits vorhandene Dateien werden nicht
überschrieben. Nach Änderungen an Samples müssen die drei Single-User-Images
neu gebaut und in den Cluster beziehungsweise die Registry geladen werden.

## Echtzeit-Zusammenarbeit

Mit `collaborationEnabled=true` wählt das Template die separaten
Collaboration-Images aus. Darin ist `jupyter-collaboration` installiert und RTC
wird beim Start des Single-User-Servers explizit aktiviert. Bei `false` werden
weiterhin die schlankeren Standard-Images ohne die Erweiterung verwendet.

RTC verbindet mehrere Browser mit demselben JupyterLab-Server und Dokument. Es
stellt nicht automatisch gemeinsame Home-Verzeichnisse zwischen verschiedenen
JupyterHub-Benutzern bereit. Ein über die JupyterLab-Freigabefunktion verteilter
Link mit Token gibt dem Empfänger vollen Zugriff auf Dateien und Kernel dieses
Benutzer-Servers und darf deshalb nur mit vertrauenswürdigen Personen geteilt
werden.

## Lokale Testanmeldung

Bei `authMode=dummy` legt der App-Ersteller das gemeinsame Passwort direkt im
Feld `sharedPassword` fest. Der Default ist `changeme`; der Benutzername kann
frei gewählt werden, `admin` ist standardmäßig Administrator.

Das Passwort wird dabei als Teil der JupyterHub-Custom-Resource und als
Umgebungsvariable des Hub-Pods gespeichert. Dieser bequeme Modus ist deshalb
ausschließlich für lokale Tests und Demos vorgesehen. Für produktive
Umgebungen muss `authMode=authentik` verwendet werden.

## Authentik/OIDC

Im Template wird `GenericOAuthenticator` verwendet. Dafür werden außerhalb des
Template-Verzeichnisses keine Codeänderungen benötigt, aber folgende
Betriebskonfiguration ist zwingend erforderlich:

1. Eine erreichbare Authentik-Instanz.
2. Eine Authentik OAuth2/OIDC Application mit einem vertraulichen Client.
3. Als Redirect URI für eine Instanz `my-jupyterhub`:
   `http://localhost:8080/apps/my-jupyterhub/hub/oauth_callback`.
4. Die Scope Mappings `openid`, `profile` und `email`; der Userinfo-Endpunkt muss
   `preferred_username` und für Gruppenautorisierung `groups` liefern.
5. Ein Secret im Ziel-Namespace:

```powershell
kubectl create secret generic jupyterhub-auth -n team-data `
  --from-literal=client-id='<authentik-client-id>' `
  --from-literal=client-secret='<authentik-client-secret>'
```

Danach wird mit `authMode=authentik`, der öffentlichen `publicUrl`, der
`authentikUrl` und optionalen Allow-/Admin-Gruppen deployt. Authentik entscheidet,
wer die Anwendung verwenden darf; JupyterHub kann den Zugriff zusätzlich auf die
angegebenen Gruppen beschränken.

Eine automatische Authentik-Installation, das Erzeugen des OAuth-Providers oder
das sichere Schreiben fremder Client-Secrets kann nicht allein durch dieses
AppTemplate erfolgen. Dafür wäre entweder Infrastructure-as-Code für Authentik
oder eine Erweiterung des Plattform-Backends und der Secret-Provisionierung nötig.

Eine als `my-jupyterhub` deployte Instanz ist erreichbar unter:

```text
http://localhost:8080/apps/my-jupyterhub/
http://127.0.0.1:8080/apps/my-jupyterhub/
```


