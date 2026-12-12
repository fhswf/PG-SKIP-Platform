# Ingress & Netzwerk-Routing

Info: Das ist eine alte Datei die ggf. überarbeitet werden muss.

Im lokalen k3d-Cluster werden HTTP-Anfragen über den integrierten **Traefik**-Ingress-Controller geroutet. Dadurch sind Frontend, Backend, Authentik und deployte Anwendungen über einen zentralen Einstiegspunkt (`127.0.0.1:8080`) anhand von `*.localhost`-Hostnamen erreichbar.

!!! info "Zuständigkeit"
    Der `localhost`-Ingress ist Bestandteil des lokalen Dev-Loops im Plattform-Repository. Produktive Domains, TLS-Zertifikate, `IngressClass`-Definitionen und External-DNS liegen im Infrastruktur-Repository (siehe [Infrastrukturarchitektur](architecture.md)).

---

## Funktionsweise

`deploy/local/k3d-cluster.yaml` bindet den k3d-LoadBalancer auf `127.0.0.1:8080` (HTTP) und `127.0.0.1:8443` (HTTPS). Traefik verteilt den Datenverkehr anhand des HTTP-`Host`-Headers:

```mermaid
graph TD
    Client["Browser / curl<br/>(z. B. http://auth.localhost:8080)"] -->|8080:80 / 8443:443| LB["k3d Traefik<br/>(LoadBalancer)"]

    subgraph Routing["Host-basiertes Routing"]
        LB -->|"Host: localhost"| Web["skip-web:5173<br/>(platform-system)"]
        LB -->|"Host: api.localhost"| API["platform-backend:80<br/>(platform-system)"]
        LB -->|"Host: auth.localhost"| Auth["authentik-server:9000<br/>(authentik)"]
        LB -->|"Host: &lt;app&gt;.&lt;ns&gt;.apps.localhost"| Apps["App-Komponenten<br/>(Namespace des Benutzers)"]
    end
```

Gemäß RFC 6761 lösen moderne Browser und Resolver `*.localhost` direkt auf `127.0.0.1` auf, sodass kein Eintrag in `/etc/hosts` erforderlich ist.

---

## Konfigurierte Routen

| URL | Ziel-Service | Namespace | Definition |
| :--- | :--- | :--- | :--- |
| `http://localhost:8080` | `skip-web:http` (5173) | `platform-system` | `deploy/local/ingress.yaml` |
| `http://api.localhost:8080` | `platform-backend:http` (80) | `platform-system` | `deploy/local/ingress.yaml` |
| `http://auth.localhost:8080` | `authentik-server:http` (9000) | `authentik` | `deploy/local/dependencies/authentik/ingress.yaml` |
| `http://<app>.<namespace>.apps.localhost:8080` | Service der Komponente | Ziel-Namespace | `deploy/crds/application-rgd.yaml` |

Ein Kubernetes-Ingress muss im selben Namespace wie sein Ziel-Service liegen; daher definiert die Authentik-Dev-Fixture ein eigenes Ingress-Manifest.

---

## URLs deployter Anwendungen

Für jede Komponenten-Definition mit `expose` vom Typ `http` erzeugt KRO aus der `Application`-RGD automatisch eine Ingress-Ressource. Das Backend berechnet den Hostnamen und gibt die resultierende URL in der API-Antwort zurück:

| Komponente | Hostname-Schema |
| :--- | :--- |
| Erste HTTP-Komponente des Templates | `<app>.<namespace>.<APPS_DOMAIN>` |
| Weitere HTTP-Komponenten | `<app>-<komponente>.<namespace>.<APPS_DOMAIN>` |

Konfigurationsparameter in `deploy/local/.env` (Secret `platform-env`):

| Variable | Lokaler Standard | Bedeutung |
| :--- | :--- | :--- |
| `APPS_DOMAIN` | `apps.localhost` | Domain-Suffix für App-Hosts (leer deaktiviert Ingress-Erzeugung) |
| `APPS_INGRESS_CLASS` | `traefik` | `ingressClassName` der erzeugten Ingresses |
| `APPS_SCHEME` / `APPS_PUBLIC_PORT` | `http` / `8080` | Schema und Port für die generierte URL-Anzeige |

!!! warning "Authentifizierung an App-Ingresses"
    Der Ingress leitet Anfragen direkt an den Container-Service weiter. Ob eine Anwendung eine eigene Authentifizierung erzwingt, legt das jeweilige Template fest (z. B. `accessToken` bei Jupyter).

---

## Neue Route hinzufügen

1. Der Ziel-Service benötigt einen benannten Port (z. B. `name: http`).
2. Ingress-Definition in `deploy/local/ingress.yaml` (oder in der entsprechenden Dev-Fixture unter `deploy/local/dependencies/<dienst>/`) ergänzen:

```yaml
---
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: mein-dienst
  labels:
    app.kubernetes.io/name: mein-dienst
    app.kubernetes.io/part-of: skip-platform
spec:
  ingressClassName: traefik
  rules:
    - host: mein-dienst.localhost
      http:
        paths:
          - path: /
            pathType: Prefix
            backend:
              service:
                name: mein-dienst
                port:
                  name: http
```

3. Plattform-Routen werden durch `make dev` automatisch angewendet; Fixture-Routen über `kubectl apply -k deploy/local/dependencies/<dienst>` bzw. das zugehörige `make install-*`-Target.

---

## Diagnose

```bash
kubectl get ingress -A
curl -I -H "Host: auth.localhost" http://localhost:8080/
curl -H "Host: api.localhost" http://localhost:8080/healthz
curl -I -H "Host: my-notebook.team-data.apps.localhost" http://localhost:8080/
```

| Fehlerbild | Ursache | Lösung |
| :--- | :--- | :--- |
| `404 page not found` (Traefik) | Host-Header stimmt mit keiner Ingress-Regel überein | Ziel-URL und `Host`-Header prüfen |
| Verbindung abgelehnt | Port `:8080` fehlt | k3d-LoadBalancer-Port `:8080` in der URL angeben |
| Subdomain wird nicht aufgelöst | Restriktiver DNS-Resolver im Client | `curl` mit `-H "Host: ..."` verwenden oder `/etc/hosts` ergänzen |
