# Template erstellen & konfigurieren

Ein Template wird vollständig deklarativ über eine `template.yaml` gemäß [Aufbau & Schema](structure.md) definiert. Anpassungen am Backend- oder Frontend-Code sowie eigene KRO-ResourceGraphDefinitions sind nicht erforderlich.

---

## Schritt 1: Verzeichnis anlegen

```bash
mkdir -p templates/streamlit
```

---

## Schritt 2: `template.yaml` erstellen

Beispiel einer Anwendung mit Ressourcen-Profilen, persistentem Speicher und optionaler LLM-Capability:

```yaml
apiVersion: platform.skip.io/v1alpha1
kind: AppTemplate

metadata:
  name: streamlit

spec:
  displayName: Streamlit App
  summary: Interaktive Data-Apps mit Streamlit
  version: 0.1.0
  author: Team Data

  categories: [data-science]
  tags: [python, streamlit, dashboard]

  description:
    format: markdown
    inline: |
      Eine Streamlit-Instanz mit persistentem Arbeitsverzeichnis.

  parameters:
    - name: size
      displayName: Größe
      type: enum
      default: small
      values:
        - name: small
          displayName: Small (0.5 CPU, 1 GiB)
          cpu: 500m
          memory: 1Gi
        - name: medium
          displayName: Medium (1 CPU, 2 GiB)
          cpu: "1"
          memory: 2Gi
    - name: storageSize
      displayName: Speicher
      type: string
      pattern: "^[0-9]+(Mi|Gi)$"
      default: 1Gi
    - name: llmAccess
      displayName: LLM-Zugang
      description: OPENAI_* Variablen für das Plattform-Gateway setzen
      type: boolean
      default: false

  capabilities:
    - name: llm
      type: llm-access
      class: standard
      when: ${parameters.llmAccess}
      properties:
        models: [mistral-small]

  components:
    - name: streamlit
      image: ghcr.io/example/streamlit-app:1.0
      ports:
        - name: http
          containerPort: 8501
      expose:
        - name: web
          type: http
          port: http
      env:
        - name: STREAMLIT_SERVER_HEADLESS
          value: "true"
      resources:
        requests:
          cpu: ${parameters.size.cpu}
          memory: ${parameters.size.memory}
        limits:
          cpu: ${parameters.size.cpu}
          memory: ${parameters.size.memory}
      storage:
        size: ${parameters.storageSize}
        mountPath: /app/data
      bindings:
        - capability: llm
          env:
            endpoint: OPENAI_BASE_URL
            credential: OPENAI_API_KEY
```

---

## Einbindung von Capabilities und mehreren Komponenten

- **LLM-Zugang**: Siehe [LLM-Gateway (`llm-access`)](../capabilities/llm-access.md).
- **Vektordatenbank**: Siehe [Vektordatenbank (`vector-db`)](../capabilities/vector-db.md).
- **Mehrere Komponenten**: Zusätzliche Dienste (z. B. PostgreSQL) werden als weitere Einträge in `spec.components` ergänzt und über `${components.<name>.host}` sowie `${components.<name>.ports.<port>}` adressiert (Beispiel: [Open WebUI](../apps/openwebui.md)).

---

## Schritt 3: Validieren und testen

1. **Katalog neu einlesen**:
```bash
curl -X POST -H 'X-User: dev@skip.de' http://api.localhost:8080/api/templates/reload
curl -s -H 'X-User: dev@skip.de' http://api.localhost:8080/api/templates/streamlit | jq .parameters
```
2. **Automatisierte Schema-Tests ausführen**: `make test` prüft sämtliche `template.yaml`-Dateien unter `templates/` auf gültige Syntax, Bindings und Port-Referenzen.
3. **Deployment im Cluster prüfen**:
```bash
kubectl get applications.kro.run,claims -n team-data
kubectl get all,pvc -n team-data -l app.kubernetes.io/part-of=<app-name>
```
