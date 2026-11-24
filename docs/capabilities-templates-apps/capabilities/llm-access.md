# LLM-Gateway (`llm-access` / LiteLLM)

Die Capability `llm-access` (`plugins/capabilities/litellm`) stellt Anwendungen einen isolierten, OpenAI-kompatiblen Zugang zum Plattform-LLM-Gateway ([LiteLLM](https://www.litellm.ai/)) bereit.

---

## Funktionsumfang

- **Virtuelle API-Keys**: Pro `CapabilityClaim` erzeugt das Plugin einen eigenen virtuellen LiteLLM-Key, beschränkt auf die im Claim angeforderten Modelle (`spec.properties.models`).
- **Secret-Übergabe**: Der Operator schreibt `endpoint` und `api-key` in das Kubernetes-Secret `<claim>-credentials` im App-Namespace.
- **Automatisches Widerrufen**: Beim Löschen der Anwendung wird der Claim entfernt und das Plugin widerruft den virtuellen Key in LiteLLM.

---

## Verwendung im `AppTemplate`

```yaml
spec:
  capabilities:
    - name: llm
      type: llm-access
      class: standard
      properties:
        models: [mistral-small, mistral-large]

  components:
    - name: app
      bindings:
        - capability: llm
          env:
            endpoint: OPENAI_API_BASE_URL
            credential: OPENAI_API_KEY
```

---

## Nutzung in der Anwendung (Python / OpenAI SDK)

```python
import os
from openai import OpenAI

client = OpenAI(
    base_url=os.environ["OPENAI_API_BASE_URL"],
    api_key=os.environ["OPENAI_API_KEY"],
)

response = client.chat.completions.create(
    model="mistral-small",
    messages=[{"role": "user", "content": "Erkläre das KRO-Prinzip auf Kubernetes."}],
)
print(response.choices[0].message.content)
```

---

## Operator-Konfiguration (`platform-env`)

| Variable | Bedeutung |
| :--- | :--- |
| `LITELLM_BASE_URL` | Cluster-interne URL des LiteLLM-Gateways für den Operator |
| `LITELLM_MASTER_KEY` | Master-Key zum Erzeugen und Widerrufen virtueller Keys |
| `LITELLM_PUBLIC_BASE_URL` | Optionaler Endpunkt, der in `<claim>-credentials` geschrieben wird (Standard: `LITELLM_BASE_URL`) |
