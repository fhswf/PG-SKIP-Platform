# Server-Installation & ArgoCD

Diese Anleitung beschreibt die automatisierte Grundinstallation eines Zielservers mit Kubernetes (`k3s`), Helm und **ArgoCD** mittels Ansible.

---

## Voraussetzungen

- **Ansible** auf dem Steuerrechner (`pip install ansible` oder über den System-Paketmanager)
- **SSH-Zugriff** auf den Zielserver mit `sudo`-Berechtigungen

---

## Schritt 1: Repository klonen

```bash
git clone git@github.com:fhswf/PG-SKIP-Platform.git
cd PG-SKIP-Platform
```

---

## Schritt 2: Inventory konfigurieren

Die Beispiel-Inventory-Datei kopieren und anpassen:

```bash
cp ansible/inventory.example.ini ansible/inventory.ini
```

In `ansible/inventory.ini` müssen Hostname/IP, SSH-Benutzer und die Server-Gruppe `[server]` (entsprechend `ansible/site.yml`) definiert werden:

```ini
[server]
mein-server ansible_host=192.168.1.100 ansible_user=ubuntu
```

---

## Schritt 3: Playbook ausführen

```bash
ansible-playbook -i ansible/inventory.ini ansible/site.yml
```

Das Playbook führt die Systemvorbereitung (Deaktivierung von Swap, Kernel-Module `overlay` und `br_netfilter`, Sysctl-Parameter), die Installation von `k3s`, die Einrichtung von Helm sowie die Vorbereitung von ArgoCD aus.

---

## Schritt 4: Initiales ArgoCD-Passwort auslesen

Nach erfolgreicher Installation lässt sich das initiale Admin-Passwort für ArgoCD aus dem Cluster-Secret abrufen:

```bash
kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' | base64 -d
```

---

## Schritt 5: Deploy-Key konfigurieren

Für den lesenden Zugriff von ArgoCD auf private Git-Repositories wird auf dem Zielsystem ein SSH-Deploy-Key erzeugt und im jeweiligen GitHub-Repository hinterlegt:

```bash
ssh-keygen -t ed25519 -C "argocd-deploy-key" -f ~/.ssh/argocd_deploy_key -N ""
```

Der öffentliche Schlüssel (`~/.ssh/argocd_deploy_key.pub`) wird im Ziel-Repository als Deploy-Key eingetragen; der private Schlüssel wird in ArgoCD unter Repository-Credentials hinterlegt.
