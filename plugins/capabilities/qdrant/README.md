# Capability-Plugin `vector-db` (Qdrant)

Provisioniert für `CapabilityClaim`s vom Typ `vector-db` Collections in der
zentralen Qdrant-Instanz und ein JWT, das nur auf diese Collections zugreifen
darf (Qdrant JWT-RBAC). Das Secret `<claim>-credentials` im Namespace des
Claims enthält `api-key` (das JWT), `endpoint` und `collection-prefix`.

```yaml
spec:
  type: vector-db
  properties:
    collections:
      - name: docs        # ^[a-z0-9][a-z0-9-]*$
        size: 1024        # Vektordimension
        distance: Cosine  # Cosine (Standard) | Dot | Euclid | Manhattan
```

Die Collections heißen `<namespace>_<claim>_<name>`; Workloads bilden den Namen
aus `collection-prefix` plus `name`. Ein beschränktes Token kann keine
Collections anlegen, deshalb legt das Plugin sie vorab an.

- Ändern sich `size` oder `distance` einer bestehenden Collection, meldet das
  Plugin `InvalidClaim` statt die Daten zu löschen.
- Aus dem Claim entfernte Collections bleiben bis zum Löschen des Claims
  erhalten, sind aber mit dem neuen Token nicht mehr erreichbar.
- Beim Löschen des Claims (`cleanup`) werden alle Collections mit seinem
  Präfix entfernt.
- Das Token hat kein Ablaufdatum und wird bei jedem Reconcile neu signiert;
  nach einer Rotation des Master-Keys erhalten Claims beim nächsten Reconcile
  (spätestens beim Operator-Neustart) ein gültiges Token.

Beim Start (`initialize`) prüft das Plugin per `GET /collections`, ob Qdrant
erreichbar ist und den Master-Key akzeptiert. Qdrant muss mit
`QDRANT__SERVICE__JWT_RBAC=true` laufen (siehe `deploy/infrastructure/qdrant`).

Registriert über den Entry Point `vector-db` in der Gruppe
`skip.capabilities` (siehe `pyproject.toml`).

```
src/skip_capability_qdrant/
├── capability.py   QdrantCapability: initialize/provision/cleanup, JWT, Secret-Verwaltung
└── client.py       Schlanker Client fuer die Collection-API von Qdrant
```

## Konfiguration

| Variable            | Standard                                                | Bedeutung                                  |
| ------------------- | ------------------------------------------------------- | ------------------------------------------ |
| `QDRANT_API_KEY`    | –                                                       | Master-Key von Qdrant (Pflicht), signiert auch die JWTs |
| `QDRANT_URL`        | `http://skip-qdrant.skip-infra.svc.cluster.local:6333`  | URL, über die der Operator Qdrant erreicht |
| `QDRANT_PUBLIC_URL` | Wert von `QDRANT_URL`                                   | Endpunkt, der Anwendungen mitgeteilt wird  |

## Tests

```sh
uv run --group dev pytest plugins/capabilities/qdrant
```
