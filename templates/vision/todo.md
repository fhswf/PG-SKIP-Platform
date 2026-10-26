# Offener Plattformvertrag für Vision-OIDC

Vision benötigt keine lokalen Plattform-Patches für `authMode=demo`.
Für `authMode=oidc` muss die Plattform offiziell Folgendes bereitstellen:

- `identity` im Capability-Operator der aktuellen Pluginarchitektur.
- Template-App-Rollen `developer` und `user` sowie Freigaben pro App.
- OIDC-Bindings `issuer`, `clientId`, `clientSecret`, `redirectUri` als Secret-Env.
- Exakte Callback-Adresse `<App-URL>/oauth2callback`, Scope `roles` und passende
  App-Entitlements. Kein globaler ForwardAuth-Zwang für den Demo-Ingress.
- Authentik-API-Zugang und erreichbare öffentliche Issuer-Adresse für den Operator.

Main `21e46f8` liefert dies noch nicht. Offizieller Branch
`43-fix-authentik-logout-issue` (`0863d89`) enthält den älteren Entwurf,
ist aber nicht konfliktfrei mit Main kombinierbar. Infrastruktur-Main `0b1528e`
ersetzt diese Plattformfunktionen nicht. Keine dieser Quellen wurde hier geändert.

Weitere Informationen: `README.md`, Abschnitt „Voraussetzungen und offene Punkte für die Plattform“.
