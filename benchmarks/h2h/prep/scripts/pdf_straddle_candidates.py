"""Cross-page sentence candidates from PDFs (page-break 'straddle' stratum).

For every page boundary where page p ends mid-sentence and page p+1 resumes in
lowercase, assemble the full sentence across the break, record both page indices
(zero-indexed), and emit a gold candidate for `gold_draft.py`.
Usage: python pdf_straddle_candidates.py REPO OUT_DIR [per_doc_cap=3] [total=120]
"""
import json, re, sys, random, collections, hashlib
from pathlib import Path
import pymupdf
REPO=Path(sys.argv[1]); OUT=Path(sys.argv[2]); CAP=int(sys.argv[3]) if len(sys.argv)>3 else 3; TOTAL=int(sys.argv[4]) if len(sys.argv)>4 else 120
cont=json.load(open(OUT/"financebench_page_continuations.json"))
# exclude exhibit-style legal/plan boilerplate docs where candidates swamp the pool
by_doc=collections.defaultdict(list)
for c in cont: by_doc[c["doc"]].append(c)
TERM=re.compile(r"[.!?]\s*$"); CLEAN_NUM=re.compile(r"^\d{1,3}$")
def lines(txt):
    out=[]
    for ln in txt.splitlines():
        s=ln.strip()
        if not s or CLEAN_NUM.fullmatch(s) or s.lower() in {"table of contents","index"}: continue
        out.append(s)
    return out
random.seed(5); cands=[]
for doc,items in by_doc.items():
    pdf=pymupdf.open(REPO/"pdfs"/f"{doc}.pdf"); random.shuffle(items)
    kept=0
    for it in items:
        p=it["page0"]
        if p+1>=len(pdf): continue
        a=lines(pdf[p].get_text("text")); b=lines(pdf[p+1].get_text("text"))
        if not a or not b: continue
        # sentence start: walk back from the end of page p to the previous terminator
        tail=[]; 
        for ln in reversed(a):
            tail.insert(0,ln)
            if TERM.search(ln) and len(tail)>1: tail=tail[1:]; break
            if len(tail)>=8: break
        head=[]
        for ln in b:
            head.append(ln)
            if TERM.search(ln): break
            if len(head)>=8: break
        sent=" ".join(tail+head); sent=re.sub(r"\s+"," ",sent)
        words=sent.split()
        if not(14<=len(words)<=80) or not TERM.search(sent): continue
        if sum(ch.isdigit() for ch in sent)/len(sent)>0.12: continue          # table residue
        if re.search(r"(Section|Article)\s+\d+\.\d+|hereinafter|herein\b",sent): continue  # exhibit boilerplate
        cands.append(dict(corpus="test-pdf-inhouse",doc_id=doc,pages=[p,p+1],evidence=sent,
            tail_on_page=" ".join(tail)[-120:],head_on_next_page=" ".join(head)[:120],strata=["straddle","page-break"],
            id=hashlib.sha1((doc+sent).encode()).hexdigest()[:10]))
        kept+=1
        if kept>=CAP: break
random.shuffle(cands); cands=cands[:TOTAL]
with open(OUT/"gold_candidates_test-pdf-inhouse_straddle.jsonl","w") as f:
    for c in cands: f.write(json.dumps(c)+"\n")
print(len(cands),"candidates across",len({c['doc_id'] for c in cands}),"docs")
for c in cands[:4]: print(c["doc_id"],c["pages"],"|",c["evidence"][:200])
