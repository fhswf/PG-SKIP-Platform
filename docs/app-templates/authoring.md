# Anleitung: Ein neues Template erstellen

Das Erstellen eines neuen Anwendungs-Templates für SKIP ist vollständig deklarativ. Es ist kein Code im Backend oder Frontend erforderlich.

In dieser Anleitung erstellen wir beispielhaft ein Template für einen **PostgreSQL-Datenbank-Service** mit eigener ResourceGraphDefinition. Das zugrunde liegende Modell ist im [Template-Modell](../architecture/template-model.md) beschrieben.

!!! tip "Geht es auch ohne eigene RGD?"
    Templates, die nur ein Image, einen Port, Ressourcen-Limits und ein Volume brauchen (wie `templates/jupyter/` und `templates/marimo/`), kommen ohne eigene `rgd.yaml` aus: Sie beschreiben die Anwendung unter `spec.application` in der `template.yaml`, und das Backend legt daraus eine Instanz der generischen `Application`-RGD an (`deploy/crds/application-rgd.yaml`, wird von `make bootstrap` installiert). Schritt 2 entfällt dann.

---

## 📝 Schritt 1: Verzeichnis anlegen

Erstelle einen neuen Ordner unter `templates/`:

```bash
mkdir -p templates/postgres
```

---

## ⚙️ Schritt 2: KRO ResourceGraphDefinition (`rgd.yaml`) erstellen

Erstelle die Datei `templates/postgres/rgd.yaml`:

```yaml
apiVersion: kro.run/v1alpha1
kind: ResourceGraphDefinition
metadata:
  name: postgres
spec:
  schema:
    apiVersion: v1alpha1
    kind: PostgresInstance
    spec:
      # Konfigurierbare Parameter
      storageSize: string | default="2Gi"
      databaseName: string | default="appdb"
      # Vom Backend befüllte Secret-Referenz
      passwordSecretRef:
        name: string | required=true
        key: string | default="password"
    status:
      availableReplicas: ${deployment.status.?availableReplicas.orValue(0)}

  resources:
    # 1. PVC für Datenbank-Dateien
    - id: pvc
      template:
        apiVersion: v1
        kind: PersistentVolumeClaim
        metadata:
          name: ${schema.metadata.name}-data
        spec:
          accessModes: [ReadWriteOnce]
          resources:
            requests:
              storage: ${schema.spec.storageSize}

    # 2. Deployment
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
                - name: postgres
                  image: postgres:16-alpine
                  ports:
                    - containerPort: 5432
                  env:
                    - name: POSTGRES_DB
                      value: ${schema.spec.databaseName}
                    - name: POSTGRES_USER
                      value: postgres
                    - name: POSTGRES_PASSWORD
                      valueFrom:
                        secretKeyRef:
                          name: ${schema.spec.passwordSecretRef.name}
                          key: ${schema.spec.passwordSecretRef.key}
                  volumeMounts:
                    - name: data
                      mountPath: /var/lib/postgresql/data
              volumes:
                - name: data
                  persistentVolumeClaim:
                    claimName: ${pvc.metadata.name}

    # 3. Service
    - id: service
      template:
        apiVersion: v1
        kind: Service
        metadata:
          name: ${schema.metadata.name}
        spec:
          ports:
            - port: 5432
              targetPort: 5432
          selector:
            app: ${schema.metadata.name}
```

---

## 🎨 Schritt 3: AppTemplate Metadaten (`template.yaml`) erstellen

Erstelle die Datei `templates/postgres/template.yaml`. Sie ist die einzige Datei, die das Backend für den Katalog liest; die Katalog-Metadaten, das Konfigurationsschema für das Formular und der Verweis auf die RGD stehen hier:

```yaml
apiVersion: skip.io/v1alpha1
kind: AppTemplate
metadata:
  name: postgres
spec:
  displayName: PostgreSQL Database
  summary: Dedizierte PostgreSQL 16 Datenbankinstanz mit persistentem Speicher
  version: "0.1.0"
  author:
    name: Team Database
  categories: [databases]
  tags: [sql, postgres, relational]

  description:
    format: markdown
    inline: |
      Eine dedizierte PostgreSQL-16-Instanz mit persistentem Volume.

  # Nutzereingaben als JSON-Schema – daraus generiert das Frontend das Formular
  configuration:
    schema:
      type: object
      additionalProperties: false
      properties:
        databaseName:
          type: string
          title: Name der initialen Datenbank
          default: appdb
        storageSize:
          type: string
          title: Festplattenspeicher
          pattern: "^[0-9]+(Mi|Gi)$"
          default: 2Gi

  # Verweis auf die eigene RGD im Template-Verzeichnis
  resources:
    file: rgd.yaml

  # UI-Formularsteuerung
  formHints:
    order: [databaseName, storageSize]
    advanced: [storageSize]
    hidden: [passwordSecretRef]  # Backend erzeugt das Passwort automatisch

  # Automatisches Passwort-Secret erzeugen
  provisioning:
    tokenSecrets:
      - specField: passwordSecretRef
        key: password
        lengthBytes: 32
```

Optional kannst du eine `README.md` (über `description.file`) und ein Logo (`logo.file`) im selben Verzeichnis ablegen – so wie `templates/jupyter/`.

---

## 🚀 Schritt 4: Template registrieren und testen

`templates/` ist als Host-Volume in den k3d-Cluster gemountet, und das Backend liest `template.yaml` direkt von dort. Ein Apply-Schritt für den Katalog ist daher nicht nötig – nur die RGD muss im Cluster vorhanden sein, und der Katalog muss neu eingelesen werden:

```bash
# 1. RGD anwenden (derzeit noch manuell, siehe Hinweis) und warten, bis KRO die CRD erzeugt hat
kubectl apply -f templates/postgres/rgd.yaml
kubectl wait --for=condition=Ready resourcegraphdefinition/postgres --timeout=60s

# 2. Katalog des Backends neu einlesen
curl -X POST -H 'X-User: dev@skip.de' http://api.localhost:8080/api/templates/reload
```

!!! warning "Offener Punkt: `rgd.yaml` wird nicht automatisch angewendet"
    Weder `make bootstrap` noch Skaffold wenden die `rgd.yaml`-Dateien aus `templates/` an; nur die generische `Application`-RGD aus `deploy/crds/` wird beim Bootstrap installiert. Bis das gelöst ist, müssen Template-Autoren ihre RGD wie oben mit `kubectl apply -f templates/<name>/rgd.yaml` selbst einspielen (nach `make reset-local` erneut).

### Validierung:
1. `make test` ausführen – die Backend-Tests laden die echten Templates aus `templates/` und schlagen fehl, wenn `template.yaml` nicht geparst werden kann.
2. Öffne die Web-Oberfläche [http://localhost:8080](http://localhost:8080).
3. Das neue Template **PostgreSQL Database** erscheint im Katalog (alternativ: `curl -H 'X-User: dev@skip.de' http://api.localhost:8080/api/templates`).
4. Klicke darauf: Es werden nur die Felder *Name der initialen Datenbank* und *Festplattenspeicher* angezeigt.
5. Klicke auf **Deploy**: Das Backend generiert das Passwort-Secret, legt die `PostgresInstance`-CR an und KRO erstellt PVC, Deployment und Service.
