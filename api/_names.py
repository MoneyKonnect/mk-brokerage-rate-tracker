"""Scheme-name matching so the same scheme is compared across structures (handles case, spacing, SEBI debt renames, erstwhile names)."""
import re
GEN=[('ultra short duration','ultra short term'),('ultra short fund','ultra short term fund'),('low duration','ultra short to short term'),
('medium to long duration','medium to long term'),('medium duration','medium term'),('short duration','short term'),('long duration','long term'),
('dynamic bond','dynamic term'),('floating rate','floating interest rates'),('floater','floating interest rates'),
('equity hybrid','aggressive hybrid'),('hybrid equity','aggressive hybrid'),('hybrid debt','conservative hybrid'),
('government securities','gilt'),('corporate debt','corporate bond'),('fund of funds','fof'),('fund of fund','fof'),('focussed','focused'),
('pvt ','private '),('liquidity','liquid'),('tax saver',''),('arbitrage opportunities','arbitrage')]
MAN={ # (AMC, old-key-after-generic) -> new name text to normalise
'SBI':{'savings':'money market','constant maturity 10-year gilt':'10 year constant maturity gilt'},
'DSP':{'savings':'money market','regular savings':'conservative hybrid','bond':'medium term','strategic bond':'dynamic term','10y g-sec':'10 year constant maturity gilt',
       'nrne':'natural resources and new energy','nifty sdl gsec 2027':'nifty sdl plus g-sec sep 2027 50:50','nifty sdl gsec 2028':'nifty sdl plus g-sec jun 2028 30:70',
       'crisil sdl gsec 2033':'crisil sdl plus g-sec apr 2033 50:50'},
'HDFC':{'income':'medium to long term','dynamic debt':'dynamic term','retirement savings':'retirement'},
'CANARA':{'income':'medium to long term','savings':'ultra short to short term'},
'SUNDARAM':{'balanced advantage':'dynamic asset allocation'},
'PGIM':{'global real estate securities fof':'global select real estate securities fund of'},
'BANDHAN':{'us treasury bond 0-1 yr sp. debt passive fof':'us treasury bond 0-1 year specific debt passive fof'},
}
def base(s):
    s=re.sub(r'\(?w\.e\.f\.?[^)]*\)?','',s,flags=re.I)
    s=re.sub(r'\(?\s*erstwhile.*$','',s,flags=re.I)
    return s.strip()
def key(a,s):
    s=base(s).lower().replace('&',' and ').replace('–','-')
    s=re.sub(r'w+hite ?oak( capital| captial)?','',s)
    for b in ['aditya birla sun life','baroda bnp paribas','mahindra manulife','motilal oswal','franklin india','templeton india','invesco india -','invesco india','mirae asset','pgim india','canara robeco','parag parikh','nippon india','bank of india','kotak','360 one','edelweiss','bandhan','sundaram','abakkus','hdfc','icici prudential','sbi','dsp','tata','union','uti','axis','hsbc','quant','jm','iti']:
        if s.startswith(b): s=s[len(b):].strip(); break
    if s.startswith('funds '): s=s[6:]
    s=' '+s+' '
    for o,n in GEN: s=s.replace(o,n)
    s=re.sub(r'\b(fund|the|with|debt|known as|elss)\b',' ',s)
    s=re.sub(r'\s+',' ',s).strip()
    return s
def key(a,s):
    s=base(s).lower().replace('&',' and ').replace('–','-')
    s=re.sub(r'w+hite ?oak( capital| captial)?','',s)
    for b in ['aditya birla sun life','baroda bnp paribas','mahindra manulife','motilal oswal','franklin india','templeton india','invesco india -','invesco india','mirae asset','pgim india','canara robeco','parag parikh','nippon india','bank of india','kotak','360 one','edelweiss','bandhan','sundaram','abakkus','hdfc','icici prudential','sbi','dsp','tata','union','uti','axis','hsbc','quant','jm','iti']:
        if s.startswith(b): s=s[len(b):].strip(); break
    if s.startswith('funds '): s=s[6:]
    s=' '+s+' '
    for o,n in GEN: s=s.replace(o,n)
    s=re.sub(r'\b(fund|the|with|debt|known as|elss)\b',' ',s)
    s=re.sub(r'\s+',' ',s).strip()
    return s
def kk(a,s):
    k=key(a,s)
    for o,n in MAN.get(a,{}).items():
        if k==key(a,o): k=key(a,n); break
    return re.sub(r'[^a-z0-9]','',k)


def erst(s):
    m = re.search(r'erstwhile(?: known as)?\s*(.*?)\)?$', s, flags=re.I)
    return m.group(1) if m else None


def loose(k):
    return re.sub(r'(index|bse)', '', k)


def match(amc, new_names, existing):
    """Map each new scheme name to an existing display name (or None = new scheme)."""
    ek = {}
    for e in existing:
        ek.setdefault(kk(amc, e), e)
    el = {}
    for k, e in ek.items():
        el.setdefault(loose(k), []).append(e)
    out = {}
    for n in new_names:
        k = kk(amc, n)
        hit = ek.get(k)
        if not hit and erst(n):
            hit = ek.get(kk(amc, erst(n)))
        if not hit:
            c = el.get(loose(k), [])
            hit = c[0] if len(c) == 1 else None
        out[n] = hit
    return out
