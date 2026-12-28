# Qdrant

## Link zur offiziellen Doku

<https://qdrant.tech/documentation/>

## Allgemeine Information

Qdrant ist eine Vektordatenbank, etwa für die Suche nach ähnlichen Texten (RAG).

## Aufgabe innerhalb der SKIP-Plattform

Apps erhalten über die Fähigkeit `vector-db` Zugang zu einzelnen Collections.

## Einbindung und Zusammenspiel

Der `capability-operator` signiert mit dem Master-Key Zugangstokens (JWT), die auf bestimmte Collections beschränkt sind. Ohne Key meldet `vector-db` `CapabilityUnavailable`.

## Konfiguration im Repository

- `deploy/charts/qdrant/`: eigenes Chart (StatefulSet)
- `deploy/infra/qdrant/`: Werte
- `deploy/services/capability-operator/`: URL und Key

Der API-Key wird beim ersten Anlegen erzeugt und im Secret `skip-qdrant` gespeichert.

## Betrieb und Fehlerdiagnose

Das Dashboard liegt unter `/dashboard` und verlangt den API-Key.

```bash
kubectl -n skip-infra logs statefulset/skip-qdrant
```
