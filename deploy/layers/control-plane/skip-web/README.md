# skip-web

Weboberfläche der Plattform. Quellcode: `services/skip-web`.

| | |
| --- | --- |
| Charts | [`skip-service`](../../../charts/skip-service/README.md), [`platform-ingress`](../../../charts/ingress/README.md) |
| Namespace | `control-plane` |
| Adresse lokal | `http://skip.localhost:8080` |
| Adresse Produktion | `https://skip.<domain>` |
| Voraussetzungen | [External Secrets](../../infra/external-secrets/README.md), [Authentik](../../platform/authentik/README.md), [skip-api](../skip-api/README.md) |

## Dateien

| Datei | Inhalt |
| --- | --- |
| `application.yaml` | Argo-CD-Application |
| `values.yaml` | Konfiguration, Probes und Ingress (`platformIngress`) |
| `manifests/authentik-secret.yaml` | Kopiert den OIDC-Client aus `authentik/skip-platform-oidc` |
| `manifests/secret-access.yaml` | Leserecht auf dieses Secret |

## OIDC-Client

Lokal wird der Client automatisch eingerichtet, siehe
[Authentik](../../platform/authentik/README.md#lokale-entwicklung). In Produktion muss er
manuell angelegt werden.

**1. Anwendung und OAuth2-Provider in Authentik:**

| Einstellung | Wert |
| --- | --- |
| Slug der Anwendung | `skip-platform` (wie `global.oidc.slug`) |
| Client-Typ | Confidential |
| Redirect-URI (strict) | `https://skip.<domain>/auth/callback` |
| Scopes | `openid`, `email`, `profile`, `groups` |
| Signaturschlüssel | muss gesetzt sein |

Den Scope `groups` gibt es in Authentik nicht automatisch. Vorlage:
[`blueprint.yaml`](../../platform/authentik/local/manifests/blueprint.yaml).

**2. Secret `skip-platform-oidc` im Namespace `authentik`:**

| Schlüssel | Inhalt |
| --- | --- |
| `client-id` | Client-ID aus Authentik |
| `client-secret` | Client-Secret aus Authentik |
| `api-token` | API-Token für `skip-api`, um Gruppen und Mitglieder zu verwalten |

## Produktion

Zusätzlich einzurichten sind ein DNS-Eintrag für `skip.<domain>` und ein TLS-Zertifikat als
Secret `skip-web-tls` im Namespace `control-plane`.

## Prüfen

```bash
kubectl -n control-plane get externalsecrets,deployments,ingress
kubectl -n control-plane logs deploy/skip-web
```

Ohne das Secret `skip-platform-oidc` startet der Pod nicht. Nach einer Änderung muss das
Deployment neu gestartet werden.
