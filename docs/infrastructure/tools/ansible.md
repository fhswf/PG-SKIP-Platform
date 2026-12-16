# Ansible

## Link zur offiziellen Doku

<https://docs.ansible.com/>

## Allgemeine Information

Ansible konfiguriert Server über SSH. Die Schritte stehen in einem Playbook. Auf dem Zielserver muss dafür kein Agent laufen.

## Aufgabe innerhalb der SKIP-Plattform

Das Playbook macht aus einem Ubuntu-Server einen k3s-Cluster mit ArgoCD. Danach übernimmt ArgoCD alles Weitere.

## Einbindung und Zusammenspiel

Ansible läuft auf dem eigenen Arbeitsplatz. Voraussetzungen sind eine SSH-Verbindung zum Server (für den FH-Server über VPN) und sudo-Rechte.

Das Playbook führt nacheinander aus:

1. Swap abschalten, Kernel-Module und Netzwerkparameter setzen.
2. Systempakete aktualisieren (`apt upgrade dist`) und benötigte Pakete installieren.
3. k3s installieren oder aktualisieren.
4. Die `kubeconfig` nach `./kubeconfig` auf dem Arbeitsplatz holen.
5. Helm und ArgoCD installieren und die Root-Application anwenden.
6. Prüfen, ob der Knoten bereit ist, und auf einen nötigen Neustart hinweisen.

!!! warning "Bestehende Server"
    Das Playbook aktualisiert auch die Systempakete. Auf einem Cluster mit dem früheren Aufbau entfernt es außerdem die alten ArgoCD-Applications. Vorher `deploy/README.md`, Abschnitt „Bestehenden Cluster umstellen“, lesen und Daten sichern.

## Konfiguration im Repository

| Datei | Inhalt |
|---|---|
| `ansible/site.yml` | Playbook |
| `ansible/tasks/` | Teilschritte für k3s, ArgoCD und die Bereitschaftsprüfung |
| `ansible/inventory.example.ini` | Vorlage für das Inventory |
| `versions.yml` | k3s-Version |
| `scripts/bootstrap.sh` | Kurzaufruf des Playbooks |

```bash
cp ansible/inventory.example.ini ansible/inventory.ini   # Server und Benutzer eintragen
ansible-playbook -i ansible/inventory.ini ansible/site.yml
```

Die Adresse von ArgoCD bildet sich aus der Server-IP (`argocd.<ip>.nip.io`). Mit `-e platform_host=…` lässt sie sich ändern. Die Adressen der Plattformdienste stehen dagegen in Git, siehe [Architektur](../architecture.md#adressen).

## Betrieb und Fehlerdiagnose

- Das Playbook kann wiederholt ausgeführt werden. k3s wird nur neu installiert, wenn sich Version oder Parameter ändern.
- Ein Downgrade oder das Überspringen einer Kubernetes-Minor-Version bricht das Playbook ab.
- Ein Neustart wird nur gemeldet, nicht ausgeführt.
- Bricht der Schritt „Wait until the ApplicationSets exist“ ab, kann ArgoCD `deploy/appsets` nicht lesen oder anwenden.
