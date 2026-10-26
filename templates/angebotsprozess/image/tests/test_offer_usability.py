"""Keep offer downloads, text editing and optional mail as separate, concise views."""
from urllib.parse import parse_qs, urlparse

from app.db import now
from test_process_usability import Page
from test_structured_workflow import artifact, client, paragraphs, run_example


def offer_panel(response):
    assert response.status_code == 200
    page = Page(response.text)
    assert not page.nested_forms
    offer = page.root.find(lambda n: n.attrs.get('id') == 'offer')[0]
    # The main process stage may collapse; its contents have no nested disclosures.
    assert not offer.find(lambda n: n.tag == 'details' and n is not offer)
    return offer


def sections_for(client, pid):
    with client.app.state.database.connect() as connection:
        return [dict(row) for row in connection.execute(
            'SELECT * FROM draft_sections WHERE process_id=? ORDER BY sort_order, id', (pid,)
        ).fetchall()]


def form_for(offer, action):
    forms = offer.find(lambda n: n.tag == 'form' and n.attrs.get('action') == action)
    assert len(forms) == 1
    return forms[0]


def assert_documents_view(offer, url, client, pid):
    assert not offer.find(lambda n: n.tag == 'form')
    downloads = offer.find(lambda n: n.tag == 'a' and n.attrs.get('href', '').startswith(url + '/artifacts/'))
    expected = [artifact(client, pid, kind) for kind in ('Angebot', 'Technische Beschreibung', 'Materialvorschlag')]
    assert [node.attrs['href'] for node in downloads] == [f"{url}/artifacts/{row['id']}" for row in expected]
    for node in downloads:
        assert 'herunterladen' in node.text().lower()
    assert 'XLSX' in downloads[-1].text()
    assert 'intern' in downloads[-1].text().lower()
    for row in expected:
        response = client.get(f"{url}/artifacts/{row['id']}")
        assert response.status_code == 200 and response.content.startswith(b'PK')


def test_default_offer_view_prioritizes_downloads_with_three_clear_navigation_links(client):
    url, pid = run_example(client)
    offer = offer_panel(client.get(url))
    assert_documents_view(offer, url, client, pid)
    navigation = offer.find(lambda n: n.tag == 'nav' and 'offer-navigation' in n.attrs.get('class', '').split())[0]
    links = navigation.find(lambda n: n.tag == 'a')
    assert len(links) == 3
    assert [parse_qs(urlparse(link.attrs['href']).query)['offer_view'][0] for link in links] == ['documents', 'texts', 'email']
    assert all(urlparse(link.attrs['href']).fragment == 'offer' for link in links)
    assert links[0].attrs.get('aria-current') == 'page'
    assert not offer.find(lambda n: n.tag in {'textarea', 'input'})


def test_text_view_selects_one_section_and_saving_updates_the_download_and_keeps_the_editor(client):
    url, pid = run_example(client)
    sections = sections_for(client, pid)
    selected = next(section for section in sections if section['section_type'] == 'commercial')
    action = f"{url}/sections/{selected['id']}"
    offer = offer_panel(client.get(f"{url}?offer_view=texts&section={selected['id']}"))
    assert offer.attrs.get('data-force-open')
    form = form_for(offer, action)
    assert len(offer.find(lambda n: n.tag == 'form')) == 1
    assert len(offer.find(lambda n: n.tag == 'textarea')) == 1
    assert form.find(lambda n: n.tag == 'textarea' and n.attrs.get('name') == 'content')[0].text() == selected['content']
    linked_sections = {
        parse_qs(urlparse(n.attrs['href']).query).get('section', [''])[0]
        for n in offer.find(lambda n: n.tag == 'a' and 'section=' in n.attrs.get('href', ''))
    }
    assert linked_sections == {str(section['id']) for section in sections}
    title, content = 'Angebot zur Spannvorrichtung', 'Gepruefter Angebotstext mit unserer verbindlichen Lieferbeschreibung.'
    saved = client.post(action, data={'title': title, 'content': content}, follow_redirects=False)
    assert saved.status_code == 303
    assert saved.headers['location'] == f"{url}?offer_view=texts&section={selected['id']}&offer_saved=text#offer"
    saved_offer = offer_panel(client.get(saved.headers['location']))
    saved_form = form_for(saved_offer, action)
    assert saved_form.find(lambda n: n.tag == 'input' and n.attrs.get('name') == 'title')[0].attrs['value'] == title
    assert saved_form.find(lambda n: n.tag == 'textarea')[0].text() == content
    offer_artifact = artifact(client, pid, 'Angebot')
    exported = paragraphs(client.get(f"{url}/artifacts/{offer_artifact['id']}"))
    assert title in exported and content in exported


def test_invalid_or_foreign_section_uses_an_owned_section_and_cannot_edit_another_process(client):
    url, pid = run_example(client)
    own_sections = sections_for(client, pid)
    created = client.post('/processes', data={
        'customer': 'Anderer Kunde', 'project_name': 'Anderer Vorgang', 'offer_number': 'OTHER-SECTION',
    }, follow_redirects=False)
    other_url = created.headers['location']
    other_pid = int(other_url.rsplit('/', 1)[-1])
    with client.app.state.database.connect() as connection:
        foreign_id = connection.execute(
            'INSERT INTO draft_sections(process_id, section_type, title, content, sort_order, updated_at) VALUES (?, ?, ?, ?, 0, ?)',
            (other_pid, 'commercial', 'PRIVATE-SECTION-TITLE', 'PRIVATE-SECTION-CONTENT', now()),
        ).lastrowid
    for invalid_id in ('999999999', str(foreign_id)):
        offer = offer_panel(client.get(f'{url}?offer_view=texts&section={invalid_id}'))
        form_for(offer, f"{url}/sections/{own_sections[0]['id']}")
        assert 'PRIVATE-SECTION' not in offer.text()
        assert len(offer.find(lambda n: n.tag == 'textarea')) == 1
    assert client.post(f'{url}/sections/{foreign_id}', data={'title': 'Wrong', 'content': 'Wrong'}).status_code == 404
    for suffix in ('?offer_view=documents', '?offer_view=texts', '?offer_view=email'):
        assert client.get(url + suffix, headers={'X-User': 'bob'}).status_code == 404
    assert client.post(f"{url}/sections/{own_sections[0]['id']}", headers={'X-User': 'bob'}, data={'title': 'Wrong', 'content': 'Wrong'}).status_code == 404


def test_mail_view_saves_in_place_and_only_offers_customer_documents_as_attachments(client):
    url, pid = run_example(client)
    offer = offer_panel(client.get(url + '?offer_view=email'))
    assert offer.attrs.get('data-force-open')
    form = form_for(offer, url + '/email')
    assert len(offer.find(lambda n: n.tag == 'textarea')) == 1
    allowed = [artifact(client, pid, kind) for kind in ('Angebot', 'Technische Beschreibung')]
    internal = artifact(client, pid, 'Materialvorschlag')
    choices = form.find(lambda n: n.tag == 'input' and n.attrs.get('name') == 'attachment_ids')
    assert {node.attrs['value'] for node in choices} == {str(row['id']) for row in allowed}
    assert not offer.find(lambda n: n.tag == 'input' and n.attrs.get('name') == 'title')
    values = {'recipient': 'kunde@example.org', 'subject': 'Angebot TEST-001', 'body': 'Anbei unser Angebot.',
              'attachment_ids': [str(row['id']) for row in allowed]}
    saved = client.post(url + '/email', data=values, follow_redirects=False)
    assert saved.status_code == 303
    assert saved.headers['location'] == url + '?offer_view=email&offer_saved=email#offer'
    updated = offer_panel(client.get(saved.headers['location']))
    draft = form_for(updated, url + '/email')
    assert draft.find(lambda n: n.tag == 'input' and n.attrs.get('name') == 'recipient')[0].attrs['value'] == values['recipient']
    assert draft.find(lambda n: n.tag == 'textarea' and n.attrs.get('name') == 'body')[0].text() == values['body']
    assert all('checked' in node.attrs for node in draft.find(lambda n: n.tag == 'input' and n.attrs.get('name') == 'attachment_ids'))
    send = form_for(updated, url + '/email/send')
    assert 'required' in send.find(lambda n: n.tag == 'input' and n.attrs.get('name') == 'confirm')[0].attrs
    assert 'disabled' in send.find(lambda n: n.tag == 'button')[0].attrs
    assert client.post(url + '/email', data={**values, 'attachment_ids': [str(internal['id'])]}).status_code == 422
    assert client.post(url + '/email/send', data={'confirm': 'true'}).status_code == 409
    assert client.post(url + '/email', data=values, headers={'X-User': 'bob'}).status_code == 404
    assert_documents_view(offer_panel(client.get(url)), url, client, pid)


def test_unknown_offer_view_falls_back_to_the_downloads(client):
    url, pid = run_example(client)
    assert_documents_view(offer_panel(client.get(url + '?offer_view=unknown')), url, client, pid)
