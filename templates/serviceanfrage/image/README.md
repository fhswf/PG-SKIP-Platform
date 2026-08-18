# Serviceanfrage

FastAPI-Anwendung für die strukturierte Bearbeitung eingehender Serviceanfragen.

## Lokaler Start

```powershell
pip install -r requirements-dev.txt
$env:DATA_DIR = "./data"
uvicorn app.main:app --reload --port 8080
```

Die Oberfläche ist anschließend unter `http://localhost:8080` erreichbar.

## RAG und Bestand

Wissensdokumente werden lokal extrahiert und anhand übereinstimmender Begriffe
abgerufen. Bestandslisten müssen als CSV oder XLSX mindestens die Spalten
`Artikelnummer`, `Bezeichnung` und `Bestand` enthalten. Optional ist `Einheit`.

## Optionales LiteLLM

Ohne `LITELLM_API_KEY` verwendet die Anwendung den regelbasierten Fallback.
Im Kubernetes-Template wird der Key optional aus dem Secret
`<Release-Name>-litellmsecretref`, Key `api-key`, gelesen. Es wird kein Schlüssel
im Repository gespeichert.

## Ticket lösen und versenden

Nach der fachlichen Freigabe kann der automatisch erzeugte Antworttext in einem
eigenen Abschlussbereich nochmals geändert werden. Das Lösen erstellt zunächst
nur einen `.eml`-Entwurf. Ein direkter Versand ist ausschließlich mit gesetztem
`SMTP_HOST` und nach einer separaten Versandbestätigung möglich. Benutzername
und Passwort werden optional aus dem Kubernetes-Secret `smtp-credentials`
(`username`, `password`) gelesen.
