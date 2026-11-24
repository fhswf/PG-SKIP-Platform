# Vision Quality Workbench

- **Template-Pfad**: `templates/vision/`
- **Template-Name**: `vision-quality-workbench`
- **Version**: `0.3.1`
- **Kategorien**: `data-science`, `ai`

---

## Beschreibung

Streamlit-Anwendung für die industrielle visuelle Qualitätskontrolle: Bilder sammeln, Defektbereiche annotieren, YOLO-Modelle trainieren und Bilder oder Kameraframes als **Fehlerfrei** bzw. **Ausschuss** klassifizieren.

```mermaid
flowchart LR
    A[Import oder Kamerafoto] --> B[Labels und Fehlerboxen prüfen]
    B --> C[Annotationen bestätigen]
    C --> D[Datensatzversion erstellen]
    D --> E[Trainieren und evaluieren]
    E --> F[Modell prüfen und freigeben]
    F --> G[Bild- oder Liveprüfung]
```

---

## Funktionsumfang

- **Import**: JPEG/PNG, ZIP, TAR (inkl. GZ/BZ2/XZ), HTTPS-URLs, Kaggle, öffentliche Hugging-Face-Datasets sowie MVTec-Schrauben-Beispieldatensatz (480 Bilder). Unterstützt Ordnerlabels, YOLO-TXT, MVTec-Masken, binäre Maskenpaare und CSV-Spaltenzuordnung.
- **Labeln**: Bestätigungspflichtige Annotationen mit einer Detection-Klasse (`0: defect`).
- **Training & Freigabe**: Unveränderliche Datensatz-Snapshots, Training mit Loss/mAP/Precision/Recall/F1-Auswertung und Freigabestufen (*Entwurf* $\rightarrow$ *Getestet* $\rightarrow$ *Freigegeben* $\rightarrow$ *Archiviert*).

---

## Zugriffsmodell

- **Demomodus (Standard)**: Ungeschützter Modus ohne Anmeldung für lokale Tests und unvertrauliche Daten. Alle Besucher erhalten Entwicklerrechte.
- **Authentik / OIDC**: Rollenbasiertes Modell (`developer` für Daten/Training/Freigabe, `user` für Nutzung freigegebener Modelle); setzt die Plattform-Identity-Capability voraus.
