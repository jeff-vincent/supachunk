"""Audit the FinanceBench open sample against two PDF text extractors.

Answers, before any harness code exists:
  1. Are evidence page numbers zero-indexed (and for which extractor do they line up)?
  2. How much of each gold evidence string can a plain text extractor even reproduce
     (strict folded containment vs soft token coverage)?
  3. How common are hyphenated line breaks, page-spanning sentences, multi-column pages?

Usage: python audit_financebench.py /path/to/financebench_repo OUT_DIR
"""
from __future__ import annotations
import csv, json, re, sys, unicodedata, collections, statistics
from pathlib import Path
import fitz  # PyMuPDF
from pypdf import PdfReader

REPO = Path(sys.argv[1]); OUT = Path(sys.argv[2]); OUT.mkdir(parents=True, exist_ok=True)
LIG = {"\ufb00":"ff","\ufb01":"fi","\ufb02":"fl","\ufb03":"ffi","\ufb04":"ffl","\u2018":"'","\u2019":"'","\u201c":'"',"\u201d":'"',"\u2013":"-","\u2014":"-"}
def fold(t:str)->str:
    for a,b in LIG.items(): t=t.replace(a,b)
    t=unicodedata.normalize("NFKC",t); t=re.sub(r"-\s+","",t); return " ".join(t.split())
TOK=re.compile(r"[A-Za-z0-9]+")
def toks(t:str)->list[str]: return [x.lower() for x in TOK.findall(fold(t))]
def coverage(ev:str, page:str)->float:
    e=toks(ev); 
    if not e: return 0.0
    bag=collections.Counter(toks(page)); need=collections.Counter(e); hit=sum(min(c,bag[t]) for t,c in need.items())
    return hit/len(e)

qs=[json.loads(l) for l in open(REPO/"data/financebench_open_source.jsonl")]
docs=sorted({q["doc_name"] for q in qs})
fitz_pages={}; pypdf_cache={}
def mu_pages(d):
    if d not in fitz_pages:
        doc=fitz.open(REPO/"pdfs"/f"{d}.pdf"); fitz_pages[d]=[p.get_text("text") for p in doc]
    return fitz_pages[d]
def py_page(d,i):
    k=(d,i)
    if k not in pypdf_cache:
        r=PdfReader(REPO/"pdfs"/f"{d}.pdf"); pypdf_cache[k]=r.pages[i].extract_text() or ""
    return pypdf_cache[k]

# 1+2: evidence audit
rows=[]; offset_votes=collections.Counter()
for q in qs:
    for j,e in enumerate(q["evidence"]):
        d=e["doc_name"]; pn=e["evidence_page_num"]; pages=mu_pages(d)
        full=e.get("evidence_text_full_page") or ""
        # which page index best reproduces the dataset's own full-page text?
        best=max(range(max(0,pn-1),min(len(pages),pn+2)), key=lambda i: coverage(full, pages[i]) if full else 0)
        offset_votes[best-pn]+=1
        ev=e["evidence_text"]; pg_mu=pages[pn] if pn<len(pages) else ""
        try: pg_py=py_page(d,pn)
        except Exception: pg_py=""
        evt=toks(ev); digit=sum(t.isdigit() for t in evt)/max(1,len(evt))
        rows.append(dict(fb_id=q["financebench_id"],ev_idx=j,doc=d,page0=pn,n_pages=len(pages),
            ev_tokens=len(evt),digit_ratio=round(digit,2),
            strict_mu=int(fold(ev) in fold(pg_mu)),strict_py=int(fold(ev) in fold(pg_py)),
            soft_mu=round(coverage(ev,pg_mu),3),soft_py=round(coverage(ev,pg_py),3),
            soft_mu_next=round(coverage(ev,pages[pn+1]),3) if pn+1<len(pages) else "",
            qtype=q["question_type"],n_evidence=len(q["evidence"])))
with open(OUT/"financebench_evidence_audit.csv","w",newline="") as f:
    w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

def pct(xs): return round(100*sum(xs)/len(xs),1)
summ={"n_questions":len(qs),"n_evidence":len(rows),"n_docs":len(docs),
 "page_offset_votes(best_idx-minus-page_num)":dict(offset_votes),
 "strict_containment_pct":{"pymupdf":pct([r["strict_mu"] for r in rows]),"pypdf":pct([r["strict_py"] for r in rows])},
 "soft_cov>=0.8_pct":{"pymupdf":pct([r["soft_mu"]>=.8 for r in rows]),"pypdf":pct([r["soft_py"]>=.8 for r in rows])},
 "soft_cov_median":{"pymupdf":statistics.median(r["soft_mu"] for r in rows),"pypdf":statistics.median(r["soft_py"] for r in rows)},
 "evidence_median_tokens":statistics.median(r["ev_tokens"] for r in rows),
 "evidence_digit_ratio_median":statistics.median(r["digit_ratio"] for r in rows),
 "evidence_gt_300_tokens_pct":pct([r["ev_tokens"]>300 for r in rows])}

# 3: corpus-wide text structure scan (PyMuPDF only)
TERM=re.compile(r"[.!?:;)\]\"'\u201d\u2019]$")
def clean_lines(txt):
    out=[]
    for ln in txt.splitlines():
        s=ln.strip()
        if not s: continue
        if re.fullmatch(r"\d{1,3}",s) or s.lower() in {"table of contents","index"}: continue
        out.append(s)
    return out
hy=[];cont=[];two_col_pages=0;total_pages=0;total_lines=0
for d in docs:
    pages=mu_pages(d); doc=fitz.open(REPO/"pdfs"/f"{d}.pdf")
    for i,txt in enumerate(pages):
        total_pages+=1; L=clean_lines(txt); total_lines+=len(L)
        for a,b in zip(L,L[1:]):
            if re.search(r"[A-Za-z]{2}-$",a) and b[:1].islower(): hy.append((d,i,a[-40:],b[:40]))
        if i+1<len(pages) and L:
            N=clean_lines(pages[i+1])
            if N and not TERM.search(L[-1]) and N[0][:1].islower() and len(L[-1])>40:
                cont.append((d,i,L[-1][-80:],N[0][:80]))
        blocks=doc[i].get_text("blocks"); w=doc[i].rect.width
        xs=[b[0] for b in blocks if len(b[4].strip())>60]
        if len(xs)>=6 and sum(x<0.35*w for x in xs)>=3 and sum(x>0.45*w for x in xs)>=3: two_col_pages+=1
summ["scan"]={"pages":total_pages,"nonblank_lines":total_lines,
 "hyphenated_linebreaks":len(hy),"per_1000_lines":round(1000*len(hy)/max(1,total_lines),2),
 "page_spanning_sentence_candidates":len(cont),"two_column_pages_heuristic":two_col_pages}
json.dump(summ,open(OUT/"financebench_audit_summary.json","w"),indent=2)
json.dump([dict(doc=a,page0=b,tail=c,head=d) for a,b,c,d in cont],open(OUT/"financebench_page_continuations.json","w"),indent=1)
json.dump([dict(doc=a,page0=b,line_end=c,next_start=d) for a,b,c,d in hy[:300]],open(OUT/"financebench_hyphen_examples.json","w"),indent=1)
print(json.dumps(summ,indent=2))
