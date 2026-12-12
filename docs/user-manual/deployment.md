# Deployment der Plattform

Diese Anleitung beschreibt die Installation und den Betrieb der SKIP-Plattform auf einem eigenen Ubuntu-Server. Mit Ansible wird der Server vorbereitet, ein K3s-Kubernetes-Cluster eingerichtet und Argo CD installiert. Anschließend stellt Argo CD die Plattformkomponenten anhand der Konfiguration im Git-Repository bereit. Ziel ist eine zentral betriebene Plattform, auf der Nutzer Anwendungen über die Self-Service-Oberfläche bereitstellen und verwenden können.

---

## Voraussetzungen

Für die Installation werden ein Zielserver und ein Rechner benötigt, von dem aus Ansible ausgeführt wird. Ansible verbindet sich per SSH mit dem Zielserver und richtet dort die benötigten Komponenten ein.

**Zielserver**
* Ubuntu als Betriebssystem (der Aufbau wurde mit Ubuntu 24.04 LTS durchgeführt)
* SSH-Zugriff mit einem Benutzer, der über sudo-Berechtigungen auf dem Zielserver verfügt
* Internetzugang, um Systempakete, Installationsskripte, Helm-Charts und Container-Images herunterzuladen
* Erreichbarkeit vom ausführenden Rechner über das Netzwerk

**Ausführender Rechner**
* Linux oder macOS; unter Windows eine Linux-Umgebung, bspw. Ubuntu über WSL
* Git, um das Repository zu klonen
* Ansible, um die Installation zu starten
* SSH-Client und die Zugangsdaten bzw. einen SSH-Schlüssel für den Zielserver
* Internetzugang, um auf GitHub zuzugreifen und benötigte Werkzeuge zu installieren
* kubectl, um nach der Installation vom eigenen Rechner auf den Cluster zuzugreifen und ihn zu verwalten

!!! note "Werkzeuge installieren"
    Installiere **Ansible** und **kubectl** auf dem ausführenden Rechner
    gemäß der Anleitung für dein Betriebssystem. Unter Windows führst du
    die folgenden Befehle innerhalb einer Linux-Umgebung aus,
    beispielsweise Ubuntu unter WSL.

    - [Ansible installieren](https://docs.ansible.com/ansible/latest/installation_guide/intro_installation.html)
    - [kubectl installieren](https://kubernetes.io/docs/tasks/tools/)

    Prüfe die Installation mit `ansible --version` und
    `kubectl version --client`. Den Clusterzugriff richtest du nach
    der Installation über die erzeugte `kubeconfig` ein.

---

## Schritt 1: Repository klonen

Klone das Repository und wechsle in das Projektverzeichnis:

```bash
git clone https://github.com/fhswf/PG-SKIP-Platform.git
cd PG-SKIP-Platform
```

Führe die folgenden Befehle aus diesem Verzeichnis aus.

---

## Schritt 2: Konfiguration anpassen

Die Inventory-Datei legt fest, auf welchem Zielserver Ansible die Installation ausführt und welcher Benutzer für die SSH-Verbindung verwendet wird. Erstelle sie aus der mitgelieferten Vorlage:

```bash
cp ansible/inventory.example.ini ansible/inventory.ini
```

Passe anschließend die Parameter in `ansible/inventory.ini` an:

- **IP-Adresse oder Hostname** des Zielservers: `ansible_host`
- **Benutzername** für die SSH-Verbindung: `ansible_user`
- **Gruppenname:** `[server]` muss erhalten bleiben, da diese Gruppe im Playbook `ansible/site.yml` verwendet wird.

Beispiel:

```ini
[server]
mein-server ansible_host=192.168.1.100 ansible_user=ubuntu
```

---

## Schritt 3: Installation ausführen

Starte die Installation aus dem Projektverzeichnis auf deinem ausführenden Rechner. Ansible verbindet sich mit dem konfigurierten Zielserver und führt dort die Einrichtung durch:

```bash
ansible-playbook -i ansible/inventory.ini ansible/site.yml
```

Falls dein Benutzer auf dem Zielserver ein Passwort für `sudo` benötigt, ergänze `--ask-become-pass`:

```bash
ansible-playbook -i ansible/inventory.ini ansible/site.yml --ask-become-pass
```

### Was wird eingerichtet?

Das Playbook führt folgende Schritte automatisch aus:

1. **Zielserver vorbereiten**
    - Systempakete aktualisieren und benötigte Pakete installieren.
    - Swap deaktivieren.
    - Kernel-Module und Netzwerkeinstellungen für Kubernetes konfigurieren.

2. **K3s installieren**
    - Einen Single-Node-Kubernetes-Cluster einrichten.
    - Den enthaltenen Traefik-Ingress-Controller für den Zugriff auf Dienste bereitstellen.

3. **Clusterzugriff vorbereiten**
    - Die Kubernetes-Zugriffskonfiguration vom Zielserver auf den ausführenden Rechner kopieren.
    - Die Serveradresse eintragen und die Datei unter `./kubeconfig` im Projektverzeichnis speichern.

4. **Helm und Argo CD einrichten**
    - Helm auf dem Zielserver installieren, falls es noch nicht vorhanden ist.
    - Argo CD über Helm installieren beziehungsweise aktualisieren.
    - Die Adresse der Argo-CD-Oberfläche ausgeben.

5. **Automatische Bereitstellung starten**
    - Die Root-Application für Argo CD anlegen.
    - Argo CD über die ApplicationSets infra und services so konfigurieren, dass die Infrastruktur- und Plattformdienste automatisch anhand der Konfiguration im Git-Repository bereitgestellt werden.

6. **Clusterstatus prüfen**
    - Prüfen, ob der Knoten registriert ist und den Zustand `Ready` erreicht.
    - Den abschließenden Knotenstatus und einen gegebenenfalls erforderlichen Neustart ausgeben.

### Alternative: Bootstrap-Skript

Ohne zusätzliche Passwortabfrage kannst du denselben Aufruf über das Bootstrap-Skript starten:

```bash
./scripts/bootstrap.sh
```

Das Skript zeigt den konfigurierten Zielserver an und führt anschließend den oben genannten Ansible-Befehl aus.

### Ergebnis

Nach erfolgreichem Abschluss ist der K3s-Cluster eingerichtet und der Knoten betriebsbereit. Argo CD ist installiert und übernimmt die Bereitstellung der Plattformkomponenten aus dem Git-Repository. Die Datei `./kubeconfig` liegt für die anschließende Verwaltung vom eigenen Rechner bereit.

Die Synchronisation und der Start der Plattformdienste können zu diesem Zeitpunkt noch laufen. Ihr Status wird im nächsten Schritt geprüft.

!!! note "Erneute Ausführung und Neustart"
    Das Playbook kann erneut ausgeführt werden, um den konfigurierten Zustand
    anzuwenden. Dabei können Systempakete aktualisiert und geänderte
    Konfigurationen übernommen werden.

    Falls nach den Paketupdates ein Neustart erforderlich ist, wird dies
    angezeigt. Ein automatischer Neustart erfolgt nicht.

---
## Schritt 4: Erstzugriff auf den Cluster und Argo CD einrichten

### Clusterzugriff einrichten

Führe im Projektverzeichnis auf deinem ausführenden Rechner folgenden Befehl aus, um die erzeugte Zugriffskonfiguration zu verwenden:

```bash
export KUBECONFIG="$PWD/kubeconfig"
```

Prüfe anschließend den Clusterstatus:

```bash
kubectl get nodes
```

Der Zielserver sollte mit dem Status Ready angezeigt werden. Die Umgebungsvariable gilt für die aktuelle Terminalsitzung. In einem neuen Terminal muss sie erneut gesetzt werden, sofern der Clusterzugriff nicht bereits anderweitig konfiguriert ist.

### Bei Argo CD anmelden

Lies auf deinem ausführenden Rechner mit folgendem Befehl das initiale Passwort für den Argo-CD-Benutzer admin aus:

```bash
kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' | base64 -d
echo
```

Öffne anschließend die während der Installation ausgegebene Argo-CD-Adresse im Browser. Standardmäßig lautet sie:

```text
http://argocd.<Server-IP>.nip.io
```

Melde dich mit dem Benutzernamen `admin` und dem ausgelesenen Passwort an. Ändere das initiale Passwort nach der ersten Anmeldung.

### Bereitstellung prüfen

In der Argo-CD-Oberfläche siehst du die verwalteten Komponenten und ihren Status:

- **Synced:** Der Stand im Cluster entspricht der Konfiguration im Git-Repository.
- **Healthy:** Die von Argo CD bewerteten Ressourcen der jeweiligen Komponente sind betriebsbereit.

Die erste Bereitstellung kann einige Minuten dauern. Bei Fehlern kannst du in der betroffenen Application die Statusmeldungen und Details der Ressourcen prüfen.

---

## 5. Erreichbare Dienste

## Schritt 5: Erreichbare Dienste

Nach erfolgreicher Bereitstellung kannst du die folgenden Oberflächen
im Browser auf deinem eigenen Rechner öffnen. Die Beispiele entsprechen
der aktuellen Konfiguration des Hochschulservers mit der IP-Adresse
`172.17.204.135`.

| Dienst | URL | Zweck |
| :--- | :--- | :--- |
| **SKIP-Plattform** | [http://skip.172.17.204.135.nip.io](http://skip.172.17.204.135.nip.io) | Anwendungen auswählen, bereitstellen und verwalten |
| **Argo CD** | [http://argocd.172.17.204.135.nip.io](http://argocd.172.17.204.135.nip.io) | Bereitstellung und Zustand der Plattformkomponenten überwachen |
| **Authentik** | [http://auth.172.17.204.135.nip.io](http://auth.172.17.204.135.nip.io) | Anmeldung sowie Benutzer- und Zugriffsverwaltung |
| **LiteLLM** | [http://litellm.172.17.204.135.nip.io/ui](http://litellm.172.17.204.135.nip.io/ui) | Sprachmodelle und Modellzugänge verwalten |

!!! note "Serveradresse und Netzwerkzugriff"
    Bei einem anderen Zielserver müssen die Domains in der
    Deployment-Konfiguration entsprechend angepasst werden.
    Die Änderung der Ansible-Inventory-Datei allein reicht dafür nicht aus.

    Die Domain `nip.io` löst die enthaltene IP-Adresse auf.
    Dein Rechner muss diese Adresse erreichen können, beispielsweise
    über das Hochschulnetz oder einen entsprechend eingerichteten VPN-Zugang.

Die Links der bereitgestellten Anwendungen findest du in der
Deployment-Übersicht der SKIP-Plattform. Anmeldung und verfügbare
Funktionen richten sich nach den eingerichteten Benutzerkonten
und Berechtigungen.

---

## Schritt 6: Clusterstatus prüfen und Betrieb steuern

Den Zustand des Clusters kannst du von deinem ausführenden Rechner
mit `kubectl` prüfen. Voraussetzung ist, dass die erzeugte
`kubeconfig` verwendet wird.

### Status und Fehler prüfen

| Aktion | Befehl | Beschreibung |
| :--- | :--- | :--- |
| **Knotenstatus prüfen** | `kubectl get nodes -o wide` | Zeigt den Zustand und die Adressen der Clusterknoten |
| **Pods anzeigen** | `kubectl get pods -A` | Zeigt die Pods und ihren Status in allen Namespaces |
| **Argo-CD-Applications prüfen** | `kubectl get applications -n argocd` | Zeigt den Synchronisations- und Gesundheitsstatus der verwalteten Komponenten |
| **Ingress-Adressen anzeigen** | `kubectl get ingress -A` | Listet die konfigurierten Zugangsadressen auf |
| **Pod-Details prüfen** | `kubectl describe pod <Podname> -n <Namespace>` | Zeigt Details und Ereignisse zur Fehlerdiagnose |
| **Logs anzeigen** | `kubectl logs <Podname> -n <Namespace> --tail=100` | Zeigt die letzten 100 Logzeilen eines Pods mit einem Container |

Ersetze `<Podname>` und `<Namespace>` durch die Werte aus der Pod-Übersicht.

### K3s auf dem Zielserver steuern

Die folgenden Befehle führst du nach einer SSH-Anmeldung
direkt auf dem Zielserver aus:

| Aktion | Befehl | Wirkung |
| :--- | :--- | :--- |
| **K3s-Dienst prüfen** | `sudo systemctl status k3s` | Zeigt den Zustand des K3s-Dienstes |
| **K3s starten** | `sudo systemctl start k3s` | Startet den zuvor gestoppten Dienst |
| **K3s neu starten** | `sudo systemctl restart k3s` | Startet den K3s-Dienst neu |
| **K3s stoppen** | `sudo systemctl stop k3s` | Stoppt den K3s-Dienst; laufende Container können weiterlaufen |
| **K3s-Protokoll anzeigen** | `sudo journalctl -u k3s -n 100 --no-pager` | Zeigt die letzten 100 Protokolleinträge |

!!! note "Wartungsarbeiten"
    Ein Stoppen oder Neustarten von K3s kann die Verwaltung und
    Verfügbarkeit der Plattform beeinträchtigen. Führe diese Aktionen
    gezielt im Rahmen von Wartungsarbeiten aus. Das Stoppen des
    K3s-Dienstes entspricht keinem vollständigen Pausieren aller Anwendungen.

### Konfiguration aktualisieren

Änderungen an den von Argo CD verwalteten Plattformkomponenten
werden im Git-Repository vorgenommen. Nach dem Übertragen der Änderungen
übernimmt Argo CD die Synchronisation mit dem Cluster.

Manuelle Änderungen an diesen Ressourcen im Cluster können durch
den automatischen Abgleich wieder überschrieben werden.
