# Identity Demo Application

Eine Beispielanwendung zur Demonstration der `identity`-Capability der SKIP-Plattform mit interner Rollentrennung:
- **Entwickler (`developer`)**: Vollzugriff inkl. System-Konfiguration und Debug-Tools
- **Nutzer (`user`)**: Konfiguration und Bearbeitung von Arbeitsbereichen
- **Beobachter (`viewer`)**: Nur-Lese-Zugriff auf Auswertungen und Dashboards

## Funktionsweise

Die Anwendung erhält über die SKIP-Plattform per Capability-Binding folgende Umgebungsvariablen:
- `OIDC_ISSUER`: OIDC-Issuer der Anwendung in Authentik (z. B. `http://auth.apps.localhost:8080/application/o/<slug>/`)
- `OIDC_CLIENT_ID`: Client-ID des zugehörigen OAuth2/OIDC-Providers
- `OIDC_CLIENT_SECRET`: Client-Secret des Providers
- `OIDC_REDIRECT_URI`: Registrierte Redirect-URI (z. B. `http://<app>.<ns>.apps.localhost:8080/auth/callback`)

Der Benutzer wird bei Erstaufruf über den OIDC-Code-Flow authentifiziert. Das ausgestellte ID-Token enthält über den Scope `roles` die dem Benutzer in SKIP zugewiesene Anwendungsrolle im Claim `roles: ["<role>"]`.
