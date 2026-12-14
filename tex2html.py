#!/usr/bin/env python3
"""Build the web version of a day's notes: DAY/tex/notes.tex -> html/dayNN.html.

usage: python3 tex2html.py DAYDIR [DAYDIR ...]        (run from the notes directory)

The page carries the ink layer (web/ink.js, web/ink.css, copied into html/ by 'make html'): every example is
followed by a blank writing pad, then any 'before' Sage cells, and its
solution is collapsed until opened.

A day may have a DAYDIR/web.py that places Sage cells and adjusts figures:

    SAGE_PAGE = 'sage/day03.html'       # page whose cells are reused, in order
    EXAMPLES = {                        # example number, in order of appearance
        3: {'fig': 4,                   # move the 4th figure under the statement
            'before': [(3, 'caption')], # cells shown below the writing pad
            'after': [(4, '')]},        # cells shown below the solution
    }
    FIGS = {1: 'skip'}                  # figures (in order) to leave out
    REPLACE = [('old tex', 'new tex')]  # edits applied to the tex before converting

html/index.html, the landing page, is rebuilt on every run from the day pages
in html/: it lists each day with its date and its sections.

PreFigure diagrams are copied from DAYDIR/prefig/output; TikZ pictures are
compiled to SVG with pdflatex and pdftocairo.
"""
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'html')
STYLE = os.path.join(HERE, 'style.sty')
TEXTWIDTH_PT = 469.75          # amsart, 12pt, 1in margins

NAMES = {'defn': 'Definition', 'thm': 'Theorem', 'prop': 'Proposition', 'cor': 'Corollary',
         'lemma': 'Lemma', 'example': 'Example', 'ex': 'Exercise'}
MATH = re.compile(r'(\\\(.*?\\\)|\\\[.*?\\\]|\\begin\{align\*\}.*?\\end\{align\*\})', re.S)

PAGE = r'''<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>@@TITLE@@</title>
  <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.css">
  <link rel="stylesheet" href="ink.css">
@@SAGE@@  <script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.js"></script>
  <script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/contrib/auto-render.min.js"></script>
  <script defer src="ink.js"></script>
  <script>
    document.addEventListener('DOMContentLoaded', function () {
      renderMathInElement(document.body, {
        delimiters: [
          { left: '\\(', right: '\\)', display: false },
          { left: '\\[', right: '\\]', display: true },
          { left: '\\begin{align*}', right: '\\end{align*}', display: true }
        ],
        // The macros from style.sty and the day's preamble.
        macros: @@MACROS@@,
        ignoredClasses: ['sage', 'sagecell']
      });
    });
  </script>
</head>
<body>

<header>
  <h1>@@TITLE@@</h1>
  <p class="lede">@@LEDE@@</p>
</header>
<nav>
@@NAV@@
</nav>
@@BODY@@

</body>
</html>
'''

SAGE_HEAD = '''  <script src="https://sagecell.sagemath.org/static/embedded_sagecell.js"></script>
  <script>
    sagecell.makeSagecell({
      inputLocation: '.sage',
      evalButtonText: 'Evaluate',
      linked: true,
      hide: ['permalink']
    });
  </script>
'''


def braced(s, i):
    """s[i] is '{': return (content, index after the matching '}')."""
    depth, j = 0, i
    while True:
        if s[j] == '{' and s[j - 1] != '\\':
            depth += 1
        elif s[j] == '}' and s[j - 1] != '\\':
            depth -= 1
            if depth == 0:
                return s[i + 1:j], j + 1
        j += 1


def command(s, name, fn):
    """Replace every \\name{...} by fn(contents), innermost first."""
    out, i, key = '', 0, '\\' + name + '{'
    while True:
        k = s.find(key, i)
        if k < 0:
            return out + s[i:]
        inner, j = braced(s, k + len(key) - 1)
        out += s[i:k] + fn(command(inner, name, fn))
        i = j


def outside_math(s, fn):
    parts = MATH.split(s)
    return ''.join(p if n % 2 else fn(p) for n, p in enumerate(parts))


def newcommands(tex):
    """\\newcommand definitions as a KaTeX macro table."""
    macros = {}
    for line in tex.splitlines():
        line = line.strip()
        m = re.match(r'\\newcommand\*?\{?(\\[A-Za-z]+)\}?(?:\[\d\])?(\{.*)$', line)
        if not m:
            continue
        body, _ = braced(m.group(2), 0)
        if 'reflectbox' in body:
            continue
        macros[m.group(1)] = body
    return macros


class Day:
    def __init__(self, daydir):
        self.dir = os.path.abspath(daydir)
        self.num = os.path.basename(self.dir.rstrip('/'))[:2]
        self.name = 'day' + self.num
        tex = open(os.path.join(self.dir, 'tex', 'notes.tex')).read()
        tex = re.sub(r'(?<!\\)%.*', '', tex)
        self.preamble, rest = tex.split(r'\begin{document}', 1)
        self.body = rest.split(r'\end{document}')[0]
        self.cfg = {}
        cfgpath = os.path.join(self.dir, 'web.py')
        if os.path.exists(cfgpath):
            exec(open(cfgpath).read(), self.cfg)
        for old, new in self.cfg.get('REPLACE', []):
            assert old in self.body, 'REPLACE text not found: ' + old
            self.body = self.body.replace(old, new)
        self.cells = []
        if self.cfg.get('SAGE_PAGE'):
            src = open(os.path.join(self.dir, self.cfg['SAGE_PAGE'])).read()
            self.cells = re.findall(r'<div class="sage"><script type="text/x-sage">\n.*?</script></div>', src, re.S)
        self.macros = newcommands(open(STYLE).read())
        self.macros.update(newcommands(self.preamble))
        self.labels = {}
        self.figs = []
        self.warnings = []

    # ---------- figures ----------

    def tikz_preamble(self):
        keep = [l for l in self.preamble.splitlines()
                if re.match(r'\s*\\(usetikzlibrary|pgfplotsset|newcommand|usepackage\{array\})', l)]
        style = [l for l in open(STYLE).read().splitlines() if l.startswith(r'\newcommand')]
        return '\n'.join([
            r'\documentclass[border=2pt]{standalone}',
            r'\usepackage{amsmath,amssymb,graphicx}',
            r'\usepackage{tikz}', r'\usepackage{pgfplots}', r'\pgfplotsset{compat=1.18}',
            r'\setlength{\textwidth}{6.5in}'] + style + keep)

    def tikz(self, src):
        """Compile one tikzpicture to SVG; return (file name, width as a fraction of the text width)."""
        doc = self.tikz_preamble() + '\n\\begin{document}\n' + src + '\n\\end{document}\n'
        name = 'tikz-' + hashlib.sha1(doc.encode()).hexdigest()[:10] + '.svg'
        dest = os.path.join(OUT, 'fig', self.name, name)
        if not os.path.exists(dest):
            with tempfile.TemporaryDirectory() as tmp:
                open(os.path.join(tmp, 'f.tex'), 'w').write(doc)
                r = subprocess.run(['pdflatex', '-interaction=nonstopmode', '-halt-on-error', 'f.tex'],
                                   cwd=tmp, capture_output=True, text=True)
                if r.returncode:
                    self.warnings.append('TikZ picture failed to compile: ' + r.stdout[-400:])
                    return None, 0
                subprocess.run(['pdftocairo', '-svg', 'f.pdf', 'f.svg'], cwd=tmp, check=True)
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                shutil.copy(os.path.join(tmp, 'f.svg'), dest)
        m = re.search(r'<svg[^>]*\bwidth="([\d.]+)(pt)?"', open(dest).read(2000))
        return name, min(1.0, float(m.group(1)) / TEXTWIDTH_PT) if m else 0.5

    def graphic(self, opts, name):
        src = os.path.join(self.dir, 'prefig', 'output', name + '.svg')
        if not os.path.exists(src):
            self.warnings.append('missing figure ' + name + '.svg')
            return None, 0
        dest = os.path.join(OUT, 'fig', self.name)
        os.makedirs(dest, exist_ok=True)
        shutil.copy(src, dest)
        m = re.search(r'width=([\d.]*)\\textwidth', opts or '')
        return name + '.svg', float(m.group(1) or 1) if m else 0.5

    def figure(self, src, index):
        """Parse one figure environment into a list of units: (images, caption, number)."""
        fig = {'index': index, 'units': [], 'skip': self.cfg.get('FIGS', {}).get(index) == 'skip'}
        item = re.compile(r'\\includegraphics(?:\[([^\]]*)\])?\{([^}]*)\}'
                          r'|(\\begin\{tikzpicture\}.*?\\end\{tikzpicture\})', re.S)

        def unit(text, scale):
            images, cap, labels = [], None, re.findall(r'\\label\{([^}]*)\}', text)
            k = text.find(r'\caption{')
            if k >= 0 and not fig['skip']:
                cap, _ = braced(text, k + len(r'\caption'))
                self.nfig += 1
                for l in labels:
                    self.labels[l] = str(self.nfig)
            if not fig['skip']:
                for m in item.finditer(text[:k] if k >= 0 else text):
                    name, w = self.graphic(m.group(1), m.group(2)) if m.group(2) else self.tikz(m.group(3))
                    if name:
                        images.append((name, w * scale))
            return {'images': images, 'cap': cap, 'num': self.nfig if cap is not None else None}

        mini = re.compile(r'\\begin\{minipage\}\{([\d.]*)\\textwidth\}(.*?)\\end\{minipage\}', re.S)
        minis = list(mini.finditer(src))
        if minis:
            for m in minis:
                fig['units'].append(unit(m.group(2), float(m.group(1) or 1)))
            tail = mini.sub('', src)
            if r'\caption{' in tail:
                fig['units'].append(unit(tail, 1))
        else:
            fig['units'].append(unit(src, 1))
        return fig

    def figure_html(self, fig):
        if fig['skip']:
            return ''
        row, caps = [], []
        for u in fig['units']:
            cap = ''
            if u['cap'] is not None:
                cap = '<p class="figcap"><b>Figure %d.</b> %s</p>' % (u['num'], self.inline(u['cap']))
            alt = html.escape(re.sub(r'\\[()]|[{}$]', '', re.sub(r'\s+', ' ', u['cap'] or 'Figure')).strip(), quote=True)
            imgs = ['<img src="fig/%s/%s" alt="%s" style="width: %.0f%%">' % (self.name, n, alt, 100 * w)
                    for n, w in u['images']]
            if len(fig['units']) > 1 and u['images']:
                # side by side, each with its own caption
                w = u['images'][0][1]
                imgs = [re.sub(r'style="[^"]*"', 'style="width: 100%"', i) for i in imgs]
                row.append('<div class="fig-unit" style="flex-basis: %.0f%%">%s%s</div>' % (100 * w, ''.join(imgs), cap))
            else:
                row.extend(imgs)
                caps.append(cap)
        return '<div class="fig" id="fig-%d">\n  <div class="fig-row">%s</div>\n%s</div>' % (
            fig['index'], '\n    '.join(row), ''.join('  %s\n' % c for c in caps if c))

    # ---------- text ----------

    def table(self, s):
        key = r'\begin{tabular}'
        while key in s:
            k = s.find(key)
            spec, j = braced(s, k + len(key))
            end = s.find(r'\end{tabular}', j)
            inner = s[j:end]
            ruled = '|' in spec or r'\hline' in inner
            head = bool(re.match(r'(\s|\\hline)*[^\\]*(?:\\(?!\\)[^\\]*)*\\\\\s*\\hline', inner))
            rows = [r.strip() for r in re.split(r'\\\\', inner.replace(r'\hline', ''))]
            out = '<table%s>' % ('' if ruled else ' class="plain"')
            for n, r in enumerate([r for r in rows if r]):
                tag = 'th' if head and n == 0 else 'td'
                out += '<tr>'
                for c in r.split('&amp;'):
                    c, span = c.strip(), ''
                    if c.startswith(r'\multicolumn'):
                        cnt, a = braced(c, len(r'\multicolumn'))
                        _, b = braced(c, a)
                        c, _ = braced(c, b)
                        span = ' colspan="%s" class="span"' % cnt
                    out += '<%s%s>%s</%s>' % (tag, span, c, tag)
                out += '</tr>'
            s = s[:k] + '\n\n' + out + '</table>\n\n' + s[end + len(r'\end{tabular}'):]
        return s

    def lists(self, s):
        pat = re.compile(r'\\begin\{(itemize|enumerate)\}(\[[^\]]*\])?((?:(?!\\begin\{(?:itemize|enumerate)\}).)*?)\\end\{\1\}', re.S)

        def one(m):
            kind, opt, inner = m.group(1), m.group(2) or '', m.group(3)
            items = [i.strip() for i in re.split(r'\\item\b', inner)[1:]]
            tag = 'ul' if kind == 'itemize' else 'ol'
            attr = ''
            for ch in 'aAiI':
                if ch in opt:
                    attr = ' type="%s"' % ch
                    break
            return '\n\n<%s%s>%s</%s>\n\n' % (tag, attr, ''.join('<li>%s</li>' % re.sub(r'\n\s*\n', ' ', i) for i in items), tag)
        while pat.search(s):
            s = pat.sub(one, s)
        return s

    def inline(self, s):
        s = html.escape(s, quote=False)
        s = re.sub(r'\\(begin|end)\{center\}', '', s)
        s = re.sub(r'\\renewcommand\{\\arraystretch\}\{[^}]*\}|\\newcolumntype.*', '', s)
        s = re.sub(r'\\(newpage|noindent|medskip|smallskip|bigskip|centering|hfill|qedhere|small|par)(?![A-Za-z])', '', s)
        s = self.table(s)
        for name, tag in (('textit', 'em'), ('emph', 'em'), ('textbf', 'b')):
            s = command(s, name, lambda x, tag=tag: '<%s>%s</%s>' % (tag, x, tag))
        s = re.sub(r'\\label\{[^}]*\}', '', s)

        def ref(m):
            if m.group(1) not in self.labels and self.final:
                self.warnings.append('unresolved reference ' + m.group(1))
            return self.labels.get(m.group(1), '??')
        s = re.sub(r'\\ref\{([^}]*)\}', ref, s)

        def text(t):
            t = t.replace('``', '\u201c').replace("''", '\u201d').replace('~', '&nbsp;')
            t = re.sub(r'(?<!-)--(?!-)', '\u2013', t).replace('---', '\u2014')
            t = re.sub(r'\\(?:l?dots)(?![A-Za-z])', '\u2026', t)
            t = re.sub(r'\\q?quad(?![A-Za-z])', '\u2003', t)
            return t.replace('\\%', '%').replace('\\ ', ' ').replace('\\,', '\u2009').replace('\\$', '$')
        s = outside_math(s, text)
        return self.lists(s)

    def paras(self, s):
        """Blank-line separated blocks become paragraphs; lists, tables and figures stand alone."""
        out = []
        for block in re.split(r'\n\s*\n', self.inline(s).strip()):
            block = block.strip()
            if not block:
                continue
            m = re.fullmatch(r'@@FIG(\d+)@@', block)
            if m:
                out.append(self.figure_html(self.figs[int(m.group(1))]))
            elif re.match(r'<(ul|ol|table)', block):
                out.append(block)
            else:
                out.append('<p>%s</p>' % block)
        return '\n'.join('  ' + o for o in out if o)

    @staticmethod
    def lead(p, label):
        """Put a run-in label at the start of the first paragraph."""
        return p.replace('<p>', '<p>' + label + ' ', 1) if p.lstrip().startswith('<p>') else '  <p>' + label + '</p>\n' + p

    def cell(self, cid, n, cap):
        capline = '  <p class="cap">%s</p>\n' % cap if cap else ''
        return '<div class="cell" id="%s">\n%s%s\n</div>' % (cid, capline, self.cells[n - 1])

    # ---------- the document ----------

    def walk(self, final):
        self.final = final
        self.nfig = 0
        body = self.body
        body = re.sub(r'\\maketitle', '', body)

        # Figures become markers so they can sit anywhere, including inside a solution.
        self.figs = []

        def stash(m):
            self.figs.append(self.figure(m.group(1), len(self.figs) + 1))
            return '\n\n@@FIG%d@@\n\n' % (len(self.figs) - 1)
        body = re.sub(r'\\begin\{figure\}(?:\[[^\]]*\])?(.*?)\\end\{figure\}', stash, body, flags=re.S)
        moved = {p['fig']: n for n, p in self.cfg.get('EXAMPLES', {}).items() if 'fig' in p}
        for f in self.figs:
            if f['index'] in moved:
                body = body.replace('@@FIG%d@@' % (f['index'] - 1), '')

        token = re.compile(
            r'\\setcounter\{(?P<ctr>[a-z]+)\}\{(?P<val>\d+)\}'
            r'|\\(?P<head>section|subsection|subsubsection)(?P<star>\*?)\{'
            r'|\\begin\{(?P<env>defn|thm|prop|cor|lemma|rmk|example|ex|proof)\}(?:\[(?P<opt>[^\]]*)\])?(?P<body>.*?)\\end\{(?P=env)\}',
            re.S)

        out, nav = [], []
        ctr = {'section': 0, 'subsection': 0, 'thm': 0}
        n = {'ex': 0, 'rmk': 0, 'para': 0, 'pf': 0}
        pending = [None]

        def flush():
            if pending[0]:
                out.append(pending[0]['after'])
                pending[0] = None

        def loose(text):
            text = text.strip()
            if not text:
                return
            flush()
            for piece in re.split(r'(@@FIG\d+@@)', text):
                piece = piece.strip()
                if not piece:
                    continue
                m = re.fullmatch(r'@@FIG(\d+)@@', piece)
                if m:
                    out.append(self.figure_html(self.figs[int(m.group(1))]))
                else:
                    n['para'] += 1
                    out.append('<div class="para" id="p%d">\n%s\n</div>' % (n['para'], self.paras(piece)))

        pos = 0
        while True:
            m = token.search(body, pos)
            if not m:
                loose(body[pos:])
                break
            loose(body[pos:m.start()])
            pos = m.end()

            if m.group('ctr'):
                if m.group('ctr') in ctr:
                    ctr[m.group('ctr')] = int(m.group('val'))
                continue

            if m.group('head'):
                title, pos = braced(body, m.end() - 1)
                head, star = m.group('head'), m.group('star')
                flush()
                if head == 'section':
                    ctr['section'] += 1
                    ctr['subsection'] = ctr['thm'] = 0
                    continue                       # the chapter title is not shown
                if head == 'subsection' and not star:
                    ctr['subsection'] += 1
                    ctr['thm'] = 0
                    text = '%d.%d %s' % (ctr['section'], ctr['subsection'], self.inline(title))
                else:
                    text = self.inline(title)
                slug = 'h%d' % (len(nav) + 1)
                tag = 'h2' if head == 'subsection' else 'h3'
                rule = '\n<!-- ============================================================ -->\n' if tag == 'h2' else ''
                out.append('%s<%s id="%s">%s</%s>' % (rule, tag, slug, text, tag))
                nav.append((slug, text, tag))
                continue

            env, opt, inner = m.group('env'), m.group('opt'), m.group('body')
            if env == 'proof':
                ex, pending[0] = pending[0], None
                if ex:
                    pid = ex['id'] + '-sol'
                else:
                    n['pf'] += 1
                    pid = 'pf%d' % n['pf']
                out.append('<details class="sol" id="%s">\n  <summary>%s</summary>\n%s\n</details>' % (
                    pid, self.inline(opt or 'Proof'), self.paras(inner)))
                if ex:
                    out.append(ex['after'])
                continue
            flush()
            if env == 'rmk':
                n['rmk'] += 1
                label = 'Remark (%s).' % self.inline(opt) if opt else 'Remark.'
                out.append('<div class="remark" id="r%d">\n%s\n</div>' % (
                    n['rmk'], self.lead(self.paras(inner), '<span class="label">%s</span>' % label)))
                continue

            ctr['thm'] += 1
            num = '%d.%d.%d' % (ctr['section'], ctr['subsection'], ctr['thm'])
            for l in re.findall(r'\\label\{([^}]*)\}', m.group(0).split('@@FIG')[0]):
                self.labels[l] = num
            eid = '%s-%s' % ('ex' if env == 'example' else 'st', num.replace('.', '-'))
            name = '%s %s' % (NAMES[env], num)
            title = '<span class="title">(%s)</span>' % self.inline(opt) if opt else ''
            if env == 'example':
                n['ex'] += 1
                plan = self.cfg.get('EXAMPLES', {}).get(n['ex'], {})
                out.append('<div class="statement" id="%s">\n%s\n</div>' % (
                    eid, self.lead(self.paras(inner), '<span class="label">%s</span>%s' % (name, title))))
                if 'fig' in plan:
                    out.append(self.figure_html(self.figs[plan['fig'] - 1]))
                out.append('<div class="pad" id="%s-pad"></div>' % eid)
                before = plan.get('before', [])
                for k, (c, cap) in enumerate(before, 1):
                    out.append(self.cell('%s-c%d' % (eid, k), c, cap))
                after = [self.cell('%s-c%d' % (eid, k), c, cap)
                         for k, (c, cap) in enumerate(plan.get('after', []), len(before) + 1)]
                pending[0] = {'id': eid, 'after': '\n'.join(after)}
            else:
                out.append('<div class="box" id="%s">\n%s\n</div>' % (
                    eid, self.lead(self.paras(inner), '<span class="name">%s</span>%s' % (name, title))))
        flush()
        return out, nav

    def build(self):
        self.walk(False)              # first pass: collect the labels
        self.warnings = []
        out, nav = self.walk(True)
        body = '\n'.join(o for o in out if o)

        m = re.search(r'\\date\{([^}]*)\}', self.preamble)
        date = m.group(1).strip() if m else ''
        title = 'Math 2443 Notes, Day ' + self.num
        lede = date + '.' if date else ''
        if self.cells:
            lede += (' Every Sage cell can be edited: press Evaluate (or Shift+Enter) to run it,'
                     ' and reload the page to restore the original code.')
        used = {k: v for k, v in self.macros.items() if re.search(re.escape(k) + r'(?![A-Za-z])', body)}
        page = PAGE.replace('@@TITLE@@', title).replace('@@LEDE@@', lede.strip())
        page = page.replace('@@SAGE@@', SAGE_HEAD if self.cells else '')
        page = page.replace('@@MACROS@@', json.dumps(used, indent=10, sort_keys=True).replace('\n}', '\n        }'))
        page = page.replace('@@NAV@@', '  <a href="index.html" class="up">All days</a>\n' + '\n'.join(
            '  <a href="#%s"%s>%s</a>' % (s, ' class="sub"' if tag == 'h3' else '', t) for s, t, tag in nav))
        page = page.replace('@@BODY@@', body)
        os.makedirs(OUT, exist_ok=True)
        open(os.path.join(OUT, self.name + '.html'), 'w').write(page)

        used_cells = page.count('text/x-sage')
        if used_cells != len(self.cells):
            self.warnings.append('%d of %d Sage cells placed' % (used_cells, len(self.cells)))
        print('%s: %d examples, %d figures, %d Sage cells' % (
            self.name, body.count('class="statement"'), body.count('class="fig"'), used_cells))
        for w in dict.fromkeys(self.warnings):
            print('   warning: ' + w)


INDEX = r'''<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Math 2443 Notes</title>
  <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.css">
  <link rel="stylesheet" href="ink.css">
  <script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.js"></script>
  <script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/contrib/auto-render.min.js"></script>
  <script>
    document.addEventListener('DOMContentLoaded', function () {
      renderMathInElement(document.body, {
        delimiters: [{ left: '\\(', right: '\\)', display: false }]
      });
    });
  </script>
</head>
<body>

<header>
  <h1>Math 2443 Notes</h1>
  <p class="lede">Lecture notes for Math 2443 at Louisiana Tech University, one page for each day of class.</p>
</header>
<ol class="days">
@@DAYS@@
</ol>

</body>
</html>
'''


def build_index():
    """Write html/index.html from the day pages that are in html/."""
    days = []
    for f in sorted(os.listdir(OUT)):
        m = re.fullmatch(r'day(\d+)\.html', f)
        if not m:
            continue
        src = open(os.path.join(OUT, f)).read()
        date = re.search(r'<p class="lede">([A-Z][a-z]+ \d+, \d{4})\.', src)
        nav = re.search(r'<nav>\n(.*?)</nav>', src, re.S).group(1)
        sections = re.findall(r'<a href="#[^"]*">(.*?)</a>', nav)
        days.append('  <li>\n    <a class="day" href="%s">Day %s</a>%s\n%s  </li>' % (
            f, m.group(1),
            '\n    <span class="date">%s</span>' % date.group(1) if date else '',
            ''.join('    <span class="topic">%s</span>\n' % t for t in sections)))
    open(os.path.join(OUT, 'index.html'), 'w').write(INDEX.replace('@@DAYS@@', '\n'.join(days)))
    print('index: %d days' % len(days))


if __name__ == '__main__':
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    for d in sys.argv[1:]:
        Day(d).build()
    build_index()
