Template bis Deployment Pipeline:

```mermaid
graph LR
    T[Template] -->|build_spec| A[ApplicationSpec]
    A -->|compile| C[CompiledApplication]
    C -->|render| R[RenderedApp]
    R -->|deploy| D[Deployment]
```

### ```build_spec()```

Übersetzt eine einfache Benutzerkonfiguration in eine vollständige Anwendungsbeschreibung.

Beispiel:

```python
spec = AiChatTemplate.build_spec(
    application_name="MyChatApp",
    config={
        "web_ui": "MyChatAppUI",
        "storage_size": "20Gi"
    }
)
```
Die generierte Spezifikation sieht dann wie folgt aus:

```python
ApplicationSpec(
    name="MyChatApp",
    components=[
        ComponentSpec(
            name="gateway",
            component_type="litellm",
            config={...},
        ),
        ComponentSpec(
            name="chat",
            component_type="open-webui",
            config={...},
        ),
    ],
    bindings=[
        BindingSpec(
            consumer="chat",
            requirement="llm",
            provider="gateway",
            provision="default",
        ),
    ],
)
```

### ```compile()```

Prüft und normalisiert die zuvor generierte ```ApplicationSpec```.

Dabei passiert Folgendes:
- Komponenten werden gegen die Registry aufgelöst
- Komponentenkonfigurationen werden validiert
- Abhängigkeiten (Plattform Services) auflösen
- Ungültige Konfigurationen ablehnen

Aus:

```python
ComponentSpec(
    component_type="open-webui",
    config={"replicase": 1}
)
```

generiert der Compiler dann ungefähr:

```python
CompiledComponent(
    instance_name="chat",
    component_type=OpenWebUI,
    config=OpenWebUIConfig(replicas=1),
)
```

Die Ausgabe ist eine validierte interne Darstellung unabhängig von jeglicher Plattform wie docker oder k8s.

### ```render()```

Übersetzt die kompilierte Anwendung für bestimmtes Zielsystem.

Dabei werden beispielsweise ergänzt:

- Namespace
- Kubernetes-Service-Namen
- Cluster-Domain
- Secret-Referenzen
- Images
- Jinja-Templates
- Labels und Annotationen.

```python
result = kubernetes_renderer.render(
    compiled,
    context=kubernetes_context,
)
```

Das Ergebnis kann sein: 

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: chat
  namespace: team-a
---
apiVersion: v1
kind: Service
metadata:
  name: gateway
```