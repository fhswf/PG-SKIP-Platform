# Ingress & Netzwerk-Routing

Im lokalen k3d-Cluster laufen alle HTTP-Anfragen über den in k3d enthaltenen **Traefik**-Ingress-Controller. So sind Frontend, Backend und Authentik über einen Einstiegspunkt (`127.0.0.1:8080`) mit sprechenden `*.localhost`-Hosts erreichbar.

!!! info "Zuständigkeit"
    Der `localhost`-Ingress gehört zum lokalen Dev-Loop und bleibt in diesem Repository. Reale Domains, TLS, IngressClasses und External-DNS liegen im Infrastruktur-Repository (siehe [Repository-Grenze](../architecture/repository-boundary.md)).

---

## 🏗️ Funktionsweise

`deploy/local/k3d-cluster.yaml` bindet den k3d-Loadbalancer auf `127.0.0.1:8080` (HTTP) und `127.0.0.1:8443` (HTTPS). Traefik routet anhand des `Host`-Headers:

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

### `*.localhost`
Browser und moderne Resolver lösen gemäß RFC 6761 alle `*.localhost`-Namen auf `127.0.0.1` auf – ein Eintrag in `/etc/hosts` ist nicht nötig. Für `curl` kann der Host-Header gesetzt werden (siehe unten).

---

## 🗺️ Routen

| URL | Ziel-Service | Namespace | Definiert in |
| :--- | :--- | :--- | :--- |
| `http://localhost:8080` | `skip-web:http` (5173) | `platform-system` | `deploy/local/ingress.yaml` |
| `http://api.localhost:8080` | `platform-backend:http` (80) | `platform-system` | `deploy/local/ingress.yaml` |
| `http://auth.localhost:8080` | `authentik-server:http` (9000) | `authentik` | `deploy/local/dependencies/authentik/ingress.yaml` |
| `http://<app>.<namespace>.apps.localhost:8080` | Service der Komponente | Namespace des Benutzers | Application-RGD (`deploy/crds/application-rgd.yaml`), pro Komponente |

Ein Ingress muss im Namespace seines Ziel-Services liegen, deshalb bringt die Authentik-Dev-Fixture ihren eigenen Ingress mit.

## 🚀 URLs der deployten Apps

Jede App hat eine eindeutige Adresse. Für jede Komponente mit einem `expose` vom Typ `http` legt KRO aus der Application-RGD einen Ingress an; das Backend berechnet den Host und liefert die URL im API-Response (`url` der App und je Komponente) – die Deployments-Ansicht zeigt sie als **Öffnen**-Button.

| Komponente | Host |
| :--- | :--- |
| erste HTTP-Komponente des Templates | `<app>.<namespace>.<APPS_DOMAIN>` |
| weitere HTTP-Komponenten | `<app>-<komponente>.<namespace>.<APPS_DOMAIN>` |

Beispiel: das Notebook `my-notebook` im Namespace `user-max-mustermann` ist unter `http://my-notebook.user-max-mustermann.apps.localhost:8080` erreichbar. Konfiguration in `deploy/local/.env` (Secret `platform-env`, gelesen vom Backend):

| Variable | Lokal | Bedeutung |
| :--- | :--- | :--- |
| `APPS_DOMAIN` | `apps.localhost` | Domain-Suffix der App-Hosts; leer = keine Ingresses |
| `APPS_INGRESS_CLASS` | `traefik` | `ingressClassName` der erzeugten Ingresses |
| `APPS_SCHEME` / `APPS_PUBLIC_PORT` | `http` / `8080` | Nur für die angezeigte URL (Port leer = Standardport) |

In einer produktiven Umgebung setzt das Infrastruktur-Repository eine echte Wildcard-Domain (`*.apps.example.org`) samt TLS; der Mechanismus bleibt derselbe.

## 🛡️ App-Absicherung via Traefik Forward-Auth & Authentik

Alle über die Application-RGD erzeugten Ingress-Ressourcen der Plattform-Apps sind über Traefik Middleware-Annotations geschützt:

```yaml
annotations:
  traefik.ingress.kubernetes.io/router.middlewares: authentik-authentik-forwardauth@kubernetescrd
```

Jeder eingehende Request an `*.apps.localhost:8080` wird vor dem Weiterleiten an den App-Pod durch die Traefik Forward-Auth-Middleware an den Authentik Outpost delegiert:

1. **Unangemeldet**: Traefik erhält von Authentik ein `302 Found` und leitet den Browser zur Authentik-Anmeldeseite weiter. Nach erfolgreichem Login wird der Benutzer transparent an die ursprüngliche App-URL zurückgeleitet.
2. **Angemeldet**: Authentik prüft über die Expression-Policy `skip-apps-access-policy`, ob der angemeldete Benutzer Zugriff auf die App im entsprechenden Namespace hat:
   - **Eigener Namespace**: Jeder Benutzer hat vollen Zugriff auf Apps in seinem persönlichen Namespace (`user-<username>`, z. B. `user-max-mustermann`).
   - **Team-Namespace**: Mitglieder einer Gruppe (z. B. `team-data`) haben Zugriff auf Apps in diesem Team-Namespace.
   - **Geteilte Apps**: Benutzer in der Gruppe `app-<namespace>-<app>` haben Zugriff auf geteilte Instanzen.
   - **Admins**: Mitglieder von `skip-admins` oder Superuser haben universellen Zugriff.
3. **Nicht berechtigt**: Authentik verweigert den Zugriff mit `403 Forbidden`.

### Sequenzdiagramm: Forward-Auth Ablauf

```mermaid
sequenceDiagram
    autonumber
    actor User as Benutzer (Browser)
    participant Traefik as Traefik Ingress
    participant Auth as Authentik (Outpost / IdP)
    participant App as App-Pod (z.B. Jupyter)

    Note over User,App: Fall 1: Nicht angemeldet
    User->>Traefik: GET http://my-jupyter.user-max-mustermann.apps.localhost:8080/
    Traefik->>Auth: Forward-Auth Request (X-Forwarded-Host, Headers)
    Auth-->>Traefik: 302 Redirect to Authentik Login
    Traefik-->>User: 302 Found (Location: http://auth.apps.localhost:8080/...)

    Note over User,App: Fall 2: Login & Autorisierung
    User->>Auth: Login mit Credentials
    Auth-->>User: Set-Cookie (authentik_proxy session)
    User->>Traefik: GET App-URL mit Session-Cookie
    Traefik->>Auth: Forward-Auth Request mit Cookie
    Auth->>Auth: Expression-Policy prüft Namespace & Gruppen
    alt Zugriff gestattet (Owner / Team / App-Gruppe / Admin)
        Auth-->>Traefik: 200 OK (inkl. X-authentik-* User-Header)
        Traefik->>App: Weiterleitung des Requests an den Pod
        App-->>Traefik: 200 OK (App Content)
        Traefik-->>User: 200 OK (Jupyter / App geladen)
    else Zugriff verweigert
        Auth-->>Traefik: 403 Forbidden
        Traefik-->>User: 403 Access Denied
    end
```

---

## ➕ Neue Route hinzufügen

1. Der Service braucht einen benannten Port (z. B. `name: http`).
2. Ingress-Block in `deploy/local/ingress.yaml` (Plattform-Komponenten) bzw. in der jeweiligen Dev-Fixture unter `deploy/local/dependencies/<dienst>/` ergänzen:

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

3. Anwenden: Plattform-Routen deployt `make dev` (Skaffold) automatisch; Fixture-Routen mit `kubectl apply -k deploy/local/dependencies/<dienst>` bzw. dem passenden `make install-*`-Target.

---

## 🧪 Diagnose

```bash
kubectl get ingress -A
# NAMESPACE         NAME                 CLASS     HOSTS                                 ...
# authentik         authentik            traefik   auth.localhost
# platform-system   platform-backend     traefik   api.localhost
# platform-system   skip-web             traefik   localhost
# team-data         my-notebook-jupyter  traefik   my-notebook.team-data.apps.localhost

curl -I -H "Host: auth.localhost" http://localhost:8080/          # Authentik
curl -H "Host: api.localhost" http://localhost:8080/healthz       # Backend
curl -I -H "Host: my-notebook.team-data.apps.localhost" http://localhost:8080/   # App
```

| Problem | Ursache | Lösung |
| :--- | :--- | :--- |
| `404 page not found` von Traefik | Host passt zu keiner Ingress-Regel | URL prüfen (`auth.localhost:8080`, nicht `localhost:8080`) |
| Verbindung abgelehnt | Port vergessen | k3d bindet Port 80 auf Host-Port `8080` – immer `:8080` anhängen |
| Subdomain wird nicht aufgelöst | Alter Browser oder restriktiver Resolver | `curl` mit `Host`-Header testen; Chrome/Firefox lösen `*.localhost` selbst auf |
