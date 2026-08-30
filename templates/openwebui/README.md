# Open WebUI

A managed [Open WebUI](https://openwebui.com) instance — a chat interface for
the platform's language models.

The app is automatically connected to the platform LLM gateway (LiteLLM):
the deployment requests the `llm` capability, and the platform injects the
gateway URL and an API key at deploy time. All models configured in the
gateway are available in the chat.
