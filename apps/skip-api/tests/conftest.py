import os

# Feste Beispielmodelle statt LiteLLM; vor dem ersten get_catalog_service()
os.environ.setdefault("MODEL_SOURCE", "mock")
