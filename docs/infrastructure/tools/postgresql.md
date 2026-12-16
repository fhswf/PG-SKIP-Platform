# PostgreSQL

## Link zur offiziellen Doku

<https://www.postgresql.org/docs/17/>

## Allgemeine Information

Relationale Datenbank, hier in Version 17.

## Aufgabe innerhalb der SKIP-Plattform

Eine gemeinsame Instanz mit je einer Datenbank und einem eigenen Login:

| Datenbank | Nutzer der Daten | Secret |
|---|---|---|
| `authentik` | Authentik | `skip-postgres-authentik` |
| `litellm` | LiteLLM | `skip-postgres-litellm` |
| `skipapi` | für `skip-api` angelegt | `skip-postgres-skipapi` |

## Einbindung und Zusammenspiel

Die Dienste erreichen die Datenbank unter `skip-postgres-headless:5432` im Namespace `skip-infra`.

## Konfiguration im Repository

- `deploy/charts/postgres/`: eigenes Chart (StatefulSet)
- `deploy/infra/postgres/values.yaml`: Datenbanken, Speicher (8 Gi), Ressourcen

!!! warning "Neue Datenbanken"
    Das Anlegeskript läuft nur beim ersten Start mit leerem Speicher. Eine später in `values.yaml` ergänzte Datenbank muss von Hand angelegt werden.

## Betrieb und Fehlerdiagnose

```bash
kubectl -n skip-infra logs statefulset/skip-postgres
kubectl -n skip-infra exec -it skip-postgres-0 -- psql -U postgres -c '\l'
```

Sicherung (ein automatisches Backup gibt es nicht):

```bash
kubectl -n skip-infra exec skip-postgres-0 -- pg_dumpall -U postgres > skip-postgres.sql
```

Die Datei enthält alle Daten und gehört nicht ins Repository.
