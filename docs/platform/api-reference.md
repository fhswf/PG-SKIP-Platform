# REST-API Referenz

Das Backend `skip-api` stellt die HTTP-REST-API der Plattform bereit. Bei laufendem Cluster ist die interaktive OpenAPI-/Swagger-UI unter [http://api.localhost:8080/docs](http://api.localhost:8080/docs) erreichbar.

---

## Authentifizierung & Header

Im regulären Betrieb erwartet `skip-api` ein von Authentik ausgestelltes JWT als Bearer-Token:

```http
Authorization: Bearer <access_token>
```

Im lokalen Entwicklungsmodus (`SKIP_ENV=local`) akzeptiert das Backend alternativ den Header `X-User` (weist dem Aufrufer lokal die Gruppen `team-data` und `skip-admins` zu):

```http
X-User: <username>
```

Anfragen ohne gültiges Token bzw. `X-User` (außer `/healthz`) werden mit HTTP `401` abgewiesen.

---

## Endpunkte

### 1. Healthcheck

- **Methode**: `GET`
- **Pfad**: `/healthz`
- **Antwort**: `200 OK` (`{"status": "ok"}`)

---

### 2. Templates auflisten

- **Methode**: `GET`
- **Pfad**: `/api/templates`
- **Antwort**: `200 OK`

```json
[
  {
    "name": "jupyter-notebook",
    "displayName": "Jupyter Notebook",
    "summary": "Managed Jupyter Notebook environment",
    "categories": ["development", "data-science", "ai"],
    "tags": ["python", "jupyter"],
    "version": "1.0.0"
  }
]
```

`POST /api/templates/reload` liest alle konfigurierten Template-Quellen neu ein und gibt Anzahl sowie etwaige Ladefehler zurück (`{"templates": 6, "errors": []}`).

---

### 3. Template-Details und Formular-Schema

`GET /api/templates/{name}` liefert das vollständige Template inklusive `descriptionMarkdown`, `parameters`, `capabilities`, `components`, `configurationSchema` und `formHints`.

`GET /api/templates/{name}/schema` liefert ausschließlich die JSON-Schema-Sicht und `formHints`:

- **Methode**: `GET`
- **Pfad**: `/api/templates/{name}/schema`
- **Antwort**: `200 OK`

```json
{
  "schema": {
    "type": "object",
    "additionalProperties": false,
    "properties": {
      "variant": {
        "title": "Variante",
        "type": "string",
        "enum": ["minimal", "scipy", "datascience"],
        "default": "minimal"
      },
      "storageSize": {
        "title": "Speicher",
        "type": "string",
        "pattern": "^[0-9]+(Mi|Gi)$",
        "default": "5Gi"
      },
      "llmAccess": {"title": "LLM-Zugang", "type": "boolean", "default": false}
    }
  },
  "formHints": {
    "order": ["variant", "size", "storageSize", "llmAccess"],
    "labels": {"variant": "Variante", "size": "Größe", "storageSize": "Speicher", "llmAccess": "LLM-Zugang"},
    "advanced": []
  }
}
```

---

### 4. Neue Anwendung deployen

- **Methode**: `POST`
- **Pfad**: `/api/apps`
- **Request Body**:

```json
{
  "template": "jupyter-notebook",
  "name": "my-jupyter-app",
  "namespace": "team-data",
  "values": {
    "variant": "minimal",
    "storageSize": "1Gi"
  }
}
```

- **Validierung**: `namespace` muss für den Benutzer autorisiert sein; `name` muss `^[a-z0-9]([-a-z0-9]{0,44}[a-z0-9])?$` entsprechen.
- **Antwort**: `201 Created` (enthält `template`, `namespace`, `name`, `phase`, `url`, `components[]`).

---

### 5. Anwendungen auflisten & Status abfragen

- `GET /api/apps`: Listet alle eigenen (`platform.skip.de/owner`) und über App-Gruppen freigegebenen Anwendungen.
- `GET /api/apps/{template}/{namespace}/{name}`: Liefert den detaillierten Status inklusive `phase` (`Deploying`, `Running`, `Failed`), `url` und `components[]`.

---

### 6. Anwendung löschen

- **Methode**: `DELETE`
- **Pfad**: `/api/apps/{template}/{namespace}/{name}`
- **Antwort**: `204 No Content` (entfernt alle `Application`-Instanzen, zugehörige `CapabilityClaim`s/Secrets per Garbage Collection sowie die Authentik-App-Gruppe).

---

### 7. App-Sharing (`members`)

- `GET /api/apps/{template}/{namespace}/{name}/members`
- `POST /api/apps/{template}/{namespace}/{name}/members` (Body: `{"username": "..."}`)
- `DELETE /api/apps/{template}/{namespace}/{name}/members/{username}`

---

### 8. S3-Speicher & Presigned URLs

#### Dateien & Ordner auflisten
- **Methode**: `GET`
- **Pfad**: `/api/storage/files?prefix=home/max.mustermann/daten/`
- **Antwort**: `200 OK`

```json
{
  "prefix": "home/max.mustermann/daten/",
  "folders": ["home/max.mustermann/daten/csv/"],
  "files": [
    {
      "key": "home/max.mustermann/daten/training.csv",
      "name": "training.csv",
      "size": 1048576,
      "last_modified": "2026-09-22T20:00:00Z"
    }
  ]
}
```

#### Presigned Upload-URL anfordern
- **Methode**: `POST`
- **Pfad**: `/api/storage/upload-url`
- **Body**: `{"filename": "model.pt", "prefix": "home/max.mustermann/models/"}`
- **Antwort**: `200 OK` (`{"upload_url": "...", "key": "..."}`)

#### Presigned Download-URL anfordern
- **Methode**: `GET`
- **Pfad**: `/api/storage/download-url?key=home/max.mustermann/models/model.pt`
- **Antwort**: `200 OK` (`{"download_url": "..."}`)

#### Freigaben verwalten
- `POST /api/storage/shares`: Erstellt Freigabe im S3-Register (`_shares/<id>.json`).
- `GET /api/storage/shares`: Listet für den Benutzer freigegebene Objekte.

---

### 9. Self-Service Teams

- `GET /api/teams`: Listet alle Teams, in denen der Benutzer Owner oder Mitglied ist.
- `POST /api/teams`: Erstellt ein Team (Body: `{"name": "ki-forschung"}`, Präfix `team-` wird ergänzt).
- `GET /api/teams/{team_name}`: Liefert Teamdetails und Mitgliederliste.
- `POST /api/teams/{team_name}/members`: Fügt einen Benutzer hinzu (Body: `{"username": "..."}`; nur Owner/`skip-admins`).
- `DELETE /api/teams/{team_name}/members/{username}`: Entfernt ein Mitglied oder verlässt das Team selbstständig.
- `DELETE /api/teams/{team_name}`: Löst das Team auf (nur Owner/`skip-admins`).
