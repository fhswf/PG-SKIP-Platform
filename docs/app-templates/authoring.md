# Anleitung: Ein neues Template erstellen

Das Erstellen eines neuen Anwendungs-Templates für SKIP ist vollständig deklarativ. Es ist kein Code im Backend oder Frontend erforderlich.

In dieser Anleitung erstellen wir beispielhaft ein Template für einen **PostgreSQL-Datenbank-Service**.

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

## 🎨 Schritt 3: AppTemplate Metadaten (`catalog.yaml`) erstellen

Erstelle die Datei `templates/postgres/catalog.yaml`:

```yaml
apiVersion: platform.skip.de/v1alpha1
kind: AppTemplate
metadata:
  name: postgres
spec:
  displayName: PostgreSQL Database
  summary: Dedizierte PostgreSQL 16 Datenbankinstanz mit persistentem Speicher
  version: 0.1.0
  author: Team Database
  category: databases
  tags: [sql, postgres, relational]
  maturity: experimental

  # Zeigt auf den KRO Kind aus der rgd.yaml
  templateRef:
    apiVersion: kro.run/v1alpha1
    kind: PostgresInstance

  # UI-Formularsteuerung
  formHints:
    order: [databaseName, storageSize]
    labels:
      databaseName: Name der Initialen Datenbank
      storageSize: Festplattenspeicher
    advanced: [storageSize]
    hidden: [passwordSecretRef]  # Backend erzeugt das Passwort automatisch

  # Automatisches Passwort-Secret erzeugen
  provisioning:
    tokenSecrets:
      - specField: passwordSecretRef
        key: password
        lengthBytes: 32
```

---

## 🚀 Schritt 4: Template registrieren und testen

Wende das neue Template einfach mit dem `just`-Befehl an:

```bash
just templates
```

### Validierung:
1. Öffne die Web-Oberfläche [http://localhost:5173](http://localhost:5173).
2. Das neue Template **PostgreSQL Database** erscheint sofort im Katalog.
3. Klicke darauf: Es werden nur die Felder *Name der Initialen Datenbank* und *Festplattenspeicher* angezeigt.
4. Klicke auf **Deploy**: Das Backend generiert das Passwort-Secret, legt die `PostgresInstance`-CR an und KRO erstellt PVC, Deployment und Service.
