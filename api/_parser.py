"""Free, code-based readers for AMC brokerage structure PDFs (no AI).
Each AMC has a brand pattern and the positions of the 1st-year and 2nd-year
base (excl. GST) trail columns among the numbers that follow the scheme name.
If an AMC changes its layout, adjust its entry in CFG."""
import io, re, html as _html
import pdfplumber

# AMC code: (brand regex, y1 index, y2 index, scale)  -- scale 0.01 converts bps to %
CFG = {
 'SBI': (r'^SBI ', 0, 1, 1), 'HDFC': (r'^HDFC ', 0, 0, 1), 'ICICI': (r'^ICICI ', 0, 1, 1), 'KOTAK': (r'^Kotak ', 0, 1, 1),
 'ABSL': (r'^ADITYA BIRLA', 1, 2, 1), 'AXIS': (r'^Axis ', 0, 1, 1), 'DSP': (r'^DSP ', 0, 0, 1), 'TATA': (r'^Tata ', 0, 0, 1),
 'UTI': (r'^UTI ', 0, 3, 1), 'HSBC': (r'^HSBC ', 0, 1, 1), 'FRANKLIN': (r'(FRANKLIN|TEMPLETON)', 0, 3, 1), 'MIRAE': (r'^Mirae ', 1, 2, 1),
 'EDEL': (r'^Edelweiss ', 0, 3, 1), 'INVESCO': (r'^Invesco ', 0, 0, 1), 'CANARA': (r'^Canara ', 1, 1, 1), 'SUNDARAM': (r'^Sundaram ', 0, 0, 1),
 'MAHINDRA': (r'^Mahindra ', 0, 0, 1), 'BBNP': (r'^Baroda ', 1, 1, 1), 'PGIM': (r'^PGIM ', 1, 1, 1), 'UNION': (r'^Union ', 0, 0, 1),
 'BOI': (r'^Bank of India', 0, 0, 1), 'JM': (r'^JM ', 0, 0, 1), 'WHITEOAK': (r'W+HITE ?OAK', 0, 1, 1), '360ONE': (r'^360 ONE', 0, 0, 1),
 'ITI': (r'^ITI ', 0, 3, 1), 'BANDHAN': (r'^Bandhan ', 0, 1, 1), 'MOTILAL': (r'^Motilal ', 0, 1, 0.01), 'NIPPON': (r'^NIPPON ', 0, 1, 1),
 'ABAKKUS': (r'^Abakkus ', 1, 1, 1), 'QUANT': (r'^quant ', None, None, 1), 'PPFAS': (r'^Parag Parikh', 0, 0, 1),
 'HELIOS': (r'^Helios ', 0, 0, 1),
}
# 3rd-year and 4th-year trail column per AMC (negative = count from the end of the row). Checked against each AMC's header, Dec 2026.
Y34 = {'SBI': (1, 1), 'HDFC': (0, 1), 'ICICI': (1, 1), 'KOTAK': (2, 3), 'ABSL': (3, 4), 'AXIS': (2, 3), 'DSP': (0, 3), 'TATA': (0, 0),
       'UTI': (3, 3), 'HSBC': (2, 3), 'FRANKLIN': (3, 3), 'MIRAE': (3, 4), 'EDEL': (3, 3), 'INVESCO': (0, 1), 'CANARA': (1, 1),
       'SUNDARAM': (0, 0), 'MAHINDRA': (0, 3), 'BBNP': (1, 4), 'PGIM': (1, -1), 'UNION': (0, 3), 'BOI': (0, 1), 'JM': (0, 0),
       'WHITEOAK': (2, 3), '360ONE': (0, 0), 'ITI': (3, 3), 'BANDHAN': (2, 3), 'MOTILAL': (2, 3), 'NIPPON': (1, 2),
       'ABAKKUS': (1, 4), 'PPFAS': (0, 0), 'HELIOS': (0, 0)}
SKIP = re.compile(r'structure|limited|asset management|mutual fund\b', re.I)


def tonum(c):
    c = c.replace(' ', '').replace('%', '')
    if re.fullmatch(r'\d*\.?\d+', c):
        return float(c)
    return None


def clean(n):
    n = re.sub(r'^\d+\)\s*', '', n); n = re.sub(r'\s*\([A-Z]{2,8}\)', '', n); n = re.sub(r'[#*$^@]+', '', n)
    return re.sub(r'\s+', ' ', n).strip()


def open_pdf(data, passwords):
    last = None
    for pw in [None] + [p for p in passwords if p]:
        try:
            pdf = pdfplumber.open(io.BytesIO(data), password=pw) if pw else pdfplumber.open(io.BytesIO(data))
            pdf.pages[0].extract_text()
            return pdf
        except Exception as e:  # wrong password or damaged file
            last = e
    raise ValueError('locked' if 'password' in str(last).lower() or 'PDFPassword' in type(last).__name__ else 'unreadable')


def table_rows(pdf):
    out = []
    for p in pdf.pages:
        for t in p.extract_tables():
            for r in t:
                out.append([(c or '').replace('\n', ' ').strip() for c in r])
    return out


def text_rows(text):
    return [re.split(r'\s{2,}', l.strip()) for l in text.split('\n')]


GLUE = re.compile(r'^(.*?[A-Za-z)\]])\s+((?:\d+\s+)?(?:(?:\d*\.\d+|\d+%)%?\s*)+)$')


def unglue(r):
    out = []
    for c in r:
        m = GLUE.match(c) if c else None
        if m and len(m.group(1)) > 6:
            out.append(m.group(1)); out.extend(m.group(2).split())
        else:
            out.append(c)
    return out


def parse_rows(rows, amc):
    brand, i1, i2, sc = CFG[amc]
    res = {}
    for r in rows:
        r = unglue(r)
        for k, c in enumerate(r):
            if re.search(brand, c, re.I) and len(c) < 140 and not SKIP.search(c):
                nums = [v for v in (tonum(x) for x in r[k + 1:]) if v is not None]
                if not nums:
                    break
                name = clean(c)
                if amc == 'QUANT':
                    bp, b, o = nums[-3:] if len(nums) >= 3 else (nums[-1],) * 3
                    res.setdefault(name, {'y1': b, 'y2': b, 'y3': b, 'y4': b, 'bp': bp, 'b': b, 'o': o})
                else:
                    pick = lambda i: nums[i] if -len(nums) <= i < 0 else nums[min(i, len(nums) - 1)]
                    i3, i4 = Y34.get(amc, (i2, i2))
                    y1, y2, y3, y4 = pick(i1), pick(i2), pick(i3), pick(i4)
                    j = min(i1, len(nums) - 1)
                    if j + 2 < len(nums) and y1 and abs(y1 + nums[j + 1] - nums[j + 2]) <= 0.011 * max(1, nums[j + 2]) \
                            and abs(nums[j + 1] / y1 - 0.18) < 0.03 and amc in ('MOTILAL',):
                        y2 = y3 = y4 = y1   # Trail | GST | Total layout (e.g. Motilal Arbitrage): one trail for all years
                    elif i2 == i1 + 1 and j + 2 < len(nums) and y1 and abs(y1 + nums[j + 1] - nums[j + 2]) <= 0.011 * max(1, nums[j + 2]) \
                            and abs(nums[j + 1] / y1 - 0.18) < 0.03:
                        y2 = y1   # Trail | GST | Total layout: the column after trail is GST, not 2nd year
                    if sc == 1:   # a page number glued to a rate (9|0.89 read as 90.89): trail % is never 10+
                        y1, y2, y3, y4 = (v % 10 if v >= 10 else v for v in (y1, y2, y3, y4))
                    res.setdefault(name, {'y1': round(y1 * sc, 4), 'y2': round(y2 * sc, 4), 'y3': round(y3 * sc, 4), 'y4': round(y4 * sc, 4)})
                break
    return res


def pdfium_rows(data, passwords):
    import pypdfium2 as pdfium
    for pw in [None] + [p for p in passwords if p]:
        try:
            d = pdfium.PdfDocument(data, password=pw)
            break
        except Exception:
            d = None
    if d is None:
        return []
    rows = []
    for i in range(len(d)):
        for line in d[i].get_textpage().get_text_bounded().replace('\r', '').split('\n'):
            rows.append(unglue([line.strip()]))
    return rows


def detect_amc(rows):
    best, n = None, 0
    for amc, (brand, *_r) in CFG.items():
        hits = sum(1 for r in rows for c in r[:3] if re.search(brand, c, re.I) and len(c) < 140)
        if hits > n:
            best, n = amc, hits
    return best if n >= 2 else None


MONS = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec']
MR = r'(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?'


def _dates(head):
    pats = [r'(\d{1,2})(?:st|nd|rd|th)?[\s\-]+' + MR + r"[\s,\-'#]*(20\d\d|\d\d)(?!\d{3})",
            MR + r'\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(20\d\d)',
            MR + r"[\s,\-'#]*(20\d\d|\d\d)(?!\d{3})"]
    found = []
    for pi, p in enumerate(pats):
        for m in re.finditer(p, head):
            g = m.groups()
            mon, y = (g[1], g[2]) if pi == 0 else (g[0], g[2] if pi == 1 else g[1])
            y = int(y) + (2000 if len(y) == 2 else 0)
            if 2024 <= y <= 2035 and not any(f[0] <= m.start() < f[1] or abs(m.start() - f[0]) < 4 for f in found):
                found.append((m.start(), m.end(), y, MONS.index(mon[:3]) + 1))
    return sorted(found)


def detect_month(text):
    """Start month of the structure: first date of a 'X to Y' range, else a date after from/w.e.f/effective/period, else the first date."""
    head = re.sub(r'\s+', ' ', text).lower().replace('\u2019', "'")[:2500]
    m = re.search(r'\d{1,2}(?:st|nd|rd|th)?\s+' + MR + r'\s*(?:to|till|-|\u2013)\s*\d{1,2}(?:st|nd|rd|th)?\s+' + MR + r",?\s+(20\d\d)", head)
    if m:
        y, a, b = int(m.group(3)), MONS.index(m.group(1)[:3]) + 1, MONS.index(m.group(2)[:3]) + 1
        if a > b:
            y -= 1
        span = (b - a) % 12
        lab = f"{MONS[a-1].title()}-{MONS[b-1].title()} {str(y if b >= a else y + 1)[2:]}" if span == 2 else f"{MONS[a-1].title()}-{str(y)[2:]}"
        return f'{y}-{a:02d}', lab
    ds = _dates(head)
    if not ds:
        return None, None
    pick = None
    for a, b in zip(ds, ds[1:]):
        if re.fullmatch(r"\s*(to|till|until|-|\u2013|\u2014|&)?\s*", head[a[1]:b[0]]) or re.fullmatch(r'\s*(to|till|until|-|\u2013)\s*(\d{1,2}(st|nd|rd|th)?\s*)?', head[a[1]:b[0]]):
            pick = (a, b); break
    if not pick:
        for d in ds:
            if re.search(r'(from|w\.?e\.?f\.?|effective|period|commencing|for)\s*[:\-]?\s*(the )?(\w+ )?$', head[max(0, d[0] - 30):d[0]]):
                pick = (d, None); break
    a, b = pick if pick else (ds[0], None)
    y, mo = a[2], a[3]
    month = f'{y}-{mo:02d}'
    if b and (b[2] * 12 + b[3]) - (y * 12 + mo) == 2:
        label = f"{MONS[mo-1].title()}-{MONS[b[3]-1].title()} {str(b[2])[2:]}"
    else:
        label = f"{MONS[mo-1].title()}-{str(y)[2:]}"
    return month, label


def parse_pdf(data, passwords=()):
    pdf = open_pdf(data, passwords)
    text = '\n'.join((p.extract_text(layout=True) or '') for p in pdf.pages)
    rows = table_rows(pdf)
    trows = text_rows(text)
    frows = pdfium_rows(data, passwords)
    amc = detect_amc(rows + trows + frows)
    out = {'amc': amc, 'rates': {}, 'month': None, 'label': None}
    out['month'], out['label'] = detect_month(text if len(text.strip()) > 200 else '\n'.join(' '.join(r) for r in frows))
    if amc:
        best = {}
        for rs in (rows, trows, frows):
            res = parse_rows(rs, amc)
            if len(res) >= 3:
                best = res; break
            if len(res) > len(best):
                best = res
        out['rates'] = best
        if amc == 'ABSL':
            for name, vals in absl_latest_period(text).items():
                k = next((n for n in best if n.upper()[:30] == name[:30]), None)
                if k:
                    best[k] = dict(zip(('y1', 'y2', 'y3', 'y4'), vals))
    return out


_PER = re.compile(r'(\d\d)-(\w{3})-(20\d\d) to (\d\d)-(\w{3})-(20\d\d)\s+1 to MAX\s+([\d.\s]+)$')


def absl_latest_period(text):
    """ABSL lists some schemes with several investment-period rows (e.g. 01-22 Oct and 23 Oct-31 Dec).
    For those, use the row that runs latest: rate for new money now. Lump-sum block sits above the name line."""
    L = text.split('\n'); out = {}
    key = lambda m: (int(m.group(6)), MONS.index(m.group(5).lower()[:3]), int(m.group(4)), int(m.group(3)), MONS.index(m.group(2).lower()[:3]), int(m.group(1)))
    for i, l in enumerate(L):
        m = re.search(r'(ADITYA BIRLA SUN LIFE .+?)\s*$', l)
        if not m:
            continue
        name = re.sub(r'\s+\d\d-\w{3}-20\d\d.*$', '', re.sub(r'\s+', ' ', m.group(1))).strip().upper()
        # split layout: <period row> / "Lump sum" / <period row> / NAME  (systematic rows follow below the name)
        rows = []
        if i >= 3 and re.fullmatch(r'\s*Lump sum\s*', L[i - 2] or '', re.I):
            rows = [x for x in (_PER.search(L[i - 1]), _PER.search(L[i - 3])) if x]
        if len(rows) > 1:
            best = max(rows, key=key)
            n = [float(v) for v in best.group(7).split()]
            if len(n) >= 5:
                out[name] = (n[1], n[2], n[3], n[4])   # columns: B30, 1st yr, 2nd yr, 3rd yr, 4th yr, 5th+
    return out


def html_grids(h):
    """Tables in an HTML mail body as grids, with colspan expanded so each value sits under its own header."""
    grids = []
    for tb in re.findall(r'<table.*?</table>', h or '', re.S | re.I):
        g = []
        for tr in re.findall(r'<tr.*?</tr>', tb, re.S | re.I):
            row = []
            for attrs, cell in re.findall(r'<t[dh]([^>]*)>(.*?)</t[dh]>', tr, re.S | re.I):
                t = _html.unescape(re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', cell))).strip()
                cs = re.search(r'colspan\s*=\s*"?(\d+)', attrs, re.I)
                row += [t] * (int(cs.group(1)) if cs else 1)
            g.append(row)
        if g:
            grids.append(g)
    return grids


def wide_table_rates(g, brand):
    """Schemes across the top (e.g. Helios): find the 'Trail' header row, the value row under it, and the scheme
    name above each column. Takes each scheme's first Trail column (the 'upto 3 years' / 1st-year rate)."""
    hi = next((i for i, r in enumerate(g) if sum(1 for c in r if c.lower() == 'trail') >= 2), None)
    if hi is None:
        return {}
    vi = next((i for i in range(hi + 1, len(g)) if sum(1 for c in g[i] if re.fullmatch(r'\d*\.\d+%?', c)) >= 2), None)
    if vi is None:
        return {}
    out = {}
    for col, c in enumerate(g[hi]):
        if c.lower() != 'trail' or col >= len(g[vi]):
            continue
        name = next((g[r][col] for r in range(hi - 1, -1, -1) if col < len(g[r]) and re.search(brand, g[r][col], re.I)), None)
        v = re.fullmatch(r'(\d*\.\d+)%?', g[vi][col])
        if name and v and name not in out:
            r = float(v.group(1))
            out[name] = {'y1': r, 'y2': r, 'y3': r, 'y4': r}
        elif name and v and name in out and out[name].get('_n', 1) == 1:
            out[name]['y4'] = float(v.group(1)); out[name]['_n'] = 2
    for r in out.values():
        r.pop('_n', None)
    return out


def parse_text(text, html='', subject=''):
    """For structures sent in the email body (e.g. PPFAS, Helios)."""
    trows = text_rows(text)
    # tables in plain-text mail often use | or tabs
    trows += [re.split(r'\s*\|\s*|\t+', l.strip()) for l in text.split('\n')]
    grids = html_grids(html)
    amc = detect_amc(trows + [c for g in grids for c in g])
    m, lab = detect_month(subject + '\n' + text)
    rates = parse_rows(trows, amc) if amc else {}
    if amc:
        for g in grids:
            wide = wide_table_rates(g, CFG[amc][0].lstrip('^'))
            if len(wide) > len(rates):
                rates = wide
    return {'amc': amc, 'rates': rates, 'month': m, 'label': lab}
