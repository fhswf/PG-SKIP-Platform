# Angebotsprozess

Der MVP führt von Kundendokumenten über eine prüfbare Anforderungsliste zu drei
Exporten: Angebot (DOCX), technische Beschreibung (DOCX) und Materialvorschlag
(XLSX). Die Daten und Analyse-Jobs liegen persistent in SQLite unter `DATA_DIR`.

## Lokal starten

```sh
cd templates/angebotsprozess/image
python -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.txt
DATA_DIR=./data uvicorn app.main:app --reload
```

Ohne `LITELLM_API_KEY` verwendet die App bewusst die lokale regelbasierte
Extraktion. Für KI-Analyse werden `LITELLM_BASE_URL`, `LITELLM_API_KEY` und
`LITELLM_MODEL` gesetzt. Der Endpunkt muss OpenAI-kompatibel sein.

Im Kubernetes-Template ist der Schlüssel optional und wird aus dem Secret
`<Release-Name>-litellmsecretref` mit dem Key `api-key` gelesen. Das Secret
wird nicht im Repository hinterlegt. Es kann bei Bedarf im Ziel-Namespace
separat angelegt werden; fehlt es, startet die Anwendung mit dem
regelbasierten Fallback.

Unterstützte Uploads: PDF, DOCX, XLSX, CSV, TXT/Markdown, EML und gängige
Bildformate. OCR benötigt Tesseract; das Container-Image bringt Deutsch und
Englisch bereits mit.

DOCX-Vorlagen können `{{KUNDE}}`, `{{PROJEKT}}`, `{{ANGEBOTSNUMMER}}`,
`{{WAEHRUNG}}` und `{{LIEFERTERMIN}}` enthalten.

## E-Mail-Versand

E-Mail-Entwürfe lassen sich ohne SMTP-Konfiguration speichern. Für den tatsächlichen,
explizit zu bestätigenden Versand werden `SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM` und
optional `SMTP_USERNAME`, `SMTP_PASSWORD` sowie `SMTP_STARTTLS` gesetzt. XLSX-Dateien
werden serverseitig nicht als Kundenanhang akzeptiert.

Im Kubernetes-Template werden Benutzername und Kennwort optional aus dem Secret
`smtp-credentials` (Keys `username` und `password`) gelesen. Der Secret-Name ist
über `smtpCredentialsSecret` konfigurierbar.

## Cluster

Das Image wird lokal gebaut und in den k3d-Cluster importiert; die RGD wird
anschließend direkt angewendet:

```sh
docker build -t angebotsprozess:dev templates/angebotsprozess/image
k3d image import angebotsprozess:dev -c skip-local
kubectl apply -f templates/angebotsprozess/rgd.yaml
```
