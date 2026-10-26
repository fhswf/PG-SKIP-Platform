"""Small HTML/DOCX bridge for the template's editable document body."""
from html import escape
from html.parser import HTMLParser
from io import BytesIO
import hashlib
import xml.etree.ElementTree as ET

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph
from docx.oxml.ns import qn


def document_html(document):
    def paragraph_html(paragraph):
        parts = []
        for run in paragraph.runs:
            text = escape(run.text).replace('\n', '<br>')
            for enabled, tag in ((run.bold, 'strong'), (run.italic, 'em'), (run.underline, 'u')):
                if enabled:
                    text = f'<{tag}>{text}</{tag}>'
            parts.append(text)
        tag = {'Heading 1': 'h1', 'Heading 2': 'h2', 'Heading 3': 'h3', 'Title': 'h1'}.get(paragraph.style.name, 'p')
        if paragraph.style.name in {'List Bullet', 'List Number'}:
            list_tag = 'ul' if paragraph.style.name == 'List Bullet' else 'ol'
            return f'<{list_tag}><li>{"".join(parts)}</li></{list_tag}>'
        return f'<{tag}>{"".join(parts) or escape(paragraph.text) or "<br>"}</{tag}>'

    def blocks(parent, container):
        result = []
        for element in parent:
            if element.tag == qn('w:p'):
                result.append(paragraph_html(Paragraph(element, container)))
            elif element.tag == qn('w:tbl'):
                table = Table(element, container)
                rows = []
                for row in table.rows:
                    cells, seen = [], set()
                    for cell in row.cells:
                        if cell._tc in seen:
                            continue
                        seen.add(cell._tc)
                        span = cell._tc.grid_span
                        cells.append(f'<td colspan="{span}">{blocks(cell._tc, cell)}</td>')
                    rows.append('<tr>' + ''.join(cells) + '</tr>')
                result.append('<table><tbody>' + ''.join(rows) + '</tbody></table>')
        return ''.join(result)
    return blocks(document.element.body, document)


class EditorParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = ET.Element('body')
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        element = ET.SubElement(self.stack[-1], tag, dict(attrs))
        if tag not in {'br', 'img', 'hr', 'input', 'meta', 'link'}:
            self.stack.append(element)

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                self.stack = self.stack[:index]
                break

    def handle_data(self, data):
        parent = self.stack[-1]
        if len(parent):
            parent[-1].tail = (parent[-1].tail or '') + data
        else:
            parent.text = (parent.text or '') + data


def edit_document(path, html, revision):
    original = path.read_bytes()
    if hashlib.sha256(original).hexdigest() != revision:
        raise ValueError('Die Vorlage wurde inzwischen geändert. Bitte neu laden.')
    return create_document(html, original)


def create_document(html, original=None):
    parser = EditorParser()
    parser.feed(html)
    document = Document(BytesIO(original)) if original is not None else Document()
    for element in list(document.element.body):
        if element.tag != qn('w:sectPr'):
            document.element.body.remove(element)

    def inline(element, paragraph, bold=False, italic=False, underline=False):
        if element.tag in {'script', 'style', 'iframe', 'object'}:
            return
        style = element.get('style', '').replace(' ', '').lower()
        bold = bold or element.tag in {'b', 'strong'} or 'font-weight:bold' in style or 'font-weight:700' in style
        italic = italic or element.tag in {'i', 'em'} or 'font-style:italic' in style
        underline = underline or element.tag == 'u' or 'text-decoration:underline' in style
        def text(value):
            if value:
                run = paragraph.add_run(value)
                run.bold, run.italic, run.underline = bold, italic, underline
        text(element.text)
        for child in element:
            if child.tag == 'br':
                paragraph.add_run().add_break()
            else:
                inline(child, paragraph, bold, italic, underline)
            text(child.tail)

    def blocks(element, container):
        if element.text and element.text.strip():
            container.add_paragraph(element.text)
        for child in element:
            if child.tag in {'script', 'style', 'iframe', 'object', 'img'}:
                continue
            if child.tag == 'table':
                rows = child.findall('./tr') + child.findall('./tbody/tr') + child.findall('./thead/tr')
                def span(cell):
                    return max(1, min(50, int(cell.get('colspan', '1'))))
                columns = max((sum(span(cell) for cell in row if cell.tag in {'td', 'th'}) for row in rows), default=0)
                if columns:
                    table = container.add_table(rows=len(rows), cols=columns)
                    table.style = 'Table Grid'
                    for i, row in enumerate(rows):
                        j = 0
                        for cell in row:
                            if cell.tag not in {'td', 'th'}:
                                continue
                            target = table.cell(i, j)
                            width = span(cell)
                            if width > 1:
                                target = target.merge(table.cell(i, j + width - 1))
                            blocks(cell, target)
                            if len(target.paragraphs) > 1 and not target.paragraphs[0].text:
                                target._tc.remove(target.paragraphs[0]._p)
                            j += width
            elif child.tag in {'ul', 'ol'}:
                for item in child:
                    paragraph = container.add_paragraph(style='List Bullet' if child.tag == 'ul' else 'List Number')
                    inline(item, paragraph)
            elif child.tag in {'div', 'section', 'article'} and any(item.tag in {'p', 'div', 'table'} for item in child):
                blocks(child, container)
            else:
                style = {'h1': 'Heading 1', 'h2': 'Heading 2', 'h3': 'Heading 3'}.get(child.tag)
                paragraph = container.add_paragraph(style=style)
                inline(child, paragraph)
            if child.tail and child.tail.strip():
                container.add_paragraph(child.tail)
    try:
        blocks(parser.root, document)
    except (ValueError, KeyError) as exc:
        raise ValueError('Der Dokumentinhalt konnte nicht gespeichert werden.') from exc
    if not document.paragraphs and not document.tables:
        document.add_paragraph('')
    result = BytesIO()
    document.save(result)
    return result.getvalue()
