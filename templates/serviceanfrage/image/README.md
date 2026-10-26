# Lokaler Start

Im Ordner `image` ausführen:

```powershell
pip install -r requirements-dev.txt
$env:DATA_DIR = "./data"
uvicorn app.main:app --reload --port 8080
```

Kundenformular: `http://localhost:8080/anfrage` · Bearbeitung: `http://localhost:8080/intern`.
