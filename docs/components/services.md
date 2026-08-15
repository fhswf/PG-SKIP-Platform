# Begleitende Plattform-Dienste: MinIO & LiteLLM

Neben der Control Plane (`skip-api`) und der Benutzeroberfläche (`skip-web`) stellt die SKIP-Plattform standardmäßig zentrale Basisinfrastruktur-Dienste bereit. Diese stehen allen deployten Workloads und Benutzern zur Verfügung.

---

## 🪣 1. MinIO (S3-kompatibler Objektspeicher)

[MinIO](https://min.io/) ist ein extrem performanter, Kubernetes-nativer S3-kompatibler Objektspeicher.

### Einsatzzweck in SKIP
- **Datensätze & Artefakte**: Speichern von Trainingsdaten, CSVs, Parquet-Dateien und Modellergebnissen aus Notebooks.
- **Modell-Gewichte**: Persistierung von ML- und Deep-Learning-Modellen.
- **Backups**: Zentrale Zwischenablage für exportierte Artefakte.

### Deployment-Konfiguration
- **Ressourcen**: Liegen in [`infra/deploy/services/minio/`](file:///home/stefan/Schreibtisch/Git/PG-SKIP-Platform/infra/deploy/services/minio).
- **Art**: `StatefulSet` mit persistentem Volume.
- **Ports & Zugriff**:
  - `9000`: S3 API Endpoint (`http://localhost:9000` oder clusterintern `http://minio.platform-system.svc.cluster.local:9000`)
  - `9001`: MinIO Web Console (`http://localhost:9001`)

### Standard-Zugangsdaten (Lokal)
| Parameter | Wert |
| :--- | :--- |
| **Root User** | `minioadmin` |
| **Root Password** | `minioadmin` |

---

## 🤖 2. LiteLLM (KI & LLM Gateway)

[LiteLLM](https://www.litellm.ai/) fungiert als universeller OpenAI-kompatibler Proxy für über 100 verschiedene Large Language Models (LLMs).

### Einsatzzweck in SKIP
- **Einheitliche Schnittstelle**: Data Scientists und Entwickler können in ihren Notebooks und Apps denselben API-Standard nutzen – unabhängig davon, ob im Hintergrund OpenAI, Anthropic Claude, Google Gemini, Ollama oder vLLM läuft.
- **Zentrales Key-Management**: API-Schlüssel für externe Anbieter werden zentral im Cluster hinterlegt, anstatt sie in jedem einzelnen Notebook konfigurieren zu müssen.
- **Rate-Limiting & Budgetierung**: Kontrolle von Token-Verbrauch und Zugriffsberechtigungen.

### Deployment-Konfiguration
- **Ressourcen**: Liegen in [`infra/deploy/services/litellm/`](file:///home/stefan/Schreibtisch/Git/PG-SKIP-Platform/infra/deploy/services/litellm).
- **Art**: `Deployment` mit ConfigMap.
- **Port & Zugriff**:
  - `4000`: OpenAI-kompatible API (`http://litellm.platform-system.svc.cluster.local:4000`)

### Beispiel-Nutzung in einem Jupyter Notebook:

```python
from openai import OpenAI

# Anbindung über das SKIP LiteLLM Gateway
client = OpenAI(
    base_url="http://litellm.platform-system.svc.cluster.local:4000/v1",
    api_key="sk-local-dev"
)

response = client.chat.completions.create(
    model="gpt-4o-mini",
    messages=[{"role": "user", "content": "Erkläre mir das KRO-Prinzip auf Kubernetes in zwei Sätzen."}]
)

print(response.choices[0].message.content)
```

---

## 📂 Kustomize Einbindung

Beide Dienste sind in der Basis-Kustomization (`infra/deploy/base/kustomization.yaml`) definiert und werden bei jedem Cluster-Setup automatisch im Namespace `platform-system` hochgefahren.
