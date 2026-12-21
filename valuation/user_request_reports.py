"""Owner-run recipient reports: public book identity and effective request state only."""
from contextlib import closing
from datetime import datetime, timezone
import html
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
    result.update(subject=subject, text=text, html=report_html(result, config['origin']))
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
        mail = config['email_notifications']
        payload = dict(sender=mail['from'], to=[address], subject=report['subject'],
                       text=report['text'], html=report['html'], provider=mail.get('provider','resend'))
        db.execute('UPDATE notification_outbox SET payload=? WHERE id=?', (json.dumps(payload), outbox_id))
    return dict(id=outbox_id, state='queued', duplicate=False)


def report_html(report, origin):
    """The preview and email share an escaped, self-contained table layout."""
    esc = lambda value:html.escape(str(value), quote=True)
    stamp = datetime.fromisoformat(report['generated_at']).astimezone(family_notifications.ZONE).strftime('%B %d, %Y · %I:%M %p %Z')
    colors = {'Pending':('#fff2d7','#785318'), 'Approved':('#eaf1fb','#24558a'),
              'Pulled':('#eeeafa','#634591'), 'Transferred':('#e2f0e8','#235d43'),
              'Declined':('#f1f1ef','#5c625e')}
    pills = ''.join('<span style="display:inline-block;margin:0 7px 7px 0;padding:7px 12px;border-radius:20px;background:'+colors[state][0]+';color:'+colors[state][1]+';font-size:13px;font-weight:600">'+str(count)+' '+esc(state.lower())+'</span>' for state,count in report['counts'].items() if count)
    rows = []
    for index,row in enumerate(report['rows']):
        day = datetime.fromisoformat(row['requested']).astimezone(family_notifications.ZONE).strftime('%b %d, %Y')
        background,ink = colors[row['status']]
        cell = 'padding:16px 14px;border-bottom:1px solid #e6eae5;vertical-align:top;'
        rows.append('<tr style="background:'+('#ffffff' if index%2==0 else '#f8faf7')+'"><td style="'+cell+'font-weight:600;color:#254d3f">'+esc(row['title'])+'</td><td style="'+cell+'color:#5b6861">'+esc(row['author'] or 'Not recorded')+'</td><td style="'+cell+'"><span style="display:inline-block;padding:5px 9px;border-radius:5px;font-size:12px;font-weight:700;background:'+background+';color:'+ink+'">'+esc(row['status'])+'</span></td><td style="'+cell+'white-space:nowrap;color:#5b6861;font-size:13px">'+esc(day)+'</td></tr>')
    if not rows:rows.append('<tr><td colspan="4" style="padding:24px;color:#5b6861">No submitted book requests recorded.</td></tr>')
    heads = ''.join('<th scope="col" style="padding:12px 14px;text-align:left;font-size:11px;letter-spacing:1px;text-transform:uppercase;color:#5b6861;border-bottom:2px solid #d8e2d9">'+x+'</th>' for x in ['Book','Author','Status','Requested'])
    return ('<div style="font-family:-apple-system,BlinkMacSystemFont,Segoe UI,Arial,sans-serif;color:#283e32;line-height:1.55;max-width:960px;margin:0 auto;background:#ffffff;border:1px solid #dce5dd;border-radius:12px;overflow:hidden">'
            '<div style="padding:26px 28px;background:#234e3e;color:#ffffff"><p style="margin:0 0 10px;font-size:11px;letter-spacing:2px;text-transform:uppercase;color:#d6e6dc">Thomas D. Sullivan Library &amp; Archive</p>'
            '<h2 style="font-family:Georgia,serif;font-size:29px;line-height:1.2;font-weight:normal;margin:0;color:#ffffff">Your library requests</h2>'
            '<p style="margin:10px 0 0;color:#d6e6dc;font-size:13px">Prepared for '+esc(report['name'])+' · '+esc(stamp)+'</p></div>'
            '<div style="padding:24px 28px 16px"><p style="margin:0 0 12px">Hello '+esc(report['name'])+', here is the current status of your book requests.</p>'
            '<p style="font-family:Georgia,serif;font-size:23px;margin:0 0 12px">'+str(len(report['rows']))+' requested '+('book' if len(report['rows'])==1 else 'books')+'</p>'+pills+'</div>'
            '<div style="overflow-x:auto"><table style="border-collapse:collapse;width:100%;font-size:14px;line-height:1.5"><thead style="background:#f1f5ef"><tr>'+heads+'</tr></thead><tbody>'+''.join(rows)+'</tbody></table></div>'
            '<div style="padding:22px 28px;font-size:12px;color:#637268"><p style="margin:0 0 10px"><strong>What the statuses mean</strong><br>Pending: awaiting a decision. Approved: a copy is reserved for you. Pulled: the reserved copy is out of storage, awaiting handover. Transferred: the copy has permanently left the library for you. Declined: the request was not approved.</p>'
            '<p style="margin:0 0 16px">Each row is one book in a submitted request. Repeated titles may represent separate requests. Statuses reflect the records when this report was prepared.</p>'
            '<a href="'+esc(origin.rstrip('/')+'/')+'" style="display:inline-block;padding:10px 16px;background:#234e3e;border-radius:6px;color:#ffffff;text-decoration:none;font-weight:600">View your requests in My List</a>'
            '<p style="margin:20px 0 0;font-family:Georgia,serif;font-size:17px;color:#234e3e">Pops Sullivan</p></div></div>')


def page():
    return '''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>User request report — Library</title><style>body{font:16px system-ui;color:#25372e;background:#f6f7f3;max-width:1050px;margin:2rem auto;padding:1rem}h1{font:32px Georgia,serif;color:#245d49;margin-bottom:.5rem}.intro{color:#617267;max-width:760px;line-height:1.6}.tools{display:flex;gap:.6rem;align-items:end;flex-wrap:wrap;padding:1rem;background:white;border:1px solid #dce5dd;border-radius:10px;margin:1.4rem 0}.tools label{display:flex;flex-direction:column;gap:.35rem;font-size:13px;font-weight:600}select,button{font:inherit;padding:.65rem .8rem;border:1px solid #b8cabe;border-radius:6px;background:white;color:#234e3e}button{cursor:pointer}button:disabled{opacity:.5;cursor:default}#send{background:#234e3e;color:white}#notice{min-height:1.5rem;font-size:14px;color:#526b5b}nav{font-size:14px}a{color:#245d49}#recipient{font-size:14px;font-weight:normal;color:#617267;margin:1rem 0} @media(max-width:600px){body{margin:.5rem auto;padding:.5rem}.tools{padding:.75rem}.tools label,.tools select{max-width:100%}#report>div>div{padding-left:16px!important;padding-right:16px!important}}@media print{.tools,nav,#notice,.intro,body>h1,#recipient{display:none}body{margin:0;max-width:none;background:white;padding:0}#report>div{border:0!important}#report a{display:none!important}tr{break-inside:avoid}thead{display:table-header-group}#report div{overflow:visible!important}}</style>
<nav><a href="/owner/#requests">← Requests</a> &nbsp;·&nbsp; <a href="/owner/email-history">Email History</a></nav>
<h1>User request report</h1><p class="intro">A clear update for each reader. Review their requested books and current status, then print, download, or email the report. Archived requests are included; unsubmitted lists and private library details are excluded.</p>
<div class="tools"><label>User<select id="user"><option value="">Choose a user</option></select></label><button id="refresh" type="button">Refresh</button><button id="csv" type="button" disabled>Download CSV</button><button id="print" type="button" disabled>Print / Save PDF</button><button id="pick-list" type="button" disabled>Word pick list</button><button id="send" type="button" disabled>Email this report</button></div>
<p class="intro">Word pick list: approved books awaiting retrieval, sorted by their assigned box. Includes checkboxes and space for notes.</p>
<p id="notice" role="status" aria-live="polite">Loading users…</p><h2 id="recipient"></h2><section id="report" aria-label="Report preview"></section><script src="/owner/request-reports.js" defer></script></html>'''
