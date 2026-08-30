# Template-Modell

Templates und Capabilities werden als Verzeichnisse im Repo gepflegt und mit
der `skip`-CLI validiert und in Cluster-Ressourcen gerendert. Das Verzeichnis
ist die einzige Quelle — die Cluster-Objekte werden daraus generiert.

![Template-Pipeline](diagrams/template-pipeline.svg)

## Aufbau eines Templates

```
templates/openwebui/
├── template.yaml   # skip.io/v1alpha1 AppTemplate
├── rgd.yaml        # KRO ResourceGraphDefinition (was deployt wird)
└── README.md       # Markdown-Beschreibung für den Katalog
```

`template.yaml` folgt der Kubernetes-Konvention: Identität unter `metadata`
(Name, Version, Autor, Kategorien), Verhalten unter `spec`:

| Feld | Bedeutung |
| --- | --- |
| `spec.configuration.schema` | Inline-JSON-Schema für die Nutzereingaben |
| `spec.resources.file` | Verweis auf die RGD im Template-Verzeichnis |
| `spec.capabilities` | Angeforderte Plattformdienste (`uses` + Ziel-`specField`) |
| `spec.formHints` | Reihenfolge, Labels, versteckte Felder im Deploy-Formular |
| `spec.provisioning.tokenSecrets` | Vom Backend generierte Zufalls-Secrets |
| `spec.description` / `spec.logo` | Katalog-Darstellung (Datei oder inline) |

## Validierung

`skip template validate` (bzw. `make validate-templates`) prüft neben dem
Meta-Schema auch die Konsistenz *zwischen* den Dateien:

- Jedes Feld im Konfigurations-Schema muss im Instanz-Spec der RGD existieren.
- Jedes injizierte Feld (Capabilities, Token-Secrets) muss im Instanz-Spec
  existieren und darf nur einmal belegt werden.
- Dateiverweise dürfen das Template-Verzeichnis nicht verlassen.

## Capabilities

Eine Capability beschreibt einen geteilten Dienst über einen
Interface-Namen (`provides: llm`) und ein Binding (`baseUrl` + optionales
API-Key-Secret). Templates fordern das Interface an, nicht den konkreten
Dienst — welcher Dienst `llm` bereitstellt, entscheidet die Plattform:

```yaml
# templates/openwebui/template.yaml
spec:
  capabilities:
    - uses: llm
      specField: llm
```

Beim Deploy injiziert das Backend `{baseUrl, apiKeySecretRef}` in das
angegebene Instanz-Spec-Feld und kopiert den API-Key als Secret in den
App-Namespace (mit `ownerReference` auf die Instanz, wird also mit ihr
aufgeräumt).

## Ausrollen

```sh
make capabilities   # rendert capabilities/*/ und wendet sie an
make templates      # rendert templates/*/ (RGD + Katalogeintrag) und wendet sie an
```

Beide Targets nutzen `skip … render | kubectl apply -f -`. Der
`templateRef` des Katalogeintrags wird dabei aus der RGD abgeleitet — es
gibt keine doppelt gepflegten Metadaten.
