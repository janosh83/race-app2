"""Plain-text version of an HTML email, sent next to the HTML part.

Made for the email templates in app/templates/emails, not for arbitrary
HTML: paragraphs and headings become lines, a table row with two cells
becomes "label: value", and a link becomes "text (url)". Elements marked
data-plain-text="skip" are left out (the hidden preheader, and the raw link
under a button, which the text version already shows).
"""
import re
from html.parser import HTMLParser

_BLOCK_TAGS = {'p', 'div', 'table', 'li', 'ul', 'ol'}
_HEADING_TAGS = {'h1', 'h2', 'h3'}
_SKIP_CONTENT_TAGS = {'head', 'style', 'script', 'title'}
_VOID_TAGS = {'br', 'img', 'meta', 'link', 'hr', 'input'}


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.stack = []          # open tags
        self.skip_depth = None   # stack depth of the element being skipped
        self.cells_in_row = []   # td count per open <tr>, for nested tables
        self.links = []          # (href, index into parts where its text starts)

    # Skipping --------------------------------------------------------------

    def _skipping(self):
        return self.skip_depth is not None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in _VOID_TAGS:
            if tag == 'br' and not self._skipping():
                self.parts.append('\n')
            return
        self.stack.append(tag)
        if self._skipping():
            return
        if tag in _SKIP_CONTENT_TAGS or attrs.get('data-plain-text') == 'skip':
            self.skip_depth = len(self.stack)
            return

        if tag in _HEADING_TAGS:
            self.parts.append('\n\n')
        elif tag in _BLOCK_TAGS:
            self.parts.append('\n')
        if tag == 'tr':
            # One line per row; no blank line between the rows of a table.
            self.parts.append('\n')
            self.cells_in_row.append(0)
        elif tag == 'td' and self.cells_in_row:
            if self.cells_in_row[-1]:
                while self.parts and not self.parts[-1].strip():
                    self.parts.pop()
                if self.parts:
                    self.parts[-1] = self.parts[-1].rstrip()
                self.parts.append(': ')
            self.cells_in_row[-1] += 1
        elif tag == 'a':
            self.links.append((attrs.get('href') or '', len(self.parts)))

    def handle_endtag(self, tag):
        if tag in _VOID_TAGS or tag not in self.stack:
            return
        # Close up to the matching tag, tolerating unclosed inner tags.
        while self.stack:
            open_tag = self.stack.pop()
            depth = len(self.stack) + 1
            if self.skip_depth is not None:
                if depth == self.skip_depth:
                    self.skip_depth = None
                if open_tag == tag:
                    return
                continue
            self._close(open_tag)
            if open_tag == tag:
                return

    def _close(self, tag):
        if tag in _HEADING_TAGS:
            self.parts.append('\n\n')
        elif tag in _BLOCK_TAGS:
            self.parts.append('\n')
        if tag == 'tr' and self.cells_in_row:
            self.cells_in_row.pop()
        elif tag == 'a' and self.links:
            href, start = self.links.pop()
            text = ''.join(self.parts[start:]).strip()
            target = href[len('mailto:'):] if href.startswith('mailto:') else href
            if target and target != text:
                self.parts.append(f' ({target})' if text else target)

    def handle_data(self, data):
        if not self._skipping():
            # As in HTML, any whitespace run (line breaks too) is one space;
            # only tags make new lines.
            self.parts.append(re.sub(r'\s+', ' ', data))


def html_to_text(html):
    """Return a readable plain-text version of an email's HTML."""
    if not html:
        return ''
    parser = _TextExtractor()
    parser.feed(html)
    parser.close()

    text = ''.join(parser.parts)
    text = text.replace(' ', ' ').replace('‌', '')
    lines = []
    for line in text.split('\n'):
        lines.append(re.sub(r'[ \t\r\f\v]+', ' ', line).strip())
    text = '\n'.join(lines)
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip() + '\n'
