# Chart `platform-ingress`

Macht einen Dienst unter `<subdomain>.<domain>` erreichbar
([Ingress](https://kubernetes.io/docs/concepts/services-networking/ingress/)). Verwendet von
`authentik`, `litellm` und `skip-web`.

## Werte

| Wert | Bedeutung |
| --- | --- |
| `global.platform.domain` | Domain der Umgebung, Pflicht |
| `global.platform.ingressClassName` | Ingress-Controller, Standard `traefik` |
| `global.platform.tls.enabled` | HTTPS aktivieren |
| `platformIngress.name` | Name der Ingress-Ressource, Pflicht |
| `platformIngress.subdomain` | Subdomain, Pflicht |
| `platformIngress.serviceName`, `servicePort` | Ziel-Service |
| `platformIngress.tlsSecretName` | Secret mit dem Zertifikat, Pflicht bei HTTPS |
| `platformIngress.annotations` | Annotationen für alle Ingress-Ressourcen |
| `platformIngress.routes` | Mehrere Ziele auf derselben Domain, ersetzt `serviceName` und `servicePort` |

`global.platform` kommt aus [`environments/`](../../environments/), `platformIngress` aus der
jeweiligen Komponente.

Jeder Eintrag in `routes` erzeugt eine eigene Ingress-Ressource mit `name`, `serviceName`,
`servicePort`, `annotations` und den Pfaden `paths` (Präfix), `exactPaths` (exakt) und
`regexPaths` (abhängig vom Controller). Beispiel:
[`litellm/ingress.yaml`](../../layers/platform/litellm/ingress.yaml).

Das Chart erstellt keine Zertifikate. Das Secret aus `tlsSecretName` muss im Namespace des
Dienstes vorhanden sein.

## Prüfen

Im Hauptordner des Repositorys:

```bash
helm template authentik-ingress deploy/charts/ingress -n authentik \
  -f deploy/layers/platform/authentik/values.yaml \
  -f deploy/environments/local.yaml
```
