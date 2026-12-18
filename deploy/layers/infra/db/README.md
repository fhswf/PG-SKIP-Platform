# Datenbank

Gemeinsamer PostgreSQL-Cluster `platform-postgres` für Authentik und LiteLLM, verwaltet von
[CloudNativePG](../cloudnative-pg/README.md).

| | |
| --- | --- |
| Adresse | `platform-postgres-rw.db.svc.cluster.local:5432`, nur mit TLS |
| Namespace | `db` |
| Größe | 3 Instanzen mit je 20 GiB |
| Voraussetzungen | [CloudNativePG](../cloudnative-pg/README.md), [External Secrets](../external-secrets/README.md) |

| Anwendung | Datenbank und Rolle | Secret in `db` |
| --- | --- | --- |
| Authentik | `authentik` | `authentik-database` |
| LiteLLM | `litellm` | `litellm-database` |

## Dateien

| Datei in `manifests/` | Inhalt |
| --- | --- |
| `cluster.yaml` | PostgreSQL-Cluster und Zugriffsregeln (`pg_hba`) |
| `authentik.yaml`, `litellm.yaml` | Rolle und Datenbank der Anwendung |
| `authentik-secret-access.yaml`, `litellm-secret-access.yaml` | Leserecht der Anwendung auf ihr Secret |
| `public-ca.yaml` | Stellt das CA-Zertifikat ohne privaten Schlüssel bereit |
| `secret-store-validation.yaml` | Rechte, mit denen External Secrets den Zugriff prüft |

## Zugriff und Zugangsdaten

- Jede Rolle kann sich nur mit ihrer eigenen Datenbank verbinden und ist kein Superuser.
- CloudNativePG erzeugt die Passwörter einmalig. External Secrets kopiert Zugangsdaten und
  CA-Zertifikat in den Namespace der Anwendung.
- Nach einer Passwortänderung müssen die Deployments der Anwendung neu gestartet werden.

## Neue Datenbank anlegen

1. `DatabaseRole` und `Database` nach dem Vorbild von `litellm.yaml` anlegen.
2. Leserecht nach dem Vorbild von `litellm-secret-access.yaml` anlegen und den
   ServiceAccount in `secret-store-validation.yaml` eintragen.
3. In `cluster.yaml` eine `hostssl`-Regel vor der `reject`-Regel ergänzen und die Rolle in
   die `reject`-Regel aufnehmen.
4. Im Namespace der Anwendung ServiceAccount, `SecretStore` und `ExternalSecret` anlegen,
   siehe `platform/litellm/manifests/database-secret.yaml`.
5. In `scripts/bootstrap.sh` auf Rolle und Datenbank warten.

## Prüfen

```bash
kubectl -n db get clusters.postgresql.cnpg.io,databases.postgresql.cnpg.io,databaseroles.postgresql.cnpg.io,pvc
```

## Hinweise

- **Kein Backup eingerichtet.** Die Replikation ersetzt kein Backup.
- Argo CD löscht Cluster, Rollen und Datenbanken nicht automatisch (`Prune=false,Delete=false`).
- Ohne `spec.storage.storageClass` wird die Standard-StorageClass des Clusters verwendet.
- Der Ausfall eines Nodes wird nur mit mehreren Worker-Nodes abgefangen.
