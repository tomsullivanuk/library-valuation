import json
from contextlib import closing
from pathlib import Path
import pytest
from valuation import user_request_reports as reports, family_owner as owner, family_requests as ledger, family_users as users, family_notifications as mail


@pytest.fixture
def setup(tmp_path):
    config=dict(database=str(tmp_path/'requests.sqlite'),owner_data_dir=str(tmp_path),origin='https://library.example',owner_email='owner@example.org',allowed_emails=['guest@example.org','other@example.org'],email_notifications={'enabled':True,'from':'library@example.org'})
    mail.initialize(config['database'])
    with closing(ledger.connect(config['database'])) as db:
        users.schema(db,config);owner.schema(db)
        with db:db.execute("UPDATE family_users SET name='Reader' WHERE email='guest@example.org'")
        catalog={str(i):dict(reference=str(i),title='Book '+str(i),author='Author') for i in range(5)}
        ledger.save(db,'guest@example.org',0,list(catalog),'PRIVATE REQUEST MESSAGE',catalog)
        sid=ledger.submit(db,'guest@example.org',1,'key',catalog,'hash')['id']
        facts={str(i):dict(copies=[dict(id='holding:'+str(i))]) for i in range(5)}
        for i in (1,2,3):owner.update(db,'owner@example.org',dict(submission=sid,reference=str(i),state='approved',version=0,slot='holding:'+str(i)),facts)
        owner.update(db,'owner@example.org',dict(submission=sid,reference='3',state='transferred',version=1,transfer_kind='sale',sale_amount='87',message='PRIVATE OWNER MESSAGE'),facts)
        owner.update(db,'owner@example.org',dict(submission=sid,reference='4',state='declined',version=0),facts)
        with db:
            db.execute('CREATE TABLE request_archives(submission TEXT PRIMARY KEY)')
            db.execute('INSERT INTO request_archives VALUES(?)',(sid,))
            db.execute('INSERT INTO submissions VALUES(?,?,?,?,?)',('review','guest@example.org','review','2026-11-01T00:00:00+00:00',json.dumps(dict(owner_pick='review',books=[dict(reference='review',title='PRIVATE REVIEW PICK')]))))
            db.execute('INSERT INTO submissions VALUES(?,?,?,?,?)',('other','other@example.org','other','2026-11-01T00:00:00+00:00',json.dumps(dict(books=[dict(reference='other',title='OTHER USER BOOK')]))))
    (tmp_path/'workspace_actions.json').write_text(json.dumps(dict(storage_visits={'2026-12-10':{'pickup':dict(source='pick',submission=sid,reference='2',slot='holding:2',done=True,updated_at='2099-01-01T00:00:00+00:00',note='PRIVATE PICKUP NOTE')}})))
    return config,sid


def test_effective_states_archives_privacy_and_preview_is_read_only(setup):
    c,sid=setup
    with closing(ledger.connect(c['database'])) as db:
        before=list(db.iterdump())
    r=reports.preview(c,'GUEST@example.org')
    assert len(r['rows'])==5
    assert [row['status'] for row in r['rows']]==['Pending','Approved','Pulled','Transferred','Declined']
    assert all(n==1 for n in r['counts'].values())
    assert r['name']=='Reader' and r['active']
    text=json.dumps(r)
    assert all(x not in text for x in ['PRIVATE','OTHER USER BOOK','87','holding:','sale_amount','location','slot','reference'])
    assert 'CST' in r['text'] or 'CDT' in r['text']
    assert 'repeated' in r['text'].lower()
    with closing(ledger.connect(c['database'])) as db:assert list(db.iterdump())==before
    assert reports.preview(c,'guest@example.org')['fingerprint']==r['fingerprint']


def test_queue_freezes_report_retries_once_and_preserves_decisions(setup):
    c,sid=setup;r=reports.preview(c,'guest@example.org')
    body=dict(recipient=r['recipient'],fingerprint=r['fingerprint'],key='send-once')
    a=reports.queue(c,c['owner_email'],body)
    assert not a['duplicate']
    with closing(ledger.connect(c['database'])) as db,db:
        frozen=dict(db.execute('SELECT * FROM notification_outbox WHERE id=?',(a['id'],)).fetchone())
        assert frozen['recipient']=='guest@example.org' and frozen['text']==r['text']
        db.execute("UPDATE request_decisions SET state='pending',slot=NULL,version=version+1 WHERE submission=? AND reference='1'",(sid,))
    b=reports.queue(c,c['owner_email'],body)
    assert b['id']==a['id'] and b['duplicate']
    with pytest.raises(ledger.Conflict):reports.queue(c,c['owner_email'],dict(body,key='new-send'))
    with closing(ledger.connect(c['database'])) as db:
        assert db.execute('SELECT count(*) FROM notification_outbox').fetchone()[0]==1
        assert dict(db.execute('SELECT * FROM notification_outbox WHERE id=?',(a['id'],)).fetchone())==frozen


def test_disabled_unknown_empty_and_nonowner_cannot_send(setup):
    c,sid=setup;r=reports.preview(c,'guest@example.org');body=dict(recipient=r['recipient'],fingerprint=r['fingerprint'],key='k')
    with pytest.raises(ValueError):reports.queue(c,'other@example.org',body)
    with pytest.raises(ValueError):reports.preview(c,'unknown@example.org')
    with closing(ledger.connect(c['database'])) as db,db:db.execute("UPDATE family_users SET active=0 WHERE email='guest@example.org'")
    assert not reports.preview(c,'guest@example.org')['active']
    with pytest.raises(ValueError):reports.queue(c,c['owner_email'],body)
    with pytest.raises(ValueError):reports.queue(c,c['owner_email'],dict(recipient=c['owner_email'],key='empty'))
    with closing(ledger.connect(c['database'])) as db:assert db.execute('SELECT count(*) FROM notification_outbox').fetchone()[0]==0


def test_undo_pull_and_transfer_correction_are_reflected(setup):
    c,sid=setup
    data=json.loads((Path(c['owner_data_dir'])/'workspace_actions.json').read_text())
    data['storage_visits']['2026-12-10']['pickup']['done']=False
    (Path(c['owner_data_dir'])/'workspace_actions.json').write_text(json.dumps(data))
    r=reports.preview(c,'guest@example.org');assert r['rows'][2]['status']=='Approved'
    with closing(ledger.connect(c['database'])) as db:
        owner.update(db,c['owner_email'],dict(submission=sid,reference='3',state='pending',version=2,correct_transfer=True,correction_reason='Test correction'),{'3':dict(copies=[dict(id='holding:3')])})
    assert reports.preview(c,'guest@example.org')['rows'][3]['status']=='Pending'


def test_table_preview_and_queued_html_escape_book_and_recipient_text(setup):
    c,sid=setup
    with closing(ledger.connect(c['database'])) as db,db:
        raw=json.loads(db.execute('SELECT payload FROM submissions WHERE id=?',(sid,)).fetchone()[0])
        raw['books'][0]['title']='<img src=x onerror=alert(1)>'
        raw['books'][0]['author']='A & B'
        db.execute('UPDATE submissions SET payload=? WHERE id=?',(json.dumps(raw),sid))
        db.execute("UPDATE family_users SET name='<script>Reader</script>' WHERE email='guest@example.org'")
    report=reports.preview(c,'guest@example.org')
    html=report['html']
    assert '<table ' in html and '<thead' in html and '<tbody' in html
    assert html.count('<tr ')==5
    assert '&lt;img src=x onerror=alert(1)&gt;' in html and 'A &amp; B' in html
    assert '<script>' not in html and '<img ' not in html
    assert '&lt;script&gt;Reader&lt;/script&gt;' in html
    result=reports.queue(c,c['owner_email'],dict(recipient=report['recipient'],fingerprint=report['fingerprint'],key='html-test'))
    with closing(ledger.connect(c['database'])) as db:
        payload=json.loads(db.execute('SELECT payload FROM notification_outbox WHERE id=?',(result['id'],)).fetchone()[0])
    assert payload['html']==report['html']
    assert payload['text']==report['text']
    assert payload['to']==['guest@example.org']
