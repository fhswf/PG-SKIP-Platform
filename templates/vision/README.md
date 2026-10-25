# Vision Quality Workbench

Streamlit-App zur visuellen Qualitätskontrolle: Bilder sammeln, Fehler markieren,
YOLO-Modelle trainieren und anschließend Bilder oder Kameraframes als
**Gut / Fehlerfrei** beziehungsweise **Ausschuss** prüfen.

## Workflow und Rollen

```mermaid
flowchart LR
    A[Import oder Kamerafoto] --> B[Labels und Fehlerboxen prüfen]
    B --> C[Annotationen bestätigen]
    C --> D[Datensatzversion erstellen]
    D --> E[Trainieren und evaluieren]
    E --> F[Modell prüfen und freigeben]
    F --> G[Bild- oder Liveprüfung]
    G -->|Explizit gespeichertes Kamerafoto| A
```

| Bereich | Entwickler | Nutzer |
| --- | --- | --- |
| Datensatz | Projekte anlegen, Daten suchen/importieren, Fotos ergänzen | Kein Zugriff |
| Labeln | Gut/Ausschuss markieren, Boxen bearbeiten, Modellvorschläge prüfen | Kein Zugriff |
| Trainieren | Datensatzversionen, Parameter, Läufe, Modellfreigaben und Downloads | Kein Zugriff |
| Modell nutzen | Modelle testen, freigegebene Modelle nutzen, Fotos zum Projekt hinzufügen | Nur freigegebene Modelle nutzen |
| Howto | Anleitung einschließlich Import und Training | Anleitung für Bild- und Kameraprüfung |

Beim Deployment wird **Authentik / OIDC** oder **Demomodus ohne Anmeldung** (derzeit
Standard, solange die Plattform keine Identity-Capability bereitstellt) gewählt. OIDC verwendet persönliche App-Rollen: Der Ersteller erhält `developer`,
weitere Personen werden in der Plattform als Entwickler oder Anwender (`user`)
freigegeben. Vision wertet ausschließlich die App-Rollen des bestätigten Benutzers
aus; globale Gruppen ersetzen keine App-Freigabe. Rechte werden auch in den Services geprüft.

Im **Demomodus** sind alle Besucher Demo-Admins mit allen App-Rechten und teilen dieselbe
Demo-Identität. Dieser ausdrücklich gewählte Modus ist ungeschützt und ausschließlich
für lokale Tests beziehungsweise unvertrauliche Daten gedacht. Eine fehlende oder
fehlerhafte OIDC-Einrichtung führt zu einer Sperre, niemals zu einem automatischen Demomodus.

1. **Importieren:** JPEG/PNG, ZIP, TAR (auch TAR.GZ, TAR.BZ2, TAR.XZ), direkte HTTPS-Dateien, Kaggle oder öffentliche
   Hugging-Face-Dataset-Repositories. Die Katalogsuche zeigt zehn Treffer pro Seite,
   Vorschauen soweit verfügbar und Links zur Quelle. Vor der Übernahme werden
   Dateistruktur, Annotationen, Splits, Dubletten und abgewiesene Dateien angezeigt.
2. **Labeln:** Gutbilder erhalten keine Boxen; Ausschussbilder benötigen mindestens
   eine Fehlerbox. Autosave speichert Entwürfe, die ausdrücklich bestätigt werden
   müssen. Ein freigegebenes Modell kann Vorschläge erzeugen; sie bleiben Entwürfe.
3. **Trainieren:** Nur bestätigte Annotationen werden in einen unveränderlichen
   Snapshot übernommen. Train/Validation/Test werden aufgeteilt; importierte Splits
   bleiben erhalten. Ein Lauf erzeugt einen Modellentwurf. Start, Abbruch, Retry,
   Laufvergleich sowie Kurven für Loss, mAP, Precision, Recall und F1 sind vorhanden.
4. **Freigeben:** Entwurf → Getestet → Freigegeben → Archiviert. Freigabe erfordert
   unabhängige Testergebnisse mit Gut- und Ausschussbildern am ausgewerteten
   Threshold. Sie ersetzt keine fachliche Abnahme für den Produktionsprozess.
5. **Nutzen:** Bilder hochladen oder Kamera ausdrücklich starten. Eine erkannte
   Fehlerbox oberhalb des Thresholds bedeutet Ausschuss; andernfalls Gut.
   Das ist keine Garantie für Fehlerfreiheit. Die Freigabe fixiert den Threshold;
   Entwickler können abweichende Werte ausdrücklich im Testmodus ausprobieren.

Kameraprüfframes werden nicht dauerhaft gespeichert. Entwickler können mit
**Pause / Foto aufnehmen** ein Rohbild einfrieren, labeln und bestätigt zum Projekt
hinzufügen. Weitere Bilder ergänzen bestehende Projekte; SHA-Dubletten werden erkannt.
Für das Training mit neuen Bildern ist eine neue Datensatzversion erforderlich.
Frühere Snapshots und Modelle bleiben unverändert.

## Importformate und fachliche Grenzen

Das Archivformat bestimmt keine Labels: Auch TAR.XZ verwendet die gewählte Zuordnung. Der spezielle Schraubenimport ist ausschließlich über die Quelle MVTec-Schrauben aktiv.

Das Importverfahren ist auswählbar: automatische Erkennung, ungelabelte Bilder,
konfigurierbare Ordnerlabels, YOLO-TXT, MVTec, binäre PNG-Maskenpaare oder CSV mit
Spaltenzuordnung. CSV unterstützt Bildpfad, Gut-/Ausschusswerte und optional vier
Boxkoordinaten in Pixeln oder normalisiert; mehrere Zeilen können mehrere Boxen bilden.

- Ordnerlabels sind Vorschläge und müssen anschließend pro Bild bestätigt werden.
  Fehlende YOLO-Labels bedeuten standardmäßig ungelabelt; die Behandlung als Gut
  muss ausdrücklich gewählt werden.
- Genau eine Detection-Klasse: `0: defect`. Mehrklassige Fehlerdiagnose und
  pixelgenaue Segmentierung sind nicht implementiert. Importierte Masken werden
  in eine umschließende Box umgewandelt, auch bei getrennten Fehlerbereichen.
- COCO, Pascal VOC und Parquet werden nicht unterstützt. Hugging Face importiert
  passende Bild-/Annotationsdateien oder ein einzelnes ZIP-/TAR-Archiv; private/gated Repositories sind nicht unterstützt.
- Beispieldatensatz: **MVTec AD Screw**, 480 Bilder, 361 Gut / 119 Ausschuss.
  Seine Lizenz **CC BY-NC-SA 4.0** erlaubt keine kommerzielle Nutzung.
  [Quelle und Lizenz](https://www.mvtec.com/research-teaching/datasets/mvtec-ad).
- Ähnliche Serienbilder werden nicht automatisch erkannt. Unabhängige Testbilder
  müssen fachlich sichergestellt werden; SHA-Deduplizierung genügt dafür nicht.

## Modelle, Bibliotheken und externe Schnittstellen

| Technik | Verwendung |
| --- | --- |
| Ultralytics `8.4.158`, PyTorch `2.10.0`, torchvision `0.25.0` | YOLO26-Detection, Fine-Tuning und lokale Inferenz |
| YOLO26 Nano / Small / Medium / Large | Nano ist Standard; Größe und Expertenparameter wie Epochen, Bildgröße, Batch, Lernrate und Patience sind wählbar |
| Streamlit `1.64.0`, native JavaScript-Komponenten, Vega-Lite | Oberfläche, Boxeditor, Browserkamera und Trainingskurven |
| SQLite, FileLock, psutil | Metadaten/Queue, Prozesskoordination und Ressourcenprüfungen |
| Pillow `12.3.0`, PyYAML `6.0.3` | Bildprüfung und Verarbeitung von Annotationen/Konfiguration |
| kagglehub `1.0.2`, kagglesdk `0.1.37`, Kaggle-HTTP-API | Katalogsuche und isolierter SDK-Download; öffentliche Daten können ohne Token funktionieren, geschützte benötigen Zugangsdaten |
| Hugging-Face-Hub-HTTP-API und Dataset-Viewer-API | Suche, Dateiliste, Download und verfügbare Bildvorschauen ohne Key für öffentliche Datasets |
| Authentik, Authlib `1.8.0` | Native OIDC-Anmeldung über Identity-Capability; expliziter Demomodus ohne Anmeldung |

Basisgewichte werden heruntergeladen, gecacht und gegen festgelegte SHA-256-Werte
geprüft. Das Training passt ein vortrainiertes YOLO26 an die eigenen Fehlerbilder an.
Ergebnis sind `.pt`-Gewichte plus Auswertungen; keine Cloud-Trainings-API, kein MLflow
und kein LLM/LiteLLM werden benötigt. Ein allgemeiner Upload beliebiger externer
`.pt`-Modelle oder Hugging-Face-Modellimport ist derzeit nicht als UI-Workflow vorhanden.
Die Bibliotheksversionen sind in `pyproject.toml` und `uv.lock` festgelegt.

## Architektur und Plattformvertrag

```mermaid
flowchart TB
    P[Plattform: AppTemplate und KRO] --> I[Deployment, Service, Ingress und PVC]
    P -->|OIDC| C[Identity-Capability: OIDC-Client, Secret und App-Rollen]
    P -->|Demo ohne Anmeldung| U
    C --> A[Authentik: OIDC und Rollenfreigaben]
    A --> U[Streamlit mit Sitzungs- und Rollenprüfung]
    I --> U
    I --> W[Trainingsworker im selben App-Container]
    U --> D[SQLite-Queue und Metadaten]
    W --> D
    U --> F[Bilder, Snapshots und Modelle auf PVC]
    W --> F
```

`template.yaml` definiert Image, Port `8501`, Ressourcen und Speicher unter `/data`.
Die App initialisiert `/data/vision.db` automatisch. Tabellen:
`projects`, `images`, `annotations`, `dataset_versions`, `training_runs`,
`model_versions` und `model_release_reviews`. Bilder und Modellgewichte liegen als
Dateien auf dem PVC. Der EntryPoint startet UI und einen Trainingsworker automatisch;
der Worker nutzt die SQLite-Queue und führt jeweils einen Lauf aus.
Es handelt sich nicht um einen separaten Kubernetes-Trainingsjob.

`src/vision_workbench/` gliedert sich nach Funktionen:
`datasets/`, `labeling/`, `training/`, `inference/`, `auth/`,
`platform_storage/`, Oberfläche und Howto in `ui/`, gemeinsame Grundlagen in `core/`,
Persistenz in `storage/`, YOLO-Anbindung in `ml/` und technische Adapter
in `infrastructure/`.

## Voraussetzungen und offene Punkte für die Plattform

- **Image bereitstellen:** Das Template referenziert
  `skip-vision-workbench:0.3.1-upstream-20261022`. Der Templateordner baut oder verteilt kein Image.
  Für andere Cluster das Image in eine erreichbare Registry veröffentlichen und
  die Referenz anpassen. Build-Kontext ist dieser Templateordner: `docker build -t skip-vision-workbench:0.3.1-upstream-20261022 .`.
- **Authentifizierung:** `authMode=oidc` fordert die Capability `identity` an.
  Die Plattform richtet pro App einen Authentik-Client, genaue Callback-Adresse
  `<App-URL>/oauth2callback` und die App-Rollen ein. Der Renderer übergibt
  `OIDC_ISSUER`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET`, `OIDC_REDIRECT_URI` per
  Kubernetes-Secret. Vision erzeugt daraus private, temporäre Streamlit-Konfiguration;
  nur der Cookie-Schlüssel bleibt auf dem PVC. Anmeldung verwendet Streamlit/Authlib,
  Authorization Code und PKCE. Vor weiteren Aktionen werden Sitzungsablauf und
  aktuelle Rollen über Authentik-UserInfo geprüft. Nur freigegebene Benutzer erhalten Zugriff.
- **Plattformvertrag:** Dieses Template enthält ausschließlich Anwendungscode
  und keine lokalen Plattformkorrekturen. Plattform-Main `21e46f8` kann den Demomodus rendern,
  unterstützt aber weder Identity-Plugin noch die vier OIDC-Bindings und App-Rollen.
  Der offizielle Identity-Branch `43-fix-authentik-logout-issue` (`0863d89`)
  kennt diesen Vertrag, verwendet aber die frühere Operatorarchitektur. Ein Merge
  mit Main erzeugt Konflikte; diese wurden ausdrücklich nicht lokal aufgelöst.
  Infrastruktur-Main `0b1528e` installiert Authentik, ergänzt jedoch keine
  Identity-Capability in der Plattform. Deshalb ist OIDC mit unverändertem
  Plattform-Main derzeit nicht vollständig deploybar. Die Auswahl bleibt als
  Zielvertrag des Templates enthalten und fällt bei fehlender Konfiguration
  geschlossen aus; sie schaltet niemals automatisch auf Demo um.
  Der alte Identity-Branch hängt außerdem an jedem App-Ingress global ForwardAuth
  an. Damit garantiert dieser Branch allein keinen anonym erreichbaren Demomodus.
- **Demomodus:** `authMode=demo` erzeugt keinen Identity-Claim und benötigt keine
  Authentik-Zugangsdaten in Vision. Die Anwendung verwendet `demo` als Demo-Admin mit allen App-Rechten
  (intern die vorhandene Rolle `developer`; kein zusätzlicher Plattform-Admin).
  Der Login der Plattform schützt die direkt erreichbare Demo-App nicht.
- **Sitzungen:** Eine bestehende Authentik-Sitzung wird beim Öffnen für SSO verwendet.
  Abgelaufene Tokens oder fehlende App-Rollen sperren weitere Aktionen; ein laufendes
  Training bleibt ein Hintergrundlauf. Portal-Logout und das sofortige Beenden aller
  bereits geöffneten App-Sitzungen sind unterschiedliche Vorgänge; vollständiges
  Single Logout über alle offenen Tabs ist hier nicht implementiert. Bei der
  Abmeldung zeigt Authentik eine Bestätigung; dort kann auch die zentrale
  Authentik-Anmeldung mit „Log out of authentik“ beendet werden.
- **Ressourcen:** Standard ist CPU, 1 CPU / 2 GiB RAM / 40 GiB Speicher.
  GPU-Zuweisung über das Plattformformular ist nicht integriert. Große Trainings
  benötigen mehr RAM und Speicher für Import, Snapshots und Arbeitskopien.
  Browser-Uploads erlauben bis zu 512 MiB je Datei und insgesamt; bei weniger als 2 GiB RAM sinkt die Grenze automatisch. Importlimits berücksichtigen freien Speicher; 8 GiB Downloadlimit ist eine
  Obergrenze, keine garantierte Kapazität. Bereits bestehende PVCs wachsen nicht
  durch eine Änderung des Template-Defaults.
- **Erreichbarkeit:** HTTPS ist außerhalb von localhost für Anmeldung und
  Browserkamera erforderlich. Ausgehender Internetzugriff wird für externe Imports
  und beim ersten Bezug der Basisgewichte benötigt.
- **Plattform-Dateiablage:** Direktes Auswählen aus Home/Freigaben und Kopieren ins
  Home ist noch nicht integriert. Aktuell: Browserdownload und manueller Upload
  in die Dateiablage. Die Plattform besitzt bereits Speicher-APIs; benötigt werden
  ein unterstützter benutzerbezogener API-Zugang aus Templates, das Durchsuchen
  geteilter Ordner und ein dokumentierter Transfervertrag. Ein ForwardAuth-Cookie
  allein ist kein nutzbares Speicher-API-Bearer-Token.
