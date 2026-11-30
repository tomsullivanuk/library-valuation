from datetime import datetime,timezone,timedelta
import json
import pytest
from valuation import pulled_sorting as sorting,family_requests as ledger,family_owner as owner,family_users as users


@pytest.fixture
def setup(tmp_path):
    data=tmp_path/'data';data.mkdir()
    c=dict(database=str(tmp_path/'requests.sqlite'),owner_email='owner@example.org',owner_data_dir=str(data),allowed_emails=['owner@example.org','one@example.org','two@example.org'])
    facts={'ref':dict(title='Shared title',author='Author',copies=[dict(id='hold:1',label='Box 15A · copy 1 of 2',location='15A'),dict(id='hold:2',label='Box 15A · copy 2 of 2',location='15A')])}
    catalog={'ref':dict(reference='ref',title='Shared title',author='Author',isbn='123')}
    ids=[];entries={}
    with ledger.connect(c['database']) as db:
        owner.schema(db);users.schema(db,c)
        for number,email in enumerate(['one@example.org','two@example.org'],1):
            ledger.save(db,email,0,['ref'],'',catalog);s=ledger.submit(db,email,1,'k',catalog,'snapshot');ids.append(s['id'])
            owner.update(db,c['owner_email'],dict(submission=s['id'],reference='ref',state='approved',slot='hold:'+str(number),version=0),facts)
            entries[str(number)]=dict(source='pick',submission=s['id'],reference='ref',slot='hold:'+str(number),done=True,updated_at=(datetime.now(timezone.utc)+timedelta(seconds=1)).isoformat())
    (data/'workspace_actions.json').write_text(json.dumps(dict(storage_visits={'2026-11-29':entries})))
    return c,facts,ids


def body(row,done=True):return {**{k:row[k] for k in ('submission','reference','slot','reservation','version','decision_version')},'sorted':done}


def test_sorting_is_copy_specific_durable_and_does_not_transfer(setup):
    c,facts,ids=setup;rows=sorting.rows(c,facts)
    assert len(rows)==2 and all(r['multiple_copies'] for r in rows)
    chosen=rows[0];sorting.save(c,c['owner_email'],body(chosen),facts)
    after=sorting.rows(c,facts)
    assert sum(r['sorted'] for r in after)==1
    with ledger.connect(c['database']) as db:
        assert owner.decision(db,chosen['submission'],'ref')['state']=='approved'
        assert db.execute('SELECT count(*) FROM sorting_events').fetchone()[0]==1
    with pytest.raises(ledger.Conflict):sorting.save(c,c['owner_email'],body(chosen),facts)
    saved=next(r for r in after if r['slot']==chosen['slot'])
    sorting.save(c,c['owner_email'],body(saved,False),facts)
    assert not any(r['sorted'] for r in sorting.rows(c,facts))


def test_reassignment_transfer_and_missing_pickup_cannot_be_sorted(setup):
    c,facts,ids=setup;row=sorting.rows(c,facts)[0]
    with pytest.raises(PermissionError):sorting.save(c,'one@example.org',body(row),facts)
    sorting.save(c,c['owner_email'],body(row),facts)
    with ledger.connect(c['database']) as db:
        owner.update(db,c['owner_email'],dict(submission=row['submission'],reference='ref',state='pending',version=1),facts)
        owner.update(db,c['owner_email'],dict(submission=row['submission'],reference='ref',state='approved',slot=row['slot'],version=2),facts)
    # A new approval cannot reuse the old sorting mark, even for the same physical slot.
    fresh=next(r for r in sorting.rows(c,facts) if r['submission']==row['submission'])
    assert not fresh['sorted'] and fresh['reservation']!=row['reservation']
    with pytest.raises(ledger.Conflict):sorting.save(c,c['owner_email'],body(row),facts)
    with ledger.connect(c['database']) as db:
        owner.update(db,c['owner_email'],dict(submission=row['submission'],reference='ref',state='transferred',transfer_kind='gift',version=3),facts)
    assert not any(r['submission']==row['submission'] for r in sorting.rows(c,facts))
    with pytest.raises(ledger.Conflict):sorting.save(c,c['owner_email'],body(fresh),facts)
    data=json.loads((__import__('pathlib').Path(c['owner_data_dir'])/'workspace_actions.json').read_text())
    for entry in data['storage_visits']['2026-11-29'].values():entry['done']=False
    (__import__('pathlib').Path(c['owner_data_dir'])/'workspace_actions.json').write_text(json.dumps(data))
    assert sorting.rows(c,facts)==[]
