# REST-API Referenz

Das Backend `skip-api` stellt eine REST-API bereit, über die alle Operationen der Plattform ausgeführt werden können.

> [!TIP]
> **Interaktive Swagger / OpenAPI-Dokumentation:**  
> Bei laufendem Cluster (`just dev-local`) ist die interaktive Swagger-UI direkt unter **[http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)** (bzw. [http://localhost:8000/docs](http://localhost:8000/docs)) erreichbar. Dort können alle Endpunkte direkt im Browser getestet werden.

---

## 🔑 Authentifizierung & Header

In der lokalen Entwicklungsumgebung erwartet das Backend den Header `X-User`:

```http
X-User: <username>
```

Beispiel: `X-User: demo-user`

---

## 📡 Endpunkte

### 1. Healthcheck
Prüft die Verfügbarkeit der API.

- **Methode**: `GET`
- **Pfad**: `/healthz`
- **Antwort**: `200 OK`
  ```json
  {
    "status": "ok"
  }
  ```

---

### 2. Templates auflisten
Gibt alle im Cluster registrierten `AppTemplates` zurück.

- **Methode**: `GET`
- **Pfad**: `/api/templates`
- **Header**: `X-User: <username>`
- **Antwort**: `200 OK`
  ```json
  [
    {
      "name": "jupyternotebook",
      "displayName": "Jupyter Notebook",
      "summary": "Ein einfaches Jupyter Notebook Template",
      "category": "data-science",
      "tags": ["python", "notebook", "analytics"],
      "maturity": "beta",
      "version": "0.4.0",
      "icon": {}
    },
    {
      "name": "marimo",
      "displayName": "Marimo Notebook",
      "summary": "Marimo Template",
      "category": "data-science",
      "tags": ["python", "notebook", "reactive"],
      "maturity": "experimental",
      "version": "0.1.0",
      "icon": {}
    }
  ]
  ```

---

### 3. Formular-Schema für ein Template abrufen
Liefert das bereinigte OpenAPI-Schema der zugehörigen KRO-CRD und UI-Hints (`formHints`).

- **Methode**: `GET`
- **Pfad**: `/api/templates/{name}/schema`
- **Header**: `X-User: <username>`
- **Beispiel**: `GET /api/templates/jupyternotebook/schema`
- **Antwort**: `200 OK`
  ```json
  {
    "schema": {
      "type": "object",
      "properties": {
        "variant": {
          "type": "string",
          "default": "minimal",
          "enum": ["minimal", "scipy", "datascience"]
        },
        "storageSize": {
          "type": "string",
          "default": "1Gi"
        }
      },
      "required": []
    },
    "formHints": {
      "order": ["variant", "storageSize"],
      "labels": {
        "variant": "Umgebung",
        "storageSize": "Speicher"
      },
      "advanced": ["storageSize"],
      "hidden": ["tokenSecretRef"]
    }
  }
  ```

---

### 4. Neue Anwendung deployen
Erstellt eine Instanz des angegebenen Templates.

- **Methode**: `POST`
- **Pfad**: `/api/apps`
- **Header**:
  - `Content-Type: application/json`
  - `X-User: <username>`
- **Request Body**:
  ```json
  {
    "template": "jupyternotebook",
    "name": "my-jupyter-app",
    "namespace": "team-data",
    "values": {
      "variant": "minimal",
      "storageSize": "1Gi"
    }
  }
  ```
- **Validierungsregeln**:
  - `namespace` muss in `ALLOWED_NAMESPACES` (z.B. `team-data`) enthalten sein.
  - `name` muss dem Regex `^[a-z0-9]([-a-z0-9]{0,44}[a-z0-9])?$` entsprechen.
- **Antwort**: `201 Created`
  ```json
  {
    "template": "jupyternotebook",
    "namespace": "team-data",
    "name": "my-jupyter-app"
  }
  ```

---

### 5. Eigene Anwendungen auflisten
Listet alle Instanzen auf, die dem aktuellen Benutzer gehören (`platform.skip.de/owner`).

- **Methode**: `GET`
- **Pfad**: `/api/apps`
- **Header**: `X-User: <username>`
- **Antwort**: `200 OK`
  ```json
  [
    {
      "template": "jupyternotebook",
      "name": "my-jupyter-app",
      "namespace": "team-data",
      "phase": "Running",
      "message": null,
      "status": {
        "availableReplicas": 1
      }
    }
  ]
  ```

---

### 6. Anwendungs-Status abfragen
- **Methode**: `GET`
- **Pfad**: `/api/apps/{template}/{namespace}/{name}`
- **Header**: `X-User: <username>`
- **Antwort**: `200 OK`
  ```json
  {
    "template": "jupyternotebook",
    "name": "my-jupyter-app",
    "namespace": "team-data",
    "phase": "Running",
    "message": null,
    "status": {
      "availableReplicas": 1,
      "conditions": [
        {
          "type": "Ready",
          "status": "True"
        }
      ]
    }
  }
  ```

---

### 7. Anwendung löschen
Löscht die Instanz und alle zugehörigen Ressourcen (durch Cascading OwnerReferences).

- **Methode**: `DELETE`
- **Pfad**: `/api/apps/{template}/{namespace}/{name}`
- **Header**: `X-User: <username>`
- **Antwort**: `204 No Content`
