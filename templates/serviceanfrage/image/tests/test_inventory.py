from fastapi.testclient import TestClient
from html import unescape
import re
from app.config import Settings
from app.main import create_app


def test_inventory_page_edit_validation_and_access(tmp_path):
    settings = Settings(tmp_path, tmp_path/'test.db', 1024*1024, 'alice', 'http://unused', '', 'chat-model')
    with TestClient(create_app(settings)) as client:
        response = client.post('/inventory/import', files={'file': ('stock.csv', b'Artikelnummer,Bezeichnung,Bestand,Einheit\nP-1,Dichtung,4,Stk.\nP-2,Ventil,2,Stk.')}, follow_redirects=False)
        assert response.status_code == 303
        assert response.headers['location'] == '/inventory'
        home = client.get('/intern').text
        assert 'href="/inventory"' in home
        assert 'Dichtung' not in home
        assert 'Dichtung' in client.get('/inventory').text
        assert 'Dichtung' not in client.get('/inventory', headers={'X-User':'bob'}).text
        with client.app.state.database.connect() as c:
            item_id = c.execute("SELECT id FROM inventory_items WHERE sku='P-1'").fetchone()[0]
        url = f'/inventory/{item_id}/update'
        data = {'sku':'P-3','description':'Neue Dichtung','stock':'7.5','unit':'kg'}
        assert client.post(url,data=data,headers={'X-User':'bob'}).status_code == 404
        for value in ('-1','nan','inf'):
            assert client.post(url,data={**data,'stock':value}).status_code == 422
        assert client.post(url,data={**data,'sku':'P-2'}).status_code == 409
        assert client.post(url,data={**data,'description':'   '}).status_code == 422
        assert client.post(url,data=data,follow_redirects=False).status_code == 303
        with client.app.state.database.connect() as c:
            item=c.execute('SELECT * FROM inventory_items WHERE id=?',(item_id,)).fetchone()
            assert (item['sku'],item['description'],item['stock'],item['unit']) == ('P-3','Neue Dichtung',7.5,'kg')
        assert 'Neue Dichtung' in client.get('/inventory').text


def test_sap_purchase_fields_are_editable_only_in_the_owners_expanded_position(tmp_path):
    settings = Settings(tmp_path, tmp_path/'test.db', 1024*1024, 'alice', 'http://unused', '', 'chat-model')
    with TestClient(create_app(settings)) as client:
        client.post('/inventory/import', files={'file': ('stock.csv', b'Artikelnummer,Bezeichnung,Bestand,Einheit\nPN-001,Pneumatikset,0,SATZ\n')})
        with client.app.state.database.connect() as connection:
            item_id = connection.execute("SELECT id FROM inventory_items WHERE owner='alice' AND sku='PN-001'").fetchone()[0]
        data = {'sku': 'PN-001', 'description': 'Pneumatikset', 'stock': '0', 'unit': 'SATZ',
                'sap_item_code': 'Sap-Pn-001', 'supplier_code': 'supplier-a', 'warehouse_code': '01',
                'purchase_price': '90.25', 'currency': 'eur', 'purchase_unit': 'SATZ',
                'sales_price': '108.50', 'sales_unit': 'SATZ'}
        url = f'/inventory/{item_id}/update'
        assert client.post(url, data=data, headers={'X-User': 'bob'}).status_code == 404
        assert client.post(url, data=data, follow_redirects=False).status_code == 303
        page = client.get('/inventory').text
        position = re.search(rf'<details\b([^>]*\bid="item-{item_id}"[^>]*)>(.*?)</details>', page, re.S)
        assert position is not None and 'open' not in position.group(1).split()
        for field in ('sap_item_code', 'supplier_code', 'warehouse_code', 'purchase_price', 'currency', 'purchase_unit', 'sales_price', 'sales_unit'):
            control = re.search(rf'<input\b[^>]*\bname="{field}"[^>]*\bvalue="([^"]*)"', position.group(2))
            assert control is not None
            assert unescape(control.group(1)) == ('EUR' if field == 'currency' else data[field])
        assert 'Sap-Pn-001' not in client.get('/inventory', headers={'X-User': 'bob'}).text

        # An older stock client must not erase ERP mappings it does not know.
        legacy = {field: data[field] for field in ('sku', 'description', 'stock', 'unit')}
        assert client.post(url, data=legacy, follow_redirects=False).status_code == 303
        with client.app.state.database.connect() as connection:
            row = connection.execute('SELECT * FROM inventory_items WHERE id=?', (item_id,)).fetchone()
            assert (row['supplier_code'], row['purchase_price']) == ('supplier-a', '90.25')
            assert (row['sales_price'], row['sales_unit']) == ('108.50', 'SATZ')
        # Explicit empty controls clear those mappings; omission above preserves them.
        assert client.post(url, data={**legacy, 'sales_price': '', 'sales_unit': ''}, follow_redirects=False).status_code == 303
        with client.app.state.database.connect() as connection:
            row = connection.execute('SELECT * FROM inventory_items WHERE id=?', (item_id,)).fetchone()
            assert row['sales_price'] == row['sales_unit'] == ''
            assert row['purchase_price'] == '90.25'


def test_invalid_sap_purchase_edit_keeps_previous_values(tmp_path):
    settings = Settings(tmp_path, tmp_path/'test.db', 1024*1024, 'alice', 'http://unused', '', 'chat-model')
    with TestClient(create_app(settings)) as client:
        client.post('/inventory/import', files={'file': ('stock.csv', b'Artikelnummer,Bezeichnung,Bestand,Einheit\nPN-001,Pneumatikset,0,SATZ\n')})
        with client.app.state.database.connect() as connection:
            item_id = connection.execute("SELECT id FROM inventory_items WHERE owner='alice'").fetchone()[0]
        base = {'sku': 'PN-001', 'description': 'Pneumatikset', 'stock': '0', 'unit': 'SATZ'}
        for invalid in ({'purchase_price': '-1'}, {'purchase_price': 'nan'}, {'purchase_price': '90 EUR'},
                        {'sales_price': '-1'}, {'sales_price': 'nan'}, {'sales_price': '108 EUR'}, {'currency': 'EURO'}):
            assert client.post(f'/inventory/{item_id}/update', data={**base, **invalid}).status_code == 422
        with client.app.state.database.connect() as connection:
            row = connection.execute('SELECT * FROM inventory_items WHERE id=?', (item_id,)).fetchone()
            assert row['purchase_price'] == '' and row['currency'] == ''
            assert row['sales_price'] == '' and row['sales_unit'] == ''
