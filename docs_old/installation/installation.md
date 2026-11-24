# Installation

## Voraussetzungen

- **ansible** (Installation via `pip install ansible` oder Paketmanager)
- **SSH-Zugriff** auf den Zielserver mit sudo-Berechtigungen


## Schritt 1: Repository clonen

```bash
git clone git@github.com:fhswf/PG-SKIP-Platform.git
cd PG-SKIP-Platform
```


## Schritt 2: Konfiguration anpassen

Die Inventory-Datei für Ansible erstellen:

```bash
cp ansible/inventory.example.ini ansible/inventory.ini
```

Parameter in `ansible/inventory.ini` anpassen:

- **IP/Hostname** des Zielservers (Parameter: `ansible_host`)
- **Benutzername** für die SSH-Verbindung (Parameter: `ansible_user`)
- **Gruppenname**: Verwenden Sie `[server]` als Gruppenname (entspricht der Konfiguration in `site.yml`)

Beispiel:
```ini
[server]
mein-server ansible_host=192.168.1.100 ansible_user=ubuntu
```


## Schritt 3: Installation ausführen

Die Installation erfolgt mit folgendem Befehl:

```bash
ansible-playbook -i ansible/inventory.ini ansible/site.yml
```

<!-- ### Was wird installiert?

Der Playbook führt folgende Schritte automatisch aus:

1. **Systemvorbereitung**
   - Deaktivierung von Swap
   - Laden benötigter Kernel-Module (overlay, br_netfilter)
   - Konfiguration von Sysctl-Parametern für Kubernetes
   - Systemupdate und Installation benötigter Pakete (curl, wget, git, jq, etc.)

2. **k3s Kubernetes-Cluster**
   - Installation von k3s (Lightweight Kubernetes)
   - Konfiguration als Single-Node-Cluster

3. **Helm und ArgoCD vorbereiten**
   - **Automatische Installation von Helm** (falls nicht vorhanden)
     - Download des offiziellen Helm-Installationsskripts von GitHub
     - Installation unter `/usr/local/bin/helm`
   - Hinzufügen des ArgoCD-Helm-Repositorys
   - Update aller Helm-Repositorys

4. **Cluster-Status prüfen**
   - Validierung der Knotenregistrierung
   - Überprüfung des Ready-Zustands

5. **kubeconfig**
   - Lokales Speichern der Kubernetes-Konfiguration für den Zugriff


## Alternative: Bootstrap-Skript

Statt den ansible-playbook-Befehl manuell auszuführen, kann auch das mitgelieferte Bootstrap-Skript verwendet werden:

```bash
./scripts/bootstrap.sh
```

Dieses Skript führt automatisch `ansible-playbook -i ansible/inventory.ini ansible/site.yml` aus und zeigt den Zielserver an.


## Hinweise

- **Helm wird automatisch installiert**: Falls Helm auf dem Zielserver noch nicht vorhanden ist, wird es im Rahmen der Installation automatisch installiert. Es ist keine manuelle Installation erforderlich.
- **Idempotenz**: Der Playbook kann mehrmals ausgeführt werden. Bereits installierte Komponenten werden erkannt und nicht erneut installiert.
- **Neustart**: Falls ein Systemneustart nach Paketupdates erforderlich ist, wird dies am Ende der Installation angezeigt. Ein automatischer Neustart erfolgt nicht.
- **kubeconfig**: Die Kubernetes-Konfiguration wird nach erfolgreicher Installation unter `./kubeconfig` gespeichert und kann für den Zugriff auf das Cluster verwendet werden. -->

## Schritt 4: Schritte nach der Installation

Passwort ArgoCD anfordern
```bash
kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' | base64 -d
```
## Schritt 5: Deploy-Key generieren und hinzufügen

Key auf dem Zielserver generieren
```bash
Befehl eintragen
```



