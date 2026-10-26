"""Documents are collected first; a separate action processes the entire case."""
import time
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient
import pytest

from app.config import Settings
from app.db import now
from app.main import create_app


@pytest.fixture
def client(tmp_path):
    settings = Settings(
        tmp_path, tmp_path / 'test.db', 1024 * 1024, 'alice',
        'http://unused', '', 'unused', litellm_enabled=False,
    )
    with TestClient(create_app(settings)) as instance:
        yield instance


def create_process(client):
    response = client.post('/processes', data={
        'customer': 'Testkunde', 'project_name': 'Dokumentverarbeitung',
        'offer_number': 'BATCH-1', 'language': 'de', 'currency': 'EUR',
    }, follow_redirects=False)
    assert response.status_code == 303
    url = response.headers['location']
    return url, int(url.rsplit('/', 1)[-1])


def snapshot(client, process_id):
    with client.app.state.database.connect() as connection:
        documents = [dict(row) for row in connection.execute(
            'SELECT * FROM documents WHERE process_id=? ORDER BY id', (process_id,))]
        jobs = [dict(row) for row in connection.execute(
            'SELECT * FROM jobs WHERE process_id=? ORDER BY id', (process_id,))]
    files = {path.name: path.read_bytes() for path in
             (client.app.state.settings.data_dir / 'uploads').iterdir()}
    return documents, jobs, files


def assert_error_redirect(response, url):
    assert response.status_code == 303
    location = urlsplit(response.headers['location'])
    assert location.path == url
    assert location.fragment == 'documents'
    error = parse_qs(location.query).get('processing_error')
    assert error and error[0]


def wait_until_complete(client, url):
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        state = client.get(url + '/status').json()
        if state['job'] and state['job']['status'] in {'completed', 'failed'}:
            assert state['job']['status'] == 'completed', state
            return state
        time.sleep(.05)
    pytest.fail('Full document processing did not complete')


def assert_not_processed(client, process_id):
    documents, jobs, _ = snapshot(client, process_id)
    assert jobs == []
    assert all(row['extraction_status'] == 'hochgeladen' for row in documents)
    assert all(row['extracted_text'] is None for row in documents)
    with client.app.state.database.connect() as connection:
        for table in ('requirements', 'draft_sections', 'generated_artifacts'):
            assert connection.execute(
                f'SELECT COUNT(*) FROM {table} WHERE process_id=?',
                (process_id,)).fetchone()[0] == 0


def test_multiple_upload_rounds_are_collected_and_only_processed_when_started(client):
    url, pid = create_process(client)
    response = client.post(url + '/upload-documents', files={
        'files': ('mechanik.txt', b'Die Grundplatte muss 400 mm breit sein.', 'text/plain'),
    }, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers['location'] == url + '#documents'
    assert_not_processed(client, pid)

    response = client.post(url + '/upload-documents', files=[
        ('files', ('lieferung.txt', b'Die Lieferung muss bis zum 15.12.2026 erfolgen.', 'text/plain')),
        ('files', ('pneumatik.txt', b'Die Vorrichtung muss einen Betriebsdruck von 6 bar erlauben.', 'text/plain')),
    ], follow_redirects=False)
    assert response.status_code == 303
    assert response.headers['location'] == url + '#documents'
    documents, jobs, files = snapshot(client, pid)
    assert len(documents) == len(files) == 3
    assert jobs == []
    assert_not_processed(client, pid)

    response = client.post(url + '/process-documents', follow_redirects=False)
    assert response.status_code == 303
    assert response.headers['location'] == url + '#calculation'
    state = wait_until_complete(client, url)
    assert state['status'] == 'Entwurf erstellt'

    documents, jobs, files = snapshot(client, pid)
    assert {row['original_name'] for row in documents} == {
        'mechanik.txt', 'lieferung.txt', 'pneumatik.txt'}
    assert len(files) == 3
    assert len(jobs) == 1 and jobs[0]['job_type'] == 'full_process'
    assert all(row['extraction_status'] == 'extrahiert' for row in documents)
    with client.app.state.database.connect() as connection:
        requirements = connection.execute(
            'SELECT document_id,approved FROM requirements WHERE process_id=?', (pid,)).fetchall()
        artifacts = connection.execute(
            'SELECT artifact_type FROM generated_artifacts WHERE process_id=?', (pid,)).fetchall()
    assert {row['document_id'] for row in requirements} == {row['id'] for row in documents}
    assert all(row['approved'] for row in requirements)
    assert {row['artifact_type'] for row in artifacts} == {
        'Angebot', 'Technische Beschreibung', 'Materialvorschlag'}


def test_processing_without_uploaded_documents_returns_error_without_job(client):
    url, pid = create_process(client)
    response = client.post(url + '/process-documents', follow_redirects=False)
    assert_error_redirect(response, url)
    assert snapshot(client, pid) == ([], [], {})


@pytest.mark.parametrize('empty_file', [False, True])
def test_empty_upload_returns_error_without_job(client, empty_file):
    url, pid = create_process(client)
    # Browsers retain filename="" for a file input with no selection. HTTPX's
    # files=("", b"") shorthand omits that parameter and sends a text field.
    kwargs = ({'headers': {'Content-Type': 'multipart/form-data; boundary=empty-upload'},
               'content': (b'--empty-upload\r\n'
                           b'Content-Disposition: form-data; name="files"; filename=""\r\n'
                           b'Content-Type: application/octet-stream\r\n\r\n'
                           b'\r\n--empty-upload--\r\n')} if empty_file else {})
    response = client.post(url + '/upload-documents', follow_redirects=False, **kwargs)
    assert_error_redirect(response, url)
    assert snapshot(client, pid) == ([], [], {})


def test_existing_documents_can_be_processed_without_another_upload(client):
    url, pid = create_process(client)
    assert client.post(url + '/documents', files={
        'file': ('kunde.txt', b'Die Anlage muss 200 Teile pro Stunde verarbeiten.', 'text/plain'),
    }, follow_redirects=False).status_code == 303
    assert_not_processed(client, pid)
    response = client.post(url + '/process-documents', follow_redirects=False)
    assert response.status_code == 303
    wait_until_complete(client, url)
    documents, jobs, files = snapshot(client, pid)
    assert len(documents) == len(files) == len(jobs) == 1
    assert documents[0]['extraction_status'] == 'extrahiert'


@pytest.mark.parametrize('empty_file_last', [False, True])
def test_processing_request_with_unuploaded_files_is_rejected_without_job(client, empty_file_last):
    url, pid = create_process(client)
    assert client.post(url + '/upload-documents', files={
        'files': ('mechanik.txt', b'Die Grundplatte muss 400 mm breit sein.', 'text/plain'),
    }, follow_redirects=False).status_code == 303
    before = snapshot(client, pid)

    # A browser with the previous combined form must not silently process only
    # the stored documents and discard a newly selected customer's document.
    kwargs = ({'headers': {'Content-Type': 'multipart/form-data; boundary=old-form'},
               'content': (b'--old-form\r\n'
                           b'Content-Disposition: form-data; name="files"; filename="lieferung.txt"\r\n'
                           b'Content-Type: text/plain\r\n\r\n'
                           b'Die Lieferung muss bis zum 15.12.2026 erfolgen.\r\n'
                           b'--old-form\r\n'
                           b'Content-Disposition: form-data; name="files"; filename=""\r\n'
                           b'Content-Type: application/octet-stream\r\n\r\n'
                           b'\r\n--old-form--\r\n')} if empty_file_last else {
                               'files': {'files': (
                                   'lieferung.txt', b'Die Lieferung muss bis zum 15.12.2026 erfolgen.', 'text/plain')}})
    response = client.post(url + '/process-documents', follow_redirects=False, **kwargs)
    assert_error_redirect(response, url)
    assert snapshot(client, pid) == before
    assert_not_processed(client, pid)


@pytest.mark.parametrize('action', ['upload-documents', 'process-documents'])
def test_other_owner_cannot_upload_or_start_processing(client, action):
    url, pid = create_process(client)
    kwargs = {'files': {
        'files': ('kunde.txt', b'Die Anlage muss sicher sein.', 'text/plain'),
    }} if action == 'upload-documents' else {}
    response = client.post(url + '/' + action, headers={'X-User': 'bob'},
                           follow_redirects=False, **kwargs)
    assert response.status_code == 404
    assert snapshot(client, pid) == ([], [], {})


def test_invalid_extension_rejects_entire_mixed_batch_without_partial_upload(client):
    url, pid = create_process(client)
    response = client.post(url + '/upload-documents', files=[
        ('files', ('kunde.txt', b'Die Anlage muss sicher sein.', 'text/plain')),
        ('files', ('programm.exe', b'not a document', 'application/octet-stream')),
    ], follow_redirects=False)
    assert_error_redirect(response, url)
    assert snapshot(client, pid) == ([], [], {})


def test_oversized_file_rejects_entire_batch_without_partial_upload(client):
    url, pid = create_process(client)
    response = client.post(url + '/upload-documents', files=[
        ('files', ('kunde.txt', b'Die Anlage muss sicher sein.', 'text/plain')),
        ('files', ('gross.txt', b'x' * (client.app.state.settings.max_upload_bytes + 1), 'text/plain')),
    ], follow_redirects=False)
    assert_error_redirect(response, url)
    assert snapshot(client, pid) == ([], [], {})


def test_too_many_files_rejects_entire_batch_without_partial_upload(client):
    url, pid = create_process(client)
    response = client.post(url + '/upload-documents', files=[
        ('files', (f'kunde-{number}.txt', f'Dokument {number}'.encode(), 'text/plain'))
        for number in range(11)
    ], follow_redirects=False)
    assert_error_redirect(response, url)
    assert snapshot(client, pid) == ([], [], {})


def test_duplicates_of_existing_documents_and_within_batch_are_not_stored_twice(client):
    url, pid = create_process(client)
    existing = b'Die Grundplatte muss 400 mm breit sein.'
    new = b'Die Lieferung muss bis zum 15.12.2026 erfolgen.'
    assert client.post(url + '/documents', files={
        'file': ('mechanik.txt', existing, 'text/plain'),
    }, follow_redirects=False).status_code == 303
    response = client.post(url + '/upload-documents', files=[
        ('files', ('mechanik-kopie.txt', existing, 'text/plain')),
        ('files', ('lieferung.txt', new, 'text/plain')),
        ('files', ('lieferung-kopie.txt', new, 'text/plain')),
    ], follow_redirects=False)
    assert response.status_code == 303
    assert response.headers['location'] == url + '#documents'
    assert_not_processed(client, pid)
    response = client.post(url + '/process-documents', follow_redirects=False)
    assert response.status_code == 303
    wait_until_complete(client, url)
    documents, jobs, files = snapshot(client, pid)
    assert {row['original_name'] for row in documents} == {'mechanik.txt', 'lieferung.txt'}
    assert len(documents) == len(files) == 2
    assert len({row['sha256'] for row in documents}) == 2
    assert len(jobs) == 1 and jobs[0]['job_type'] == 'full_process'


@pytest.mark.parametrize('action', ['upload-documents', 'process-documents'])
def test_busy_process_does_not_save_new_files_or_create_second_job(client, action):
    url, pid = create_process(client)
    with client.app.state.database.connect() as connection:
        stamp = now()
        connection.execute(
            "INSERT INTO jobs(process_id,job_type,status,created_at,updated_at) VALUES(?,'full_process','running',?,?)",
            (pid, stamp, stamp))
    before = snapshot(client, pid)
    kwargs = {'files': {
        'files': ('kunde.txt', b'Die Anlage muss sicher sein.', 'text/plain'),
    }} if action == 'upload-documents' else {}
    response = client.post(url + '/' + action, follow_redirects=False, **kwargs)
    assert_error_redirect(response, url)
    assert snapshot(client, pid) == before
