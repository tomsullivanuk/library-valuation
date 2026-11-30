"""Owner-only sorting of pulled, assigned copies; never records a handover."""
from contextlib import closing
from datetime import datetime, timezone
import json
from valuation import family_requests as ledger, family_owner as owner
from valuation.storage_visit import pickup_records, request_status


def schema(db):
    db.executescript('''CREATE TABLE IF NOT EXISTS sorted_picks(
      submission TEXT,reference TEXT,slot TEXT,reservation TEXT,sorted INTEGER NOT NULL,
      version INTEGER NOT NULL,updated TEXT NOT NULL,actor TEXT NOT NULL,
      PRIMARY KEY(submission,reference,slot,reservation));
    CREATE TABLE IF NOT EXISTS sorting_events(
      id INTEGER PRIMARY KEY,submission TEXT,reference TEXT,slot TEXT,reservation TEXT,
      sorted INTEGER NOT NULL,created TEXT NOT NULL,actor TEXT NOT NULL);''')


def reservation(db,decision):
    """Identity of the current approval, stable across owner-message edits."""
    result=decision['updated']
    for event in db.execute('SELECT id,payload FROM request_events WHERE submission=? AND reference=? ORDER BY id',(decision['submission'],decision['reference'])):
        payload=json.loads(event['payload']);before=payload.get('before',{});after=payload.get('after',{})
        if after.get('state')=='approved' and (before.get('state')!='approved' or before.get('slot')!=after.get('slot')):result=str(event['id'])
    return result


def rows(config, facts=None):
    if facts is None:
        from valuation.workspace_service import load_model
        facts=owner.live_facts(load_model(config['owner_data_dir'],config['owner_output_dir'],family_overlay=False),config['owner_data_dir'])
    pickups=pickup_records(config.get('owner_data_dir'))
    with closing(ledger.connect(config['database'])) as db:
        owner.schema(db);schema(db)
        names={r['email']:r['name'] for r in db.execute('SELECT email,name FROM family_users')}
        result=[]
        for submission in ledger.submissions(db):
            for book in submission['payload']['books']:
                ref=book['reference'];decision=owner.decision(db,submission['id'],ref)
                if request_status(db,decision,pickups)!='pulled':continue
                copy=next((c for c in facts.get(ref,{}).get('copies',[]) if c['id']==decision['slot']),None)
                if not copy:continue
                epoch=reservation(db,decision)
                saved=db.execute('SELECT * FROM sorted_picks WHERE submission=? AND reference=? AND slot=? AND reservation=?',(submission['id'],ref,decision['slot'],epoch)).fetchone()
                fact=facts.get(ref,{})
                result.append(dict(submission=submission['id'],reference=ref,slot=decision['slot'],reservation=epoch,
                    decision_version=decision['version'],version=saved['version'] if saved else 0,
                    sorted=bool(saved and saved['sorted']),updated=saved['updated'] if saved else '',
                    recipient=submission['email'],name=names.get(submission['email']) or submission['email'],
                    title=fact.get('title',book['title']),author=fact.get('author',book.get('author','')),
                    isbn=book.get('isbn',''),publication=' · '.join(str(book.get(k,'')) for k in ('publisher','year') if book.get(k)),
                    copy=copy.get('label',''),location=copy.get('location','')))
        counts={}
        for row in result:counts[row['reference']]=counts.get(row['reference'],0)+1
        for row in result:row['multiple_copies']=counts[row['reference']]>1
        return sorted(result,key=lambda r:(r['title'].casefold(),r['name'].casefold(),r['slot']))


def save(config,actor,body,facts=None):
    if actor!=config['owner_email']:raise PermissionError('Owner access required')
    if type(body.get('sorted')) is not bool or type(body.get('version')) is not int or type(body.get('decision_version')) is not int:raise ValueError('Invalid sorting update')
    identity=tuple(body.get(k) for k in ('submission','reference','slot','reservation'))
    if not all(isinstance(v,str) and v for v in identity):raise ValueError('Invalid copy assignment')
    if not any(tuple(row[k] for k in ('submission','reference','slot','reservation'))==identity for row in rows(config,facts)):
        raise ledger.Conflict('This copy is no longer in the pulled list. Reload before sorting it.')
    pickups=pickup_records(config.get('owner_data_dir'))
    with closing(ledger.connect(config['database'])) as db,db:
        schema(db);db.execute('BEGIN IMMEDIATE')
        decision=owner.decision(db,identity[0],identity[1])
        if decision['slot']!=identity[2] or reservation(db,decision)!=identity[3] or decision['version']!=body['decision_version'] or request_status(db,decision,pickups)!='pulled':
            raise ledger.Conflict('The assignment changed. Reload before sorting this copy.')
        old=db.execute('SELECT version FROM sorted_picks WHERE submission=? AND reference=? AND slot=? AND reservation=?',identity).fetchone()
        if (old['version'] if old else 0)!=body['version']:raise ledger.Conflict('Sorting changed on another device. Reload to see the latest.')
        stamp=datetime.now(timezone.utc).isoformat()
        db.execute('INSERT OR REPLACE INTO sorted_picks VALUES(?,?,?,?,?,?,?,?)',identity+(int(body['sorted']),body['version']+1,stamp,actor))
        db.execute('INSERT INTO sorting_events(submission,reference,slot,reservation,sorted,created,actor) VALUES(?,?,?,?,?,?,?)',identity+(int(body['sorted']),stamp,actor))
    return dict(ok=True)


def page():
    return '''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Sort pulled books — Library</title>
<style>body{max-width:1000px;margin:2rem auto;padding:1rem;background:#faf9f5;color:#25372e;font:18px/1.5 system-ui}a,h1,h2{color:#245d49}header img{width:140px;height:auto}h1{font-family:Georgia}form,.controls{display:flex;gap:.75rem;align-items:end;flex-wrap:wrap}label{display:grid;gap:.3rem}input,select,button{font:inherit;padding:.65rem;box-sizing:border-box;max-width:100%;min-height:44px}#query{width:min(36rem,100%)}button{border:1px solid #245d49;border-radius:6px;background:#245d49;color:white;cursor:pointer}button:disabled{opacity:.6}article{background:white;border:1px solid #ccd9d0;border-radius:10px;padding:1rem;margin:1rem 0}article.sorted{background:#edf3ef}article h2{font-size:1.2rem;margin:.3rem 0}.recipient{font-size:1.2rem;font-weight:700}.muted{font-size:.9rem;color:#52665a}.warning{padding:.6rem;background:#fff2d9;color:#654511}#notice{min-height:1.5em}p{margin:.5rem 0}@media(max-width:600px){body{margin:.5rem auto}form,label,#query{width:100%}button{width:100%}article{padding:.8rem}}</style>
<header><img src="/register/emblem.png" width="1536" height="1024" alt="Thomas D. Sullivan Library &amp; Archive"><p><a href="/owner/#reports">Back to Reports</a> · <a href="/owner/#requests">Requests</a></p></header>
<h1>Sort pulled books</h1><p>Pick up a book from your pile, find its title, and place it with the person shown below. Mark it sorted once it is in their pile or bag.</p><p class="muted">Only copies marked Pulled and still awaiting handover appear here. Sorting saves across devices. Mark transferred in Requests when you hand the books over.</p>
<form id="filters"><label>Find a book<input id="query" type="search" placeholder="Title, author, or ISBN" autocomplete="off"></label><label>Recipient<select id="recipient"><option value="">Everyone</option></select></label><label>Show<select id="view"><option value="remaining">To sort</option><option value="sorted">Sorted</option><option value="all">All pulled books</option></select></label></form>
<div class="controls"><button id="reload" type="button">Reload latest</button><a href="/owner/#storage-visit">Storage visit — record pulled books</a></div><p id="progress"></p><p id="notice" role="status" aria-live="polite">Loading pulled books…</p><section id="results" aria-label="Pulled books"></section><script src="/owner/sort-pulled.js" defer></script></html>'''
