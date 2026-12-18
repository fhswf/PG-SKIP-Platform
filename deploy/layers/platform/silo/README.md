# Silo

S3-kompatibler Objektspeicher. `skip-api` speichert darin die Dateien der Nutzer.

| | |
| --- | --- |
| Chart | `silo` 7.3.5 von `ghcr.io/pgsty/charts` (OCI) |
| Namespace | `silo` |
| S3-Endpunkt | `http://silo.silo.svc.cluster.local:9000` |
| Konsole | Service `silo-console`, Port 9001 |
| Voraussetzungen | [External Secrets](../../infra/external-secrets/README.md) |

## Dateien

| Datei | Inhalt |
| --- | --- |
| `application.yaml` | Argo-CD-Application |
| `values.yaml` | Eine Instanz (`standalone`), 50 GiB Speicher, Ressourcen |
| `manifests/password-generator.yaml` | Generator für das Root-Passwort |
| `manifests/external-secret.yaml` | Legt das Secret `silo-credentials` an |

## Zugangsdaten

`silo-credentials` enthält `rootUser` (`silo-admin`) und `rootPassword`. Das Passwort wird
einmalig erzeugt. `skip-api` erhält eine Kopie und verwendet damit den Root-Zugang.

Das Secret bleibt erhalten, wenn das `ExternalSecret` gelöscht wird
(`creationPolicy: Orphan`).

## Zugriff

Silo ist nur im Cluster erreichbar. Konsole lokal öffnen:

```bash
kubectl -n silo get secret silo-credentials -o jsonpath='{.data.rootPassword}' | base64 -d
kubectl -n silo port-forward svc/silo-console 9001:9001   # http://localhost:9001
```

## Hinweise

- Den Bucket `skip-storage` legt `skip-api` bei Bedarf selbst an.
- Es gibt nur eine Instanz und kein eingerichtetes Backup.
- Die Version steht in `application.yaml` und `scripts/bootstrap.sh` und muss an beiden
  Stellen gleich sein.
