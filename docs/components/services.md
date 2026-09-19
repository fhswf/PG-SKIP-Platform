# Shared Services: MinIO & LiteLLM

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
- **Datensätze & Artefakte**: Speichern von Trainingsdaten, CSVs, Parquet-Dateien und Modellergebnissen aus Notebooks.
- **Modell-Gewichte**: Persistierung von ML- und Deep-Learning-Modellen.
- **Backups**: Zentrale Zwischenablage für exportierte Artefakte.

### Anbindung
- **Betrieb**: MinIO wird vom Infrastruktur-Repository bereitgestellt (`StatefulSet`, Persistenz, Zugangsdaten, Domain). Endpunkt und Credentials kommen aus dessen Secret-Management, nicht aus diesem Repository.
- **Nutzung**: Workloads sprechen MinIO über gängige S3-SDKs (z. B. `boto3`, `s3fs`) mit dem von der Infrastruktur vorgegebenen Endpunkt an.
- **Status**: Es gibt derzeit keine Capability für Objektspeicher im `capability-operator` und keine lokale MinIO-Instanz im Dev-Cluster.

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

1. Das Template fordert die Capability an, z. B. in `templates/openwebui/template.yaml`:
   ```yaml
   spec:
     capabilities:
       - uses: llm
         specField: llm
   ```
2. `skip-api` legt beim Deploy einen `CapabilityClaim` (`spec.type: llm-access`) im App-Namespace an.
3. Der `capability-operator` erzeugt über `LITELLM_BASE_URL`/`LITELLM_MASTER_KEY` einen virtuellen LiteLLM-Key für genau diesen Claim, schreibt ihn als Secret in den App-Namespace und setzt `status.binding.endpoint` sowie die `Ready`-Condition.
4. Die Anwendung erhält Gateway-URL und Secret-Referenz im angegebenen Instanz-Feld (`llm`). Welche Umgebungsvariablen daraus werden, legt die `rgd.yaml` des Templates fest – Open WebUI mappt `${schema.spec.llm.baseUrl}` auf `OPENAI_API_BASE_URL` und den Secret-Key auf `OPENAI_API_KEY`.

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

## 🧪 3. Lokale Entwicklung ohne Shared Services

Im lokalen k3d-Cluster läuft **kein** LiteLLM und kein MinIO. Die `LITELLM_*`-Werte in `deploy/local/.env` (aus `.env.example`) sind Dummy-Werte; `CapabilityClaim`s bleiben dann bei `Ready=False` mit Reason `ProvisioningFailed`, bis ein erreichbares Gateway konfiguriert ist. Das ist lokal erwartet und kein Fehler des Operators.

Um gegen ein echtes Gateway zu entwickeln:

1. `LITELLM_BASE_URL`, `LITELLM_MASTER_KEY` (und ggf. `LITELLM_PUBLIC_BASE_URL`) in `deploy/local/.env` auf eine erreichbare LiteLLM-Instanz setzen.
2. Skaffold mit Ctrl-C beenden und `make dev` neu starten – Kustomize generiert das Secret `platform-env` neu.
3. Prüfen: `kubectl get claims -A` sollte `Ready=True` zeigen; die Ursache bei Fehlern liefert `kubectl logs -n platform-system deploy/capability-operator`.

Leichtgewichtige lokale Instanzen als Entwicklungs-Fixtures (etwa unter `deploy/local/dependencies/`) sind laut [Repository-Grenze](../architecture/repository-boundary.md) erlaubt, existieren aber derzeit nicht.
