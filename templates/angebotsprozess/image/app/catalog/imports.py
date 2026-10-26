"""Versioned workbook import with exact decimals and cell provenance."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO
import json
from zipfile import ZipFile

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from fastapi import Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import RedirectResponse


SCHEMA = """
CREATE TABLE IF NOT EXISTS structured_imports (
 document_id INTEGER PRIMARY KEY REFERENCES internal_documents(id) ON DELETE CASCADE,
 owner TEXT NOT NULL,
 data_type TEXT NOT NULL CHECK(data_type IN ('MATERIAL','KALKULATION')),
 schema_version TEXT NOT NULL,
 payload TEXT NOT NULL,
 UNIQUE(owner,data_type)
);
"""

# Every declared column is part of v1, including optional (nullable) fields.
TABLES = {
    'Metadaten': 'schema_name schema_version dateityp datenstand:date',
    'Artikel': 'artikel_id bezeichnung artikelgruppe einheit_code beschreibung aktiv:bool',
    'Lieferanten': 'lieferant_id bezeichnung aktiv:bool',
    'Materialpreise': 'preis_id artikel_id lieferant_id preis_netto:num waehrung preismenge:positive einheit_code staffel_ab_menge:num staffel_bis_menge:positive? gueltig_ab:date gueltig_bis:date?',
    'Baugruppen': 'baugruppe_id bezeichnung einheit_code material_kalkulation preisartikel_id? beschreibung aktiv:bool',
    'Baugruppenpositionen': 'position_id baugruppe_id position_nr:int komponenten_typ komponenten_id menge:positive',
    'Merkmaldefinitionen': 'merkmal_code bezeichnung datentyp einheit_code?',
    'Artikelmerkmale': 'artikel_id merkmal_code wert_zahl:decimal? wert_text? wert_bool:bool?',
    'Lagerbestaende': 'bestand_id artikel_id lagerort menge:num stichtag:date',
    'Profile': 'profil_id bezeichnung zielwaehrung aktiv:bool',
    'Leistungen': 'leistung_id bezeichnung',
    'Stundensaetze': 'satz_id profil_id leistung_id satz_netto_pro_h:num waehrung gueltig_ab:date gueltig_bis:date?',
    'Aufwandsstandards': 'standard_id baugruppe_id leistung_id vorgang_code bezugsart stunden:num verbindlichkeit gueltig_ab:date gueltig_bis:date?',
    'Zuschlaege': 'regel_id profil_id bezeichnung phase basis_code satz:num richtung artikelgruppe_filter? leistung_filter? reihenfolge:int gueltig_ab:date gueltig_bis:date?',
    'Zusatzkostenstandards': 'kostenstandard_id baugruppe_id bezeichnung bezugsart betrag_netto:num waehrung gueltig_ab:date gueltig_bis:date?',
    'Wechselkurse': 'kurs_id von_waehrung nach_waehrung kurs:positive gueltig_ab:date gueltig_bis:date? quelle',
}
REQUIRED = {
    'MATERIAL': ('Artikel', 'Lieferanten', 'Materialpreise', 'Baugruppen', 'Baugruppenpositionen'),
    'KALKULATION': ('Profile', 'Leistungen', 'Stundensaetze', 'Aufwandsstandards', 'Zuschlaege'),
}
OPTIONAL = {
    'MATERIAL': ('Merkmaldefinitionen', 'Artikelmerkmale', 'Lagerbestaende'),
    'KALKULATION': ('Zusatzkostenstandards', 'Wechselkurse'),
}
ENUMS = {
    'dateityp': {'MATERIAL', 'KALKULATION'},
    'einheit_code': {'STK', 'SATZ', 'M', 'KG', 'H', 'MM', 'N', 'BAR', 'NM'},
    'waehrung': {'EUR', 'USD', 'CHF', 'GBP'},
    'zielwaehrung': {'EUR', 'USD', 'CHF', 'GBP'},
    'von_waehrung': {'EUR', 'USD', 'CHF', 'GBP'},
    'nach_waehrung': {'EUR', 'USD', 'CHF', 'GBP'},
    'material_kalkulation': {'KOMPONENTEN', 'ARTIKELPREIS'},
    'komponenten_typ': {'ARTIKEL', 'BAUGRUPPE'},
    'datentyp': {'ZAHL', 'TEXT', 'BOOLEAN'},
    'bezugsart': {'EINMAL_PRO_AUFTRAG', 'PRO_BAUGRUPPENEINHEIT'},
    'verbindlichkeit': {'VORGABE', 'RICHTWERT'},
    'phase': {'KOSTEN', 'VERKAUF'},
    'basis_code': {'MATERIAL_DIREKT', 'ARBEIT_DIREKT', 'SONSTIGE_DIREKT', 'KOSTEN_ZWISCHENSUMME', 'KOSTEN_VOR_VERKAUF', 'ANGEBOT_ZWISCHENSUMME'},
    'richtung': {'ZUSCHLAG', 'ABSCHLAG'},
}


class ImportProblem(ValueError):
    """An actionable, source-specific validation failure."""


def columns(table):
    return [token.rstrip('?').split(':')[0] for token in TABLES[table].split()]


def fail(row, field, message):
    location = row['_sources'].get(field, f"{row['_sheet']}, Zeile {row['_row']}")
    raise ImportProblem(f'{location}: {message}')


def convert(cell, spec, source):
    optional = spec.endswith('?')
    kind = spec.rstrip('?').partition(':')[2] or 'text'
    value = cell.value
    if cell.data_type == 'f':
        raise ImportProblem(f'{source}: Formeln sind in Eingabetabellen nicht zulässig.')
    if value is None or (isinstance(value, str) and not value.strip()):
        if optional:
            return None
        raise ImportProblem(f'{source}: Pflichtwert fehlt.')
    if kind == 'text':
        if not isinstance(value, str):
            raise ImportProblem(f'{source}: Text erwartet; IDs müssen als Text gespeichert sein.')
        return value.strip()
    if kind == 'bool':
        if not isinstance(value, bool):
            raise ImportProblem(f'{source}: Echter Excel-Wahrheitswert erwartet (WAHR/FALSCH).')
        return value
    if kind == 'date':
        if not isinstance(value, (date, datetime)):
            raise ImportProblem(f'{source}: Echtes Excel-Datum erwartet.')
        return (value.date() if isinstance(value, datetime) else value).isoformat()
    if isinstance(value, bool) or not isinstance(value, (float, int, Decimal)):
        raise ImportProblem(f'{source}: Echte Excel-Zahl erwartet.')
    try:
        number = Decimal(str(value))
    except InvalidOperation as exc:
        raise ImportProblem(f'{source}: Ungültige Zahl.') from exc
    if not number.is_finite() or (kind != 'decimal' and number < 0):
        raise ImportProblem(f'{source}: Endliche, nichtnegative Zahl erwartet.')
    if kind in {'positive', 'int'} and number <= 0:
        raise ImportProblem(f'{source}: Wert muss größer als 0 sein.')
    if kind == 'int':
        if number != number.to_integral_value():
            raise ImportProblem(f'{source}: Ganze Zahl erwartet.')
        return int(number)
    # Strings retain exact decimal values through JSON / SQLite serialization.
    return str(number)


@dataclass
class Dataset:
    filename: str
    data_type: str
    tables: dict

    def dumps(self):
        return json.dumps({'filename': self.filename, 'data_type': self.data_type, 'tables': self.tables}, ensure_ascii=False)

    @classmethod
    def loads(cls, payload):
        return cls(**json.loads(payload))

    def counts(self):
        return {name: len(rows) for name, rows in self.tables.items() if name != 'Metadaten'}


def parse_workbook(content: bytes, filename: str, *, required=False) -> Dataset | None:
    """Read a v1 workbook; return None only for unrelated reference workbooks."""
    try:
        with ZipFile(BytesIO(content)) as archive:
            if sum(info.file_size for info in archive.infolist()) > 64 * 1024 * 1024:
                raise ImportProblem(f'{filename}: Entpackte Arbeitsmappe ist zu groß (maximal 64 MB).')
        workbook = load_workbook(BytesIO(content), read_only=True, data_only=False)
    except ImportProblem:
        raise
    except Exception as exc:
        raise ImportProblem(f'{filename}: Keine lesbare XLSX-Arbeitsmappe.') from exc
    try:
        if 'Metadaten' not in workbook.sheetnames:
            structured_headers = any(
                set(columns(name)) <= set(next(workbook[name].iter_rows(max_row=1, values_only=True), ()))
                for name in TABLES if name != 'Metadaten' and name in workbook.sheetnames
            )
            if required or structured_headers:
                raise ImportProblem(f'{filename}: Pflichtblatt Metadaten fehlt.')
            return None
        metadata = _read_table(workbook['Metadaten'], filename)
        if len(metadata) != 1:
            raise ImportProblem(f'{filename}, Metadaten: Genau eine Datenzeile erforderlich.')
        meta = metadata[0]
        if meta['schema_name'] != 'angebot_kalkulation':
            fail(meta, 'schema_name', 'Erwartet wird angebot_kalkulation.')
        if meta['schema_version'] != '1.0.0':
            fail(meta, 'schema_version', 'Nicht unterstützte Strukturversion; erwartet wird 1.0.0.')
        data_type = meta['dateityp']
        if data_type not in REQUIRED:
            fail(meta, 'dateityp', 'Erwartet wird MATERIAL oder KALKULATION.')
        permitted = {'Metadaten', 'Hinweise', 'Feldbeschreibung', *REQUIRED[data_type], *OPTIONAL[data_type]}
        unknown = set(workbook.sheetnames) - permitted
        if unknown:
            raise ImportProblem(f'{filename}: Unbekannte Tabellenblätter: {", ".join(sorted(unknown))}.')
        tables = {'Metadaten': metadata}
        for name in REQUIRED[data_type] + OPTIONAL[data_type]:
            if name not in workbook.sheetnames:
                if name in REQUIRED[data_type]:
                    raise ImportProblem(f'{filename}: Pflichtblatt {name} fehlt.')
                tables[name] = []
            else:
                tables[name] = _read_table(workbook[name], filename)
        primary = 'Artikel' if data_type == 'MATERIAL' else 'Profile'
        if not tables[primary]:
            raise ImportProblem(f'{filename}, {primary}: Keine Geschäftsdaten. Leere Vorlagen erst befüllen.')
        dataset = Dataset(filename, data_type, tables)
        validate_dataset(dataset)
        return dataset
    except ImportProblem:
        raise
    except Exception as exc:
        raise ImportProblem(f'{filename}: Tabelleninhalt konnte nicht gelesen werden; XLSX-Datei prüfen.') from exc
    finally:
        workbook.close()


def _read_table(sheet, filename):
    if sheet.max_row is None or sheet.max_column is None:
        sheet.calculate_dimension(force=True)
    if sheet.max_row > 20001 or sheet.max_column > 64:
        raise ImportProblem(f'{filename}, {sheet.title}: Zu viele Zeilen oder Spalten (maximal 20.000 Datensätze und 64 Spalten).')
    tokens = TABLES[sheet.title].split()
    expected = columns(sheet.title)
    iterator = sheet.iter_rows()
    first = next(iterator, ())
    headers = [c.value for c in first]
    named = [v for v in headers if v is not None]
    if len(named) != len(set(map(str, named))) or set(named) != set(expected):
        missing = set(expected) - set(named)
        extra = set(named) - set(expected)
        raise ImportProblem(f'{filename}, {sheet.title}, Zeile 1: Spalten passen nicht. '
                            f'Fehlend: {", ".join(sorted(missing)) or "keine"}; '
                            f'unbekannt: {", ".join(sorted(map(str, extra))) or "keine"}.')
    indices = {name: headers.index(name) for name in expected}
    rows = []
    for row_number, cells in enumerate(iterator, 2):
        if all(c.value is None or c.value == '' for c in cells):
            continue
        if any(c.value is not None and headers[index] is None for index, c in enumerate(cells)):
            raise ImportProblem(f'{filename}, {sheet.title}, Zeile {row_number}: Daten unter einer leeren Spaltenüberschrift.')
        sources = {name: f'{filename}, {sheet.title}!{get_column_letter(index + 1)}{row_number}' for name, index in indices.items()}
        row = {'_sheet': sheet.title, '_row': row_number, '_sources': sources}
        for name, spec in zip(expected, tokens):
            row[name] = convert(cells[indices[name]], spec, sources[name])
            if row[name] is not None and name in ENUMS and row[name] not in ENUMS[name]:
                fail(row, name, 'Erlaubte Werte: ' + ', '.join(sorted(ENUMS[name])) + '.')
        rows.append(row)
    return rows


def _reference(rows, field, targets, target_field):
    keys = {r[target_field] for r in targets}
    for row in rows:
        if row[field] is not None and row[field] not in keys:
            fail(row, field, f'Unbekannter Verweis {row[field]!r} auf {target_field}.')


def _overlap(a, b):
    return a['gueltig_ab'] <= (b['gueltig_bis'] or '9999-12-31') and b['gueltig_ab'] <= (a['gueltig_bis'] or '9999-12-31')


def _unique_intervals(rows, fields, *, price_tiers=False):
    groups = {}
    for row in rows:
        key = tuple(row[name] for name in fields)
        for previous in groups.get(key, []):
            if not _overlap(row, previous):
                continue
            if price_tiers:
                lower = max(Decimal(row['staffel_ab_menge']), Decimal(previous['staffel_ab_menge']))
                upper = min(Decimal(row['staffel_bis_menge'] or 'Infinity'), Decimal(previous['staffel_bis_menge'] or 'Infinity'))
                if lower >= upper:
                    continue
            fail(row, fields[0], 'Mehrdeutige, überlappende Datensätze; weiterer Treffer: ' + previous['_sources'][fields[0]])
        groups.setdefault(key, []).append(row)


def validate_dataset(dataset):
    t = dataset.tables
    for name, rows in t.items():
        seen = set()
        pk = columns(name)[:2] if name == 'Artikelmerkmale' else columns(name)[:1]
        for row in rows:
            key = tuple(row[field] for field in pk)
            if key in seen:
                fail(row, pk[0], f'Doppelter Schlüssel {key}.')
            seen.add(key)
            if 'gueltig_ab' in row and row['gueltig_bis'] is not None and row['gueltig_bis'] < row['gueltig_ab']:
                fail(row, 'gueltig_bis', 'Gültigkeitsende liegt vor dem Beginn.')
    if dataset.data_type == 'MATERIAL':
        _validate_material(t)
    else:
        _validate_calculation(t)


def _validate_material(t):
    articles = {r['artikel_id']: r for r in t['Artikel']}
    groups = {r['baugruppe_id']: r for r in t['Baugruppen']}
    _reference(t['Materialpreise'], 'artikel_id', t['Artikel'], 'artikel_id')
    _reference(t['Materialpreise'], 'lieferant_id', t['Lieferanten'], 'lieferant_id')
    _reference(t['Baugruppen'], 'preisartikel_id', t['Artikel'], 'artikel_id')
    _reference(t['Baugruppenpositionen'], 'baugruppe_id', t['Baugruppen'], 'baugruppe_id')
    for row in t['Materialpreise']:
        if row['einheit_code'] != articles[row['artikel_id']]['einheit_code']:
            fail(row, 'einheit_code', 'Preiseinheit stimmt nicht mit der Artikelbasiseinheit überein.')
        if row['staffel_bis_menge'] is not None and Decimal(row['staffel_bis_menge']) <= Decimal(row['staffel_ab_menge']):
            fail(row, 'staffel_bis_menge', 'Staffelobergrenze muss über der Untergrenze liegen.')
    _unique_intervals(t['Materialpreise'], ('artikel_id', 'lieferant_id'), price_tiers=True)
    for row in t['Baugruppen']:
        if (row['material_kalkulation'] == 'ARTIKELPREIS') != bool(row['preisartikel_id']):
            fail(row, 'preisartikel_id', 'Preisartikel ist genau bei ARTIKELPREIS erforderlich, bei KOMPONENTEN leer.')
        if row['preisartikel_id'] and articles[row['preisartikel_id']]['einheit_code'] != row['einheit_code']:
            fail(row, 'preisartikel_id', 'Preisartikel und Baugruppe müssen dieselbe Basiseinheit haben.')
    positions = set()
    edges = {key: [] for key in groups}
    for row in t['Baugruppenpositionen']:
        key = (row['baugruppe_id'], row['position_nr'])
        if key in positions:
            fail(row, 'position_nr', 'Positionsnummer innerhalb der Baugruppe doppelt.')
        positions.add(key)
        target = articles if row['komponenten_typ'] == 'ARTIKEL' else groups
        if row['komponenten_id'] not in target:
            fail(row, 'komponenten_id', 'Komponente existiert nicht im angegebenen Stamm.')
        if target[row['komponenten_id']]['einheit_code'] in {'STK', 'SATZ'}:
            amount = Decimal(row['menge'])
            if amount != amount.to_integral_value():
                fail(row, 'menge', 'Bedarf in STK oder SATZ muss ganzzahlig sein.')
        if row['komponenten_typ'] == 'BAUGRUPPE':
            edges[row['baugruppe_id']].append((row['komponenten_id'], row))
    # Iterative cycle detection avoids recursion limits with deeply nested input.
    state = {}
    for key in groups:
        if state.get(key) == 2:
            continue
        stack = [(key, iter(edges[key]))]
        state[key] = 1
        while stack:
            node, children = stack[-1]
            child = next(children, None)
            if child is None:
                state[node] = 2
                stack.pop()
                continue
            target, row = child
            if state.get(target) == 1:
                fail(row, 'komponenten_id', 'Zyklischer Baugruppenverweis.')
            if state.get(target) != 2:
                state[target] = 1
                stack.append((target, iter(edges[target])))
    _reference(t['Artikelmerkmale'], 'artikel_id', t['Artikel'], 'artikel_id')
    _reference(t['Artikelmerkmale'], 'merkmal_code', t['Merkmaldefinitionen'], 'merkmal_code')
    _reference(t['Lagerbestaende'], 'artikel_id', t['Artikel'], 'artikel_id')
    definitions = {r['merkmal_code']: r for r in t['Merkmaldefinitionen']}
    for row in t['Merkmaldefinitionen']:
        if row['datentyp'] != 'ZAHL' and row['einheit_code'] is not None:
            fail(row, 'einheit_code', 'Eine Einheit ist nur bei numerischen Merkmalen erlaubt.')
    for row in t['Artikelmerkmale']:
        expected = {'ZAHL': 'wert_zahl', 'TEXT': 'wert_text', 'BOOLEAN': 'wert_bool'}[definitions[row['merkmal_code']]['datentyp']]
        populated = [field for field in ('wert_zahl', 'wert_text', 'wert_bool') if row[field] is not None]
        if populated != [expected]:
            fail(row, expected, 'Genau die zum Merkmaltyp passende Wertspalte muss befüllt sein.')


def _validate_calculation(t):
    for table in ('Stundensaetze', 'Zuschlaege'):
        _reference(t[table], 'profil_id', t['Profile'], 'profil_id')
    for table in ('Stundensaetze', 'Aufwandsstandards'):
        _reference(t[table], 'leistung_id', t['Leistungen'], 'leistung_id')
    _reference(t['Zuschlaege'], 'leistung_filter', t['Leistungen'], 'leistung_id')
    _unique_intervals(t['Stundensaetze'], ('profil_id', 'leistung_id'))
    _unique_intervals(t['Aufwandsstandards'], ('baugruppe_id', 'vorgang_code', 'leistung_id'))
    _unique_intervals(t['Zuschlaege'], ('profil_id', 'phase', 'reihenfolge'))
    _unique_intervals(t['Wechselkurse'], ('von_waehrung', 'nach_waehrung'))
    for row in t['Wechselkurse']:
        if row['von_waehrung'] == row['nach_waehrung']:
            fail(row, 'nach_waehrung', 'Bei gleicher Währung gilt Faktor 1; keine Kurszeile erforderlich.')
    for row in t['Zuschlaege']:
        if row['basis_code'] == 'KOSTEN_ZWISCHENSUMME' and row['phase'] != 'KOSTEN':
            fail(row, 'basis_code', 'KOSTEN_ZWISCHENSUMME ist nur in Phase KOSTEN erlaubt.')
        if row['basis_code'] in {'KOSTEN_VOR_VERKAUF', 'ANGEBOT_ZWISCHENSUMME'} and row['phase'] != 'VERKAUF':
            fail(row, 'basis_code', 'Diese Basis ist nur in Phase VERKAUF erlaubt.')
        if row['artikelgruppe_filter'] is not None and row['basis_code'] != 'MATERIAL_DIREKT':
            fail(row, 'artikelgruppe_filter', 'Artikelgruppenfilter ist nur bei MATERIAL_DIREKT erlaubt.')
        if row['leistung_filter'] is not None and row['basis_code'] != 'ARBEIT_DIREKT':
            fail(row, 'leistung_filter', 'Leistungsfilter ist nur bei ARBEIT_DIREKT erlaubt.')


def validate_pair(datasets):
    """Cross-file references are pending until both dataset types are present."""
    if not {'MATERIAL', 'KALKULATION'} <= datasets.keys():
        return False
    material, calculation = datasets['MATERIAL'].tables, datasets['KALKULATION'].tables
    for table in ('Aufwandsstandards', 'Zusatzkostenstandards'):
        _reference(calculation[table], 'baugruppe_id', material['Baugruppen'], 'baugruppe_id')
    for row in calculation['Zuschlaege']:
        if row['artikelgruppe_filter'] is not None and row['artikelgruppe_filter'] not in {a['artikelgruppe'] for a in material['Artikel']}:
            fail(row, 'artikelgruppe_filter', 'Artikelgruppe existiert nicht im Materialstamm.')
    return True


def load_datasets(connection, owner):
    return {row['data_type']: Dataset.loads(row['payload']) for row in connection.execute(
        'SELECT data_type,payload FROM structured_imports WHERE owner=?', (owner,))}


def library_state(connection, owner):
    datasets = load_datasets(connection, owner)
    ready = validate_pair(datasets)
    return {'ready': ready, 'missing': [kind for kind in REQUIRED if kind not in datasets],
            'documents': {row['document_id']: {'dataset': datasets[row['data_type']], 'counts': datasets[row['data_type']].counts()}
                          for row in connection.execute('SELECT document_id,data_type FROM structured_imports WHERE owner=?', (owner,))}}


def save_imports(database, settings, owner, uploads, *, replace=False, references=()):
    """Validate the final pair before changing files or database; one transaction."""
    import hashlib
    import secrets
    from ..db import now

    incoming = {dataset.data_type: dataset for dataset, _, _ in uploads}
    if len(incoming) != len(uploads):
        raise ImportProblem('Je Import ist genau eine Datei je Dateityp MATERIAL / KALKULATION erlaubt.')
    written = []
    obsolete = []
    try:
        with database.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            existing = load_datasets(connection, owner)
            duplicates = incoming.keys() & existing.keys()
            if duplicates and not replace:
                raise ImportProblem('Bereits vorhanden: ' + ', '.join(sorted(duplicates)) +
                                    '. Zum Aktualisieren „Vorhandene strukturierte Daten ersetzen“ auswählen.')
            validate_pair({**existing, **incoming})
            for dataset, content, media_type in uploads:
                old = connection.execute('SELECT d.id,d.stored_name FROM internal_documents d '
                                         'JOIN structured_imports s ON s.document_id=d.id '
                                         'WHERE s.owner=? AND s.data_type=?', (owner, dataset.data_type)).fetchone()
                if old:
                    obsolete.append(settings.data_dir / 'internal' / old['stored_name'])
                    connection.execute('DELETE FROM internal_documents WHERE id=? AND owner=?', (old['id'], owner))
                name = secrets.token_hex(16) + '.xlsx'
                path = settings.data_dir / 'internal' / name
                written.append(path)
                path.write_bytes(content)
                count = sum(dataset.counts().values())
                stamp = now()
                document_id = connection.execute(
                    'INSERT INTO internal_documents(owner,original_name,stored_name,media_type,document_type,sha256,extraction_status,extracted_text,created_at,updated_at) '
                    'VALUES(?,?,?,?,?,?,?,?,?,?)',
                    (owner, dataset.filename, name, media_type, 'Strukturdaten ' + dataset.data_type,
                     hashlib.sha256(content).hexdigest(), f'importiert · Version 1.0.0 · {count} Datensätze', '', stamp, stamp),
                ).lastrowid
                connection.execute('INSERT INTO structured_imports(document_id,owner,data_type,schema_version,payload) VALUES(?,?,?,?,?)',
                                   (document_id, owner, dataset.data_type, '1.0.0', dataset.dumps()))
            for document in references:
                name = secrets.token_hex(16) + document['suffix']
                path = settings.data_dir / 'internal' / name
                written.append(path)
                path.write_bytes(document['content'])
                stamp = now()
                document_id = connection.execute(
                    'INSERT INTO internal_documents(owner,original_name,stored_name,media_type,document_type,sha256,extraction_status,extracted_text,created_at,updated_at) '
                    'VALUES(?,?,?,?,?,?,?,?,?,?)',
                    (owner, document['filename'], name, document['media_type'], 'Referenzdokument',
                     hashlib.sha256(document['content']).hexdigest(), 'extrahiert', document['text'], stamp, stamp),
                )
    except Exception:
        for path in written:
            path.unlink(missing_ok=True)
        raise
    # The committed transaction is authoritative; cleanup cannot undo its data.
    for path in obsolete:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


def library_context(connection, owner):
    documents = connection.execute(
        'SELECT * FROM internal_documents WHERE owner=? ORDER BY updated_at DESC,id DESC', (owner,)
    ).fetchall()
    return {'internal_documents': documents, 'structured': library_state(connection, owner)}


def register_routes(app, database, templates, settings, user):
    from pathlib import Path

    @app.post('/internal-documents/structured/import')
    async def upload(request: Request, files: list[UploadFile] = File(...), replace: bool = Form(False),
                     owner: str = Depends(user)):
        try:
            if not 1 <= len(files) <= 2:
                raise ImportProblem('Eine oder zwei XLSX-Dateien auswählen (eine je Dateityp).')
            uploads = []
            for file in files:
                filename = Path(file.filename or 'datei').name
                if Path(filename).suffix.lower() != '.xlsx':
                    raise ImportProblem(f'{filename}: Strukturierte Grundlagen müssen XLSX-Dateien sein.')
                content = await file.read(settings.max_upload_bytes + 1)
                if len(content) > settings.max_upload_bytes:
                    raise ImportProblem(f'{filename}: Datei überschreitet die erlaubte Uploadgröße.')
                dataset = parse_workbook(content, filename, required=True)
                uploads.append((dataset, content, file.content_type or 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'))
            save_imports(database, settings, owner, uploads, replace=replace)
        except ImportProblem as exc:
            with database.connect() as connection:
                context = library_context(connection, owner)
            return templates.TemplateResponse(request, 'internal_library.html', {**context, 'import_error': str(exc)}, status_code=422)
        return RedirectResponse('/internal-documents', status_code=303)

    @app.get('/internal-documents/{document_id}/data')
    def view(request: Request, document_id: int, sheet: str | None = None, page: int = 1,
             owner: str = Depends(user)):
        with database.connect() as connection:
            imported = connection.execute('SELECT s.payload,d.original_name FROM structured_imports s '
                                          'JOIN internal_documents d ON d.id=s.document_id WHERE s.document_id=? AND s.owner=? AND d.owner=?',
                                          (document_id, owner, owner)).fetchone()
        if not imported:
            raise HTTPException(404, 'Strukturierte Datei nicht gefunden.')
        dataset = Dataset.loads(imported['payload'])
        sheet = sheet or next(name for name in dataset.tables if name != 'Metadaten')
        if sheet not in dataset.tables or page < 1:
            raise HTTPException(404, 'Tabellenblatt oder Seite nicht gefunden.')
        rows = dataset.tables[sheet]
        return templates.TemplateResponse(request, 'structured_data.html', {
            'dataset': dataset, 'document_id': document_id, 'sheet': sheet, 'columns': columns(sheet),
            'rows': rows[(page - 1) * 100:page * 100], 'page': page, 'has_next': len(rows) > page * 100,
        })
