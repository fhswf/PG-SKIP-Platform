# LiteLLM

## Link zur offiziellen Doku

<https://docs.litellm.ai/>

## Allgemeine Information

LiteLLM ist ein Gateway: Anwendungen sprechen eine OpenAI-kompatible Schnittstelle an, LiteLLM leitet an das jeweilige Modell weiter.

## Aufgabe innerhalb der SKIP-Plattform

Apps erhalten über die Fähigkeit `llm-access` Zugang zu Sprachmodellen. Der `capability-operator` legt dafür Zugangsschlüssel in LiteLLM an.

## Einbindung und Zusammenspiel

- Daten liegen in der gemeinsamen [PostgreSQL](postgresql.md) (Datenbank `litellm`).
- Die Anmeldung an der Oberfläche läuft über [Authentik](authentik.md). Mitglieder der Gruppe `skip-admins` sind `proxy_admin`, alle anderen dürfen nur lesen.
- Modelle werden in der Oberfläche gepflegt und in der Datenbank gespeichert.

!!! todo "Offen"
    Welche Modelle hinterlegt sind, steht nicht im Repository.

## Konfiguration im Repository

| Pfad | Inhalt |
|---|---|
| `deploy/infra/litellm/app.yaml` | Chart `litellm-helm` |
| `deploy/infra/litellm/values.yaml`, `env/prod.yaml` | Einstellungen, Host, Rollen |
| `deploy/charts/platform-config/templates/litellm-sso.yaml` | SSO-Client |

`LITELLM_SALT_KEY` verschlüsselt gespeicherte Zugangsdaten. Er darf nicht mehr geändert werden, sobald Modelle gespeichert sind.

## Betrieb und Fehlerdiagnose

```bash
kubectl -n skip-infra logs deploy/skip-litellm
```

Änderungen an der SSO-ConfigMap starten den Pod nicht neu. Dafür `skip/sso-config-rev` in `values.yaml` bzw. `env/prod.yaml` hochzählen.
