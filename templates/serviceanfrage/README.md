# Serviceanfrage

Serviceanfragen mit LLM analysieren, die Weiterverarbeitung automatisch vorschlagen und den letzten Schritt manuell bestätigen.

- `/anfrage`: Kundenanfrage erfassen.
- `/intern`: Anfragen bearbeiten, Wissensbasis und Ersatzteilbestand verwalten.

**Zugriff:** Beide Bereiche sind über dieselbe App-URL erreichbar. Die Anwendung hat keine eigene Anmeldung; alle Besucher – auch im internen Bereich – arbeiten als der konfigurierte Standardbenutzer. URL nur an vertrauenswürdige Personen weitergeben.

Bei LLM-Ausfällen wird ein gekennzeichneter Standardentwurf verwendet. E-Mails werden erst nach ausdrücklicher Freigabe versendet.
