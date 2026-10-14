# Identity & Rollenverwaltung Demo

Dieses Template stellt eine Webanwendung bereit, die das interne Rollen- und Identitätsmanagement über Authentik und die `identity`-Capability demonstriert.

## Rollen

Die Anwendung unterscheidet drei Berechtigungsstufen:

- **Entwickler (`developer`)**: Vollzugriff auf alle Bereiche, System-Konfiguration und Live-Debugging. Der Ersteller der App erhält beim Deploy automatisch diese Rolle.
- **Nutzer (`user`)**: Darf anwendungsspezifische Workflows konfigurieren und Daten verwalten.
- **Beobachter (`viewer`)**: Nur-Lese-Zugriff auf Berichte, Dashboards und Exporte.

## Freigabe & Rollenvergabe

Über den Button **Teilen** in der Deployments-Übersicht können Mitglieder mit einer spezifischen Rolle eingeladen werden. Standardmäßig wird die Rolle mit den geringsten Rechten (`viewer`) vorausgewählt.
