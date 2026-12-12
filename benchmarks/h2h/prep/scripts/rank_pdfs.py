"""Download candidate PDFs and rank them by how well they exercise the PDF claims.

Run on a machine with internet access (ACL Anthology / NIST are not reachable from every sandbox).
  python rank_pdfs.py --manifest out/acl_pdf_candidates.json --dest data/pdf_inhouse --top 24
  python rank_pdfs.py --local DIR --dest ignored --top 10        # dry run on local PDFs

For each PDF it records sha256, pages, whether a text layer exists, two-column page share,
end-of-line hyphen counts (auto-labelled soft/hard), and page-spanning sentence candidates.
Score = usable page-break sentences + 0.05 * soft hyphens + 2 * two-column share.
Writes <dest>/ranked.json and <dest>/straddle_candidates.jsonl (cap 3 per doc).
"""
import argparse, hashlib, json, re, urllib.request, collections, random
from pathlib import Path
import pymupdf
ap=argparse.ArgumentParser(); ap.add_argument("--manifest"); ap.add_argument("--local"); ap.add_argument("--dest",required=True); ap.add_argument("--top",type=int,default=24)
a=ap.parse_args(); dest=Path(a.dest); dest.mkdir(parents=True,exist_ok=True)
TERM=re.compile(r"[.!?]\s*$"); EOL=re.compile(r"([A-Za-z]{2,})-\s*\n\s*([a-z][A-Za-z]*)")
def lines(txt):
    out=[]
    for ln in txt.splitlines():
        s=ln.strip()
        if not s or re.fullmatch(r"\d{1,3}",s) or s.lower() in {"table of contents","index"}: continue
        out.append(s)
    return out
def scan(path):
    doc=pymupdf.open(path); pages=[p.get_text("text") for p in doc]; n=len(pages)
    if sum(len(p) for p in pages)<200*max(1,n)/4: return None            # no usable text layer
    full="\n".join(pages); flat=re.sub(r"\s+"," ",full).lower(); lab=collections.Counter()
    for m in EOL.finditer(full):
        pre,suf=m.group(1),re.match(r"[A-Za-z]+",m.group(2)).group(0)
        j=len(re.findall(r"\b"+re.escape((pre+suf).lower())+r"\b",flat)); h=len(re.findall(r"\b"+re.escape(f"{pre}-{suf}".lower())+r"\b",flat))
        lab["soft" if j and not h else "hard" if h and not j else "ambiguous" if h and j else "unknown"]+=1
    two=0
    for i,pg in enumerate(doc):
        w=pg.rect.width; xs=[b[0] for b in pg.get_text("blocks") if len(b[4].strip())>60]
        if len(xs)>=6 and sum(x<0.35*w for x in xs)>=3 and sum(x>0.45*w for x in xs)>=3: two+=1
    cands=[]
    for i in range(n-1):
        A=lines(pages[i]); B=lines(pages[i+1])
        if not A or not B or TERM.search(A[-1]) or not B[0][:1].islower() or len(A[-1])<=40: continue
        tail=[]
        for ln in reversed(A):
            tail.insert(0,ln)
            if TERM.search(ln) and len(tail)>1: tail=tail[1:]; break
            if len(tail)>=8: break
        head=[]
        for ln in B:
            head.append(ln)
            if TERM.search(ln) or len(head)>=8: break
        s=re.sub(r"\s+"," "," ".join(tail+head))
        if 14<=len(s.split())<=80 and TERM.search(s): cands.append(dict(pages=[i,i+1],evidence=s))
    return dict(pages=n,two_col_share=round(two/n,2),hyphen=dict(lab),straddle_usable=len(cands)),cands
items=[]
if a.local: items=[dict(id=p.stem,path=p) for p in sorted(Path(a.local).glob("*.pdf"))]
else:
    for x in json.load(open(a.manifest)):
        tgt=dest/f"{x['id']}.pdf"
        if not tgt.exists():
            try:
                req=urllib.request.Request(x["url"],headers={"User-Agent":"supachunk-h2h/0.1"}); tgt.write_bytes(urllib.request.urlopen(req,timeout=60).read())
            except Exception as e: print("skip",x["id"],e); continue
        items.append(dict(id=x["id"],path=tgt,meta=x))
ranked=[];allc=[]
for it in items:
    r=scan(it["path"])
    if r is None: print("no text layer:",it["id"]); continue
    st,c=r; sha=hashlib.sha256(Path(it["path"]).read_bytes()).hexdigest()
    score=st["straddle_usable"]+0.05*st["hyphen"].get("soft",0)+2*st["two_col_share"]
    ranked.append(dict(id=it["id"],sha256=sha,score=round(score,2),**st,**{k:v for k,v in it.get("meta",{}).items() if k in("title","venue","url")}))
    for x in c[:3]: allc.append(dict(corpus="test-pdf-inhouse",doc_id=it["id"],strata=["straddle","page-break"],**x))
ranked.sort(key=lambda r:-r["score"]); top=ranked[:a.top]
json.dump(dict(ranked=ranked,selected=[r["id"] for r in top]),open(dest/"ranked.json","w"),indent=1)
keep={r["id"] for r in top}
with open(dest/"straddle_candidates.jsonl","w") as f:
    for c in allc:
        if c["doc_id"] in keep: f.write(json.dumps(c)+"\n")
print(f"{len(ranked)} scanned, {len(top)} selected, {sum(1 for c in allc if c['doc_id'] in keep)} straddle candidates")
for r in top[:5]: print(r["id"],r["score"],r["pages"],r["two_col_share"],r["hyphen"],r["straddle_usable"])
