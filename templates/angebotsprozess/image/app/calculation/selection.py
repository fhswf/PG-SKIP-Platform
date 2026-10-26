"""Select versioned catalog solutions and expose their reproducible calculation."""
from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
import hashlib
import json
from urllib.parse import urlencode

from fastapi import Depends, Form, Request
from fastapi.responses import RedirectResponse

from ..catalog.imports import ImportProblem, load_datasets, validate_pair
from ..db import now


SCHEMA = """
CREATE TABLE IF NOT EXISTS structured_quotes (
 process_id INTEGER PRIMARY KEY REFERENCES offer_processes(id) ON DELETE CASCADE,
 config TEXT NOT NULL,
 review_fingerprint TEXT NOT NULL DEFAULT ''
);
"""


def _inputs(connection, process_id, owner):
    process = dict(connection.execute('SELECT * FROM offer_processes WHERE id=? AND owner=?', (process_id, owner)).fetchone())
    requirements = [dict(row) for row in connection.execute('SELECT * FROM requirements WHERE process_id=? ORDER BY id', (process_id,))]
    documents = [dict(row) for row in connection.execute('SELECT * FROM documents WHERE process_id=? ORDER BY id', (process_id,))]
    datasets = load_datasets(connection, owner)
    return process, requirements, documents, datasets


def selection_options(connection, process_id, owner):
    from ..catalog.matching import propose_assemblies

    process, requirements, documents, datasets = _inputs(connection, process_id, owner)
    saved = connection.execute('SELECT config FROM structured_quotes WHERE process_id=?', (process_id,)).fetchone()
    config = json.loads(saved['config']) if saved else {}
    available = validate_pair(datasets)
    proposals = propose_assemblies(datasets['MATERIAL'], [r for r in requirements if r['approved']], documents) if available else []
    proposal_map = {item['baugruppe_id']: item for item in proposals}
    assemblies = []
    for row in datasets.get('MATERIAL').tables['Baugruppen'] if 'MATERIAL' in datasets else []:
        if row['aktiv']:
            assemblies.append({**row, **proposal_map.get(row['baugruppe_id'], {})})
    active_profiles = [row for row in datasets['KALKULATION'].tables['Profile'] if row['aktiv']] if 'KALKULATION' in datasets else []
    profiles = [row for row in active_profiles if row['zielwaehrung'] == process['currency']]
    suppliers = []
    if 'MATERIAL' in datasets:
        material = datasets['MATERIAL'].tables
        names = {r['lieferant_id']: r['bezeichnung'] for r in material['Lieferanten'] if r['aktiv']}
        for article in material['Artikel']:
            choices = sorted({r['lieferant_id'] for r in material['Materialpreise'] if r['artikel_id'] == article['artikel_id'] and r['lieferant_id'] in names})
            if len(choices) > 1:
                suppliers.append({'article': article, 'choices': [{'id': key, 'name': names[key]} for key in choices]})
    return {
        'available': available, 'has_data': bool(datasets), 'assemblies': assemblies,
        'profiles': profiles, 'profile_currencies': sorted({row['zielwaehrung'] for row in active_profiles}),
        'suppliers': suppliers, 'proposals': proposals,
        'config': config, 'selected': {r['baugruppe_id']: r['menge'] for r in config.get('selections', [])},
        # The offer supplies its explicit calculation date, independently of catalog data dates.
        'default_date': process['created_at'][:10] or date.today().isoformat(),
    }


def ensure_structured_quote(connection, process_id, owner):
    """Select only an evidenced, unique solution and explicit requested quantity."""
    if connection.execute('SELECT 1 FROM structured_quotes WHERE process_id=?', (process_id,)).fetchone():
        return True
    options = selection_options(connection, process_id, owner)
    if not options['available']:
        return False
    supported = [p for p in options['proposals'] if p.get('supported') and p.get('quantity') is not None and not p.get('conflicts')]
    if len(supported) != 1 or len(options['profiles']) != 1:
        return False
    candidate = supported[0]
    config = {
        'selections': [{'baugruppe_id': candidate['baugruppe_id'], 'menge': str(candidate['quantity']),
                        '_sources': {'baugruppe_id': candidate.get('catalog_source', ''), 'menge': candidate.get('quantity_sources', [])}}],
        'profil_id': options['profiles'][0]['profil_id'], 'calculation_date': options['default_date'],
        'supplier_choices': {}, 'scope_notes': '', 'selection_source': 'Quellenbezogener Baugruppenvorschlag',
    }
    connection.execute('INSERT INTO structured_quotes(process_id,config) VALUES(?,?)',
                       (process_id, json.dumps(config, ensure_ascii=False)))
    return True


def quote_context(connection, process_id, owner, currency):
    from .structured import calculate_structured_quote

    saved = connection.execute('SELECT * FROM structured_quotes WHERE process_id=?', (process_id,)).fetchone()
    if not saved:
        return None
    config = json.loads(saved['config'])
    process, requirements, documents, datasets = _inputs(connection, process_id, owner)
    options = selection_options(connection, process_id, owner)
    quote = calculate_structured_quote(datasets, config['selections'], config['profil_id'], config['calculation_date'],
                                       supplier_choices=config.get('supplier_choices', {}))
    quote['mode'] = 'structured'
    quote.setdefault('warnings', [])
    if quote.get('currency') != currency:
        quote['missing'].append('Zielwährung des Kalkulationsprofils stimmt nicht mit der Angebotswährung überein.')
        quote['complete'], quote['sales_price'] = False, None
    if process['status'] in {'Analyse läuft', 'Automatische Verarbeitung läuft'}:
        # Full-process export is allowed once extraction is complete, never on stale files.
        if any(d['extraction_status'] != 'extrahiert' for d in documents):
            quote['missing'].append('Die Dokumentanalyse ist noch nicht vollständig.')
            quote['complete'], quote['sales_price'] = False, None
    selected_ids = {r['baugruppe_id'] for r in config['selections']}
    selected_quantities = {r['baugruppe_id']: Decimal(r['menge']) for r in config['selections']}
    matching_warnings = []
    for assembly in options['assemblies']:
        if assembly['baugruppe_id'] in selected_ids:
            matching_warnings.extend(assembly.get('warnings', []))
            matching_warnings.extend(assembly.get('conflicts', []))
            if not assembly.get('supported'):
                matching_warnings.append('Technische Zuordnung fachlich bestätigen: ' + assembly['bezeichnung'])
            if assembly.get('quantity') is not None and Decimal(str(assembly['quantity'])) != selected_quantities[assembly['baugruppe_id']]:
                matching_warnings.append('Ausgewählte Menge weicht von der belegten Anfragemenge ab: ' + assembly['bezeichnung'])
    quote['warnings'] = list(dict.fromkeys(str(w) for w in [*quote['warnings'], *matching_warnings]))
    sections = [dict(row) for row in connection.execute('SELECT section_type,title,content FROM draft_sections WHERE process_id=? ORDER BY section_type', (process_id,))]
    imports = [dict(row) for row in connection.execute(
        'SELECT d.id,d.sha256,s.data_type FROM internal_documents d JOIN structured_imports s ON s.document_id=d.id WHERE d.owner=? ORDER BY s.data_type', (owner,))]
    process_evidence = {key: process[key] for key in ('customer', 'project_name', 'offer_number', 'requested_delivery', 'language', 'currency', 'selected_template_id')}
    fingerprint = hashlib.sha256(json.dumps([config, requirements, documents, sections, imports, process_evidence],
                                           sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    review_missing = []
    if process['status'] not in {'Anforderungen freigegeben', 'Entwurf erstellt'}:
        review_missing.append('Die Dokumentverarbeitung und Anforderungsprüfung müssen vor der Freigabe abgeschlossen sein.')
    if not requirements or any(not r['approved'] and r['kind'] != 'Option' for r in requirements):
        review_missing.append('Kundenanforderungen prüfen und freigeben.')
    if not documents or any(d['extraction_status'] != 'extrahiert' for d in documents):
        review_missing.append('Kundendokumente vollständig analysieren.')
    open_points = [r for r in requirements if r['approved'] and (r['kind'] == 'Klärungspunkt' or r['requirement_text'].casefold().startswith('offen:'))]
    if (open_points or quote['warnings']) and not config.get('scope_notes', '').strip():
        review_missing.append('Offene Punkte, technische Abweichungen oder Richtwerte durch geprüfte Angebotsannahmen abdecken.')
    approved = bool(saved['review_fingerprint']) and saved['review_fingerprint'] == fingerprint and not review_missing and quote['complete']
    quote['approved'] = approved
    quote['review_missing'] = review_missing
    plans = quote.get('solution_plans', [])
    if config.get('scope_notes'):
        plans = [*plans, {'name': 'Bestätigte Angebotsannahmen', 'concept': config['scope_notes'], 'reviewed': approved}]
    for plan in plans:
        plan['reviewed'] = approved
    return {
        'structured_active': True, 'structured_options': options, 'structured_config': config,
        'calculation': quote, 'calculation_bom': quote.get('material_items', []),
        'bom_items': quote.get('material_items', []), 'cost_lines': quote.get('cost_lines', []),
        'solution_plans': plans, 'calculation_settings': {}, 'calculation_fingerprint': fingerprint,
        'calculation_review_current': approved, 'calculation_internal_files': imports, 'pending_calculation_material': [],
    }


def ensure_planning(connection, process_id, owner, currency):
    """Create a catalog selection only when source quantity and profile are unique."""
    return ensure_structured_quote(connection, process_id, owner)


def calculation_context(connection, process_id, owner, currency):
    """Return the catalog quote or an open structured result without creating data."""
    saved = quote_context(connection, process_id, owner, currency)
    if saved is not None:
        return saved
    from .structured import calculate_structured_quote

    options = selection_options(connection, process_id, owner)
    if not options['available']:
        reason = 'Die Kalkulationsgrundlagen fehlen oder sind unvollständig.'
    elif not options['profiles']:
        reason = f'Es fehlt ein aktives Kalkulationsprofil in der Angebotswährung {currency}.'
    else:
        reason = 'Der Lieferumfang ist noch nicht eindeutig zugeordnet.'
    # Reuse the structured engine's empty result so exports and explanation
    # consumers always receive the same Decimal fields and collection shapes.
    quote = calculate_structured_quote({}, [], '', options['default_date'])
    quote.update(mode='structured', currency=currency, missing=[reason], approved=False, review_missing=[])
    fingerprint = hashlib.sha256(json.dumps(
        [process_id, owner, currency, reason, options['default_date']], ensure_ascii=False,
    ).encode()).hexdigest()
    return {
        'structured_active': False, 'structured_options': options, 'structured_config': {},
        'calculation': quote, 'calculation_bom': [], 'bom_items': [], 'cost_lines': [],
        'solution_plans': [], 'calculation_settings': {}, 'calculation_fingerprint': fingerprint,
        'calculation_review_current': False, 'calculation_internal_files': [], 'pending_calculation_material': [],
    }


def register_routes(app, database, user, get_process, render_exports):
    def redirect(pid, error=''):
        query = '?' + urlencode({'calculation_error': error}) if error else ''
        return RedirectResponse(f'/processes/{pid}{query}#calculation', status_code=303)

    def finish(pid, error=''):
        with database.connect() as connection:
            has_exports = connection.execute('SELECT 1 FROM generated_artifacts WHERE process_id=?', (pid,)).fetchone()
        if has_exports:
            render_exports(pid)
        from ..intelligence.workflow import queue_explanation
        with database.connect() as connection:
            owner = connection.execute('SELECT owner FROM offer_processes WHERE id=?', (pid,)).fetchone()[0]
        queue_explanation(database, pid, owner)
        return redirect(pid, error)

    @app.post('/processes/{process_id}/calculation/currency')
    def change_currency(process_id: int, currency: str = Form(...), owner: str = Depends(user)):
        with database.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            process = get_process(connection, process_id, owner)
            running = connection.execute(
                "SELECT 1 FROM jobs WHERE process_id=? AND job_type!='price_explanation' AND status IN ('queued','running')",
                (process_id,),
            ).fetchone()
            if running or process['status'] not in {'Anforderungen freigegeben', 'Entwurf erstellt'}:
                return redirect(process_id, 'Zuerst die Dokumentverarbeitung abschließen.')
            connection.execute('SAVEPOINT calculation_currency')
            try:
                datasets = load_datasets(connection, owner)
                if not validate_pair(datasets):
                    raise ImportProblem('Zuerst die Material- und Kalkulationsdatei vollständig importieren.')
                profiles = [row for row in datasets['KALKULATION'].tables['Profile']
                            if row['aktiv'] and row['zielwaehrung'] == currency]
                if len(profiles) != 1:
                    raise ImportProblem('Für die gewählte Währung muss genau ein aktives Kalkulationsprofil vorhanden sein.')
                saved = connection.execute('SELECT config FROM structured_quotes WHERE process_id=?', (process_id,)).fetchone()
                if saved:
                    config = json.loads(saved['config'])
                    config['profil_id'] = profiles[0]['profil_id']
                    connection.execute("UPDATE structured_quotes SET config=?,review_fingerprint='' WHERE process_id=?",
                                       (json.dumps(config, ensure_ascii=False), process_id))
                connection.execute('UPDATE offer_processes SET currency=? WHERE id=?', (currency, process_id))
                if not ensure_structured_quote(connection, process_id, owner):
                    raise ImportProblem('Die Währung wurde nicht geändert. Der Lieferumfang ist nicht eindeutig zugeordnet.')
                quote = quote_context(connection, process_id, owner, currency)['calculation']
                if not quote['complete']:
                    reason = quote['missing'][0] if quote['missing'] else 'Preisgrundlagen prüfen.'
                    raise ImportProblem('Die Währung wurde nicht geändert. Die Kalkulation ist noch unvollständig: ' + reason)
                connection.execute('UPDATE offer_processes SET updated_at=? WHERE id=?', (now(), process_id))
                database.audit(connection, process_id, owner, 'Angebotswährung geändert',
                               f"{process['currency']} → {currency}; Kalkulationsprofil {profiles[0]['profil_id']}")
                connection.execute('RELEASE calculation_currency')
            except ImportProblem as exc:
                connection.execute('ROLLBACK TO calculation_currency')
                connection.execute('RELEASE calculation_currency')
                return redirect(process_id, str(exc))
        return finish(process_id)

    @app.post('/processes/{process_id}/structured-calculation')
    async def save(request: Request, process_id: int, owner: str = Depends(user)):
        form = await request.form()
        error = ''
        with database.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            process = get_process(connection, process_id, owner)
            if process['status'] not in {'Anforderungen freigegeben', 'Entwurf erstellt'}:
                return redirect(process_id, 'Zuerst die Dokumentanalyse und Anforderungsprüfung abschließen.')
            connection.execute('SAVEPOINT structured_selection')
            try:
                datasets = load_datasets(connection, owner)
                if not validate_pair(datasets):
                    raise ImportProblem('Zuerst die Material- und Kalkulationsdatei vollständig importieren.')
                profiles = {r['profil_id']: r for r in datasets['KALKULATION'].tables['Profile'] if r['aktiv']}
                profile = str(form.get('profil_id', ''))
                if profile not in profiles or profiles[profile]['zielwaehrung'] != process['currency']:
                    raise ImportProblem('Aktives Kalkulationsprofil in der Angebotswährung auswählen.')
                calculation_date = str(form.get('calculation_date', ''))
                try:
                    date.fromisoformat(calculation_date)
                except ValueError:
                    raise ImportProblem('Gültigen Kalkulationsstichtag angeben.')
                assembly_ids = form.getlist('assembly_id')
                if not assembly_ids or len(assembly_ids) != len(set(assembly_ids)):
                    raise ImportProblem('Mindestens eine Baugruppe auswählen; jede Baugruppe einmal angeben.')
                available = {r['baugruppe_id']: r for r in datasets['MATERIAL'].tables['Baugruppen'] if r['aktiv']}
                selections = []
                for key in assembly_ids:
                    if key not in available:
                        raise ImportProblem('Ausgewählte Baugruppe ist nicht aktiv oder nicht vorhanden.')
                    try:
                        quantity = Decimal(str(form.get('quantity_' + key, '')).replace(',', '.'))
                    except InvalidOperation:
                        raise ImportProblem(f'{key}: Gültige Bedarfsmengen angeben.')
                    if not quantity.is_finite() or quantity <= 0 or (available[key]['einheit_code'] in {'STK', 'SATZ'} and quantity != quantity.to_integral_value()):
                        raise ImportProblem(f'{key}: Positive Menge in der Basiseinheit angeben; STK und SATZ müssen ganzzahlig sein.')
                    selections.append({'baugruppe_id': key, 'menge': str(quantity), '_sources': {
                        'baugruppe_id': available[key]['_sources']['baugruppe_id'],
                        'menge': f"Angebot {process['offer_number']}, fachlich ausgewählte Baugruppenmenge",
                    }})
                suppliers = {key.removeprefix('supplier_'): str(value) for key, value in form.items() if key.startswith('supplier_') and value}
                config = {'selections': selections, 'profil_id': profile, 'calculation_date': calculation_date,
                          'supplier_choices': suppliers, 'scope_notes': str(form.get('scope_notes', '')).strip(),
                          'selection_source': 'Fachlich ausgewählte Katalogbaugruppen'}
                connection.execute('INSERT INTO structured_quotes(process_id,config,review_fingerprint) VALUES(?,?,?) '
                                   'ON CONFLICT(process_id) DO UPDATE SET config=excluded.config,review_fingerprint=excluded.review_fingerprint',
                                   (process_id, json.dumps(config, ensure_ascii=False), ''))
                context = quote_context(connection, process_id, owner, process['currency'])
                if form.get('reviewed'):
                    reasons = [*context['calculation']['missing'], *context['calculation']['review_missing']]
                    if reasons:
                        error = 'Entwurf gespeichert; Freigabe noch offen: ' + '; '.join(reasons)
                    else:
                        connection.execute('UPDATE structured_quotes SET review_fingerprint=? WHERE process_id=?',
                                           (context['calculation_fingerprint'], process_id))
                database.audit(connection, process_id, owner, 'Tabellenkalkulation gespeichert', json.dumps(selections, ensure_ascii=False))
                connection.execute('RELEASE structured_selection')
            except ImportProblem as exc:
                # Validation before persistence preserves the previous selection.
                connection.execute('ROLLBACK TO structured_selection')
                connection.execute('RELEASE structured_selection')
                return redirect(process_id, str(exc))
        return finish(process_id, error)
