"""Owner-run recipient reports: public book identity and effective request state only."""
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json

from valuation import family_owner, family_requests, family_notifications
from valuation.family_users import email
from valuation.storage_visit import pickup_records, request_status

STATUS = {'pending':'Pending', 'approved':'Approved', 'pulled':'Pulled',
          'transferred':'Transferred', 'declined':'Declined'}


def users(config):
    with closing(family_requests.connect(config['database'])) as db:
        return [dict(row) for row in db.execute('SELECT email,name,active FROM family_users ORDER BY name,email')]


def _report(config, db, address):
    user = db.execute('SELECT email,name,active FROM family_users WHERE email=?', (address,)).fetchone()
    if not user:
        raise ValueError('Choose an existing Library user')
    pickups = pickup_records(config.get('owner_data_dir'))
    rows = []
    # Includes archived submissions; archived is an owner inbox convenience, not a withdrawal.
    for submission in family_requests.submissions(db, address, include_archived=True):
        if submission['payload'].get('owner_pick') == 'review':
            continue
        for book in submission['payload']['books']:
            decision = family_owner.decision(db, submission['id'], book['reference'])
            state = request_status(db, decision, pickups)
            if state not in STATUS:
                raise ValueError('A request has an unrecognized status; review it before reporting')
            rows.append(dict(title=book['title'], author=book.get('author',''),
                             requested=submission['created'], status=STATUS[state]))
    rows.sort(key=lambda r: (r['title'].casefold(), r['requested']))
    result = dict(recipient=address, name=user['name'] or address, active=bool(user['active']), rows=rows,
                  counts={label:sum(r['status']==label for r in rows) for label in STATUS.values()})
    result['fingerprint'] = hashlib.sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()
    result['generated_at'] = datetime.now(timezone.utc).isoformat()
    subject, text = message(result, config['origin'])
    result.update(subject=subject, text=text)
    return result


def preview(config, address):
    address = email(address)
    with closing(family_requests.connect(config['database'])) as db:
        return _report(config, db, address)


def message(report, origin):
    stamp = datetime.fromisoformat(report['generated_at']).astimezone(family_notifications.ZONE).strftime('%B %d, %Y at %I:%M %p %Z')
    summary = ', '.join(f"{count} {status.lower()}" for status,count in report['counts'].items() if count)
    lines = [f"Hello {report['name']},", '', 'Here is the current status of your Library book requests.',
             f'As of {stamp}.', summary or 'No submitted book requests recorded.', '',
             'Pending: awaiting a decision.', 'Approved: a copy is reserved for you.',
             'Pulled: the reserved copy has been taken out of storage, awaiting handover.',
             'Transferred: the copy has permanently left the library for you.',
             'Declined: the request was not approved.', '',
             'Each entry below is one book in a submitted request. Repeated titles may represent separate requests.', '']
    for row in report['rows']:
        date = datetime.fromisoformat(row['requested']).astimezone(family_notifications.ZONE).strftime('%b %d, %Y')
        lines.extend([f"{row['status']} — {row['title']}",
                      *(['Author: '+row['author']] if row['author'] else []), 'Requested: '+date, ''])
    lines.extend(['These are the recorded statuses at the time this report was prepared.',
                  'Open My List in the Library to view your requests: '+origin.rstrip('/')+'/', '', 'Pops Sullivan'])
    return 'Your Library requests — current status', '\n'.join(lines)


def queue(config, actor, body):
    if actor != config['owner_email']:
        raise ValueError('Owner access required')
    if not config.get('email_notifications',{}).get('enabled'):
        raise ValueError('Email delivery is not enabled')
    address = email(body.get('recipient',''))
    key = body.get('key','')
    if not isinstance(key,str) or not 1 <= len(key) <= 80:
        raise ValueError('Reload the report before sending')
    outbox_id = 'request-report/'+hashlib.sha256((address+'\0'+key).encode()).hexdigest()
    with closing(family_requests.connect(config['database'])) as db, db:
        db.execute('BEGIN IMMEDIATE')
        prior = db.execute('SELECT state FROM notification_outbox WHERE id=?', (outbox_id,)).fetchone()
        if prior:
            return dict(id=outbox_id, state=prior['state'], duplicate=True)
        report = _report(config, db, address)
        if not report['active']:
            raise ValueError('This user is disabled; the report can be viewed but not emailed')
        if not report['rows']:
            raise ValueError('No submitted requests to email')
        if report['fingerprint'] != body.get('fingerprint'):
            raise family_requests.Conflict('Requests changed since this preview. Refresh and review the report before sending.')
        family_notifications.enqueue(db, outbox_id, report['subject'], report['text'], recipient=address)
    return dict(id=outbox_id, state='queued', duplicate=False)


def page():
    return '''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>User request report — Library</title><style>body{font:17px system-ui;color:#25372e;max-width:1050px;margin:2rem auto;padding:1rem}h1,h2{color:#245d49}label{display:block}select,button,a.button{font:inherit;padding:.55rem;margin:.4rem .4rem .4rem 0}button{cursor:pointer}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f3f7f4;padding:1rem;line-height:1.5}#notice{min-height:1.5rem} @media print{.tools,nav,#notice{display:none}body{margin:0;max-width:none}pre{background:none;padding:0}}</style>
<nav><a href="/owner/#requests">Back to Requests</a> · <a href="/owner/email-history">Email History</a></nav>
<h1>User request report</h1><p>Review one user’s submitted requests and their current status, including archived requests. Saved lists that have not been submitted are excluded. No book values, purchase history, storage locations, or private notes are included.</p>
<div class="tools"><label for="user">User</label><select id="user"><option value="">Choose a user</option></select><button id="refresh" type="button">Refresh report</button><button id="csv" type="button" disabled>Download CSV</button><button id="print" type="button" disabled>Print / Save PDF</button><button id="send" type="button" disabled>Email this report</button></div>
<p id="notice" role="status" aria-live="polite">Loading users…</p><h2 id="recipient"></h2><pre id="report"></pre><script src="/owner/request-reports.js" defer></script></html>'''
