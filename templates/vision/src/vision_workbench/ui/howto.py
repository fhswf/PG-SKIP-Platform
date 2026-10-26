"""Role-aware usage instructions without model or database initialization."""

import streamlit as st

from vision_workbench.core.access import Principal, Role


def howto_page(actor: Principal) -> None:
    """Explain available workflows, decisions and their consequences."""
    st.header("Howto")
    st.caption("Anleitung für Entwickler und Anwender")
    with st.expander("Anmeldung, Rollen und Demomodus"):
        st.markdown(
            "Der Betreiber wählt beim Deployment **Authentik / OIDC** oder den "
            "**Demomodus ohne Anmeldung**. OIDC nutzt deine bestehende Authentik-Anmeldung. "
            "Der Ersteller erhält Entwicklerrechte; weitere Personen werden in der Plattform "
            "mit der App-Rolle Entwickler oder Anwender freigegeben. Anwender können ausschließlich "
            "freigegebene Modelle nutzen. Berechtigungen werden vor weiteren Aktionen geprüft.\n\n"
            "Im **Demomodus** sind alle Besucher Demo-Admins mit sämtlichen App-Rechten und verwenden dieselbe "
            "Demo-Identität. Es gibt keinen persönlichen Zugriffsschutz; nur unvertrauliche Testdaten verwenden. "
            "Ein fehlgeschlagener OIDC-Login schaltet niemals automatisch in den Demomodus um."
        )
    st.markdown(
        "Die App prüft Bilder auf **Fehlerbereiche**. Ein erkannter Fehlerbereich "
        "oberhalb des eingestellten Thresholds bedeutet **Ausschuss**; andernfalls "
        "lautet die Vorhersage **Fehlerfrei**. Das Ergebnis hängt von Trainingsdaten, "
        "Modell und Aufnahmebedingungen ab."
    )
    st.info(
        "Deine Rolle: Entwickler – Datensätze bearbeiten, Modelle trainieren, prüfen und freigeben."
        if actor.role is Role.DEVELOPER
        else "Deine Rolle: Anwender – freigegebene Modelle für Bild- und Kameraprüfung verwenden."
    )
    st.subheader("Bilder und Live-Kamera prüfen")
    st.markdown(
        "1. **Modell nutzen** öffnen und ein Modell auswählen. Anwender sehen nur freigegebene Modelle.\n"
        "2. Den **verbindlichen Defekt-Threshold** der Modellversion prüfen. Anwender verwenden "
        "den bei Freigabe festgeschriebenen Wert; nur Entwickler können im ausdrücklich "
        "gekennzeichneten Testmodus abweichende Werte ausprobieren. "
        "Der Score ist keine Wahrscheinlichkeit für ein fehlerfreies Teil.\n"
        "3. **Bilder hochladen** und **Bilder prüfen** wählen oder **Live-Kamera** starten.\n"
        "4. Bild, Fehlerboxen und Entscheidung prüfen. Bei unklaren Ergebnissen den Entwickler "
        "informieren, statt das Ergebnis als sichere Qualitätsfreigabe zu betrachten."
    )
    st.markdown(
        "**Dateien:** JPEG/PNG; maximal 32 Bilder, 25 MiB je Datei und 128 MiB insgesamt. "
        "CSV und ZIP mit Ergebnisbildern können heruntergeladen werden. Ergebnisse sind "
        "vorübergehend; Navigation sowie Modell-/Thresholdwechsel verwerfen sie.\n\n"
        "**Kamera:** Kamerazugriff erlauben; HTTPS oder localhost erforderlich. "
        "Die Live-Prüfung verwendet verkleinerte Bilder (maximal 640 Pixel Kantenlänge) "
        "und kann dadurch kleine Kratzer schlechter erkennen. Bildrate und Reaktionszeit "
        "hängen von der Hardware ab. **Kamera stoppen**, wenn die Prüfung beendet ist. "
        "Live-Bilder werden nicht automatisch gespeichert. Entwickler können pausierte Fotos ausdrücklich labeln und zu einem Projekt hinzufügen."
    )
    with st.expander("Wenn etwas nicht funktioniert"):
        st.markdown(
            "- **Kein Modell sichtbar:** Es fehlt eine für dein Konto verfügbare Version; "
            "Anwender benötigen ein freigegebenes Modell.\n"
            "- **Kamera startet nicht:** Browserberechtigung, HTTPS und Nutzung durch andere Programme prüfen.\n"
            "- **Prüfung fehlgeschlagen:** Es liegt keine gültige Gut-/Ausschussentscheidung vor. "
            "Dateiformat, Größenlimit und Modellverfügbarkeit prüfen.\n"
            "- **Zu viele übersehene Fehler oder falscher Ausschuss:** Aufnahmebedingungen vergleichen; "
            "Den Entwickler auf die Fehlentscheidungen hinweisen. Dieser prüft Threshold und Modell anhand unabhängiger Beispiele."
        )
    if actor.role is not Role.DEVELOPER:
        st.subheader("Wie das Modell entsteht")
        st.markdown(
            "Der Entwickler importiert Bilder, prüft Gut-/Ausschusslabels und markiert Fehlerboxen. "
            "Aus einer festen Datensatz-Version wird ein Modell trainiert. Nach Bewertung und "
            "Freigabe steht es hier für die Prüfung bereit. Weitere Trainingsbilder oder "
            "Labeländerungen verändern ein bereits vorhandenes Modell nicht."
        )
        return
    st.divider()
    st.subheader("Dateien über die Plattform austauschen")
    st.markdown(
        "**Import:** Datei aus deinem Home oder einer Freigabe in der Plattform-Dateiablage "
        "herunterladen und unter **Datensatz → Dateien** hochladen. Danach Struktur und "
        "Vorlabeling prüfen. Ordnerdaten als ZIP oder TAR bereitstellen; TAR.GZ, TAR.BZ2 und TAR.XZ werden unterstützt.\n\n"
        "**Datensatz exportieren:** Unter **Trainieren → Datensatz-Versionen → "
        "Datensatz herunterladen** den Download vorbereiten und die YOLO-ZIP herunterladen. "
        "Sie enthält Bilder, bestätigte Labels, Splits und Manifest der festen Version. "
        "Für spätere Labeländerungen zuerst eine neue Version erstellen.\n\n"
        "**Modell exportieren:** Unter **Trainieren → Modellversionen → Modell herunterladen** "
        "den Download vorbereiten und die .pt-Datei herunterladen. Maximal 128 MiB je Download. "
        "Anschließend ZIP oder Modell manuell in dein Plattform-Home hochladen und dort teilen. "
        "Eine direkte Auswahl oder Kopie in die Dateiablage ist mit der aktuellen "
        "Plattform-Anmeldung nicht verfügbar. Das Modell wird durch den Download nicht freigegeben."
    )
    st.info(
        "Eine neue Modellfreigabe benötigt unabhängige Testergebnisse mit Gut- und Ausschussbildern am gleichen Threshold. Die fachliche Eignung muss der Entwickler weiterhin prüfen."
    )
    st.subheader("Speicher, Upload und große Datensatzexports")
    st.markdown(
        "Remote-Imports erlauben höchstens 8 GiB, sofern genug Datenspeicher für Archiv, Kopie "
        "und Entpacken vorhanden ist. Die App berücksichtigt den konfigurierten Speicher und "
        "256 MiB Reserve; neue Instanzen verwenden standardmäßig 40 GiB. Bestehende Instanzen "
        "behalten ihre Speichergröße. Browser-Uploads sind abhängig vom RAM auf höchstens "
        "128 MiB je Datei und 256 MiB zusammen begrenzt; größere Archive per HTTPS/Anbieter importieren.\n\n"
        "Für einen Datensatzexport unter **Trainieren → Datensatz herunterladen** zuerst "
        "**Exportübersicht prüfen** wählen. Bei großen Versionen jeden **ZIP-Teil** nacheinander "
        "vorbereiten und herunterladen. Jeder Teil ist höchstens 128 MiB groß und enthält passende "
        "Bilder, Labels und Splits. Alle Teile in dasselbe Zielprojekt importieren und die Labels prüfen. "
        "Das beigelegte Manifest beschreibt die vollständige ursprüngliche Version."
    )
    st.subheader("Integrität einer Datensatz-Version prüfen")
    st.markdown(
        "Unter **Datensatz-Versionen → Integrität prüfen** werden das Manifest und alle "
        "gespeicherten Dateien anhand von SHA-256-Prüfsummen und Dateigrößen verglichen. "
        "Fehlende, veränderte oder zusätzliche Dateien werden erkannt. Dieselbe Prüfung "
        "läuft automatisch vor dem Training und beim Datensatzexport. Sie verändert "
        "keine Daten und bewertet weder die Richtigkeit der Labels noch die Modellqualität."
    )
    st.subheader("Trainingskurven im Laufprotokoll")
    st.markdown(
        "Unter **Trainieren** einen Trainingslauf auswählen und im **Laufprotokoll** "
        "den Tab **Trainingskurven** öffnen. Precision, Recall, F1-Score, mAP@50 und mAP@50–95 "
        "zeigen die Erkennungsqualität der Defektboxen auf dem Validierungsdatensatz. "
        "Höhere Werte sind besser; die Qualitätsachsen zeigen immer 0–100 %. F1 verbindet Precision und Recall als harmonisches Mittel. Für jeden Verlusttyp gibt es einen eigenen Tab mit gemeinsamer Skala für Training und Validierung; "
        "sie sollten tendenziell sinken. Gegenläufige Verluste können Überanpassung anzeigen. "
        "Die Anzeige aktualisiert sich alle zwei Sekunden, Messpunkte entstehen nach abgeschlossenen "
        "Epochen. Vor der ersten Epoche sind noch keine Kurven verfügbar. "
        "Die bildbasierte Gut-/Ausschussbewertung bleibt separat; Boxmetriken sind keine Gut-Wahrscheinlichkeiten. "
        "Das Textprotokoll bleibt im zweiten Tab verfügbar."
    )
    st.subheader("Datensätze suchen und auswählen")
    st.markdown(
        "Unter **Datensatz** Kaggle oder Hugging Face wählen und mindestens drei Zeichen "
        "eingeben. Die Suche zeigt nach einer kurzen Tipp-Pause bis zu zehn Treffer pro Seite. "
        "Mit Vorherige/Nächste Seite oder Ergebnisseite durch bis zu zehn Seiten blättern. "
        "Neue Suchbegriffe beginnen auf Seite 1. Die Karten zeigen "
        "Lizenz und verfügbaren Bildern in zwei Spalten. **Dataset-Seite öffnen ↗** öffnet "
        "die Originalseite in einem neuen Tab. HF-Beispielbilder laden automatisch, sofern zugänglich. "
        "**Datensatz auswählen** übernimmt die ID; "
        "bei Kaggle einschließlich der Version. URL/ID bleibt direkt eingebbar. "
        "Bei Hugging Face lassen sich Dateien ansehen, Ordner/ZIP auswählen und optional "
        "ein Viewer-Beispielbild laden. Parquet und gated/private HF-Datasets werden nicht unterstützt. "
        "Ein Anbieterbild zeigt nicht zwingend den gewählten Ordner oder Commit. "
        "**Struktur ansehen** oder **Vorschau erstellen** startet den Download; erst die "
        "Bestätigung speichert Bilder im Projekt. Lizenz und Labelzuordnung vorher prüfen. "
        "**Direkter Downloadlink** erkennt Anbieter-Dataset-Seiten automatisch."
    )
    st.subheader("Importverfahren und Dateizuordnung")
    st.markdown(
        "Mit **Struktur ansehen** zunächst die Archivpfade prüfen, dann **Vorlabeling beim Import** wählen. "
        "**Automatisch erkennen** unterstützt YOLO, MVTec mit ground_truth und train/test-Bildmaskenpaare. "
        "**Nur Bilder** ignoriert Annotationen; einen Maskenordner ausdrücklich ausschließen. "
        "**Ordnerlabels** ordnet vollständige Ordnernamen auf Gut/Ausschuss zu; Ausschuss ohne Box bleibt ein Entwurf. "
        "**YOLO** übernimmt Klasse 0 = defect aus YAML und TXT-Dateien. "
        "**MVTec** ordnet ground_truth/<Fehlerart>/<Bildname>_mask.png zu und erstellt neue Splits. "
        "**Eigene Bild-/Maskenpaare** verwendet Bildwurzel, Maskenwurzel und Suffix; Masken müssen binäre PNGs sein. "
        "**CSV** liest UTF-8 mit Kopfzeile: Bild- und Labelspalte auswählen, optional vier Boxspalten "
        "in der Reihenfolge x_min,y_min,x_max,y_max sowie Pixel oder normalisierte Koordinaten. "
        "Bildpfade sind relativ zum ausgewählten Bildordner. Mehrere Zeilen können mehrere Boxen enthalten. "
        "Fehlende Annotationen bleiben standardmäßig ungelabelt; Gut nur ausdrücklich aktivieren. "
        "Anschließend **Vorschau erstellen**, Fehler und Zuordnungen prüfen und bestätigen. "
        "COCO und Pascal VOC werden nicht unterstützt. Ein vorhandenes Modell kann anschließend vorbeschriften; "
        "der Import selbst führt keine Modellvorhersage aus."
    )
    st.subheader("Datensatz vorbereiten und erweitern")
    st.markdown(
        "1. Unter **Datensatz** ein Projekt anlegen oder ein bestehendes auswählen.\n"
        "2. Dateien, HTTPS-Adresse, Kaggle, Hugging Face oder MVTec-Schrauben als Importquelle wählen.\n"
        "3. **Vorschau erstellen**, Bilder, Labels, Boxen und Splits prüfen, gegebenenfalls bestätigen "
        "und **Bilder übernehmen**. Gleiche Bildbytes werden über ihre Prüfsumme als Dubletten erkannt.\n"
        "4. Für weitere Fotos **dasselbe Projekt** auswählen und erneut importieren. "
        "Der Import ergänzt die Bildsammlung und ersetzt sie nicht."
    )
    st.table(
        [
            {
                "Format / Option": "JPEG/PNG einzeln oder als ZIP",
                "Verhalten": "Bilder ohne Annotationen müssen gelabelt werden.",
            },
            {
                "Format / Option": "Labels aus Ordnernamen",
                "Verhalten": "good/ok/fehlerfrei und bad/defect/ausschuss liefern unbestätigte Klassenvorschläge, keine Fehlerboxen.",
            },
            {
                "Format / Option": "YOLO Detection",
                "Verhalten": "YAML, images und labels/*.txt; genau Klasse 0: defect. Boxen und Splits werden geprüft und nach Bestätigung übernommen.",
            },
            {
                "Format / Option": "MVTec-Schrauben / unterstützte Maskenpaare",
                "Verhalten": "Defektmasken erzeugen eine umschließende Fehlerbox je Bild. Vorschläge vor Übernahme prüfen.",
            },
            {
                "Format / Option": "Andere Formate",
                "Verhalten": "COCO-JSON und VOC-XML werden nicht unterstützt. Eigene Maskenpaare und CSV über die Importzuordnung konfigurieren.",
            },
        ]
    )
    st.markdown(
        "**Hugging Face:** öffentliche, frei zugängliche JPEG/PNG-, YOLO-Ordner oder einzelne ZIP-Dateien "
        "ohne API-Key; optional Ordner und feste Revision wählen. Parquet und private/zugangsbeschränkte "
        "Datasets sind noch nicht unterstützt. **Kaggle:** Zugriff hängt vom Dataset ab; "
        "geschützte Daten benötigen eine Einrichtung durch den Betreiber. Beide Quellen maximal 8 GiB Download und 8 GiB entpackte Daten; 25 MiB je Bild.\n\n"
        "**MVTec-Schrauben:** 480 Bilder, 361 Gut und 119 Ausschuss; "
        "lokale Beispielkopie, Upload von screw.tar.xz oder Download. Eigener überwachter Split "
        "337/72/71, kein ursprünglicher Anomalie-Benchmark. CC BY-NC-SA 4.0: "
        "Für kommerziellen Einsatz eigene Daten oder gesonderte Nutzungsrechte verwenden."
    )
    st.subheader("Kamerafotos zum Datensatz hinzufügen")
    st.markdown(
        "1. Unter **Datensatz → Kamera** das Zielprojekt auswählen und **Kamera starten**. "
        "Dafür ist kein Modell erforderlich. Alternativ unter **Modell nutzen → Live-Kamera** "
        "ein Zielprojekt für Aufnahmen auswählen.\n"
        "2. **Pause / Foto aufnehmen** friert das aktuelle, unmarkierte Kamerabild ein und pausiert die Live-Prüfung.\n"
        "3. **Gut / Fehlerfrei** wählen oder **Bad / Ausschuss** wählen und mindestens eine Box "
        "um den tatsächlichen Fehler ziehen. Modellvorhersagen werden nicht als Trainingslabels übernommen.\n"
        "4. Foto, Label und Boxen prüfen, die Bestätigung anhaken und **Bild bestätigen und hinzufügen**. "
        "Erst jetzt wird das Foto gespeichert; danach läuft die Kamera weiter.\n"
        "5. **Fortsetzen**, **Aufnahme verwerfen**, Stop oder Navigation verwerfen ungespeicherte Aufnahmen."
    )
    st.caption(
        "Einzelaufnahmen: maximal 2048 Pixel Kantenlänge und 2 MiB JPEG, abhängig von der Kameraauflösung. "
        "Neue Fotos werden als Trainingsbilder ergänzt; vorhandene Test-/Validation-Splits bleiben erhalten. "
        "Für unabhängige Evaluation separate Aufnahmen verwenden. Anschließend eine neue Datensatz-Version "
        "erstellen und erneut trainieren; vorhandene Modelle ändern sich nicht."
    )
    st.subheader("Labels und Datensatz-Versionen")
    st.markdown(
        "Unter **Labeln** jedes Bild prüfen: **Fehlerfrei** ohne Boxen, "
        "**Ausschuss** mit mindestens einer Box um den Fehler. Labels ausdrücklich bestätigen. "
        "Vorbeschriftung mit einem freigegebenen Modell liefert nur Vorschläge, die geprüft werden müssen.\n\n"
        "Danach unter **Trainieren → Datensatz-Versionen** eine **Datensatz-Version erstellen**: Sie hält Bilder, Labels und Splits unverändert fest. "
        "Training lernt aus Train; Validation hilft bei der Modellwahl; Test ist die unabhängige "
        "Abschlussprüfung. Bereits importierte Validation-/Test-Splits bleiben erhalten. "
        "Split-Anteile und Seed steuern die Aufteilung noch nicht zugeordneter Bilder.\n\n"
        "Neue Fotos oder Labeländerungen wirken nur auf die bearbeitbare Bildsammlung. "
        "Erst eine **neue Datensatz-Version und ein neuer Trainingslauf** berücksichtigen sie. "
        "Vorhandene Versionen und Modelle bleiben unverändert. Serienbilder ähnlicher Teile "
        "aus derselben Kameraaufnahme nicht auf Train und Test verteilen; sonst kann die Qualität "
        "zu optimistisch erscheinen. Ähnliche Bilder werden nicht allein durch die Prüfsumme erkannt."
    )
    st.subheader("Training: Optionen und Auswirkungen")
    st.table(
        [
            {
                "Option": "Modellgröße",
                "Auswirkung": "Nano/Small benötigen weniger Rechenleistung; Medium/Large mehr Zeit und Speicher. Größer garantiert keine bessere Erkennung.",
            },
            {
                "Option": "Epochs",
                "Auswirkung": "Mehr Durchläufe können das Lernen verbessern, kosten Zeit und können Überanpassung verursachen.",
            },
            {
                "Option": "Bildgröße",
                "Auswirkung": "Höhere Auflösung erhält kleine Fehler besser, benötigt aber mehr Rechenleistung und Speicher.",
            },
            {
                "Option": "Batchgröße",
                "Auswirkung": "Mehr Bilder pro Schritt benötigen mehr Speicher. Auto nutzt auf CPU Batch 4; auf GPU automatische Auswahl.",
            },
            {
                "Option": "Learning Rate",
                "Auswirkung": "Steuert die Schrittweite des Lernens; zu hoch kann instabil sein, zu niedrig langsam.",
            },
            {
                "Option": "Patience",
                "Auswirkung": "Frühzeitiger Stopp nach ausbleibender Verbesserung; 0 deaktiviert diesen Stopp.",
            },
        ]
    )
    st.markdown(
        "Ohne Expertenmodus: **30 Epochs, 640 Pixel, Batch 2, Learning Rate 0,001, Patience 10**. "
        "Ein Lauf arbeitet gleichzeitig; weitere warten. Der Standardcontainer trainiert auf CPU. "
        "Eine Epoche bei 128 Pixeln prüft nur den Ablauf, nicht die Erkennungsqualität. "
        "Das Training verwendet vortrainierte YOLO-Basisgewichte und erzeugt ein Modell als .pt-Artefakt."
    )
    st.subheader("Bewerten und freigeben")
    st.markdown(
        "**Entwurf → Getestet → Freigegeben → Archiviert**. Statuswechsel erfordern eine Bestätigung, "
        "sind aber keine automatische Güteprüfung. Übersehene Ausschussbilder (Recall), fälschlich "
        "abgewiesene Gutteile und Fehlerboxen prüfen; eine hohe Gesamtgenauigkeit allein genügt nicht. "
        "Threshold anhand Validation abstimmen, Test für die Abschlussbewertung zurückhalten. "
        "Anwender sehen ausschließlich freigegebene Modelle. Archivierte Modelle sind nicht mehr nutzbar."
    )
    st.info(
        "Aktuelle Grenzen: Externe trainierte Modelle können noch nicht direkt importiert werden. "
        "Zusätzliche gespeicherte JPEG/PNG-Fotos lassen sich bereits jederzeit ins bestehende Projekt importieren."
    )
