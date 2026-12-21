from contextlib import closing
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

import pytest
from docx import Document
from valuation import family_owner as owner, family_requests as ledger, family_users as users
from valuation import user_pick_lists as picks


@pytest.fixture
def setup(tmp_path):
    config=dict(database=str(tmp_path/'requests.sqlite'),owner_data_dir=str(tmp_path),owner_output_dir=str(tmp_path/'output'),
                owner_email='owner@example.org',allowed_emails=['reader@example.org','other@example.org'])
    boxes=['10','2A','9','2','81 and 81a','','1']
    catalog={str(i):dict(reference=str(i),title='Shared title' if i<2 else 'Book '+str(i),author='Author',isbn=str(i)) for i in range(11)}
    facts={str(i):dict(title=catalog[str(i)]['title'],author='Author',value='$100 private',copies=[dict(id='h:'+str(i),location=boxes[i] if i<7 else '99')]) for i in range(11)}
    with closing(ledger.connect(config['database'])) as db:
        users.schema(db,config);owner.schema(db)
        with db:db.execute("UPDATE family_users SET name='Reader <One>' WHERE email='reader@example.org'")
        ledger.save(db,'reader@example.org',0,list(catalog),'PRIVATE MESSAGE',catalog)
        sid=ledger.submit(db,'reader@example.org',1,'s',catalog,'snapshot')['id']
        for i in range(10):owner.update(db,config['owner_email'],dict(submission=sid,reference=str(i),state='approved',version=0,slot='h:'+str(i)),facts)
        owner.update(db,config['owner_email'],dict(submission=sid,reference='8',state='transferred',version=1,transfer_kind='gift'),facts)
        owner.update(db,config['owner_email'],dict(submission=sid,reference='9',state='declined',version=1),facts)
        with db:
            db.execute('CREATE TABLE request_archives(submission TEXT PRIMARY KEY)')
            db.execute('INSERT INTO request_archives VALUES(?)',(sid,))
            db.execute('INSERT INTO submissions VALUES(?,?,?,?,?)',('review','reader@example.org','review','2026-01-01T00:00:00+00:00',json.dumps(dict(owner_pick='review',books=[catalog['0']]))))
            db.execute('INSERT INTO submissions VALUES(?,?,?,?,?)',('other','other@example.org','other','2026-01-01T00:00:00+00:00',json.dumps(dict(books=[dict(reference='other',title='OTHER USER BOOK')]))))
    (tmp_path/'workspace_actions.json').write_text(json.dumps(dict(storage_visits={'2026-01-01':{'p':dict(source='pick',submission=sid,reference='7',slot='h:7',done=True,updated_at='2099-01-01T00:00:00+00:00',note='PRIVATE NOTE')}})))
    return config,facts,sid


def test_pick_list_uses_assigned_copy_natural_sort_and_effective_status_without_writes(setup):
    config,facts,sid=setup
    # Another copy's different box must never be selected for this reservation.
    facts['0']['copies'].insert(0,dict(id='unused:1',location='77'))
    with closing(ledger.connect(config['database'])) as db:before=list(db.iterdump())
    raw_before=Path(config['owner_data_dir'],'workspace_actions.json').read_bytes()
    report=picks.pick_list(config,'READER@example.org',facts=facts)
    assert [e['location'] for e in report['entries']]==['1','2','2A','9','10','81 and 81a','']
    assert report['name']=='Reader <One>'
    assert all(word not in json.dumps(report) for word in ['OTHER USER','PRIVATE','value','slot','h:'])
    with closing(ledger.connect(config['database'])) as db:assert list(db.iterdump())==before
    assert Path(config['owner_data_dir'],'workspace_actions.json').read_bytes()==raw_before


def test_docx_native_table_contains_all_entries_repeated_header_and_no_private_values(setup):
    config,facts,_=setup
    report=picks.pick_list(config,'reader@example.org',facts=facts)
    data=picks.word_document(report);doc=Document(BytesIO(data))
    assert len(doc.tables)==1
    table=doc.tables[0];assert len(table.rows)==len(report['entries'])+1
    assert [row.cells[1].text for row in table.rows[1:]]==['1','2','2A','9','10','81 and 81a','Not recorded']
    assert all(row.cells[0].text=='☐' for row in table.rows[1:])
    assert table.rows[0]._tr.xpath('./w:trPr/w:tblHeader')
    assert all(row._tr.xpath('./w:trPr/w:cantSplit') for row in table.rows[1:])
    # Both matching titles retain edition identifiers for picking the correct books.
    assert table.rows[3].cells[2].text.endswith('1')
    assert table.rows[5].cells[2].text.endswith('0')
    with ZipFile(BytesIO(data)) as archive:
        xml=archive.read('word/document.xml').decode()
        assert 'Reader &lt;One&gt;' in xml and 'PRIVATE' not in xml and '$100' not in xml
        assert not any('vbaProject' in name for name in archive.namelist())


def test_no_eligible_requests_unknown_user_and_bad_copy_assignments_fail_safely(setup):
    config,facts,_=setup
    with pytest.raises(ValueError,match='existing Library user'):picks.pick_list(config,'unknown@example.org',facts=facts)
    with pytest.raises(ValueError,match='No approved books'):picks.pick_list(config,'other@example.org',facts=facts)
    broken=deepcopy(facts);broken['1']['copies']=[]
    with pytest.raises(ledger.Conflict,match='no longer in current inventory'):picks.pick_list(config,'reader@example.org',facts=broken)


def test_distinct_reserved_copies_are_both_included_and_disabled_users_can_print(setup):
    config,facts,sid=setup
    facts['0']['copies'].append(dict(id='second:1',location='3A'))
    with closing(ledger.connect(config['database'])) as db:
        with db:
            db.execute("UPDATE family_users SET active=0 WHERE email='reader@example.org'")
            db.execute('INSERT INTO submissions VALUES(?,?,?,?,?)',('second','reader@example.org','second','2026-01-02T00:00:00+00:00',json.dumps(dict(books=[dict(reference='0',title='Shared title',author='Author')]))))
        owner.update(db,config['owner_email'],dict(submission='second',reference='0',state='approved',version=0,slot='second:1'),facts)
    report=picks.pick_list(config,'reader@example.org',facts=facts)
    assert len(report['entries'])==8
    assert [r['location'] for r in report['entries'] if r['title']=='Shared title']==['2A','3A','10']
