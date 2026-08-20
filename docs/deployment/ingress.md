# Ingress & Netzwerk-Routing

In der SKIP-Plattform erfolgt das zentrale Routing für alle HTTP- und HTTPS-Anfragen über einen **Kubernetes Ingress-Controller**. Dadurch können mehrere Dienste (Frontend, Backend-API, Authentik, Templates) über einen einzigen Einstiegspunkt und sprechende Domain-Namen (`*.localhost`) angesprochen werden.

---

## 🏗️ Funktionsweise & Architektur

Im lokalen **k3d-Cluster** ist standardmäßig [Traefik](https://traefik.io/) als Ingress-Controller vorinstalliert. 

Der k3d-Cluster leitet die Host-Ports an den Traefik-LoadBalancer im Cluster weiter:

```mermaid
graph TD
    Client["Browser / Client<br/>(z. B. http://auth.localhost:8080)"] -->|Port 8080:80 / 8443:443| LB["k3d Traefik Ingress Controller<br/>(LoadBalancer)"]
    
    subgraph Routing["Host-Header basiertes Routing"]
        LB -->|"Host: localhost"| Web["skip-web:5173<br/>(Frontend UI)"]
        LB -->|"Host: api.localhost"| API["platform-backend:80<br/>(FastAPI Backend)"]
        LB -->|"Host: auth.localhost"| Auth["authentik-server:9000<br/>(Authentik IAM)"]
        LB -.->|"Host: <app>.apps.localhost"| UserApps["User Workloads<br/>(Jupyter / Marimo)"]
    end
```

### 🌐 Die Magie von `*.localhost`
Moderne Browser und Betriebssysteme lösen gemäß **RFC 6761** alle Domains mit der Endung `.localhost` (wie `auth.localhost`, `api.localhost`) automatisch direkt auf die lokale Loopback-Adresse `127.0.0.1` auf. 

> Es ist **kein** manueller Eintrag in der `/etc/hosts`-Datei erforderlich!

---

## 🗺️ Aktuelle Ingress-Routen der Plattform

In der lokalen Entwicklungsumgebung (`infra/deploy/overlays/local/ingress.yaml`) sind folgende Routen definiert:

| Domain / URL | Port | Ziel-Service (K8s) | Beschreibung |
| :--- | :--- | :--- | :--- |
| **`http://localhost:8080`** | `8080` | `skip-web:http` (5173) | Frontend Benutzeroberfläche |
| **`http://api.localhost:8080`** | `8080` | `platform-backend:http` (80) | FastAPI Control Plane API |
| **`http://auth.localhost:8080`** | `8080` | `authentik-server:http` (9000) | Authentik SSO & Identity Provider |

---

## 📄 Ingress-Konfiguration (`ingress.yaml`)

Die Ingress-Definitionen für das lokale Setup befinden sich in [`infra/deploy/overlays/local/ingress.yaml`](file:///home/stefan/Schreibtisch/Git/PG-SKIP-Platform/infra/deploy/overlays/local/ingress.yaml):

```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: authentik
  labels:
    app.kubernetes.io/name: authentik
    app.kubernetes.io/part-of: skip-platform
spec:
  ingressClassName: traefik
  rules:
    - host: auth.localhost
      http:
        paths:
          - path: /
            pathType: Prefix
            backend:
              service:
                name: authentik-server
                port:
                  name: http
```

---

## ➕ Anleitung: Neue Ingress-Route hinzufügen

Wenn du einen neuen Plattformdienst oder ein Tool über den Ingress verfügbar machen möchtest:

### Schritt 1: Service überprüfen
Stelle sicher, dass dein Ziel-Service einen benannten Port besitzt (z. B. `name: http` oder Port-Nummer `8080`):

```yaml
apiVersion: v1
kind: Service
metadata:
  name: mein-dienst
spec:
  ports:
    - name: http
      port: 8080
      targetPort: 8080
```

### Schritt 2: Ingress-Manifest in `ingress.yaml` ergänzen
Füge in [`infra/deploy/overlays/local/ingress.yaml`](file:///home/stefan/Schreibtisch/Git/PG-SKIP-Platform/infra/deploy/overlays/local/ingress.yaml) einen neuen Ingress-Block hinzu:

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

### Schritt 3: Anwenden
Das Manifest wird beim nächsten `just deploy-local` oder `just dev-local` automatisch angewendet.  
Alternativ manuell anwenden:

```bash
kubectl apply -f infra/deploy/overlays/local/ingress.yaml
```

Dein Dienst ist nun direkt unter **`http://mein-dienst.localhost:8080`** erreichbar.

---

## 🧪 Diagnose & Testing

### 1. Ingress-Ressourcen im Cluster auflisten
```bash
kubectl get ingress -n platform-system
```
*Ausgabe:*
```
NAME               CLASS     HOSTS            ADDRESS      PORTS   AGE
authentik          traefik   auth.localhost   172.18.0.2   80      10m
platform-backend   traefik   api.localhost    172.18.0.2   80      10m
skip-web           traefik   localhost        172.18.0.2   80      10m
```

### 2. Route manuell mit cURL testen
Falls ein Browser die Subdomain nicht auflöst, kann der `Host`-Header direkt mit cURL getestet werden:

```bash
# Testet den Authentik-Ingress
curl -I -H "Host: auth.localhost" http://localhost:8080/

# Testet das API-Backend
curl -I -H "Host: api.localhost" http://localhost:8080/healthz
```

---

## ⚠️ Häufige Fallstricke

| Problem | Ursache | Lösung |
| :--- | :--- | :--- |
| `404 Not Found` (Traefik) | Der angeforderte Hostname stimmt mit keiner Ingress-Regel überein. | URL prüfen: Nutze `auth.localhost:8080` statt `localhost:8080` für Authentik. |
| Port vergessen | Port `8080` wurde in der URL weggelassen (`http://auth.localhost`). | In k3d ist Port 80 an Host-Port 8080 gebunden. Immer `:8080` anhängen. |
| Subdomain löst im Browser nicht auf | Alter Browser oder restriktiver DNS-Resolver. | Prüfe mit `ping auth.localhost` oder nutze Chrome/Firefox mit Standardeinstellungen. |
