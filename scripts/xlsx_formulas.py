"""Read a pricing workbook (.xlsx) and evaluate its own formulas, without Excel.

Used by scripts/spreadsheet_cases.py to work out what the spreadsheet says each test quote
should cost. Supports what the GRT pricing model uses: + - * / ^, comparisons, {array}
constants, cross-sheet references, ranges, and IF, IFERROR, CHOOSE, MATCH, MIN, MAX, SUM,
ROUND, COUNTIF, OR, AND. Cells with text formulas (TEXT, &) keep their saved value.
"""
import math
import re
import zipfile
from xml.etree import ElementTree as ET

NS = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main',
      'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'}


def read_workbook(path):
    """{sheet name: {cell ref: {'v': saved value, 'f': formula or None}}}"""
    z = zipfile.ZipFile(path)
    shared = []
    if 'xl/sharedStrings.xml' in z.namelist():
        for si in ET.fromstring(z.read('xl/sharedStrings.xml')).findall('m:si', NS):
            shared.append(''.join(t.text or '' for t in si.iter('{%s}t' % NS['m'])))
    book = ET.fromstring(z.read('xl/workbook.xml'))
    rels = {r.get('Id'): r.get('Target') for r in ET.fromstring(z.read('xl/_rels/workbook.xml.rels'))}
    sheets = {}
    for s in book.find('m:sheets', NS):
        target = rels[s.get('{%s}id' % NS['r'])].lstrip('/')
        if not target.startswith('xl/'):
            target = 'xl/' + target
        cells = {}
        for c in ET.fromstring(z.read(target)).iter('{%s}c' % NS['m']):
            v, f, t = c.find('m:v', NS), c.find('m:f', NS), c.get('t')
            val = None
            if v is not None:
                val = v.text
                if t == 's':
                    val = shared[int(val)]
                elif t in (None, 'n'):
                    try:
                        val = float(val)
                    except (TypeError, ValueError):
                        pass
                elif t == 'b':
                    val = val == '1'
            cells[c.get('r')] = {'v': val, 'f': f.text if f is not None else None}
        sheets[s.get('name')] = cells
    return sheets


TOKEN = re.compile(r'\s*(?:(?P<num>\d+\.?\d*(?:[eE][-+]?\d+)?)|(?P<str>"[^"]*")'
                   r'|(?P<ref>(?:[A-Za-z_]+!)?\$?[A-Z]{1,3}\$?\d+(?::\$?[A-Z]{1,3}\$?\d+)?)'
                   r'|(?P<fn>[A-Z_.]+(?=\())|(?P<op><>|<=|>=|[-+*/^&=<>(),{};:])|(?P<name>[A-Za-z_]+))')


def tokenize(formula):
    out, i = [], 0
    while i < len(formula):
        m = TOKEN.match(formula, i)
        if not m or m.end() == i:
            raise ValueError('cannot read formula at %r' % formula[i:i + 20])
        i = m.end()
        out.append((m.lastgroup, m.group(m.lastgroup)))
    return out


def col_number(c):
    n = 0
    for ch in c:
        n = n * 26 + ord(ch) - 64
    return n


def col_name(n):
    s = ''
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


class Workbook:
    def __init__(self, path):
        self.cells = read_workbook(path)
        self.inputs = {}
        self.cache = {}

    def set(self, sheet, ref, value):
        self.inputs[(sheet, ref)] = value
        self.cache.clear()

    def reset(self):
        self.inputs.clear()
        self.cache.clear()

    def get(self, sheet, ref):
        key = (sheet, ref)
        if key in self.inputs:
            return self.inputs[key]
        if key not in self.cache:
            c = self.cells[sheet].get(ref)
            f = c and c['f']
            if f and not f.startswith('_xlfn') and '&' not in f and 'TEXT(' not in f:
                self.cache[key] = _Parser(self, sheet, tokenize(f)).run()
            else:
                self.cache[key] = c['v'] if c else None
        return self.cache[key]


class _Parser:
    def __init__(self, book, sheet, tokens):
        self.book, self.sheet, self.t, self.p = book, sheet, tokens, 0

    def run(self):
        v = self.expr()
        if self.p != len(self.t):
            raise ValueError('unexpected text in formula')
        return v

    def peek(self):
        return self.t[self.p] if self.p < len(self.t) else (None, None)

    def take(self, want=None):
        tok = self.t[self.p]
        if want is not None and tok[1] != want:
            raise ValueError('expected %s, got %s' % (want, tok))
        self.p += 1
        return tok

    def expr(self):
        a = self.add()
        while self.peek()[1] in ('=', '<>', '<', '>', '<=', '>='):
            op = self.take()[1]
            b = self.add()
            a = {'=': lambda: _eq(a, b), '<>': lambda: not _eq(a, b), '<': lambda: a < b,
                 '>': lambda: a > b, '<=': lambda: a <= b, '>=': lambda: a >= b}[op]()
        return a

    def add(self):
        a = self.mul()
        while self.peek()[1] in ('+', '-'):
            op = self.take()[1]
            b = self.mul()
            a = _num(a) + _num(b) if op == '+' else _num(a) - _num(b)
        return a

    def mul(self):
        a = self.power()
        while self.peek()[1] in ('*', '/'):
            op = self.take()[1]
            b = self.power()
            if op == '*':
                a = _num(a) * _num(b)
            else:
                if _num(b) == 0:
                    raise ZeroDivisionError
                a = _num(a) / _num(b)
        return a

    def power(self):
        a = self.unary()
        while self.peek()[1] == '^':
            self.take()
            a = _num(a) ** _num(self.unary())
        return a

    def unary(self):
        if self.peek()[1] == '-':
            self.take()
            return -_num(self.unary())
        if self.peek()[1] == '+':
            self.take()
            return _num(self.unary())
        return self.atom()

    def atom(self):
        kind, v = self.peek()
        if kind == 'num':
            self.take()
            return float(v)
        if kind == 'str':
            self.take()
            return v[1:-1]
        if v == '(':
            self.take()
            x = self.expr()
            self.take(')')
            return x
        if v == '{':
            self.take()
            arr = [self.expr()]
            while self.peek()[1] in (',', ';'):
                self.take()
                arr.append(self.expr())
            self.take('}')
            return arr
        if kind == 'ref':
            self.take()
            v = v.replace('$', '')
            sheet = self.sheet
            if '!' in v:
                sheet, v = v.split('!')
            if ':' in v:
                a, b = (re.match(r'([A-Z]+)(\d+)', x) for x in v.split(':'))
                return [self.book.get(sheet, col_name(c) + str(r))
                        for r in range(int(a.group(2)), int(b.group(2)) + 1)
                        for c in range(col_number(a.group(1)), col_number(b.group(1)) + 1)]
            return self.book.get(sheet, v)
        if kind == 'name' and v in ('TRUE', 'FALSE'):
            self.take()
            return v == 'TRUE'
        if kind == 'fn':
            self.take()
            self.take('(')
            spans, depth, start = [], 0, self.p
            while True:  # split the arguments; each is evaluated only when the function asks
                tv = self.t[self.p][1]
                if tv in ('(', '{'):
                    depth += 1
                elif tv in (')', '}'):
                    if depth == 0:
                        spans.append((start, self.p))
                        break
                    depth -= 1
                elif tv == ',' and depth == 0:
                    spans.append((start, self.p))
                    start = self.p + 1
                self.p += 1
            self.take(')')
            tokens = self.t
            arg = lambda i: _Parser(self.book, self.sheet, tokens[spans[i][0]:spans[i][1]]).run()
            n = 0 if spans[0][0] == spans[0][1] else len(spans)
            if v not in FUNCTIONS:
                raise ValueError('formula function %s is not supported' % v)
            return FUNCTIONS[v](arg, n)
        raise ValueError('cannot read %s %s' % (kind, v))


def _eq(a, b):
    if isinstance(a, str) and isinstance(b, str):
        return a.lower() == b.lower()
    return a == b


def _num(x):
    if x is None or x == '':
        return 0.0
    if isinstance(x, bool):
        return float(x)
    if isinstance(x, str):
        raise ValueError('not a number: ' + x)
    return x


def _round(x, digits):  # Excel ROUND: half away from zero
    m = 10 ** digits
    s = -1 if x < 0 else 1
    return s * math.floor(abs(x) * m + 0.5 + 1e-9) / m


def _flat(xs):
    for x in xs:
        if isinstance(x, list):
            yield from _flat(x)
        else:
            yield x


def _iferror(arg):
    try:
        return arg(0)
    except (ZeroDivisionError, ValueError, StopIteration):
        return arg(1)


FUNCTIONS = {
    'IF': lambda a, n: a(1) if a(0) else (a(2) if n > 2 else False),
    'IFERROR': lambda a, n: _iferror(a),
    'CHOOSE': lambda a, n: a(int(_num(a(0)))),
    'MATCH': lambda a, n: next(i + 1 for i, x in enumerate(a(1)) if _eq(x, a(0))),
    'MIN': lambda a, n: min(_num(x) for i in range(n) for x in _flat([a(i)])),
    'MAX': lambda a, n: max(_num(x) for i in range(n) for x in _flat([a(i)])),
    'SUM': lambda a, n: sum(_num(x) for i in range(n) for x in _flat([a(i)]) if not isinstance(x, str)),
    'ROUND': lambda a, n: _round(_num(a(0)), int(_num(a(1)))),
    'COUNTIF': lambda a, n: sum(1 for x in a(0) if _eq(x, a(1))),
    'OR': lambda a, n: any(a(i) for i in range(n)),
    'AND': lambda a, n: all(a(i) for i in range(n)),
}


def check_saved_values(book, sheet):
    """Recompute every numeric formula cell and compare with the value Excel saved."""
    bad, n = [], 0
    for ref, c in book.cells[sheet].items():
        if c['f'] and isinstance(c['v'], float):
            n += 1
            v = book.get(sheet, ref)
            if abs(v - c['v']) > 1e-6 * max(1, abs(c['v'])):
                bad.append((ref, v, c['v']))
    return n, bad
