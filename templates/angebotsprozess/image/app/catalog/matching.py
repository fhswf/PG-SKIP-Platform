"""Evidence based assembly proposals for the versioned material catalogue.

This module proposes, never approves.  Customer quantities are not added across
documents, component quantities are not mistaken for an order quantity, and a
technical contradiction remains visible even when an assembly name fits.
"""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal, InvalidOperation
import re
import unicodedata

from .imports import Dataset


_STOP = set('der die das den dem des ein eine einer eines einem einen fuer fur zur zum und oder mit von vom bei auf im in an zu ist sind wird werden muss soll je pro inklusive komplett vollstaendig genau samt erforderlich vorgesehen benoetigt technisch technische ausfuehrung'.split())
_WORD_NUMBERS = dict(zip(('ein', 'eine', 'einer', 'eins', 'zwei', 'drei', 'vier', 'fuenf', 'sechs', 'sieben', 'acht', 'neun', 'zehn', 'elf', 'zwoelf'), ('1', '1', '1', '1', '2', '3', '4', '5', '6', '7', '8', '9', '10', '11', '12')))


def _normal(value):
    text = str(value or '').casefold().replace('ß', 'ss')
    text = text.replace('ä', 'ae').replace('ö', 'oe').replace('ü', 'ue')
    return ''.join(c for c in unicodedata.normalize('NFKD', text) if not unicodedata.combining(c))


def _stem(word):
    for ending in ('en', 'es', 'er', 'e', 'n', 's'):
        if len(word) > 6 and word.endswith(ending):
            return word[:-len(ending)]
    return word


def _tokens(value):
    return {_stem(w) for w in re.findall(r'[a-z][a-z0-9]*', _normal(value)) if w not in _STOP and len(w) > 2}


def _similarity(subject, description):
    wanted, available = _tokens(subject), _tokens(description)
    return len(wanted & available) / len(wanted) if wanted else 0.0


def _number(value):
    value = str(value or '').strip().replace(' ', '')
    if re.fullmatch(r'\d{1,3}(?:\.\d{3})+(?:,\d+)?', value):
        value = value.replace('.', '')
    try:
        number = Decimal(value.replace(',', '.'))
        return number if number.is_finite() else None
    except InvalidOperation:
        return None


def _numeric_words(text):
    return re.sub(r'\b[a-z]+\b', lambda m: _WORD_NUMBERS.get(m[0], m[0]), _normal(text))


def _unit(value):
    return {'stueck': 'STK', 'stuck': 'STK', 'stk': 'STK', 'satz': 'SATZ', 'saetze': 'SATZ', 'm': 'M', 'kg': 'KG', 'h': 'H'}.get(_normal(value).strip(' .'), str(value).upper())


def _excluded(text, category=''):
    text = _normal(text)
    return ('beistell' in _normal(category) or 'kundenseitig' in _normal(category)
            or bool(re.search(r'\b(?:kundenbeistellung\w*|kundenseitig\w*|bauseitig\w*|vom kunden|wir stellen|kein\w*|nicht (?:bestandteil|zu liefern|enthalten)|entfall\w*)\b', text)))


def _evidence(requirements, documents):
    evidence, supplied, rows, order_quantities = [], [], [], []
    for requirement in requirements:
        item = dict(requirement)
        if 'approved' in item and not item['approved']:
            continue
        if _normal(item.get('kind')) in {'option', 'klaerungspunkt', 'klarungspunkt'}:
            continue
        text = str(item.get('requirement_text', item.get('text', '')) or '').strip()
        if not text:
            continue
        source = str(item.get('source_locator') or f"Anforderung {item.get('id', '?')}")
        entry = {'text': text, 'source': source}
        (supplied if _excluded(text, item.get('category', '')) else evidence).append(entry)
    for document in documents or []:
        document = dict(document)
        name = str(document.get('original_name', document.get('name', 'Kundendokument')))
        text = str(document.get('extracted_text', document.get('text', '')) or '')
        header, sheet = None, ''
        for line_number, raw in enumerate(text.splitlines(), 1):
            line = raw.strip()
            table = re.fullmatch(r'\[Tabelle:\s*(.*?)\]', line)
            if table:
                sheet, header = table[1], None
                continue
            if not line:
                continue
            source = f'{name}, ' + (f'Tabelle {sheet}, ' if sheet else '') + f'extrahierte Zeile {line_number}'
            cells = [cell.strip() for cell in line.split('|')]
            normalized = [_normal(cell) for cell in cells]
            if 'bestandteil' in normalized and 'menge' in normalized:
                header = {field: normalized.index(field) for field in normalized}
                continue
            if len(cells) == 2 and re.fullmatch(r'(?:anfrage|bestell|auftrags|angebots|gesamt)menge(?:\s*\([^)]*\))?', normalized[0]):
                quantity = _number(cells[1])
                if quantity is not None and quantity > 0:
                    order_quantities.append({'quantity': quantity, 'source': source, 'text': line})
            if header and len(cells) > max(header.values()):
                def cell(field):
                    return cells[header[field]] if field in header else ''
                subject = cell('bestandteil')
                if not subject:
                    continue
                entry = {'text': line, 'source': source, 'subject': subject, 'specification': cell('technische vorgabe'),
                         'quantity': str(_number(cell('menge'))) if _number(cell('menge')) is not None else None,
                         'unit': _unit(cell('einheit')), 'position': cell('position')}
                if _excluded(subject + ' ' + cell('technische vorgabe'), cell('kategorie')):
                    supplied.append(entry)
                else:
                    rows.append(entry)
                    evidence.append(entry)
            else:
                # Preserve each sentence separately: an exclusion of site assembly
                # must not exclude the supplier's assembly in the preceding sentence.
                for sentence in re.split(r'(?<=[.!?])\s+(?=[A-ZÄÖÜ])', line):
                    entry = {'text': sentence, 'source': source}
                    (supplied if _excluded(sentence) else evidence).append(entry)
    # Repeated sources are references to the same scope, never additional units.
    def unique(items, keys):
        seen, result = set(), []
        for item in items:
            key = tuple(_normal(item.get(key, '')) for key in keys)
            if key not in seen:
                result.append(item)
                seen.add(key)
        return result
    return unique(evidence, ('source', 'text')), unique(supplied, ('subject', 'text')), unique(rows, ('subject', 'quantity', 'specification')), order_quantities


def _features(material, article_id):
    definitions = {r['merkmal_code']: r for r in material.tables.get('Merkmaldefinitionen', [])}
    return [(definitions.get(row['merkmal_code'], {}), row) for row in material.tables.get('Artikelmerkmale', []) if row['artikel_id'] == article_id]


def _expected_feature(definition, text):
    """Extract only values tied to a dimension, unit or labelled property."""
    text = _numeric_words(text)
    label = _normal(definition.get('bezeichnung', ''))
    code = _normal(definition.get('merkmal_code', ''))
    unit = definition.get('einheit_code', '')
    dimensions = re.search(r'(\d+(?:[.,]\d+)?)\s*[x×]\s*(\d+(?:[.,]\d+)?)(?:\s*[x×]\s*(\d+(?:[.,]\d+)?))?\s*mm\b', text)
    if dimensions and unit == 'MM':
        for marker, index in (('laeng', 1), ('breit', 2), ('dick', 3), ('hoehe', 3)):
            if marker in label or marker in code:
                return _number(dimensions[index]) if dimensions[index] else None
    pressure_range = re.search(r'(\d+(?:[.,]\d+)?)\s*(?:[-–]|bis)\s*(\d+(?:[.,]\d+)?)\s*bar\b', text)
    if unit == 'BAR' and pressure_range:
        if 'min' in code or 'untere' in label:
            return _number(pressure_range[1])
        if 'max' in code or 'obere' in label:
            return _number(pressure_range[2])
        preset = re.search(r'(?:voreingestellt|voreinstellung|voreingestellte\w*)\s*(?:auf\s*)?(\d+(?:[.,]\d+)?)\s*bar\b', text)
        if preset and ('vorein' in code or 'vorein' in label):
            return _number(preset[1])
        return None
    if unit == 'STK' and ('anzahl' in label or 'anzahl' in code):
        nouns = _tokens(label) - _tokens('Anzahl versorgter vorhandener benoetigter')
        for match in re.finditer(r'(\d+(?:[.,]\d+)?)\s+([a-z]+)', text):
            if _stem(match[2]) in nouns:
                return _number(match[1])
        return None
    if unit in {'N', 'NM', 'BAR', 'MM', 'KG', 'M'}:
        values = {_number(m[1]) for m in re.finditer(r'(\d+(?:[.,]\d+)?)\s*' + re.escape(unit.lower()) + r'\b', text)}
        if len(values) == 1:
            return values.pop()
    return None


def _check_features(material, article, scope):
    conflicts, checks = [], []
    text = str(scope.get('specification') or scope['text'])
    normalized = _normal(text)
    catalog_text = _normal(' '.join(str(article.get(field, '')) for field in ('artikel_id', 'bezeichnung', 'beschreibung')))
    for model in re.findall(r'\b(?:modell|typ|artikelnummer|ausfuehrung)\s*:?\s*([a-z0-9][a-z0-9.-]*\d[a-z0-9.-]*)\b', normalized):
        if not re.search(r'(?<!\w)' + re.escape(model) + r'(?!\w)', catalog_text):
            conflicts.append(f"{article['artikel_id']}: Geforderter Typ {model} ist im Katalogartikel nicht belegt ({scope['source']}).")
    for definition, feature in _features(material, article['artikel_id']):
        source_field = 'wert_zahl' if feature.get('wert_zahl') is not None else 'wert_text'
        actual, expected = feature.get(source_field), None
        if source_field == 'wert_zahl':
            expected = _expected_feature(definition, text)
            # Decimal grouping is language-specific; normalize before comparing.
            actual_number = Decimal(actual)
            if expected is not None and expected != actual_number:
                conflicts.append(f"{article['artikel_id']}: {definition.get('bezeichnung', feature['merkmal_code'])}: benötigt {expected}, Katalog {actual} ({scope['source']}; {feature.get('_sources', {}).get(source_field, '')}).")
        elif actual:
            expected_tokens = _tokens(actual)
            if expected_tokens and expected_tokens <= _tokens(text):
                expected = actual
            else:
                # Named material and actuation alternatives are explicit technical
                # contradictions, rather than a weaker name similarity score.
                alternatives = re.findall(r'\b(?:aluminium|edelstahl|stahl|messing|kunststoff|[a-z]*ventil|manuell|automatisch)\b', normalized)
                if ('werkstoff' in _normal(definition.get('bezeichnung')) or 'betaetig' in _normal(definition.get('bezeichnung'))):
                    relevant = [w for w in alternatives if ('ventil' in w or w in {'manuell', 'automatisch'}) == ('betaetig' in _normal(definition.get('bezeichnung')))]
                    if relevant:
                        conflicts.append(f"{article['artikel_id']}: {definition.get('bezeichnung')}: Kundenangabe {', '.join(relevant)}, Katalog {actual} ({scope['source']}).")
        checks.append({'feature': feature['merkmal_code'], 'value': actual, 'expected': str(expected) if expected is not None else None,
                       'verified': expected is not None, 'source': feature.get('_sources', {}).get(source_field, ''), 'customer_source': scope['source']})
    return conflicts, checks


def _components(material, assembly_id):
    articles = {r['artikel_id']: r for r in material.tables.get('Artikel', [])}
    positions = defaultdict(list)
    for row in material.tables.get('Baugruppenpositionen', []):
        positions[row['baugruppe_id']].append(row)
    found = {}
    def visit(key, factor, path):
        if key in path:
            return
        for row in positions[key]:
            amount = factor * Decimal(row['menge'])
            component_id = row['komponenten_id']
            if row['komponenten_typ'] == 'BAUGRUPPE':
                visit(component_id, amount, path | {key})
            elif component_id in articles:
                entry = found.setdefault(component_id, {'article': articles[component_id], 'quantity': Decimal(0), 'sources': []})
                entry['quantity'] += amount
                entry['sources'].append(row.get('_sources', {}).get('menge', f"Baugruppenposition {row.get('position_id', '?')}"))
    visit(assembly_id, Decimal(1), set())
    return list(found.values())


def propose_assemblies(material: Dataset, requirements: list[dict], documents: list[dict] | None = None) -> list[dict]:
    """Return ranked grounded candidates, including conflicts and exact provenance.

    ``quantity`` is a decimal string or None and always an explicit overall order
    quantity.  ``supported`` means no detected scope/technical contradiction; the
    caller must still obtain user confirmation before applying a proposal.
    Document dictionaries accept ``name``/``text`` or database column names.
    """
    evidence, excluded, scope_rows, quantities = _evidence(requirements, documents)
    result = []
    for assembly in material.tables.get('Baugruppen', []):
        if not assembly.get('aktiv', True):
            continue
        name = assembly['bezeichnung']
        title_tokens = _tokens(name)
        name_evidence = [e for e in evidence if (_similarity(name, e['text']) >= .75 and len(title_tokens & _tokens(e['text'])) >= min(2, len(title_tokens))) or re.search(r'(?<!\w)' + re.escape(assembly['baugruppe_id']) + r'(?!\w)', e['text'], re.I)]
        components = _components(material, assembly['baugruppe_id'])
        coverage, conflicts, warnings = [], [], []
        for scope in scope_rows:
            matches = sorted([(.85 * _similarity(scope['subject'], c['article']['bezeichnung'])
                               + .15 * _similarity(c['article']['bezeichnung'], scope['subject']), c)
                              for c in components], key=lambda pair: pair[0], reverse=True)
            best_score = matches[0][0] if matches else 0
            best = [c for score, c in matches if score == best_score]
            record = dict(scope)
            record.update(artikel_id=None, catalog_sources=[], features=[])
            if best_score >= .65 and len(best) == 1:
                component = best[0]
                article = component['article']
                record.update(artikel_id=article['artikel_id'], catalog_quantity=str(component['quantity']),
                              catalog_sources=component['sources'] + [article.get('_sources', {}).get('bezeichnung', '')])
                wanted = _number(scope.get('quantity'))
                if wanted is not None and wanted != component['quantity']:
                    conflicts.append(f"{scope['subject']}: Kundenbedarf {wanted}, Baugruppe {component['quantity']} je Einheit ({scope['source']}).")
                if scope['unit'] and _unit(scope['unit']) != article['einheit_code']:
                    conflicts.append(f"{scope['subject']}: Einheit {scope['unit']} passt nicht zu {article['einheit_code']} ({scope['source']}).")
                feature_conflicts, checks = _check_features(material, article, scope)
                conflicts.extend(feature_conflicts)
                record['features'] = checks
                if not article.get('aktiv', True):
                    conflicts.append(f"{article['artikel_id']}: Artikel ist inaktiv.")
            else:
                warnings.append(f"Lieferposition nicht eindeutig durch die Baugruppe abgedeckt: {scope['subject']} ({scope['source']}).")
            coverage.append(record)
        # A corrected/approved prose requirement can contradict an older table.
        # Check both sources; retaining the table must not hide that conflict.
        structured_keys = {(row['source'], row['text']) for row in scope_rows}
        for component in components:
            article = component['article']
            for entry in evidence:
                if (entry['source'], entry['text']) in structured_keys:
                    continue
                if _similarity(article['bezeichnung'], entry['text']) < .9:
                    continue
                additional_conflicts, _ = _check_features(material, article, entry)
                conflicts.extend(additional_conflicts)
        # Name alone can propose a candidate, but cannot certify an unvalidated
        # bill of material.  A broad generic category cannot select an arbitrary BG.
        covered = {row['artikel_id'] for row in coverage if row['artikel_id']}
        coverage_ratio = len(covered) / len(components) if components else 0
        if not name_evidence and not (len(covered) >= 2 and coverage_ratio >= .75):
            continue
        for entry in excluded:
            for component in components:
                article_name = component['article']['bezeichnung']
                matched = (_similarity(entry['subject'], article_name) >= .75 if entry.get('subject')
                           else _similarity(article_name, entry['text']) >= .9)
                if matched:
                    conflicts.append(f"Kundenbeistellung/Ausschluss ist in der Baugruppe enthalten: {entry.get('subject') or article_name} ({entry['source']}).")
        candidate_quantities = list(quantities)
        for entry in name_evidence:
            text = _numeric_words(entry['text'])
            for match in re.finditer(r'\b(?:angebot|anfrage|bestellung)\s+(?:fuer|ueber|von)\s+(\d+(?:[.,]\d+)?)\s+(?:stueck|stk\.?|satz|saetze)\b(.{0,180})', text):
                if _similarity(name, match[2]) >= .75:
                    candidate_quantities.append({'quantity': _number(match[1]), 'source': entry['source'], 'text': entry['text']})
        quantity_values = {q['quantity'] for q in candidate_quantities if q['quantity'] is not None and q['quantity'] > 0}
        quantity = next(iter(quantity_values)) if len(quantity_values) == 1 else None
        if len(quantity_values) > 1:
            conflicts.append('Widersprüchliche Anfragemengen: ' + ', '.join(str(q) for q in sorted(quantity_values)) + '; keine Menge automatisch gewählt.')
        elif quantity is None:
            warnings.append('Explizite Anfragemenge der vollständigen Baugruppe fehlt; keine Menge angenommen.')
        if scope_rows and covered != {c['article']['artikel_id'] for c in components}:
            missing = [c['article']['bezeichnung'] for c in components if c['article']['artikel_id'] not in covered]
            if missing:
                warnings.append('Baugruppenbestandteile ohne eindeutige Lieferposition: ' + ', '.join(missing) + '.')
        if not scope_rows:
            warnings.append('Keine strukturierten Lieferpositionen zum vollständigen technischen Abgleich vorhanden.')
        result.append({'baugruppe_id': assembly['baugruppe_id'], 'name': name, 'quantity': str(quantity) if quantity is not None else None,
                       'quantity_sources': list(dict.fromkeys(q['source'] for q in candidate_quantities)),
                       'reason': 'Baugruppenbezeichnung und belegte Lieferpositionen mit dem importierten Katalog abgeglichen.',
                       'evidence': name_evidence, 'coverage': coverage, 'excluded': excluded,
                       'warnings': list(dict.fromkeys(warnings)), 'conflicts': list(dict.fromkeys(conflicts)),
                       'score': round((1 if name_evidence else 0) + coverage_ratio, 4),
                       'supported': not conflicts and bool(name_evidence or covered) and all(row['artikel_id'] for row in coverage),
                       'catalog_source': assembly.get('_sources', {}).get('baugruppe_id', '')})
    return sorted(result, key=lambda row: (not row['supported'], -row['score'], row['baugruppe_id']))
