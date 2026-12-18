# skip-api

Backend der Plattform. Verwaltet Templates, Deployments, Dateien und Teams.
Quellcode: `services/skip-api`.

| | |
| --- | --- |
| Chart | [`skip-service`](../../../charts/skip-service/README.md) |
| Namespace | `control-plane` |
| Adresse | `http://skip-api.control-plane.svc.cluster.local`, nur im Cluster |

## Voraussetzungen

| Komponente | Wofür |
| --- | --- |
| [External Secrets](../../infra/external-secrets/README.md) | Kopiert die Zugangsdaten |
| [Silo](../../platform/silo/README.md) | Dateien der Nutzer |
| [Authentik](../../platform/authentik/README.md) | Login, Gruppen und Mitglieder |
| [KRO](../../infra/kro/README.md) | Starten von Apps |
| [capability-operator](../capability-operator/README.md) | Zugänge für Apps, liefert die CRD `CapabilityClaim` |

## Dateien

| Datei | Inhalt |
| --- | --- |
| `application.yaml` | Argo-CD-Application |
| `values.yaml` | Konfiguration, Template-Quellen, Probes, Rechte im Cluster |
| `manifests/authentik-secret.yaml` | Kopiert den API-Token aus `authentik/skip-platform-oidc` |
| `manifests/silo-secret.yaml` | Kopiert die Zugangsdaten aus `silo/silo-credentials` |
| `manifests/secret-access.yaml` | Leserecht auf diese beiden Secrets |

## Konfiguration

| Wert in `values.yaml` | Bedeutung |
| --- | --- |
| `config.ALLOWED_NAMESPACES` | Gemeinsame Namespaces für Deployments. Sie müssen bereits existieren. |
| `config.CAPABILITY_TYPES` | Angebotene Capabilities, passend zu `CAPABILITY_PLUGINS` im `capability-operator` |
| `templateSources` | Quellen der Templates, Standard ist der Katalog im Image |

Für private Template-Repositories `GITHUB_TEMPLATES_TOKEN` über `extraEnv` aus einem Secret
einbinden.

## Prüfen

```bash
kubectl -n control-plane get externalsecrets,deployments,services
kubectl -n control-plane logs deploy/skip-api
```

## Hinweise

- Ohne das Secret `authentik/skip-platform-oidc` startet der Pod nicht. In Produktion muss
  es [manuell angelegt](../skip-web/README.md#oidc-client) werden.
- Nach einer Änderung der Zugangsdaten muss das Deployment neu gestartet werden.
- Für Produktion einen festen Image-Tag in `environments/prod.yaml` setzen statt `latest`.
