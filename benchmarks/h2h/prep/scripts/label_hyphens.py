"""Auto-label end-of-line hyphens in FinanceBench PDFs as soft (line-break artifact),
hard (genuine compound hyphen) or ambiguous, using document-internal evidence.

soft:  the joined form (prefix+suffix) occurs elsewhere in the same document and the
       hyphenated form never occurs inside a line.
hard:  the hyphenated form occurs elsewhere inside a line and the joined form never does.
Usage: python label_hyphens.py REPO OUT_DIR
"""
import json, re, sys, collections, random
from pathlib import Path
import pymupdf
REPO=Path(sys.argv[1]); OUT=Path(sys.argv[2])
qs=[json.loads(l) for l in open(REPO/"data/financebench_open_source.jsonl")]
docs=sorted({q["doc_name"] for q in qs})
EOL=re.compile(r"([A-Za-z]{2,})-\s*\n\s*([a-z][A-Za-z]*)")
res=[];cnt=collections.Counter()
for d in docs:
    pages=[p.get_text("text") for p in pymupdf.open(REPO/"pdfs"/f"{d}.pdf")]
    full="\n".join(pages); flat=re.sub(r"\s+"," ",full)
    words=collections.Counter(w.lower() for w in re.findall(r"[A-Za-z]+",re.sub(r"-\s*\n\s*","",full)))
    for pi,txt in enumerate(pages):
        for m in EOL.finditer(txt):
            a,b=m.group(1),m.group(2); suf=re.match(r"[A-Za-z]+",b).group(0)
            joined=(a+suf).lower(); hy=f"{a}-{suf}".lower()
            j=sum(1 for _ in re.finditer(r"\b"+re.escape(joined)+r"\b",flat.lower()))
            h=sum(1 for _ in re.finditer(r"\b"+re.escape(hy)+r"\b",flat.lower()))
            # exclude this occurrence's own wrapped form from the hyphen count (it is "a- b" in flat)
            label="soft" if (j>0 and h==0) else "hard" if (h>0 and j==0) else "ambiguous" if (h>0 and j>0) else "unknown"
            cnt[label]+=1; res.append(dict(doc=d,page0=pi,prefix=a,suffix=suf,joined=joined,label=label,joined_elsewhere=j,hyphenated_elsewhere=h))
print(dict(cnt), "total", sum(cnt.values()))
random.seed(7)
sample=[]
for lab in ("soft","hard","ambiguous","unknown"):
    pool=[r for r in res if r["label"]==lab]; sample+=random.sample(pool,min(60,len(pool)))
json.dump(sample,open(OUT/"hyphen_labeled_sample.json","w"),indent=1)
json.dump(dict(cnt),open(OUT/"hyphen_label_counts.json","w"))
for lab in ("soft","hard"):
    print(lab,[ (r["prefix"]+"-"+r["suffix"]) for r in res if r["label"]==lab][:12])
