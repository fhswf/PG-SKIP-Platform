# Authentik

[Authentik](https://docs.goauthentik.io/): Login und Benutzerverwaltung der Plattform.

| | |
| --- | --- |
| Chart | `authentik` 2026.8.4 von `https://charts.goauthentik.io` |
| Namespace | `authentik` |
| Adresse lokal | `http://auth.localhost:8080` |
| Adresse Produktion | `https://auth.<domain>` |
| Voraussetzungen | [External Secrets](../../infra/external-secrets/README.md), [Datenbank](../../infra/db/README.md) |

## Dateien

| Datei | Inhalt |
| --- | --- |
| `application.yaml` | Argo-CD-Application |
| `values.yaml` | Werte für Authentik und das [Ingress-Chart](../../../charts/ingress/README.md) (`platformIngress`) |
| `manifests/password-generator.yaml`, `external-secret.yaml` | Erzeugen den Signaturschlüssel `authentik-credentials` |
| `manifests/database-secret.yaml` | Kopiert die Datenbank-Zugangsdaten |
| `local/` | Nur lokale Entwicklung, siehe unten |

## Secrets

- `authentik-credentials` wird einmalig erzeugt und bleibt beim Löschen des
  `ExternalSecret` erhalten. Der Schlüssel muss gesichert werden und darf sich nicht ändern.
- `authentik-database` enthält Zugangsdaten und CA-Zertifikat. Die Verbindung prüft
  Zertifikat und Hostnamen (`verify-full`).

## Produktion

Einzurichten sind:

- DNS-Eintrag für `auth.<domain>`
- TLS-Zertifikat als Secret `authentik-tls` im Namespace `authentik`
- Admin-Passwort unter `https://auth.<domain>/if/flow/initial-setup/` (mit Schrägstrich am Ende)
- OIDC-Client für SKIP, siehe [skip-web](../../control-plane/skip-web/README.md#oidc-client)

## Lokale Entwicklung

Lokal wird zusätzlich `local/` angewendet, von `scripts/bootstrap.sh` oder vom ApplicationSet
`skip-local-dev`. In Produktion wird der Ordner nicht verwendet.

| Datei in `local/` | Inhalt |
| --- | --- |
| `manifests/credentials.yaml` | Erzeugt `skip-platform-oidc` (OIDC-Client, API-Token) und `authentik-local-admin` |
| `manifests/blueprint.yaml` | [Blueprint](https://docs.goauthentik.io/customize/blueprints/) mit OIDC-Provider, API-Token und den Gruppen `skip-admins` und `team-data` |
| `values.yaml` | Bindet Blueprint und Zugangsdaten in den Worker ein |

Benutzer ist `akadmin`. Das Passwort gilt nur, wenn das Konto auf einem neuen Cluster
angelegt wurde:

```bash
kubectl -n authentik get secret authentik-local-admin -o jsonpath='{.data.password}' | base64 -d
```

## Prüfen

```bash
kubectl -n authentik get secretstores,externalsecrets,pods,ingress
```

Die Version steht in `application.yaml` und `scripts/bootstrap.sh` und muss an beiden
Stellen gleich sein.
