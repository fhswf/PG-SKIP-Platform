# K3s

## Link zur offiziellen Doku

<https://docs.k3s.io/>

## Allgemeine Information

k3s ist eine schlanke Kubernetes-Distribution. Sie bringt Ingress-Controller, Load-Balancer, lokalen Speicher und DNS bereits mit.

## Aufgabe innerhalb der SKIP-Plattform

k3s ist die Laufzeitumgebung der Plattform. Der Cluster besteht aus einem Knoten.

## Einbindung und Zusammenspiel

Genutzte Bestandteile:

| Bestandteil | Zweck |
|---|---|
| Traefik | Ingress auf Port 80 und 443 |
| ServiceLB | macht Traefik unter der Server-IP erreichbar |
| local-path-provisioner | Speicher (PVC) auf der Festplatte des Servers |
| CoreDNS | Namensauflösung im Cluster |

!!! note "Ein Knoten"
    Daten liegen nur auf diesem Server. Fällt er aus, ist die Plattform nicht erreichbar. Ein Backup richtet das Repository nicht ein.

## Konfiguration im Repository

- `versions.yml`: `k3s.version`
- `ansible/tasks/install-k3s.yml`: Installation
- `ansible/site.yml`: Parameter der Installation (`k3s_install_exec`)

## Betrieb und Fehlerdiagnose

Auf dem Server:

```bash
sudo systemctl status k3s
sudo journalctl -u k3s -n 100 --no-pager
sudo k3s kubectl get nodes
sudo k3s kubectl get pods -A
```
