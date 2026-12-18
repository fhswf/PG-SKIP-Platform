# External Secrets

[External Secrets Operator](https://external-secrets.io/latest/): erzeugt Zugangsdaten im
Cluster und kopiert sie zwischen Namespaces. In Git stehen dadurch keine Secrets.

| | |
| --- | --- |
| Chart | `external-secrets` 2.15.0 von `https://charts.external-secrets.io` |
| Namespace | `external-secrets` |
| Voraussetzungen | keine |

## Dateien

| Datei | Inhalt |
| --- | --- |
| `application.yaml` | Argo-CD-Application |
| `values.yaml` | Installiert die CRDs mit dem Chart |

## Verwendung

Die Ressourcen liegen in den `manifests/` der jeweiligen Komponente:

| Ressource | Zweck | Beispiel |
| --- | --- | --- |
| [`Password`](https://external-secrets.io/latest/api/generator/password/) | Zufallswert erzeugen | `platform/silo` |
| [`SecretStore`](https://external-secrets.io/latest/provider/kubernetes/) | Lesezugriff auf einen anderen Namespace | `control-plane/skip-api` |
| [`ExternalSecret`](https://external-secrets.io/latest/api/externalsecret/) | Secret anlegen, aus `Password` oder `SecretStore` | beide |

- Erzeugte Werte verwenden `refreshPolicy: CreatedOnce` und werden nicht rotiert.
- Kopierte Werte werden stündlich aktualisiert. Pods, die sie als Umgebungsvariablen
  lesen, müssen danach neu gestartet werden.
- Jeder `SecretStore` verwendet einen eigenen ServiceAccount, der nur die benötigten
  Secrets lesen darf.

## Prüfen

```bash
kubectl -n external-secrets get pods
kubectl get secretstores,externalsecrets -A
```

Die Version steht in `application.yaml` und `scripts/bootstrap.sh` und muss an beiden
Stellen gleich sein.
