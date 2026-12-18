# CloudNativePG

[CloudNativePG](https://cloudnative-pg.io/)-Operator: verwaltet PostgreSQL im Cluster. Der
Datenbank-Cluster selbst liegt in [`db`](../db/README.md).

| | |
| --- | --- |
| Chart | `cloudnative-pg` 0.30.0 von `https://cloudnative-pg.github.io/charts` |
| Release | `cnpg` |
| Namespace | `cnpg-system` |
| Voraussetzungen | Kubernetes 1.29 oder neuer |

## Dateien

| Datei | Inhalt |
| --- | --- |
| `application.yaml` | Argo-CD-Application |
| `values.yaml` | CRDs, Zuständigkeit für alle Namespaces (`clusterWide`), Ressourcen |

## Prüfen

```bash
kubectl -n cnpg-system get pods
kubectl get clusters.postgresql.cnpg.io -A
```

`db` benötigt die vom Operator erzeugten Passwörter für `DatabaseRole` (ab CloudNativePG
1.31). Die Version steht in `application.yaml` und `scripts/bootstrap.sh` und muss an beiden
Stellen gleich sein.
