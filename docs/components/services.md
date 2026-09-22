# Shared Services: MinIO & LiteLLM

!!! info "Authentik"
    Der Identity Provider Authentik ist ebenfalls ein Shared Service mit lokaler Dev-Fixture (`make install-authentik`); er hat eine eigene Seite: [Identity & SSO (Authentik)](authentik.md).

Neben der Control Plane (`skip-api`), der Benutzeroberfläche (`skip-web`) und dem `capability-operator` nutzt die SKIP-Plattform zentrale Basisdienste, die **nicht Teil dieses Repositorys** sind: einen S3-kompatiblen Objektspeicher (MinIO) und ein LLM-Gateway (LiteLLM). Sie werden als *Shared Services* vom Infrastruktur-Repository betrieben; diese Seite beschreibt, **wie die Plattform sie konsumiert**.

!!! info "Zuständigkeit"
    Gemäß der [Aufteilung zwischen Plattform- und Infrastruktur-Repository](../architecture/repository-boundary.md) verantwortet dieses Repository, *was* die Software zum Betrieb braucht; das Infrastruktur-Repository verantwortet, *wo und wie* sie betrieben wird – inklusive MinIO, LiteLLM, deren Persistenz, Secrets und Domains. In diesem Repository gibt es deshalb keine Manifeste mehr für diese Dienste, und `make init-local` startet sie nicht.

```mermaid
graph LR
    subgraph Platform["Plattform-Repository (dieses Repository)"]
        Web["skip-web"]
        Api["skip-api"]
        Claim["CapabilityClaim"]
        Op["capability-operator"]
        Apps["App-Instanzen<br/>(z. B. Open WebUI, Notebooks)"]
    end

    subgraph Infra["Infrastruktur-Repository (Shared Services)"]
        LiteLLM["LiteLLM<br/>(LLM-Gateway)"]
        MinIO["MinIO<br/>(S3-Objektspeicher)"]
    end

    Web -- "LITELLM_API_KEY<br/>(Secret platform-env)" --> LiteLLM
    Api -- "Capability llm<br/>aus template.yaml" --> Claim
    Claim --> Op
    Op -- "LITELLM_BASE_URL + LITELLM_MASTER_KEY<br/>legt virtuelle Keys an" --> LiteLLM
    Op -- "Key als Secret<br/>im App-Namespace" --> Apps
    Apps --> LiteLLM
    Apps -.-> MinIO
```

---

## 🪣 1. MinIO (S3-kompatibler Objektspeicher)

[MinIO](https://min.io/) ist ein extrem performanter, Kubernetes-nativer S3-kompatibler Objektspeicher.

### Einsatzzweck in SKIP
- **Benutzer-Home-Verzeichnis**: Jeder Benutzer erhält einen isolierten Bereich (`home/<username>/`) für persönliche Skripte, Notizbücher und Arbeitsdaten.
- **Dateifreigabe (Sharing)**: Gezielte Freigabe von Dateien oder Ordnern an andere Benutzer oder Authentik-Gruppen über `/api/storage/shares`.
- **Datensätze & Artefakte**: Speichern von Trainingsdaten, CSVs, Parquet-Dateien und Modellergebnissen aus Notebooks.
- **Modell-Gewichte**: Persistierung von ML- und Deep-Learning-Modellen.

### Anbindung
- **Betrieb**: MinIO wird vom Infrastruktur-Repository bereitgestellt (`StatefulSet`, Persistenz, Zugangsdaten, Domain). Endpunkt und Credentials kommen aus dessen Secret-Management.
- **Lokale Dev-Fixture**: Für lokale Tests steht eine Dev-Fixture unter `deploy/local/dependencies/minio/` bereit, die über `make install-minio` im Namespace `minio` gestartet wird (Console: [http://minio.localhost:8080](http://minio.localhost:8080), S3-API: `http://s3.localhost:8080`).
- **Nutzung**: `skip-api` verwaltet Home-Präfixe und Freigaben über `/api/storage`. Workloads greifen über gängige S3-SDKs (z. B. `boto3`, `s3fs`) mit den bereitgestellten Umgebungsvariablen (`S3_ENDPOINT_URL`, `S3_BUCKET_NAME`) darauf zu.

---

## 🤖 2. LiteLLM (KI & LLM Gateway)

[LiteLLM](https://www.litellm.ai/) fungiert als universeller OpenAI-kompatibler Proxy für über 100 verschiedene Large Language Models (LLMs).

### Einsatzzweck in SKIP
- **Einheitliche Schnittstelle**: Data Scientists und Entwickler können in ihren Notebooks und Apps denselben API-Standard nutzen – unabhängig davon, ob im Hintergrund OpenAI, Anthropic Claude, Google Gemini, Ollama oder vLLM läuft.
- **Zentrales Key-Management**: API-Schlüssel für externe Anbieter werden zentral im Gateway hinterlegt; Anwendungen erhalten pro Instanz einen eigenen virtuellen Key.
- **Rate-Limiting & Budgetierung**: Kontrolle von Token-Verbrauch und Zugriffsberechtigungen.

### Wie die Plattform LiteLLM konsumiert

Das Gateway selbst wird vom Infrastruktur-Repository betrieben. Dieses Repository liefert nur die Konfiguration und den Operator, der es benutzt:

| Variable (Secret `platform-env`) | Verbraucher | Bedeutung |
| :--- | :--- | :--- |
| `LITELLM_API_KEY` | `skip-web` | Wird per `envFrom` an das Frontend durchgereicht |
| `LITELLM_BASE_URL` | `capability-operator` | URL, über die der Operator das Gateway erreicht (intern) |
| `LITELLM_MASTER_KEY` | `capability-operator` | Master-Key, mit dem der Operator virtuelle Keys anlegt |
| `LITELLM_PUBLIC_BASE_URL` (optional) | `capability-operator` | Endpunkt, der den Anwendungen mitgeteilt wird (Standard: `LITELLM_BASE_URL`) |

Die Werte liegen lokal in `deploy/local/.env` und werden von Kustomize (`deploy/local/kustomization.yaml`) zum Secret `platform-env` im Namespace `platform-system` generiert; `skip-web` und `capability-operator` binden dieses Secret per `envFrom` ein.

**Ablauf beim Deploy einer App mit LLM-Zugang:**

1. Das Template fordert die Capability an und bindet sie an Umgebungsvariablen, z. B. in `templates/openwebui/template.yaml`:
   ```yaml
   spec:
     capabilities:
       - name: llm
         type: llm-access
         class: standard
         properties:
           models: [mistral-small, mistral-large]
     components:
       - name: open-webui
         bindings:
           - capability: llm
             env:
               endpoint: OPENAI_API_BASE_URL
               credential: OPENAI_API_KEY
   ```
2. `skip-api` legt beim Deploy den `CapabilityClaim` `<app>-llm` (`spec.type: llm-access`) im App-Namespace an, mit `ownerReference` auf die Application-Instanz.
3. Der `capability-operator` erzeugt über `LITELLM_BASE_URL`/`LITELLM_MASTER_KEY` einen virtuellen LiteLLM-Key für genau diesen Claim, schreibt ihn zusammen mit dem Endpoint in das Secret `<app>-llm-credentials` (Schlüssel `api-key` und `endpoint`) und setzt `status.binding` sowie die `Ready`-Condition.
4. Die Application-Instanz enthält die Bindings bereits als `env`-Einträge mit `secretKeyRef` auf dieses Secret; der Pod startet, sobald das Secret existiert. Welche Variablennamen die App bekommt, bestimmt allein das Template.

```bash
# Claims und ihren Status anzeigen
kubectl get claims -A
```

### Beispiel-Nutzung in einem Jupyter Notebook:

Endpunkt und Key stammen aus dem Capability-Binding bzw. dem vom Operator angelegten Secret und werden der App über die in ihrer RGD definierten Umgebungsvariablen bereitgestellt (hier die Namen, die auch Open WebUI verwendet) – niemals fest im Code hinterlegen:

```python
import os
from openai import OpenAI

# Anbindung über das LiteLLM-Gateway der Plattform
client = OpenAI(
    base_url=os.environ["OPENAI_API_BASE_URL"],  # Gateway-Endpunkt aus dem Capability-Binding
    api_key=os.environ["OPENAI_API_KEY"],        # virtueller Key aus dem Secret des Claims
)

response = client.chat.completions.create(
    model="gpt-4o-mini",
    messages=[{"role": "user", "content": "Erkläre mir das KRO-Prinzip auf Kubernetes in zwei Sätzen."}]
)

print(response.choices[0].message.content)
```

---

## 🧪 3. Lokale Entwicklung: LiteLLM als Dev-Fixture

Für den lokalen Cluster gibt es eine leichtgewichtige LiteLLM-Instanz als Entwicklungs-Fixture (laut [Repository-Grenze](../architecture/repository-boundary.md) erlaubt, nicht mit dem produktiven Setup zu verwechseln). MinIO wird lokal weiterhin nicht bereitgestellt.

- **Installation**: `make install-litellm` (Teil von `make init-local`) installiert das offizielle Helm-Chart `oci://ghcr.io/berriai/litellm-helm` in den eigenen Namespace `litellm` – bewusst getrennt von `platform-system`, weil Skaffold diesen Namespace bei Ctrl-C löscht. Das Chart bringt ein Standalone-Postgres mit, das LiteLLM für virtuelle Keys braucht.
- **Konfiguration**: `deploy/local/dependencies/litellm/values.yaml` definiert die Modelle `mistral-small` und `mistral-large` (Provider Mistral). Master-Key und Provider-Key kommen aus `deploy/local/.env` (`LITELLM_MASTER_KEY`, `MISTRAL_API_KEY`) und landen im Secret `litellm-env`. Ist `MISTRAL_API_KEY` leer, wird die Installation mit Hinweis übersprungen.
- **Erreichbarkeit**: `http://litellm.litellm.svc.cluster.local:4000` – das ist der Default von `LITELLM_BASE_URL` in `.env.example`, den der `capability-operator` nutzt.
- **Prüfen**: `kubectl get pods -n litellm`, danach `kubectl apply -f apps/capability-operator/examples/llm-access-claim.yaml` und `kubectl get claims -A` – der Claim sollte `Ready=True` zeigen und ein Secret `my-llm-credentials` mit dem virtuellen Key anlegen.

Um stattdessen gegen ein anderes Gateway zu entwickeln, `LITELLM_BASE_URL` und `LITELLM_MASTER_KEY` in `deploy/local/.env` anpassen und `make dev` neu starten (Kustomize generiert `platform-env` neu).
