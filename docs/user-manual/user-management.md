# Benutzerkonfiguration (Authentik)

Die Verwaltung von Benutzerkonten, Passwörtern und globalen Gruppen erfolgt ausschließlich über den Identity Provider **Authentik**.

---

## Zero-Password-Policy

Das Plattform-Frontend (`skip-web`) und das Backend (`skip-api`) speichern oder verarbeiten zu keinem Zeitpunkt Benutzerpasswörter.

- Die Anmeldung erfolgt vollständig über **OpenID Connect (OIDC)** im Browser gegen Authentik.
- Nach erfolgreichem Login erhält die Plattform ein kryptografisch signiertes JWT (Bearer-Token) mit Benutzername, E-Mail-Adresse und Gruppenmitgliedschaften.
- Funktionen wie Passwort-Reset, Zwei-Faktor-Authentifizierung oder Anbindung externer Verzeichnisdienste (LDAP, Active Directory, Upstream-OIDC/SAML) werden zentral in Authentik konfiguriert.

---

## Voreingestellte Konten (Lokale Umgebung)

In der lokalen Entwicklungsumgebung (`make install-authentik`) legt ein Blueprint folgende Konten automatisch an:

| Benutzername | Passwort | Zugewiesene Gruppen | Rolle |
| :--- | :--- | :--- | :--- |
| `akadmin` | `AdminPw` | `authentik Admins`, `skip-admins` | Plattform- und Authentik-Administrator |
| `max.mustermann` | `Start123!` | `team-data` | Regulärer Benutzer mit Zugriff auf `team-data` |

Zugriff auf die Authentik-Administration lokal: [http://auth.localhost:8080/if/admin/](http://auth.localhost:8080/if/admin/).

---

## Neuen Benutzer in Authentik anlegen

1. Authentik Admin-Oberfläche öffnen (`/if/admin/`) und als Administrator anmelden.
2. Zu **Directory** $\rightarrow$ **Users** navigieren und **Create** wählen.
3. **Username** (z. B. `erika.musterfrau`), **Name** und **Email** eintragen.
4. Den neu angelegten Benutzer öffnen, den Reiter **Password** wählen und ein Initialpasswort setzen.
5. Optional unter **Groups** eine globale Gruppe zuweisen (z. B. `team-data` oder `skip-admins`).

Der Benutzer kann sich unmittelbar danach an der SKIP Plattform anmelden und über die Benutzersuche in App-Freigaben sowie Teams ausgewählt werden.

---

## Gruppen- und Berechtigungsmodell

In Authentik existieren drei funktional getrennte Gruppentypen:

```mermaid
graph TD
    subgraph Authentik["Authentik Identity Provider"]
        subgraph Global["1. Globale Gruppen"]
            AdminGrp["skip-admins<br/>(Plattform-Administratoren)"]
            TenantGrp["team-data<br/>(Feste Namespaces / Institute)"]
        end
        subgraph Apps["2. Dynamische App-Gruppen"]
            AppGrp["app-user-max-jupyter<br/>(App-Sharing)"]
        end
        subgraph Teams["3. Self-Service Teams"]
            TeamGrp["team-ki-forschung<br/>(type: team, owner: max.mustermann)"]
        end
    end

    AdminGrp -->|Vollzugriff| Platform["SKIP Plattform"]
    TenantGrp -->|Zusätzlicher K8s-Namespace| Platform
    AppGrp -->|Zugriff auf geteilte App| Platform
    TeamGrp -->|Kollaboration & Speicherfreigaben| Platform
```

| Gruppentyp | Namensschema | Verwaltet durch | Zweck und Berechtigung |
| :--- | :--- | :--- | :--- |
| **Globale Gruppen** | `skip-admins`, `team-data` | Authentik-Admin / Blueprint / LDAP | Plattformweite Rollen und Berechtigung für vordefinierte Kubernetes-Namespaces (`ALLOWED_NAMESPACES`). |
| **App-Gruppen** | `app-<namespace>-<name>` | `skip-api` (automatisch beim Deploy) | Freigabe einzelner App-Instanzen für weitere Benutzer. Wird beim Löschen der App entfernt. |
| **Self-Service Teams** | `team-<teamname>` | Benutzer über `skip-web` (`/teams`) | Arbeitsgruppen für Speicherfreigaben und Zusammenarbeit. Metadaten in Authentik: `type: team`, `owner: <username>`. |

### Berechtigungen nach Rolle und Namespace

| Rolle / Gruppe | Erlaubte Ziel-Namespaces | Sichtbare Anwendungen |
| :--- | :--- | :--- |
| Authentifizierter Benutzer | Persönlicher Namespace `user-<username>` (On-Demand erzeugt) | Eigene Anwendungen |
| Mitglied einer Gruppe aus `ALLOWED_NAMESPACES` | Zusätzlich der gleichnamige Gruppen-Namespace (z. B. `team-data`) | Eigene Anwendungen im jeweiligen Namespace |
| Mitglied einer App-Gruppe `app-<ns>-<name>` | Keine zusätzliche Deploy-Berechtigung | Freigegebene Anwendung (lesend, kein Löschen) |
| Mitglied von `skip-admins` | Alle Namespaces | Alle Anwendungen mit Owner-Rechten |
