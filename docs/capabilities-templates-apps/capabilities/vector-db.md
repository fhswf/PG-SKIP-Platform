# Vektordatenbank (`vector-db` / Qdrant)

Die Capability `vector-db` (`plugins/capabilities/qdrant`) stellt Anwendungen isolierte Collections in der zentralen Qdrant-Vektordatenbank für RAG- und Similarity-Search-Anwendungen bereit.

---

## Funktionsumfang

- **Vorab-Erzeugung von Collections**: Das Plugin legt pro Claim die unter `spec.properties.collections` definierten Collections mit dem Namensschema `<namespace>_<claim>_<name>` an.
- **Collection-basiertes JWT-RBAC**: Das Plugin signiert mit dem Qdrant-Master-Key ein HS256-JWT, das Lese- und Schreibzugriff (`rw`) ausschließlich auf die eigenen Collections erlaubt. Das Anlegen weiterer Collections durch die App ist unterbunden.
- **Secret-Übergabe**: Das Secret `<claim>-credentials` enthält die Schlüssel `endpoint`, `api-key` (das signierte JWT) und `collection-prefix`.

---

## Verwendung im `AppTemplate`

```yaml
spec:
  capabilities:
    - name: vectors
      type: vector-db
      class: standard
      properties:
        collections:
          - name: docs
            size: 1024        # Vektordimension des Embedding-Modells
            distance: Cosine  # Cosine | Dot | Euclid | Manhattan

  components:
    - name: app
      bindings:
        - capability: vectors
          env:
            endpoint: QDRANT_URL
            credential: QDRANT_API_KEY
            collectionPrefix: QDRANT_COLLECTION_PREFIX
```

Der vollständige Collection-Name innerhalb der Anwendung ergibt sich aus `<QDRANT_COLLECTION_PREFIX><name>`. `size` und `distance` bestehender Collections lassen sich nachträglich nicht ändern.

---

## Erreichbarkeit und Konfiguration

- **Cluster-intern**: REST-API unter `http://skip-qdrant.skip-infra.svc.cluster.local:6333`, gRPC unter Port `6334`.
- **Lokal**: Dashboard unter `http://qdrant.localhost:8080/dashboard`.
- **Operator-Key**: `capability-operator.secret.qdrantApiKey` muss mit `qdrant.auth.apiKey` übereinstimmen.
