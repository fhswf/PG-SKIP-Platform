# KRO & Kubernetes CRD-Modell

Ein zentrales Alleinstellungsmerkmal der **SKIP Plattform** ist die Nutzung von **KRO (Kube Resource Orchestrator)** in Kombination mit einer schlanken Plattform-Katalog-CRD (`AppTemplate`).

Anstatt hunderte Zeilen Helm-Charts oder prozedurale Skripte im Backend zu pflegen, nutzt SKIP standardisierte Kubernetes-Ressourcen.

---

## 🎯 Warum KRO (Kube Resource Orchestrator)?

KRO löst das klassische Problem der Kubernetes-Orchestrierung:
- **Herkömmlich**: Man schreibt entweder komplexe Kubernetes-Operatoren in Go (hoher Wartungsaufwand) oder verwendet Helm/Templates, die außerhalb des Clusters ausgeführt werden und keine Controller-Logik bieten.
- **Mit KRO**: Man definiert einen **Ressourcen-Graphen** in einfachem YAML (`ResourceGraphDefinition`). KRO übernimmt die Erzeugung der CRD, die Abhängigkeitsauflösung, das Instanziieren von Unter-Ressourcen (Deployments, Services, Ingress, PVCs) und die Statusaggregation im Cluster.

---

## 🏗️ Das Zwei-Ebenen-CRD-Modell

In SKIP arbeiten zwei Kubernetes-Ressourcentypen Hand in Hand:

```mermaid
classDiagram
    class AppTemplate {
        +String displayName
        +String summary
        +String version
        +String category
        +List~String~ tags
        +String maturity
        +TemplateRef templateRef
        +FormHints formHints
        +Provisioning provisioning
    }

    class ResourceGraphDefinition {
        +Schema schema
        +List~Resource~ resources
    }

    class JupyterNotebook_CR {
        +String variant
        +String storageSize
        +TokenSecretRef tokenSecretRef
        +Status status
    }

    AppTemplate ..> ResourceGraphDefinition : referenziert Kind
    ResourceGraphDefinition ..> JupyterNotebook_CR : definiert Schema & generiert CRD
```

---

## 1. Plattform-Katalog: `AppTemplate` (`platform.skip.de/v1alpha1`)

Die `AppTemplate`-CRD dient als **Metadaten- und UI-Katalog**. Sie enthält Informationen darüber, wie das Template in der Benutzeroberfläche dargestellt werden soll und welche Provisioning-Schritte nötig sind.

### Beispiel: `catalog.yaml` (Jupyter Notebook)

```yaml
apiVersion: platform.skip.de/v1alpha1
kind: AppTemplate
metadata:
  name: jupyternotebook
spec:
  displayName: Jupyter Notebook
  summary: Ein einfaches Jupyter Notebook Template
  version: 0.4.0
  author: Platform Team
  maintainers:
    - name: Platform Team
      email: platform@skip.de
  category: data-science
  tags: [python, notebook, analytics]
  docsUrl: https://docs.skip.de/templates/jupyter
  maturity: beta

  # Referenz auf die KRO-CRD
  templateRef:
    apiVersion: kro.run/v1alpha1
    kind: JupyterNotebook

  # Steuerung des dynamischen UI-Formulars
  formHints:
    order: [variant, storageSize]
    labels:
      variant: Umgebung
      storageSize: Speicher
    advanced: [storageSize]
    hidden: [tokenSecretRef]  # Wird automatisch vom Backend verwaltet

  # Automatisches Secret-Provisioning durch das Backend
  provisioning:
    tokenSecrets:
      - specField: tokenSecretRef
        key: token
        lengthBytes: 24
```

### Wichtige Abschnitte in `AppTemplate`:

- **`templateRef`**: Zeigt auf die KRO-Kind-Definition (z.B. `JupyterNotebook` oder `MarimoNotebook`).
- **`formHints`**:
  - `order`: Reihenfolge der Eingabefelder im UI-Formular.
  - `labels`: Benutzerfreundliche Beschriftungen.
  - `advanced`: Felder, die in einem "Erweitert"-Akkordeon eingeklappt sind.
  - `hidden`: Felder, die im UI ausgeblendet werden (z.B. Backend-generierte Token-Secrets).
- **`provisioning`**: Definiert automatische Aktionen, die das Backend vor dem Anlegen der KRO-CR ausführt (z.B. Generierung kryptografischer Token-Secrets).

---

## 2. Orchestrierung: `ResourceGraphDefinition` (`kro.run/v1alpha1`)

Die `ResourceGraphDefinition` (RGD) beschreibt die **eigentliche Anwendungs-Topologie**.

### Beispiel: `rgd.yaml` (Jupyter Notebook)

```yaml
apiVersion: kro.run/v1alpha1
kind: ResourceGraphDefinition
metadata:
  name: jupyternotebook
spec:
  schema:
    apiVersion: v1alpha1
    kind: JupyterNotebook
    spec:
      # Jupyter-Image-Variante (quay.io/jupyter/<variant>-notebook)
      variant: string | default="minimal" enum="minimal,scipy,datascience"
      # Groesse des persistenten /home/jovyan/work Volumes
      storageSize: string | default="1Gi"
      # Vom Backend befüllte Secret-Referenz
      tokenSecretRef:
        name: string | required=true
        key: string | default="token"
    status:
      # Statusaggregation für UI & Backend
      availableReplicas: ${deployment.status.?availableReplicas.orValue(0)}

  resources:
    # 1. Persistenter Speicher
    - id: pvc
      template:
        apiVersion: v1
        kind: PersistentVolumeClaim
        metadata:
          name: ${schema.metadata.name}-work
        spec:
          accessModes: [ReadWriteOnce]
          resources:
            requests:
              storage: ${schema.spec.storageSize}

    # 2. Workload Deployment
    - id: deployment
      template:
        apiVersion: apps/v1
        kind: Deployment
        metadata:
          name: ${schema.metadata.name}
        spec:
          replicas: 1
          selector:
            matchLabels:
              app: ${schema.metadata.name}
          template:
            metadata:
              labels:
                app: ${schema.metadata.name}
            spec:
              containers:
                - name: notebook
                  image: quay.io/jupyter/${schema.spec.variant}-notebook:latest
                  ports:
                    - containerPort: 8888
                  env:
                    - name: JUPYTER_TOKEN
                      valueFrom:
                        secretKeyRef:
                          name: ${schema.spec.tokenSecretRef.name}
                          key: ${schema.spec.tokenSecretRef.key}
                  volumeMounts:
                    - name: work
                      mountPath: /home/jovyan/work
                  resources:
                    requests:
                      cpu: 250m
                      memory: 512Mi
                    limits:
                      memory: 2Gi
              volumes:
                - name: work
                  persistentVolumeClaim:
                    claimName: ${pvc.metadata.name}
```

---

## ⚡ Wie KRO & Backend interagieren

1. **RGD anwenden**: `kubectl apply -f templates/jupyternotebook/rgd.yaml`
2. **KRO erzeugt CRD**: KRO generiert vollautomatisch die Kubernetes-CRD `jupyternotebooks.kro.run`.
3. **OpenAPI Schema bereitgestellt**: Kubernetes besitzt nun das vollständige Schema inklusive Validierungsregeln (`enum`, `default`, `type`).
4. **Backend liest Schema**: `skip-api` fragt `crd.spec.versions.schema.open_apiv3_schema` ab, wendet die `hidden`-Filter aus `AppTemplate` an und sendet es an das Frontend.
5. **Instanz anlegen**: Wenn der Nutzer im Frontend "Deploy" klickt, sendet das Backend eine `JupyterNotebook`-Ressource an die Kubernetes-API.
6. **KRO Reconciler**: KRO bemerkt das neue Objekt, evaluiert alle Platzhalter (`${schema.spec.variant}`, `${pvc.metadata.name}`) und erzeugt die tatsächlichen Kubernetes-Objekte (PVC, Deployment).
7. **Status-Rückmeldung**: KRO spiegelt den Status der Replicas zurück in `status.availableReplicas`. Das Backend liest diesen Status und signalisiert der UI: `Running`.
