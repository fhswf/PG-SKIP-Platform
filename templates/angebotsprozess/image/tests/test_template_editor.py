import hashlib
from io import BytesIO

from docx import Document
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from test_process_usability import Page


def test_edit_template_download_and_conflicts(tmp_path):
    settings = Settings(tmp_path, tmp_path / 'test.db', 1024 * 1024, 'alice', 'http://unused', '', 'chat-model')
    document = Document()
    paragraph = document.add_paragraph()
    paragraph.add_run('Angebot ').bold = True
    paragraph.add_run('{{KUNDE}}')
    document.add_table(rows=1, cols=2).cell(0, 0).text = 'Preis'
    original = BytesIO()
    document.save(original)
    with TestClient(create_app(settings)) as client:
        upload = client.post('/templates', files={'file': ('Test.docx', original.getvalue())}, follow_redirects=False)
        assert upload.headers['location'] == '/templates'
        home = client.get('/').text
        assert 'href="/templates"' in home
        assert 'Test.docx' not in home
        assert 'Test.docx' in client.get('/templates').text
        with client.app.state.database.connect() as connection:
            template_id = connection.execute('SELECT id FROM document_templates').fetchone()[0]
        url = f'/templates/{template_id}'
        page = client.get(url)
        assert 'Platzhalterprüfung' not in page.text
        assert page.text.count('contenteditable="true"') == 1
        assert 'name="texts"' not in page.text
        revision = hashlib.sha256(original.getvalue()).hexdigest()
        data = {'revision': revision, 'content_html': '<p><strong>Neues Angebot {{KUNDE}}</strong></p><p>Neuer Absatz</p><table><tbody><tr><td><p>Einzelpreis</p></td><td><p>100 EUR</p></td></tr></tbody></table><ul><li>Lieferung</li></ul>'}
        assert client.post(url + '/content', data=data, headers={'X-User': 'bob'}).status_code == 404
        assert client.post(url + '/content', data=data, follow_redirects=False).status_code == 303
        downloaded = Document(BytesIO(client.get(url + '/download').content))
        assert downloaded.paragraphs[0].text == 'Neues Angebot {{KUNDE}}'
        assert downloaded.paragraphs[0].runs[0].bold
        assert downloaded.paragraphs[1].text == 'Neuer Absatz'
        assert downloaded.paragraphs[2].style.name == 'List Bullet'
        assert downloaded.tables[0].cell(0, 0).text == 'Einzelpreis'
        assert downloaded.tables[0].cell(0, 1).text == '100 EUR'
        assert client.post(url + '/content', data=data).status_code == 409
        reloaded = client.get(url).text
        assert '<strong>Neues Angebot {{KUNDE}}</strong>' in reloaded
        assert '<ul><li>Lieferung</li></ul>' in reloaded


def test_internal_library_separate_and_owner_scoped(tmp_path):
    settings = Settings(tmp_path, tmp_path / 'test.db', 1024 * 1024, 'alice', 'http://unused', '', 'chat-model')
    with TestClient(create_app(settings)) as client:
        response = client.post('/internal-documents', data={'document_type': 'Referenzdokument'}, files={'file': ('Intern.txt', b'Internal reference')}, follow_redirects=False)
        assert response.status_code == 303
        assert response.headers['location'] == '/internal-documents'
        home = client.get('/').text
        assert 'href="/internal-documents"' in home
        assert 'Intern.txt' not in home
        assert 'internal-upload' not in home
        assert 'Intern.txt' in client.get('/internal-documents').text
        assert 'Intern.txt' not in client.get('/internal-documents', headers={'X-User': 'bob'}).text


def test_create_template_online_and_reuse_editor(tmp_path):
    settings = Settings(tmp_path, tmp_path / 'test.db', 1024 * 1024, 'alice', 'http://unused', '', 'chat-model')
    with TestClient(create_app(settings)) as client:
        assert 'href="/templates/new"' in client.get('/templates').text
        page = client.get('/templates/new')
        assert page.status_code == 200
        assert page.text.count('contenteditable="true"') == 1
        assert 'type="file"' not in page.text
        with client.app.state.database.connect() as connection:
            assert connection.execute('SELECT COUNT(*) FROM document_templates').fetchone()[0] == 0
        assert client.post('/templates/new', data={'display_name': '   '}).status_code == 422
        response = client.post('/templates/new', data={
            'display_name': 'Online-Angebot', 'description': 'Direkt erstellt',
            'content_html': '<h2>Angebot {{PROJEKT}}</h2><p>Guten Tag <strong>{{KUNDE}}</strong></p>',
        }, follow_redirects=False)
        assert response.status_code == 303
        url = response.headers['location']
        assert 'Online-Angebot' in client.get('/templates').text
        assert 'Direkt erstellt' in client.get(url).text
        assert client.get(url, headers={'X-User': 'bob'}).status_code == 404
        assert 'Online-Angebot' not in client.get('/templates', headers={'X-User': 'bob'}).text
        download = client.get(url + '/download')
        document = Document(BytesIO(download.content))
        assert document.paragraphs[0].text == 'Angebot {{PROJEKT}}'
        assert document.paragraphs[0].style.name == 'Heading 2'
        assert document.paragraphs[1].runs[-1].bold
        assert client.post(url + '/content', data={
            'revision': hashlib.sha256(download.content).hexdigest(),
            'content_html': '<p>Nachträglich bearbeitet</p>',
        }, follow_redirects=False).status_code == 303
        assert 'Nachträglich bearbeitet' in client.get(url).text


def test_library_deletion_respects_usage_and_owner_without_editor_management_boxes(tmp_path):
    settings = Settings(tmp_path, tmp_path / 'test.db', 1024 * 1024, 'alice', 'http://unused', '', 'chat-model')
    with TestClient(create_app(settings)) as client:
        urls = []
        for name in ('Freie Vorlage', 'Verwendete Vorlage'):
            response = client.post('/templates/new', data={
                'display_name': name, 'content_html': '<p>Angebot {{KUNDE}}</p>',
            }, follow_redirects=False)
            assert response.status_code == 303
            urls.append(response.headers['location'])
        free_url, used_url = urls
        used_id = int(used_url.rsplit('/', 1)[-1])
        created = client.post('/processes', data={
            'customer': 'Testkunde', 'project_name': 'Testprojekt', 'offer_number': 'TEMPLATE-USAGE',
        }, follow_redirects=False)
        process_id = int(created.headers['location'].rsplit('/', 1)[-1])
        with client.app.state.database.connect() as connection:
            connection.execute('UPDATE offer_processes SET selected_template_id=? WHERE id=?', (used_id, process_id))

        page = Page(client.get('/templates').text)
        entries = page.root.find(lambda node: 'template-entry' in node.attrs.get('class', '').split())
        assert len(entries) == 2
        for url in urls:
            entry = next(entry for entry in entries if entry.find(
                lambda node: node.tag == 'a' and node.attrs.get('href') == url))
            delete_buttons = entry.find(lambda node: node.tag == 'button' and node.text().strip() == 'Löschen')
            assert len(delete_buttons) == 1
            if url == used_url:
                assert 'disabled' in delete_buttons[0].attrs
                assert delete_buttons[0].attrs.get('title')
            else:
                assert 'disabled' not in delete_buttons[0].attrs
                assert entry.find(lambda node: node.tag == 'form' and node.attrs.get('method') == 'post'
                                  and node.attrs.get('action') == url + '/delete')
            detail = Page(client.get(url).text)
            assert not detail.root.find(lambda node: node.tag == 'form'
                                        and node.attrs.get('action') in {url + '/replace', url + '/delete'})
            assert 'Datei ersetzen' not in detail.root.text()
            assert client.post(url + '/delete', headers={'X-User': 'bob'}, follow_redirects=False).status_code == 404
            assert client.get(url).status_code == 200

        original = client.get(used_url + '/download').content
        assert client.post(used_url + '/delete', follow_redirects=False).status_code == 409
        assert client.get(used_url + '/download').content == original
        deleted = client.post(free_url + '/delete', follow_redirects=False)
        assert deleted.status_code == 303 and deleted.headers['location'] == '/templates'
        assert client.get(free_url).status_code == 404
        assert client.get(used_url).status_code == 200
        with client.app.state.database.connect() as connection:
            assert connection.execute('SELECT COUNT(*) FROM document_templates').fetchone()[0] == 1
            assert connection.execute('SELECT selected_template_id FROM offer_processes WHERE id=?',
                                      (process_id,)).fetchone()[0] == used_id
