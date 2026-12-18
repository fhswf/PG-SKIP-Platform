# LiteLLM

[LiteLLM](https://docs.litellm.ai/): gemeinsames Gateway für Sprachmodelle mit
OpenAI-kompatibler API.

| | |
| --- | --- |
| Chart | `litellm` 1.114.0 von `ghcr.io/berriai/litellm/chart` (OCI) |
| Namespace | `litellm` |
| Oberfläche lokal | `http://litellm.localhost:8080` |
| Oberfläche Produktion | `https://litellm.<domain>` |
| Voraussetzungen | [External Secrets](../../infra/external-secrets/README.md), [Datenbank](../../infra/db/README.md) |

| Service | Aufgabe |
| --- | --- |
| `litellm-gateway:4000` | Anfragen an Sprachmodelle |
| `litellm-backend:4001` | Verwaltung, z. B. Keys und Modelle |
| `litellm-ui:3000` | Weboberfläche |

## Dateien

| Datei | Inhalt |
| --- | --- |
| `application.yaml` | Argo-CD-Application |
| `values.yaml` | Werte für das LiteLLM-Chart |
| `ingress.yaml` | Routen für das [Ingress-Chart](../../../charts/ingress/README.md) |
| `manifests/password-generator.yaml`, `external-secret.yaml` | Erzeugen `litellm-credentials` |
| `manifests/database-secret.yaml` | Kopiert die Datenbank-Zugangsdaten |

## Secrets und Modelle

- `litellm-credentials` enthält `master-key` und `salt-key`. Beide werden einmalig erzeugt
  und bleiben beim Löschen des `ExternalSecret` erhalten.
- Der `salt-key` verschlüsselt die gespeicherten Zugangsdaten der Modellanbieter. Er muss
  gesichert werden und darf sich nicht ändern.
- Modelle und Zugangsdaten der Anbieter werden in LiteLLM eingerichtet und in der Datenbank
  gespeichert. In Git sind keine hinterlegt.

## Routen

`ingress.yaml` verteilt die Pfade einer Domain auf die drei Services. Reihenfolge und
`.txt`-Regel benötigen Traefik. Die Liste stammt aus Chart 1.114.0 und muss bei jedem Upgrade
abgeglichen werden. Allgemeine Pfade wie `/v1` gehören nicht zum Gateway, weil darunter
auch Verwaltungspfade des Backends liegen.

## Produktion

Einzurichten sind ein DNS-Eintrag für `litellm.<domain>` und ein TLS-Zertifikat als Secret
`litellm-tls` im Namespace `litellm`.

## Prüfen

```bash
kubectl -n litellm get secretstores,externalsecrets,pods,jobs,ingress
kubectl -n litellm port-forward svc/litellm-gateway 4000:4000   # direkter API-Zugriff
```

## Hinweise

- Datenbank-Migrationen laufen vor jedem Start einer neuen Version. Schlagen sie fehl, wird
  die neue Version nicht ausgerollt.
- Je Service läuft eine Instanz. Für mehrere Instanzen wird Redis benötigt, das nicht
  installiert ist.
- Ein Login über Authentik ist nicht eingerichtet.
- Die Version steht in `application.yaml` und `scripts/bootstrap.sh` und muss an beiden
  Stellen gleich sein.
