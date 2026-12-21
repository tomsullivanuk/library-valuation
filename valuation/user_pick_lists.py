"""Read-only, owner-generated Word checklists for reserved books awaiting retrieval."""
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from io import BytesIO
import re

from valuation import family_owner, family_requests
from valuation.family_users import email
from valuation.storage_visit import pickup_records, request_status

DOCX_TYPE = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'


def box_sort_key(location):
    """Sort 2, 2A, 9, 10 numerically, keeping combined location labels intact."""
    return (not bool(location), tuple((0, int(part)) if part.isdigit() else (1, part.casefold())
                                     for part in re.split(r'(\d+)', location) if part))


def pick_list(config, address, *, facts=None):
    address = email(address)
    with closing(family_requests.connect(config['database'])) as db:
        db.execute('BEGIN')
        user = db.execute('SELECT email,name FROM family_users WHERE email=?', (address,)).fetchone()
        if not user:
            raise ValueError('Choose an existing Library user')
        pickups = pickup_records(config.get('owner_data_dir'))
        approved = []
        for submission in family_requests.submissions(db, address, include_archived=True):
            if submission['payload'].get('owner_pick') == 'review':
                continue
            for book in submission['payload']['books']:
                decision = family_owner.decision(db, submission['id'], book['reference'])
                if request_status(db, decision, pickups) == 'approved':
                    approved.append((book, decision))
        if not approved:
            raise ValueError('No approved books are awaiting retrieval for this user')
        if facts is None:
            from valuation.workspace_service import load_model
            model = load_model(config['owner_data_dir'], config['owner_output_dir'], family_overlay=False)
            facts = family_owner.live_facts(model, config['owner_data_dir'])
        entries, slots = [], set()
        for book, decision in approved:
            fact = facts.get(book['reference'], {})
            copy = next((c for c in fact.get('copies', []) if c['id'] == decision['slot']), None)
            if copy is None:
                raise family_requests.Conflict('An assigned copy is no longer in current inventory. Review the assignments in Requests before downloading.')
            if copy['id'] in slots:
                raise family_requests.Conflict('A physical copy is assigned more than once. Review the assignments in Requests before downloading.')
            slots.add(copy['id'])
            entries.append(dict(title=fact.get('title') or book['title'], author=fact.get('author') or book.get('author',''),
                                location=copy.get('location',''), publisher=book.get('publisher',''),
                                year=book.get('year',''), isbn=book.get('isbn','')))
    entries.sort(key=lambda row:(box_sort_key(row['location']), row['title'].casefold(), row['author'].casefold()))
    return dict(name=user['name'] or address, email=address, entries=entries,
                generated_at=datetime.now(timezone.utc).isoformat())


def word_document(picks):
    """Editable native table; repeated headers and one unsplit row per assigned copy."""
    from docx import Document
    from docx.shared import Inches, Pt, RGBColor
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from valuation.family_notifications import ZONE

    entries = picks['entries']
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Inches(8.5), Inches(11)
    section.top_margin = section.bottom_margin = section.left_margin = section.right_margin = Inches(1)
    section.header_distance = section.footer_distance = Inches(.45)
    for style in doc.styles:
        if style.type != 1:
            continue
        style.font.name, style.font.size = 'Times New Roman', Pt(12)
        style.font.color.rgb = RGBColor(0, 0, 0)
        fonts = style.element.get_or_add_rPr().find(qn('w:rFonts'))
        if fonts is not None:
            for key in list(fonts.attrib):
                if 'theme' in key.lower():
                    del fonts.attrib[key]
        style.paragraph_format.space_after = Pt(6)
        style.paragraph_format.line_spacing = 1.1
    for border in doc.styles['Title'].element.xpath('./w:pPr/w:pBdr/w:bottom'):
        border.set(qn('w:val'), 'nil')
    doc.styles['Title'].font.size = Pt(19)
    header = section.header.paragraphs[0]
    header.text = 'THOMAS D. SULLIVAN LIBRARY & ARCHIVE'
    header.runs[0].font.size = Pt(9)
    doc.add_paragraph('Storage pick list', style='Title')
    paragraph = doc.add_paragraph()
    paragraph.add_run(picks['name']).bold = True
    paragraph.add_run('\n' + picks['email'])
    locations = {row['location'] for row in entries if row['location']}
    doc.add_paragraph(f"{len(entries)} approved books across {len(locations)} box locations. Ordered by box number.")
    doc.add_paragraph('Check each book as you retrieve it. Use Notes for missing books or questions.')
    stamp = datetime.fromisoformat(picks['generated_at']).astimezone(ZONE).strftime('%b %d, %Y at %I:%M %p %Z')
    paragraph = doc.add_paragraph('Prepared ' + stamp + '. Already-pulled and transferred books are excluded.')
    paragraph.runs[0].font.size = Pt(10)
    duplicates = Counter(row['title'].casefold() for row in entries)
    table = doc.add_table(rows=1, cols=4)
    table.alignment, table.autofit = WD_TABLE_ALIGNMENT.CENTER, False
    widths = [.42, 1.0, 4.25, .83]
    for column, width in zip(table.columns, widths):
        column.width = Inches(width)
    for cell, width, label in zip(table.rows[0].cells, widths, ['', 'Box', 'Book and author', 'Notes']):
        cell.width, cell.text = Inches(width), label
        for run in cell.paragraphs[0].runs:
            run.bold, run.font.size = True, Pt(11)
        shade = OxmlElement('w:shd')
        shade.set(qn('w:fill'), 'E5EBE7')
        cell._tc.get_or_add_tcPr().append(shade)
    table.rows[0]._tr.get_or_add_trPr().append(OxmlElement('w:tblHeader'))
    for entry in entries:
        row = table.add_row()
        for cell, width in zip(row.cells, widths):
            cell.width = Inches(width)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.TOP
        row.cells[0].text = '☐'
        row.cells[0].paragraphs[0].runs[0].font.name = 'DejaVu Sans'
        row.cells[0].paragraphs[0].runs[0].font.size = Pt(13)
        row.cells[1].text = entry['location'] or 'Not recorded'
        paragraph = row.cells[2].paragraphs[0]
        paragraph.add_run(entry['title']).bold = True
        if entry['author']:
            paragraph.add_run('\n' + entry['author']).font.size = Pt(11)
        if duplicates[entry['title'].casefold()] > 1:
            details = '; '.join(str(entry.get(key,'')) for key in ('publisher','year','isbn') if entry.get(key))
            if details:
                paragraph.add_run('\n' + details).font.size = Pt(10)
        row._tr.get_or_add_trPr().append(OxmlElement('w:cantSplit'))
        for cell in row.cells:
            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.space_before = Pt(3)
                paragraph.paragraph_format.space_after = Pt(5)
                paragraph.paragraph_format.line_spacing = 1.05
                paragraph.paragraph_format.keep_with_next = False
            borders = OxmlElement('w:tcBorders')
            for edge in ('top','left','bottom','right'):
                border = OxmlElement('w:' + edge)
                for key, value in [('val','single'), ('sz','4'), ('color','D9D9D9')]:
                    border.set(qn('w:' + key), value)
                borders.append(border)
            cell._tc.get_or_add_tcPr().append(borders)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer.add_run(picks['name'] + ' — Pick list    Page ').font.size = Pt(9)
    page = OxmlElement('w:fldSimple')
    page.set(qn('w:instr'), 'PAGE')
    footer._p.append(page)
    doc.core_properties.title = 'Storage pick list for ' + picks['name']
    doc.core_properties.author = 'Thomas D. Sullivan Library'
    stream = BytesIO()
    doc.save(stream)
    return stream.getvalue()
