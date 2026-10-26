"""Deterministic calculation for the versioned material/calculation workbooks.

The caller supplies the selected assemblies, order quantities, profile and date.
Descriptions and LLM output never supply prices or executable calculation rules.
Amounts remain Decimals and every derived position retains its input cells.
"""
from __future__ import annotations

from collections import defaultdict, deque
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext

from ..catalog.imports import Dataset, ImportProblem, validate_dataset, validate_pair


ZERO = Decimal('0.00')
ONE = Decimal('1')
CENT = Decimal('0.01')


def _money(value):
    with localcontext() as context:
        context.prec = max(64, len(value.as_tuple().digits) + max(value.adjusted(), 0) + 4)
        return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _cells(value):
    """Flatten source maps without interpreting their contents as instructions."""
    if isinstance(value, str):
        return [value] if value else []
    if isinstance(value, dict):
        return list(dict.fromkeys(cell for item in value.values() for cell in _cells(item)))
    if isinstance(value, (list, tuple, set)):
        return list(dict.fromkeys(cell for item in value for cell in _cells(item)))
    return []


def _source(row, field):
    return row.get('_sources', {}).get(field) or f"{row.get('_sheet', 'Daten')}, Zeile {row.get('_row', '?')}, {field}"


def _row_cells(row):
    return _cells(row.get('_sources', {}))


def _valid(row, calculation_date):
    return row['gueltig_ab'] <= calculation_date <= (row.get('gueltig_bis') or '9999-12-31')


def _blank():
    result = {name: ZERO for name in (
        'material_cost', 'labor_cost', 'other_cost', 'external_cost',
        'manufacturing_labor_cost', 'direct_cost', 'material_overhead',
        'manufacturing_overhead', 'project_overhead', 'subtotal', 'risk_cost',
        'cost_after_risk', 'warranty_reserve', 'contribution',
        'cost_rule_total', 'sales_rule_total',
    )}
    result.update(complete=False, missing=[], warnings=[], currency='', sales_price=None,
                  material_items=[], cost_lines=[], solution_plans=[], rules=[],
                  source_cells=[], assembly_quantities={}, supplier_options={})
    return result


def calculate_structured_quote(datasets, selections, profil_id, calculation_date, *, supplier_choices=None):
    """Evaluate schema 1.0.0, returning an open result for unresolved inputs.

    ``datasets`` maps MATERIAL/KALKULATION to Dataset instances (or their JSON
    dictionaries). ``selections`` contains ``baugruppe_id`` and positive
    ``menge``; optional ``_sources`` / ``source_locator`` preserve customer
    evidence. Supplier choices map article IDs to explicitly selected suppliers.

    ``complete`` describes a fully determined calculation, not a commercial
    approval. RICHTWERT assumptions are returned as warnings and all positions
    remain unreviewed so the workflow can manage approval separately.
    """
    result = _blank()
    missing = result['missing']
    prepared = {}
    for kind in ('MATERIAL', 'KALKULATION'):
        value = (datasets or {}).get(kind)
        if value is None:
            missing.append(f'Strukturierte Grundlagen {kind} fehlen.')
            continue
        prepared[kind] = value if isinstance(value, Dataset) else Dataset(**value)
    if missing:
        return result
    try:
        for dataset in prepared.values():
            validate_dataset(dataset)
        validate_pair(prepared)
    except ImportProblem as exc:
        missing.append(str(exc))
        return result
    try:
        chosen_date = date.fromisoformat(str(calculation_date)).isoformat()
        if chosen_date != str(calculation_date):
            raise ValueError
    except (ValueError, TypeError):
        missing.append('Kalkulationsstichtag: Ein ausdrückliches Datum im Format JJJJ-MM-TT ist erforderlich.')
        return result
    material = prepared['MATERIAL'].tables
    calculation = prepared['KALKULATION'].tables
    profiles = {r['profil_id']: r for r in calculation['Profile']}
    profile = profiles.get(profil_id)
    if profile is None:
        missing.append(f'Kalkulationsprofil {profil_id!r} ist nicht vorhanden.')
        return result
    result['currency'] = profile['zielwaehrung']
    result['profile_id'] = profil_id
    result['calculation_date'] = chosen_date
    if profile['aktiv'] is not True:
        missing.append(f"{_source(profile, 'aktiv')}: Kalkulationsprofil {profil_id} ist inaktiv.")
        return result
    # Preserve precision through component multiplication, conversion and line
    # rounding. Imported decimal values are strings, so their width is known.
    numeric_fields = {'preis_netto', 'preismenge', 'staffel_ab_menge', 'staffel_bis_menge',
                      'menge', 'satz_netto_pro_h', 'stunden', 'satz', 'betrag_netto', 'kurs'}
    numeric_values = [value for dataset in prepared.values() for rows in dataset.tables.values()
                      for row in rows for key, value in row.items() if key in numeric_fields and value is not None]
    numeric_values += [selection.get('menge') for selection in (selections or [])]
    numeric_width = 16
    for value in numeric_values:
        try:
            number = Decimal(str(value))
            if number.is_finite():
                numeric_width = max(numeric_width, len(number.as_tuple().digits) + abs(number.as_tuple().exponent))
        except (InvalidOperation, TypeError, ValueError):
            pass  # Selection validation below supplies the actionable error.
    with localcontext() as context:
        context.prec = max(64, numeric_width * (len(material['Baugruppen']) + 8))
        engine = _Calculator(result, material, calculation, chosen_date, supplier_choices or {})
        engine.calculate(selections or [])
    return result


class _Calculator:
    def __init__(self, result, material, calculation, calculation_date, supplier_choices):
        self.result = result
        self.material = material
        self.calculation = calculation
        self.day = calculation_date
        self.suppliers = supplier_choices
        self.articles = {r['artikel_id']: r for r in material['Artikel']}
        self.groups = {r['baugruppe_id']: r for r in material['Baugruppen']}
        self.vendors = {r['lieferant_id']: r for r in material['Lieferanten']}
        self.positions = defaultdict(list)
        for row in material['Baugruppenpositionen']:
            self.positions[row['baugruppe_id']].append(row)
        self.group_qty = defaultdict(lambda: Decimal('0'))
        self.group_sources = defaultdict(list)
        self.article_qty = defaultdict(lambda: Decimal('0'))
        self.article_sources = defaultdict(list)
        self.sources = _row_cells(next(r for r in calculation['Profile'] if r['profil_id'] == result['profile_id']))

    def problem(self, row, field, message):
        self.result['missing'].append(f'{_source(row, field)}: {message}')

    def add_sources(self, row):
        self.sources.extend(_row_cells(row))

    def fx(self, currency, row, field):
        target = self.result['currency']
        if currency == target:
            return ONE, []
        candidates = [r for r in self.calculation['Wechselkurse']
                      if r['von_waehrung'] == currency and r['nach_waehrung'] == target and _valid(r, self.day)]
        if len(candidates) != 1:
            self.problem(row, field, f'Genau ein direkter Wechselkurs {currency} → {target} am {self.day} ist erforderlich; '
                         f'{len(candidates)} Treffer. Keine automatische Umkehrung oder Verkettung.')
            return None, []
        self.add_sources(candidates[0])
        return Decimal(candidates[0]['kurs']), _row_cells(candidates[0])

    def select_groups(self, selections):
        roots = set()
        selected_quantities = defaultdict(lambda: Decimal('0'))
        for index, selection in enumerate(selections, 1):
            group_id = selection.get('baugruppe_id')
            group = self.groups.get(group_id)
            if group is None:
                self.result['missing'].append(f'Angebotsauswahl {index}: Unbekannte Baugruppe {group_id!r}.')
                continue
            value = selection.get('menge')
            try:
                quantity = Decimal(str(value)) if not isinstance(value, bool) else Decimal('NaN')
                valid = quantity.is_finite() and quantity > 0
            except (InvalidOperation, ValueError, TypeError):
                valid = False
            if not valid:
                self.result['missing'].append(f'Angebotsauswahl {index}, {group_id}: Menge muss eine endliche Zahl größer als 0 sein.')
                continue
            if group['einheit_code'] in {'STK', 'SATZ'} and quantity != quantity.to_integral_value():
                self.result['missing'].append(f'Angebotsauswahl {index}, {group_id}: Menge in {group["einheit_code"]} muss ganzzahlig sein.')
                continue
            roots.add(group_id)
            self.group_qty[group_id] += quantity
            selected_quantities[group_id] += quantity
            self.group_sources[group_id].extend(_cells(selection.get('_sources') or selection.get('sources'))
                                                 or _cells(selection.get('source_locator'))
                                                 or [f'Angebotsauswahl {index}: {group_id}, Menge {quantity}'])
        if not roots:
            self.result['missing'].append('Mindestens eine Baugruppe mit bestätigter Angebotsmenge auswählen.')
            return
        # Build the reachable graph first, then propagate quantities in
        # topological order. Shared subassemblies are expanded once in total.
        reachable = set()
        queue = list(roots)
        edges = defaultdict(list)
        indegree = defaultdict(int)
        while queue:
            group_id = queue.pop()
            if group_id in reachable:
                continue
            reachable.add(group_id)
            group = self.groups[group_id]
            if group['material_kalkulation'] == 'ARTIKELPREIS':
                continue
            for position in self.positions[group_id]:
                if position['komponenten_typ'] == 'BAUGRUPPE':
                    child = position['komponenten_id']
                    edges[group_id].append((child, position))
                    indegree[child] += 1
                    queue.append(child)
        ready = deque(sorted(group_id for group_id in reachable if indegree[group_id] == 0))
        while ready:
            group_id = ready.popleft()
            group = self.groups[group_id]
            quantity = self.group_qty[group_id]
            self.add_sources(group)
            if group['einheit_code'] in {'STK', 'SATZ'} and quantity != quantity.to_integral_value():
                self.problem(group, 'einheit_code', f'Abgeleiteter Bedarf {quantity} für Baugruppe {group_id} in '
                             f'{group["einheit_code"]} muss ganzzahlig sein; Auswahl und Stücklistenmengen prüfen.')
            if group['aktiv'] is not True:
                self.problem(group, 'aktiv', f'Baugruppe {group_id} ist inaktiv und darf nicht ausgewählt werden.')
            if group['material_kalkulation'] == 'ARTIKELPREIS':
                article_id = group['preisartikel_id']
                self.article_qty[article_id] += quantity
                self.article_sources[article_id].extend(self.group_sources[group_id] + [_source(group, 'preisartikel_id')])
            else:
                for position in sorted(self.positions[group_id], key=lambda row: row['position_nr']):
                    if position['komponenten_typ'] == 'ARTIKEL':
                        article_id = position['komponenten_id']
                        self.article_qty[article_id] += quantity * Decimal(position['menge'])
                        self.article_sources[article_id].extend(self.group_sources[group_id] + [_source(position, 'menge')])
                        self.add_sources(position)
                for child, position in edges[group_id]:
                    self.group_qty[child] += quantity * Decimal(position['menge'])
                    self.group_sources[child].extend(self.group_sources[group_id] + [_source(position, 'menge')])
                    self.add_sources(position)
                    indegree[child] -= 1
                    if indegree[child] == 0:
                        ready.append(child)
        self.result['assembly_quantities'] = dict(self.group_qty)
        for group_id in sorted(roots):
            group = self.groups[group_id]
            self.result['solution_plans'].append({
                'name': group['bezeichnung'], 'concept': group['beschreibung'],
                'baugruppe_id': group_id, 'quantity': selected_quantities[group_id],
                'reviewed': False, 'sources': _row_cells(group),
                'source_cells': {'selection': self.group_sources[group_id], 'catalog': group['_sources']},
            })

    def materials(self):
        for article_id, quantity in self.article_qty.items():
            article = self.articles[article_id]
            self.add_sources(article)
            if article['einheit_code'] in {'STK', 'SATZ'} and quantity != quantity.to_integral_value():
                self.problem(article, 'einheit_code', f'Abgeleiteter Bedarf {quantity} für Artikel {article_id} in '
                             f'{article["einheit_code"]} muss ganzzahlig sein; Auswahl und Stücklistenmengen prüfen.')
            candidates = [r for r in self.material['Materialpreise'] if r['artikel_id'] == article_id
                          and _valid(r, self.day) and Decimal(r['staffel_ab_menge']) <= quantity
                          and (r['staffel_bis_menge'] is None or quantity < Decimal(r['staffel_bis_menge']))
                          and self.vendors[r['lieferant_id']]['aktiv'] is True]
            options = list(dict.fromkeys(r['lieferant_id'] for r in candidates))
            self.result['supplier_options'][article_id] = options
            selected_supplier = self.suppliers.get(article_id)
            if selected_supplier:
                candidates = [r for r in candidates if r['lieferant_id'] == selected_supplier]
            price = candidates[0] if len(candidates) == 1 else None
            if article['aktiv'] is not True:
                self.problem(article, 'aktiv', f'Artikel {article_id} ist inaktiv und darf nicht neu ausgewählt werden.')
            if price is None:
                relevant = [r for r in self.material['Materialpreise'] if r['artikel_id'] == article_id]
                locations = ', '.join(_source(r, 'preis_netto') for r in relevant)
                suffix = f' Geprüfte Preiszellen: {locations}.' if locations else ''
                self.problem(article, 'artikel_id', f'Artikel {article_id}, Gesamtmenge {quantity}, Stichtag {self.day}: '
                             f'Genau ein gültiger Preis mit aktivem Lieferanten erforderlich; {len(candidates)} Treffer.'
                             + (' Lieferantenwahl erforderlich.' if len(candidates) > 1 else '') + suffix)
            factor, fx_sources = self.fx(price['waehrung'], price, 'waehrung') if price else (None, [])
            unit_price = Decimal(price['preis_netto']) / Decimal(price['preismenge']) * factor if factor is not None else None
            amount = _money(quantity / Decimal(price['preismenge']) * Decimal(price['preis_netto']) * factor) if factor is not None else None
            source_map = {
                'article': article['_sources'], 'quantity': list(dict.fromkeys(self.article_sources[article_id])),
                'price': price['_sources'] if price else {}, 'exchange_rate': fx_sources,
            }
            locator = '; '.join(_cells(source_map))
            self.result['material_items'].append({
                'position': len(self.result['material_items']) + 1, 'article_id': article_id,
                'article_no': article_id, 'description': article['bezeichnung'],
                'category': article['artikelgruppe'], 'quantity': quantity, 'unit': article['einheit_code'],
                'unit_price': unit_price, 'price_currency': self.result['currency'], 'currency': self.result['currency'],
                'price_source': _source(price, 'preis_netto') if price else '', 'source_locator': locator,
                'source_cells': source_map, 'price_id': price['preis_id'] if price else None,
                'supplier_id': price['lieferant_id'] if price else None,
                'original_currency': price['waehrung'] if price else None,
                'original_price': Decimal(price['preis_netto']) if price else None,
                'price_quantity': Decimal(price['preismenge']) if price else None,
                'exchange_rate': factor, 'amount': amount, 'line_total': amount, 'reviewed': False,
            })
            if price:
                self.add_sources(price)
                self.add_sources(self.vendors[price['lieferant_id']])
            if amount is not None:
                self.result['material_cost'] += amount

    def labor(self):
        services = {row['leistung_id']: row for row in self.calculation['Leistungen']}
        operations = defaultdict(list)
        for row in self.calculation['Aufwandsstandards']:
            if row['baugruppe_id'] in self.group_qty:
                operations[(row['baugruppe_id'], row['vorgang_code'], row['leistung_id'])].append(row)
        for (group_id, operation, service_id), versions in operations.items():
            standards = [row for row in versions if _valid(row, self.day)]
            if len(standards) != 1:
                self.problem(versions[0], 'gueltig_ab', f'Baugruppe {group_id}, Vorgang {operation}: '
                             f'Genau ein gültiger Aufwandsstandard am {self.day} erforderlich; {len(standards)} Treffer.')
                continue
            standard = standards[0]
            group_quantity = self.group_qty[group_id]
            multiplier = ONE if standard['bezugsart'] == 'EINMAL_PRO_AUFTRAG' else group_quantity
            hours = Decimal(standard['stunden']) * multiplier
            rates = [row for row in self.calculation['Stundensaetze']
                     if row['profil_id'] == self.result['profile_id'] and row['leistung_id'] == service_id and _valid(row, self.day)]
            rate = rates[0] if len(rates) == 1 else None
            if rate is None:
                self.problem(standard, 'leistung_id', f'Leistung {service_id}, Profil {self.result["profile_id"]}: '
                             f'Genau ein gültiger Stundensatz am {self.day} erforderlich; {len(rates)} Treffer.')
            factor, fx_sources = self.fx(rate['waehrung'], rate, 'waehrung') if rate else (None, [])
            unit_price = Decimal(rate['satz_netto_pro_h']) * factor if factor is not None else None
            amount = _money(hours * unit_price) if unit_price is not None else None
            assumption = (f"{standard['verbindlichkeit']}: {standard['stunden']} h, {standard['bezugsart']}; "
                          f'Baugruppe {group_id}, Gesamtmenge {group_quantity}, Vorgang {operation}.')
            if standard['verbindlichkeit'] == 'RICHTWERT':
                self.result['warnings'].append(f"{_source(standard, 'verbindlichkeit')}: Richtwert {standard['standard_id']} "
                                               'ist eine fachlich zu prüfende Aufwandsannahme.')
            source_map = {'hours': standard['_sources'], 'assembly_quantity': list(dict.fromkeys(self.group_sources[group_id])),
                          'hourly_rate': rate['_sources'] if rate else {}, 'exchange_rate': fx_sources,
                          'service': services[service_id]['_sources']}
            self.result['cost_lines'].append({
                'position': len(self.result['cost_lines']) + 1, 'kind': 'labor', 'code': service_id,
                'standard_id': standard['standard_id'], 'baugruppe_id': group_id, 'operation': operation,
                'description': services[service_id]['bezeichnung'], 'quantity': hours, 'unit': 'h',
                'unit_price': unit_price, 'currency': self.result['currency'], 'price_currency': self.result['currency'],
                'source_locator': '; '.join(_cells(source_map)), 'source_cells': source_map,
                'assumption': assumption, 'verbindlichkeit': standard['verbindlichkeit'],
                'reviewed': False, 'manufacturing': False, 'amount': amount, 'line_total': amount,
                'rate_id': rate['satz_id'] if rate else None, 'exchange_rate': factor,
                'original_currency': rate['waehrung'] if rate else None,
                'original_rate': Decimal(rate['satz_netto_pro_h']) if rate else None,
            })
            self.add_sources(standard)
            self.add_sources(services[service_id])
            if rate:
                self.add_sources(rate)
            if amount is not None:
                self.result['labor_cost'] += amount

    def extras(self):
        for row in self.calculation['Zusatzkostenstandards']:
            if row['baugruppe_id'] not in self.group_qty or not _valid(row, self.day):
                continue
            group_id = row['baugruppe_id']
            quantity = ONE if row['bezugsart'] == 'EINMAL_PRO_AUFTRAG' else self.group_qty[group_id]
            factor, fx_sources = self.fx(row['waehrung'], row, 'waehrung')
            unit_price = Decimal(row['betrag_netto']) * factor if factor is not None else None
            amount = _money(quantity * unit_price) if unit_price is not None else None
            source_map = {'standard': row['_sources'], 'assembly_quantity': list(dict.fromkeys(self.group_sources[group_id])),
                          'exchange_rate': fx_sources}
            self.result['cost_lines'].append({
                'position': len(self.result['cost_lines']) + 1, 'kind': 'other', 'code': row['kostenstandard_id'],
                'standard_id': row['kostenstandard_id'], 'baugruppe_id': group_id,
                'description': row['bezeichnung'], 'quantity': quantity, 'unit': 'Auftrag' if quantity == ONE else 'Einheit',
                'unit_price': unit_price, 'currency': self.result['currency'], 'price_currency': self.result['currency'],
                'source_locator': '; '.join(_cells(source_map)), 'source_cells': source_map,
                'assumption': row['bezugsart'], 'reviewed': False, 'amount': amount, 'line_total': amount,
                'exchange_rate': factor, 'original_currency': row['waehrung'], 'original_price': Decimal(row['betrag_netto']),
            })
            self.add_sources(row)
            if amount is not None:
                self.result['other_cost'] += amount

    def rules(self):
        direct = self.result['direct_cost']
        running = direct
        frozen = direct
        active = [row for row in self.calculation['Zuschlaege'] if row['profil_id'] == self.result['profile_id'] and _valid(row, self.day)]
        for phase in ('KOSTEN', 'VERKAUF'):
            if phase == 'VERKAUF':
                frozen = running
                self.result['subtotal'] = frozen
                self.result['cost_after_risk'] = frozen
            for row in sorted((r for r in active if r['phase'] == phase), key=lambda r: r['reihenfolge']):
                code = row['basis_code']
                if code == 'MATERIAL_DIREKT':
                    contributing = [line for line in self.result['material_items']
                                    if row['artikelgruppe_filter'] is None or line['category'] == row['artikelgruppe_filter']]
                    basis = sum((line['amount'] or ZERO for line in contributing), ZERO)
                elif code == 'ARBEIT_DIREKT':
                    contributing = [line for line in self.result['cost_lines'] if line['kind'] == 'labor'
                                    and (row['leistung_filter'] is None or line['code'] == row['leistung_filter'])]
                    basis = sum((line['amount'] or ZERO for line in contributing), ZERO)
                elif code == 'SONSTIGE_DIREKT':
                    contributing = [line for line in self.result['cost_lines'] if line['kind'] == 'other']
                    basis = self.result['other_cost']
                elif code in {'KOSTEN_ZWISCHENSUMME', 'ANGEBOT_ZWISCHENSUMME'}:
                    contributing = self.result['material_items'] + self.result['cost_lines'] + self.result['rules']
                    basis = running
                else:  # KOSTEN_VOR_VERKAUF is validated by the schema.
                    contributing = self.result['material_items'] + self.result['cost_lines'] + [r for r in self.result['rules'] if r['phase'] == 'KOSTEN']
                    basis = frozen
                amount = _money(basis * Decimal(row['satz']))
                signed = amount if row['richtung'] == 'ZUSCHLAG' else -amount
                running += signed
                source_map = {'rule': row['_sources'], 'basis': list(dict.fromkeys(
                    cell for line in contributing for cell in _cells(line['source_cells'])))}
                self.result['rules'].append({
                    'rule_id': row['regel_id'], 'description': row['bezeichnung'], 'phase': phase,
                    'basis_code': code, 'basis': basis, 'rate': Decimal(row['satz']), 'direction': row['richtung'],
                    'amount': signed, 'line_total': signed, 'total_after': running,
                    'sequence': row['reihenfolge'], 'currency': self.result['currency'],
                    'article_group_filter': row['artikelgruppe_filter'], 'service_filter': row['leistung_filter'],
                    'source_cells': source_map, 'source_locator': '; '.join(_cells(source_map)),
                })
                self.result['cost_rule_total' if phase == 'KOSTEN' else 'sales_rule_total'] += signed
                self.add_sources(row)
                if running < ZERO:
                    self.problem(row, 'satz', 'Regel erzeugt eine negative Gesamtsumme; Zuschlag/Abschlag prüfen.')
        self.result['contribution'] = running - frozen
        self.result['calculated_price'] = _money(running)

    def calculate(self, selections):
        self.select_groups(selections)
        self.materials()
        self.labor()
        self.extras()
        self.result['direct_cost'] = self.result['material_cost'] + self.result['labor_cost'] + self.result['other_cost']
        if not self.result['material_items'] and not self.result['cost_lines']:
            self.result['missing'].append('Die ausgewählten Baugruppen enthalten keine Material-, Arbeits- oder Zusatzkostenpositionen.')
        self.rules()
        self.sources.extend(cell for values in self.group_sources.values() for cell in values)
        self.result['source_cells'] = list(dict.fromkeys(self.sources))
        self.result['missing'] = list(dict.fromkeys(self.result['missing']))
        self.result['complete'] = not self.result['missing']
        self.result['sales_price'] = self.result['calculated_price'] if self.result['complete'] else None
