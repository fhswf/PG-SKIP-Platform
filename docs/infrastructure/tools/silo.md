# Silo

## Link zur offiziellen Doku

<https://github.com/pgsty/minio>

## Allgemeine Information

Silo ist ein Fork des Objektspeichers MinIO. Er ist mit der S3-Schnittstelle und den `MINIO_*`-Variablen kompatibel.

## Aufgabe innerhalb der SKIP-Plattform

`skip-api` speichert Dateien im Bucket `skip-storage`.

## Einbindung und Zusammenspiel

`skip-api` erreicht Silo clusterintern unter `http://skip-silo.skip-infra.svc.cluster.local:9000`. Die S3-Schnittstelle ist nicht nach außen veröffentlicht, nur die Web-Konsole (Port 9001).

## Konfiguration im Repository

- `deploy/charts/silo/`: eigenes Chart (StatefulSet, 10 Gi Speicher)
- `deploy/infra/silo/`: Werte
- `deploy/services/skip-api/`: Endpunkt, Bucket, Zugangsdaten

Die Root-Zugangsdaten sind zugleich die S3-Zugangsdaten von `skip-api`. Beide Stellen müssen übereinstimmen.

## Betrieb und Fehlerdiagnose

```bash
kubectl -n skip-infra logs statefulset/skip-silo
```

Meldet `skip-api` abgelehnte Zugriffe, zuerst prüfen, ob die Zugangsdaten an beiden Stellen gleich sind.
