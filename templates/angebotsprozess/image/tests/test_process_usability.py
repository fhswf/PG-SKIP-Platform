"""Exercise collecting documents before processing and the concise calculation view."""
from html.parser import HTMLParser
import re
import time

from test_structured_workflow import ROOT, client, context, run_example, selection_payload, upload_foundations


class Node:
    def __init__(self, tag='', attrs=(), parent=None):
        self.tag, self.attrs, self.parent = tag, dict(attrs), parent
        self.children = []

    def find(self, predicate):
        result = [self] if predicate(self) else []
        return result + [node for child in self.children if isinstance(child, Node) for node in child.find(predicate)]

    def text(self, visible=False):
        if visible and self.tag in {'script', 'style', 'head'}:
            return ''
        children = self.children
        if visible and self.tag == 'details' and 'open' not in self.attrs:
            children = [child for child in children if isinstance(child, Node) and child.tag == 'summary']
        return ' '.join(child.text(visible) if isinstance(child, Node) else child for child in children)


class Page(HTMLParser):
    VOID = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'param', 'source', 'track', 'wbr'}

    def __init__(self, html):
        super().__init__()
        self.root = Node()
        self.current = self.root
        self.nested_forms = False
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag == 'form':
            ancestor = self.current
            while ancestor:
                self.nested_forms |= ancestor.tag == 'form'
                ancestor = ancestor.parent
        node = Node(tag, attrs, self.current)
        self.current.children.append(node)
        if tag not in self.VOID:
            self.current = node

    def handle_endtag(self, tag):
        node = self.current
        while node.parent:
            if node.tag == tag:
                self.current = node.parent
                return
            node = node.parent

    def handle_data(self, text):
        self.current.children.append(text)


def test_four_stages_and_sources_available_without_overwhelming_default_view(client):
    url, pid = run_example(client)
    page = Page(client.get(url).text)
    assert not page.nested_forms
    cards = page.root.find(lambda n: 'card' in n.attrs.get('class', '').split() and 'accordion' in n.attrs.get('class', '').split())
    assert [n.attrs.get('id') for n in cards] == ['documents', 'requirements', 'calculation', 'offer']
    calculation = cards[2]
    visible = calculation.text(visible=True)
    assert '1.749,60' in visible
    assert 'Berechneter Angebotsentwurf' in visible
    assert 'Pneumatische Tisch-Spannvorrichtung' in visible
    assert 'Materialpreise!' not in visible
    assert 'Aufwandsstandards!' not in visible
    assert 'Materialliste_Sondermaschinenbau.xlsx · Materialpreise' in calculation.text()
    assert 'Interne_Kalkulationssaetze.xlsx · Aufwandsstandards' in calculation.text()
    assert not re.search(r'\b(?:Materialpreise|Aufwandsstandards|Stundensaetze|Zuschlaege|Artikel)![A-Z]+\d+', calculation.text())
    assert 'Kalkulation freigeben' not in calculation.text()
    assert 'Freigabe ausstehend' not in calculation.text()
    assert 'Zur manuellen Kalkulation wechseln' not in calculation.text()
    assert 'Vor der Freigabe erforderlich' not in calculation.text()
    assert not calculation.find(lambda n: n.tag == 'input' and n.attrs.get('name') == 'reviewed')
    assert not calculation.find(lambda n: n.tag == 'form' and n.attrs.get('action', '').endswith('/manual'))
    assert '3. Preis und Zusammenfassung' in visible
    panels = calculation.find(lambda n: n.tag == 'details' and n is not calculation)
    assert [panel.attrs.get('id') for panel in panels] == ['cost-breakdown', 'structured-configuration']
    assert all('open' not in panel.attrs for panel in panels)
    breakdown = panels[0]
    tables = calculation.find(lambda n: n.tag == 'table')
    assert tables == breakdown.find(lambda n: n.tag == 'table')
    assert [table.attrs['aria-label'] for table in tables] == ['Materialkosten', 'Arbeitsaufwand', 'Zuschläge und Abschläge']
    assert len(tables[0].find(lambda n: n.tag == 'tr')) == 6
    assert len(tables[1].find(lambda n: n.tag == 'tr')) == 4
    for component in ('Grundplatte 400 x 300', 'Pneumatisches Spannmodul', 'Konstruktion', 'Montage', 'Funktionsprüfung'):
        assert component in breakdown.text()
    for amount in ('580,00', '820,00', '58,00', '291,60', '1.749,60'):
        assert amount in breakdown.text()
    assert 'Grundplatte 400 x 300' not in visible
    assert not breakdown.find(lambda n: n.tag in {'form', 'input'} or (n.tag == 'details' and n is not breakdown))
    assert 'Interne Kalkulation herunterladen' not in calculation.text()
    assert 'Vollständige Kalkulation und Quellen:' not in calculation.text()
    offer = cards[3]
    assert 'Interne Kalkulation herunterladen (XLSX)' in offer.text()
    assert not offer.find(lambda n: n.tag == 'details' and n is not offer)
    navigation = offer.find(lambda n: n.tag == 'nav' and 'offer-navigation' in n.attrs.get('class', '').split())[0]
    assert len(navigation.find(lambda n: n.tag == 'a')) == 3
    assert not offer.find(lambda n: n.tag == 'form')
    assert 'Jetzt verbindlich versenden' not in page.root.text(visible=True)


def test_uploads_collect_documents_before_one_processing_action_creates_calculated_draft(client):
    upload_foundations(client)
    created = client.post('/processes', data={
        'customer': 'Demo Gehäusetechnik GmbH', 'project_name': 'Spannvorrichtung',
        'offer_number': 'UPLOAD-THEN-PROCESS', 'requested_delivery': '2026-12-15',
    }, follow_redirects=False)
    url = created.headers['location']
    pid = int(url.rsplit('/', 1)[-1])
    with client.app.state.database.connect() as connection:
        connection.execute("UPDATE offer_processes SET created_at='2026-10-14T12:00:00+00:00' WHERE id=?", (pid,))
    page = Page(client.get(url).text)
    documents = page.root.find(lambda n: n.attrs.get('id') == 'documents')[0]
    forms = documents.find(lambda n: n.tag == 'form')
    assert not page.nested_forms
    assert len(forms) == 2
    upload_form, processing_form = forms
    assert upload_form.attrs['action'] == url + '/upload-documents'
    assert upload_form.attrs['method'] == 'post'
    assert upload_form.attrs['enctype'] == 'multipart/form-data'
    picker = upload_form.find(lambda n: n.tag == 'input' and n.attrs.get('type') == 'file')[0]
    assert picker.attrs['name'] == 'files' and 'multiple' in picker.attrs
    assert {'.docx', '.xlsx'} <= set(picker.attrs['accept'].split(','))
    upload_buttons = upload_form.find(lambda n: n.tag == 'button')
    assert len(upload_buttons) == 1 and upload_buttons[0].text().strip() == 'Hochladen'
    assert 'disabled' not in upload_buttons[0].attrs
    assert processing_form.attrs['action'] == url + '/process-documents'
    assert processing_form.attrs['method'] == 'post'
    assert not processing_form.find(lambda n: n.tag == 'input' and n.attrs.get('type') == 'file')
    buttons = processing_form.find(lambda n: n.tag == 'button')
    assert len(buttons) == 1 and buttons[0].text().strip() == 'Dokumente verarbeiten'
    assert 'disabled' in buttons[0].attrs
    assert 'Analyse einzeln durchführen' not in documents.text()
    assert 'Nur Dokumente analysieren' not in documents.text()

    files = [path for path in (ROOT / 'Extern').iterdir() if path.is_file()]
    # Separate upload rounds must only collect files, with no analysis in between.
    for count, path in enumerate(files, start=1):
        uploaded = client.post(upload_form.attrs['action'],
                               files=[('files', (path.name, path.read_bytes()))], follow_redirects=False)
        assert uploaded.status_code == 303
        with client.app.state.database.connect() as connection:
            assert connection.execute('SELECT COUNT(*) FROM documents WHERE process_id=?', (pid,)).fetchone()[0] == count
            assert connection.execute('SELECT COUNT(*) FROM jobs WHERE process_id=?', (pid,)).fetchone()[0] == 0
            assert connection.execute('SELECT COUNT(*) FROM requirements WHERE process_id=?', (pid,)).fetchone()[0] == 0
        uploaded_page = Page(client.get(url).text)
        uploaded_documents = uploaded_page.root.find(lambda n: n.attrs.get('id') == 'documents')[0]
        for uploaded_path in files[:count]:
            assert uploaded_path.name in uploaded_documents.text()
        processing_form = uploaded_documents.find(lambda n: n.tag == 'form' and n.attrs.get('action') == url + '/process-documents')[0]
        assert 'disabled' not in processing_form.find(lambda n: n.tag == 'button')[0].attrs

    started = client.post(processing_form.attrs['action'], data={'template_id': ''}, follow_redirects=False)
    assert started.status_code == 303
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        state = client.get(url + '/status').json()
        if state['job'] and state['job']['status'] in {'completed', 'failed'}:
            break
        time.sleep(.05)
    assert state['job']['status'] == 'completed', state
    assert state['status'] == 'Entwurf erstellt'
    with client.app.state.database.connect() as connection:
        assert connection.execute('SELECT COUNT(*) FROM documents WHERE process_id=?', (pid,)).fetchone()[0] == len(files)
        assert connection.execute('SELECT COUNT(*) FROM requirements WHERE process_id=?', (pid,)).fetchone()[0] > 0
        assert connection.execute("SELECT COUNT(*) FROM jobs WHERE process_id=? AND job_type='full_process'", (pid,)).fetchone()[0] == 1
    quote = context(client, pid)['calculation']
    assert quote['complete'] and str(quote['sales_price']) == '1749.60'
    assert not quote['approved']


def test_multiple_files_can_be_uploaded_together_without_starting_analysis(client):
    created = client.post('/processes', data={
        'customer': 'Demo', 'project_name': 'Mehrfachupload', 'offer_number': 'UPLOAD-ONLY',
    }, follow_redirects=False)
    url = created.headers['location']
    pid = int(url.rsplit('/', 1)[-1])
    files = [path for path in (ROOT / 'Extern').iterdir() if path.is_file()]
    response = client.post(url + '/upload-documents',
                           files=[('files', (path.name, path.read_bytes())) for path in files], follow_redirects=False)
    assert response.status_code == 303
    with client.app.state.database.connect() as connection:
        assert connection.execute('SELECT COUNT(*) FROM documents WHERE process_id=?', (pid,)).fetchone()[0] == len(files)
        assert connection.execute('SELECT COUNT(*) FROM jobs WHERE process_id=?', (pid,)).fetchone()[0] == 0
        assert connection.execute('SELECT COUNT(*) FROM requirements WHERE process_id=?', (pid,)).fetchone()[0] == 0


def test_document_actions_are_disabled_during_processing(client):
    url, pid = run_example(client)
    with client.app.state.database.connect() as connection:
        connection.execute("UPDATE offer_processes SET status='Analyse läuft' WHERE id=?", (pid,))
    page = Page(client.get(url).text)
    documents = page.root.find(lambda n: n.attrs.get('id') == 'documents')[0]
    for action in ('upload-documents', 'process-documents'):
        form = documents.find(lambda n: n.tag == 'form' and n.attrs.get('action') == url + '/' + action)[0]
        assert 'disabled' in form.find(lambda n: n.tag == 'button')[0].attrs


def test_selection_recalculates_without_a_calculation_approval(client):
    url, pid = run_example(client)
    page = Page(client.get(url).text)
    selector = page.root.find(lambda n: n.attrs.get('id') == 'structured-configuration')[0]
    form = selector.find(lambda n: n.tag == 'form')[0]
    assert not form.find(lambda n: n.tag == 'input' and n.attrs.get('name') == 'reviewed')
    assert 'Auswahl übernehmen und neu berechnen' in form.text()
    assert client.post(form.attrs['action'], data=selection_payload('2'), follow_redirects=False).status_code == 303
    quote = context(client, pid)['calculation']
    assert quote['complete'] and str(quote['sales_price']) == '3139.20'
    assert not quote['approved']


def test_price_explanation_is_visible_with_exact_calculated_facts_when_llm_is_disabled(client):
    url, pid = run_example(client)
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        state = client.get(url + '/status').json()
        if not state['price_explanation_pending']:
            break
        time.sleep(.05)
    assert not state['price_explanation_pending'], state
    page = Page(client.get(url).text)
    explanation = page.root.find(lambda n: 'calculation-explanation' in n.attrs.get('class', '').split())[0]
    visible = explanation.text(visible=True)
    assert 'So setzt sich der Preis zusammen' in visible
    for title in ('Materialkosten', 'Arbeitsaufwand', 'Materialgemeinkosten', 'Verkaufsaufschlag', 'Angebotspreis netto'):
        assert title in visible
    for formula in (
        '150,00 + 240,00 + 90,00 + 60,00 + 40,00 = 580,00 EUR',
        '300,00 + 360,00 + 160,00 = 820,00 EUR',
        '10 % × 580,00 EUR = 58,00 EUR',
        '20 % × 1.458,00 EUR = 291,60 EUR',
        '1.400,00 + 58,00 + 291,60 = 1.749,60 EUR',
    ):
        assert formula in visible
    assert 'LLM-Erklärung ist deaktiviert' in visible


def test_missing_prices_and_validation_errors_are_visible(client):
    url, pid = run_example(client)
    client.post(url + '/structured-calculation', data=selection_payload(calculation_date='2027-01-01'), follow_redirects=False)
    page = Page(client.get(url).text)
    calculation = page.root.find(lambda n: n.attrs.get('id') == 'calculation')[0]
    assert 'Noch offen' in calculation.text(visible=True)
    assert 'Genau ein gültiger Preis' in calculation.text(visible=True)
    selector = page.root.find(lambda n: n.attrs.get('id') == 'structured-configuration')[0]
    assert 'open' not in selector.attrs
    assert not page.root.find(lambda n: n.tag == 'form' and 'calculation-approval' in n.attrs.get('class', '').split())
    result = client.post(url + '/structured-calculation', data=selection_payload(profil_id='INVALID'))
    assert result.status_code == 200
    assert 'Aktives Kalkulationsprofil' in Page(result.text).root.text(visible=True)


def test_currency_mismatch_offers_one_explicit_recovery_without_manual_checks(client):
    url, pid = run_example(client)
    with client.app.state.database.connect() as connection:
        connection.execute('DELETE FROM structured_quotes WHERE process_id=?', (pid,))
        connection.execute("UPDATE offer_processes SET currency='USD' WHERE id=?", (pid,))
        from app.calculation.selection import ensure_planning
        ensure_planning(connection, pid, 'alice', 'USD')
    page = Page(client.get(url).text)
    calculation = page.root.find(lambda n: n.attrs.get('id') == 'calculation')[0]
    visible = calculation.text(visible=True)
    assert 'Vorgang in USD; Kalkulationsgrundlagen in EUR.' in visible
    assert 'In EUR neu berechnen' in visible
    assert '1.749,60' not in visible
    forms = calculation.find(lambda n: n.tag == 'form')
    assert len(forms) == 1
    assert forms[0].attrs['action'] == url + '/calculation/currency'
    currencies = forms[0].find(lambda n: n.tag == 'input' and n.attrs.get('name') == 'currency')
    assert len(currencies) == 1 and currencies[0].attrs['value'] == 'EUR'
    assert not calculation.find(lambda n: n.tag == 'details' and n is not calculation)
    for removed in ('Kalkulationsposition', 'Kalkulation freigeben', 'Kalkulation speichern und prüfen',
                    'Lieferumfang und Lösungskonzepte bearbeiten', 'Kalkulationsregeln und Freigabe',
                    'Materialgemeinkostenzuschlag', 'Einzelpreis fehlt'):
        assert removed not in calculation.text()
    assert not page.nested_forms


def test_missing_foundations_links_library_without_exposing_manual_calculation(client):
    url, pid = run_example(client)
    with client.app.state.database.connect() as connection:
        connection.execute('DELETE FROM structured_quotes WHERE process_id=?', (pid,))
        connection.execute('DELETE FROM internal_documents')
    page = Page(client.get(url).text)
    calculation = page.root.find(lambda n: n.attrs.get('id') == 'calculation')[0]
    assert 'Die Kalkulationsgrundlagen fehlen oder sind unvollständig.' in calculation.text(visible=True)
    assert calculation.find(lambda n: n.tag == 'a' and n.attrs.get('href') == '/internal-documents')
    assert not calculation.find(lambda n: n.tag == 'form')
    assert not calculation.find(lambda n: n.tag == 'input')
    assert 'Kalkulationsposition' not in calculation.text()


def test_existing_quote_currency_conflict_keeps_recovery_visible(client):
    url, pid = run_example(client)
    with client.app.state.database.connect() as connection:
        connection.execute("UPDATE offer_processes SET currency='USD' WHERE id=?", (pid,))
    page = Page(client.get(url).text)
    calculation = page.root.find(lambda n: n.attrs.get('id') == 'calculation')[0]
    visible = calculation.text(visible=True)
    assert 'Vorgang in USD; Kalkulationsgrundlagen in EUR.' in visible
    assert 'In EUR neu berechnen' in visible
    assert '1.749,60' not in visible
    assert not calculation.find(lambda n: n.attrs.get('id') == 'structured-configuration')
    assert calculation.find(lambda n: n.tag == 'form' and n.attrs.get('action') == url + '/calculation/currency')
    assert 'unter „Grundlagen ändern“ korrigieren' not in visible


def test_unassigned_scope_uses_one_closed_optional_selector(client):
    url, pid = run_example(client)
    with client.app.state.database.connect() as connection:
        connection.execute('DELETE FROM structured_quotes WHERE process_id=?', (pid,))
    page = Page(client.get(url).text)
    calculation = page.root.find(lambda n: n.attrs.get('id') == 'calculation')[0]
    assert 'Der Lieferumfang ist noch nicht eindeutig zugeordnet.' in calculation.text(visible=True)
    panels = calculation.find(lambda n: n.tag == 'details' and n is not calculation)
    assert len(panels) == 1 and panels[0].attrs['id'] == 'structured-configuration'
    assert 'open' not in panels[0].attrs
    assert not calculation.find(lambda n: n.tag == 'input' and n.attrs.get('name') == 'reviewed')
    assert not calculation.find(lambda n: n.tag == 'form' and '/calculation/settings' in n.attrs.get('action', ''))
