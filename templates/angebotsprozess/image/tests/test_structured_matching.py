"""Customer scope is evidence, rather than an instruction to invent a price BOM."""
from copy import deepcopy
from pathlib import Path

import pytest

from app.documents.extraction import extract_text
from app.catalog.imports import Dataset, parse_workbook
from app.catalog.matching import propose_assemblies


ROOT = Path(__file__).parents[2] / 'testdata/Beispiel 1'


@pytest.fixture
def material():
    path = next((ROOT / 'Intern').glob('Materialliste*.xlsx'))
    return parse_workbook(path.read_bytes(), path.name)


@pytest.fixture
def documents():
    return [{'original_name': path.name, 'extracted_text': extract_text(path)} for path in sorted((ROOT / 'Extern').iterdir()) if path.suffix in {'.xlsx', '.docx'}]


def test_actual_documents_cover_five_supplier_lines_and_three_customer_provisions(material, documents):
    candidates = propose_assemblies(material, [], documents)
    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate['quantity'] == '1'
    assert candidate['supported']
    assert candidate['conflicts'] == []
    assert candidate['warnings'] == []
    assert len(candidate['coverage']) == 5
    assert {line['artikel_id'] for line in candidate['coverage']} == {'GP-001', 'SP-001', 'PN-001', 'DR-001', 'BF-001'}
    assert len([row for row in candidate['excluded'] if row.get('position', '').startswith('BE-')]) == 3
    base = next(row for row in candidate['coverage'] if row['artikel_id'] == 'GP-001')
    assert {feature['expected'] for feature in base['features']} == {'400', '300', '15', 'Aluminium'}
    assert all('Artikelmerkmale!' in feature['source'] for feature in base['features'])
    assert 'Tabelle Lieferumfang' in base['source']
    assert 'Baugruppenpositionen!' in base['catalog_sources'][0]


def test_duplicate_documents_and_requirements_do_not_multiply_the_order(material, documents):
    requirement = {'id': 15, 'approved': 1, 'text': 'Angebot für 1 Stück einer pneumatischen Tisch-Spannvorrichtung', 'source_locator': 'Kundenanfrage, Zeile 6'}
    candidate = propose_assemblies(material, [requirement, requirement], documents + documents)[0]
    assert candidate['quantity'] == '1'
    assert len(candidate['coverage']) == 5
    assert next(row for row in candidate['coverage'] if row['artikel_id'] == 'SP-001')['quantity'] == '2'


@pytest.mark.parametrize('feature,value,description', [
    ('LAENGE_MM', '450', 'Länge'),
    ('BREITE_MM', '350', 'Breite'),
    ('DICKE_MM', '20', 'Dicke'),
    ('SPANNKRAFT_N', '800', 'Spannkraft'),
    ('BETRIEBSDRUCK_BAR', '8', 'Betriebsdruck'),
    ('SPANNMODUL_ANZAHL', '4', 'Anzahl'),
    ('DRUCK_MAX_BAR', '10', 'Obere Grenze'),
    ('DRUCK_VOREINSTELLUNG_BAR', '8', 'Voreingestellter Druck'),
])
def test_technical_variant_contradiction_prevents_supported_proposal(material, documents, feature, value, description):
    matching = [row for row in material.tables['Artikelmerkmale'] if row['merkmal_code'] == feature]
    for row in matching:
        row['wert_zahl'] = value
    candidate = propose_assemblies(material, [], documents)[0]
    assert not candidate['supported']
    assert any(description in conflict for conflict in candidate['conflicts'])


@pytest.mark.parametrize('feature,value', [('WERKSTOFF', 'Stahl'), ('BETAETIGUNG', 'Magnetventil')])
def test_text_variants_are_checked_not_just_assembly_name(material, documents, feature, value):
    next(row for row in material.tables['Artikelmerkmale'] if row['merkmal_code'] == feature)['wert_text'] = value
    candidate = propose_assemblies(material, [], documents)[0]
    assert not candidate['supported']
    assert any(value in conflict for conflict in candidate['conflicts'])


def test_customer_component_quantity_must_match_assembly_not_requested_order(material, documents):
    next(row for row in material.tables['Baugruppenpositionen'] if row['komponenten_id'] == 'SP-001')['menge'] = '4'
    candidate = propose_assemblies(material, [], documents)[0]
    assert candidate['quantity'] == '1'
    assert not candidate['supported']
    assert any('Kundenbedarf 2, Baugruppe 4' in conflict for conflict in candidate['conflicts'])


def test_no_overall_quantity_is_assumed_from_component_quantities(material, documents):
    documents = [document for document in documents if document['original_name'].endswith('.xlsx')]
    documents[0]['extracted_text'] = documents[0]['extracted_text'].replace('Anfragemenge (Stück) | 1', 'Mengenangabe | offen')
    candidate = propose_assemblies(material, [], documents)[0]
    assert candidate['quantity'] is None
    assert any('Anfragemenge' in warning for warning in candidate['warnings'])


def test_conflicting_overall_quantities_are_never_silently_selected(material, documents):
    documents[0]['extracted_text'] = documents[0]['extracted_text'].replace('Angebot für 1 Stück', 'Angebot für 2 Stück')
    candidate = propose_assemblies(material, [], documents)[0]
    assert candidate['quantity'] is None
    assert not candidate['supported']
    assert any('Widersprüchliche Anfragemengen' in conflict for conflict in candidate['conflicts'])


def test_two_explicit_requested_units_keep_per_unit_component_quantities(material, documents):
    for document in documents:
        document['extracted_text'] = document['extracted_text'].replace('Angebot für 1 Stück', 'Angebot für 2 Stück').replace('Anfragemenge (Stück) | 1', 'Anfragemenge (Stück) | 2')
    candidate = propose_assemblies(material, [], documents)[0]
    assert candidate['quantity'] == '2'
    assert candidate['supported']
    assert next(row for row in candidate['coverage'] if row['artikel_id'] == 'SP-001')['catalog_quantity'] == '2'


def test_customer_provided_article_must_not_be_in_procurement_bom(material, documents):
    material.tables['Artikel'].append({'artikel_id': 'CUSTOMER-TABLE', 'bezeichnung': 'Arbeitstisch', 'aktiv': True, 'einheit_code': 'STK'})
    material.tables['Baugruppenpositionen'].append({'baugruppe_id': material.tables['Baugruppen'][0]['baugruppe_id'], 'komponenten_typ': 'ARTIKEL', 'komponenten_id': 'CUSTOMER-TABLE', 'menge': '1'})
    candidate = propose_assemblies(material, [], documents)[0]
    assert not candidate['supported']
    assert any('Kundenbeistellung/Ausschluss' in conflict and 'Arbeitstisch' in conflict for conflict in candidate['conflicts'])


def test_explicit_negative_requirement_is_preserved(material, documents):
    requirements = [{'approved': 1, 'requirement_text': 'Keine pneumatischen Spannmodule zu liefern.', 'source_locator': 'Nachtrag, Zeile 2'}]
    candidate = propose_assemblies(material, requirements, documents)[0]
    assert not candidate['supported']
    assert any('Kundenbeistellung/Ausschluss' in conflict for conflict in candidate['conflicts'])


def test_unapproved_option_and_clarification_are_not_positive_matching_evidence(material):
    name = material.tables['Baugruppen'][0]['bezeichnung']
    assert propose_assemblies(material, [{'text': name, 'approved': 0}]) == []
    assert propose_assemblies(material, [{'text': name, 'approved': 1, 'kind': 'Option'}]) == []
    assert propose_assemblies(material, [{'text': name, 'approved': 1, 'kind': 'Klärungspunkt'}]) == []


def test_no_arbitrary_catalogue_candidate_for_unrelated_request(material):
    assert propose_assemblies(material, [{'text': 'Eine elektrische Förderanlage mit Kameraprüfung anbieten.', 'approved': 1}]) == []
    assert propose_assemblies(material, [], [{'name': 'Anfrage', 'text': 'Bitte senden Sie uns ein Angebot.'}]) == []


def test_inactive_assembly_is_not_proposed(material, documents):
    material.tables['Baugruppen'][0]['aktiv'] = False
    assert propose_assemblies(material, [], documents) == []


def test_inactive_component_makes_candidate_unsupported(material, documents):
    material.tables['Artikel'][0]['aktiv'] = False
    candidate = propose_assemblies(material, [], documents)[0]
    assert not candidate['supported']
    assert any('inaktiv' in conflict for conflict in candidate['conflicts'])


def test_generic_ids_names_and_nested_boms(material, documents):
    original = material.tables['Baugruppen'][0]['baugruppe_id']
    material.tables['Baugruppen'][0]['baugruppe_id'] = 'CUSTOM-ASSEMBLY'
    material.tables['Baugruppen'].append({'baugruppe_id': 'SUB', 'bezeichnung': 'Unterbaugruppe', 'aktiv': False})
    for row in material.tables['Baugruppenpositionen']:
        row['baugruppe_id'] = 'SUB'
    material.tables['Baugruppenpositionen'].append({'baugruppe_id': 'CUSTOM-ASSEMBLY', 'komponenten_typ': 'BAUGRUPPE', 'komponenten_id': 'SUB', 'menge': '1'})
    candidate = propose_assemblies(material, [], documents)[0]
    assert candidate['baugruppe_id'] != original
    assert candidate['baugruppe_id'] == 'CUSTOM-ASSEMBLY'
    assert candidate['supported']
    assert len(candidate['coverage']) == 5


def test_same_name_alternative_is_ranked_by_technical_compatibility(material, documents):
    original = material.tables['Baugruppen'][0]
    alternative = deepcopy(original)
    alternative['baugruppe_id'] = 'BG-OTHER-VARIANT'
    material.tables['Baugruppen'].append(alternative)
    for row in list(material.tables['Baugruppenpositionen']):
        alternate = deepcopy(row)
        alternate['baugruppe_id'] = alternative['baugruppe_id']
        if alternate['komponenten_id'] == 'SP-001':
            alternate['menge'] = '4'
        material.tables['Baugruppenpositionen'].append(alternate)
    candidates = propose_assemblies(material, [], documents)
    assert candidates[0]['baugruppe_id'] == original['baugruppe_id']
    assert candidates[0]['supported']
    assert not candidates[1]['supported']


def test_requested_unit_mismatch_is_reported(material, documents):
    for document in documents:
        document['extracted_text'] = document['extracted_text'].replace('Grundplatte | 1 | Stück', 'Grundplatte | 1 | kg')
    candidate = propose_assemblies(material, [], documents)[0]
    assert not candidate['supported']
    assert any('Einheit KG passt nicht zu STK' in conflict for conflict in candidate['conflicts'])


def test_approved_correction_is_not_hidden_by_older_technical_table(material, documents):
    requirement = {'approved': 1, 'text': 'Grundplatte aus Aluminium: 500 x 300 x 15 mm.', 'source_locator': 'Freigegebener Nachtrag, Zeile 2'}
    candidate = propose_assemblies(material, [requirement], documents)[0]
    assert not candidate['supported']
    assert any('benötigt 500, Katalog 400' in conflict and 'Nachtrag' in conflict for conflict in candidate['conflicts'])


def test_explicit_model_must_be_grounded_in_catalogue(material, documents):
    for document in documents:
        document['extracted_text'] = document['extracted_text'].replace('Je 1.000 N Spannkraft', 'Typ ZX-987; Je 1.000 N Spannkraft')
    candidate = propose_assemblies(material, [], documents)[0]
    assert not candidate['supported']
    assert any('Typ zx-987' in conflict for conflict in candidate['conflicts'])


def test_generic_minimal_catalogue_does_not_depend_on_sample_identifiers():
    material = Dataset('Acme.xlsx', 'MATERIAL', {'Baugruppen': [{'baugruppe_id': 'C', 'bezeichnung': 'Hydraulische Presse', 'aktiv': True}], 'Artikel': [], 'Baugruppenpositionen': []})
    candidates = propose_assemblies(material, [{'text': 'Angebot für 3 Stück einer hydraulischen Presse', 'approved': 1, 'source_locator': 'Anfrage 7'}])
    assert len(candidates) == 1
    assert candidates[0]['baugruppe_id'] == 'C'
    assert candidates[0]['quantity'] == '3'
    assert 'Anfrage 7' in candidates[0]['quantity_sources']
