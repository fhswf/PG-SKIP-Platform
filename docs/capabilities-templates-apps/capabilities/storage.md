# Objektspeicher (MinIO / Silo)

Die SKIP Plattform nutzt einen S3-kompatiblen Objektspeicher ([MinIO](https://min.io/) in Produktion, `pgsty/silo` als lokale Dev-Fixture) als zentralen Dateispeicher für Benutzer-Home-Verzeichnisse und Dateifreigaben.

!!! note "Aktueller Integrationsstand"
    Im Unterschied zu `llm-access` und `vector-db` wird der S3-Objektspeicher derzeit direkt über die Control Plane (`skip-api/storage/`) und das Web-Frontend (`/storage`) eingebunden und nicht als `CapabilityClaim` über den `capability-operator` provisioniert.

---

## Bucket-Struktur und Isolation

```text
s3://<S3_BUCKET_NAME>/
├── home/
│   ├── max.mustermann/
│   │   ├── projekte/datenanalyse.ipynb
│   │   └── daten/training_set.csv
│   └── erika.musterfrau/
└── _shares/
    └── a1b2c3d4-e5f6-...json
```

- **Namensraum-Isolation**: Benutzer erhalten unter *Meine Dateien* ausschließlich Zugriff auf Objekte unterhalb von `home/<username>/`.
- **Freigaben (`_shares/`)**: Freigaberegeln für einzelne Benutzer oder Authentik-Teams werden als JSON-Objekte unter `_shares/<share_id>.json` persistiert.

---

## Direkter Up- und Download via Presigned URLs

`skip-api` stellt nach Berechtigungsprüfung zeitlich begrenzte **AWS Signature Version 4 (SigV4) Presigned URLs** aus (PUT: 15 Minuten, GET: 1 Stunde), sodass der Datentransfer direkt zwischen Browser und S3-Endpunkt stattfindet:

```mermaid
sequenceDiagram
    autonumber
    actor User as Benutzer / Browser
    participant Web as skip-web
    participant API as skip-api
    participant S3 as S3-Storage (MinIO / Silo)

    User->>Web: Datei-Upload ("dataset.csv")
    Web->>API: POST /api/storage/upload-url {filename, prefix}
    API->>API: Prüft Schreibberechtigung & generiert Presigned PUT URL
    API-->>Web: {upload_url, key}
    Web->>S3: PUT <upload_url>
    S3-->>Web: 200 OK
```

---

## Lokale Endpunkte (Silo)

- **Cluster-intern**: `http://minio.minio.svc.cluster.local:9000`
- **Browser / Ingress**: `http://s3.localhost:8080`
