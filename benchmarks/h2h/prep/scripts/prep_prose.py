"""Normalize two pinned prose corpora and emit stratified gold *candidates*.

Candidates are verbatim evidence sentences with context, auto-tagged with strata, for
`gold_draft.py` (LLM drafts a question) and `gold_review.py` (human accepts/edits).
Usage: python prep_prose.py K8S_REPO RUST_REPO OUT_DIR
"""
import json, re, sys, random, collections, hashlib
from pathlib import Path
try:
    import tiktoken
    enc=tiktoken.get_encoding("cl100k_base"); TOKENIZER="tiktoken-cl100k_base"
except Exception:  # offline sandbox: tiktoken must download its BPE file on first use
    enc=None; TOKENIZER="approx-4char (recompute with tiktoken in the harness)"
K8S=Path(sys.argv[1])/"content/en/docs/concepts"; RUST=Path(sys.argv[2])/"src"; OUT=Path(sys.argv[3]); OUT.mkdir(parents=True,exist_ok=True)

def norm_k8s(t:str)->str:
    t=re.sub(r"\A---\n.*?\n---\n","",t,flags=re.S)
    t=re.sub(r"<!--.*?-->","",t,flags=re.S)
    t=re.sub(r"\{\{<\s*glossary_tooltip[^>]*?text=\"([^\"]+)\"[^>]*>\}\}",r"\1",t)
    t=re.sub(r"\{\{[<%]\s*(note|caution|warning)\s*[>%]\}\}",lambda m:m.group(1).capitalize()+": ",t)
    t=re.sub(r"\{\{[<%]\s*/\s*\w[\w-]*\s*[>%]\}\}","",t)
    t=re.sub(r"\{\{[<%].*?[>%]\}\}","",t,flags=re.S)         # remaining shortcodes (feature-state, code_sample, tabs, param...)
    t=re.sub(r"```.*?```","",t,flags=re.S)                   # drop fenced code: evidence is prose
    t=re.sub(r"!\[[^\]]*\]\([^)]*\)","",t)
    t=re.sub(r"\[([^\]]+)\]\([^)]*\)",r"\1",t)               # links -> text
    t=re.sub(r"<[^>]+>","",t)
    return t
def norm_rust(t:str)->str:
    t=re.sub(r"\{\{#.*?\}\}","",t)
    t=re.sub(r"```.*?```","",t,flags=re.S)
    t=re.sub(r"<!--.*?-->","",t,flags=re.S)
    t=re.sub(r"</?Listing[^>]*>|<img[^>]*>|<span[^>]*>|</span>","",t)
    t=re.sub(r"\[([^\]]+)\]\([^)]*\)",r"\1",t); t=re.sub(r"\[([^\]]+)\]\[[^\]]*\]",r"\1",t)
    t=re.sub(r"^\[[^\]]+\]:.*$","",t,flags=re.M)
    t=re.sub(r"^> ?","",t,flags=re.M)
    return t
def tidy(t:str)->str: return re.sub(r"\n{3,}","\n\n",t).strip()

def load(root,fn,prefix,skip=()):
    docs={}
    for f in sorted(root.rglob("*.md")):
        if f.name in skip or f.name.startswith("SUMMARY"): continue
        txt=tidy(fn(f.read_text(errors="ignore")))
        if len(txt.split())<150: continue
        docs[f"{prefix}/{f.relative_to(root).with_suffix('')}"]=txt
    return docs
corpora={"test-prose-a":load(K8S,norm_k8s,"k8s"),"test-prose-b":load(RUST,norm_rust,"rust")}

SENT=re.compile(r"(?<=[.!?])\s+(?=[A-Z\"'(])")
def sentences(doc):  # returns (sentence, start_char)
    out=[];pos=0
    for para in re.split(r"\n\s*\n",doc):
        i=doc.find(para,pos); pos=i+len(para)
        if para.lstrip().startswith(("#","|","-","*")) and len(para.split())<12: continue
        off=0
        for s in SENT.split(para):
            j=para.find(s,off); off=j+len(s); out.append((s.strip(),i+j))
    return out
ANAPHORA=re.compile(r"^(This|That|These|Those|It|They|Such|Here|There|However|Also|But|And|So|Then|Thus|Instead|Otherwise|In this|As noted|For example|Note)\b")
DEICTIC=re.compile(r"\b(above|below|following|preceding|previous section|next section|this page|this section|this document)\b",re.I)
def mask(s): return re.sub(r"\d+(\.\d+)?","#",s)
report={"strata_tokenizer":TOKENIZER}
for cid,docs in corpora.items():
    # reference chunking: 256 tokens, no overlap, over each normalized doc
    ref_bounds={}
    for d,t in docs.items():
        if enc is not None:
            ids=enc.encode(t); b=[]
            for k in range(256,len(ids),256): b.append(len(enc.decode(ids[:k])))
        else:
            b=list(range(1024,len(t),1024))
        ref_bounds[d]=b
    allsent=[];tmpl=collections.Counter();gram=collections.Counter(); mgram=collections.defaultdict(set)
    per_doc={}
    for d,t in docs.items():
        ss=sentences(t); per_doc[d]=ss
        for s,_ in ss:
            tmpl[mask(s)]+=1; w=s.lower().split()
            mw=mask(" ".join(s.split())).lower().split()
            for k in range(len(mw)-5): mgram[" ".join(mw[k:k+6])].add(" ".join(s.split()))
            for k in range(len(w)-7): gram[" ".join(w[k:k+8])]+=1
    cands=[]
    for d,t in docs.items():
        ss=per_doc[d]
        for n,(s,st) in enumerate(ss):
            s=" ".join(s.split()); w=s.split()
            if not(10<=len(w)<=45) or s.endswith(("?",":")): continue
            if ANAPHORA.match(s) or DEICTIC.search(s) or re.search(r"[<>|*]|\{\{|\bTODO\b",s): continue
            wl=s.lower().split(); grams=[" ".join(wl[k:k+8]) for k in range(len(wl)-7)]
            if grams and any(gram[g]>1 for g in grams): continue          # unique in corpus
            if not re.search(r"\d|`|[A-Z][a-z]+[A-Z]|--",s) and len(w)<14: continue  # prefer specific content
            en=st+len(s); strad=any(st<b<en for b in ref_bounds[d])
            mw=mask(s).lower().split(); sibs=set()
            if re.search(r"\d",s):
                for k in range(len(mw)-5): sibs|=mgram.get(" ".join(mw[k:k+6]),set())
                sibs.discard(s)
            dist=bool(sibs) and any(re.sub(r"\D","",x)!=re.sub(r"\D","",s) for x in sibs)
            strata=["straddle" if strad else "single"]+(["distractor"] if dist else [])
            dv=sorted({m for x in sibs for m in re.findall(r"\d+(?:\.\d+)?",x)}-set(re.findall(r"\d+(?:\.\d+)?",s)))[:5] if dist else []
            ctx_prev=ss[n-1][0] if n>0 else ""; ctx_next=ss[n+1][0] if n+1<len(ss) else ""
            cands.append(dict(corpus=cid,doc_id=d,evidence=s,context_prev=ctx_prev,context_next=ctx_next,strata=strata,
                distractor_value_hints=dv,id=hashlib.sha1((d+s).encode()).hexdigest()[:10]))
    random.seed(11); by=collections.defaultdict(list)
    for c in cands: by["distractor" if "distractor" in c["strata"] else "straddle" if "straddle" in c["strata"] else "single"].append(c)
    pick=[]; per_doc_cap=collections.Counter()
    for kind,n in (("straddle",90),("single",90),("distractor",40)):
        pool=by[kind][:]; random.shuffle(pool); taken=0
        for c in pool:
            if per_doc_cap[c["doc_id"]]>=3: continue
            per_doc_cap[c["doc_id"]]+=1; pick.append(c); taken+=1
            if taken>=n: break
    with open(OUT/f"gold_candidates_{cid}.jsonl","w") as f:
        for c in pick: f.write(json.dumps(c)+"\n")
    report[cid]=dict(docs=len(docs),words=sum(len(t.split()) for t in docs.values()),
        candidates_total=len(cands),by_kind={k:len(v) for k,v in by.items()},picked=len(pick),
        picked_docs=len({c['doc_id'] for c in pick}))
    with open(OUT/f"normalized_docs_{cid}.jsonl","w") as f:
        for d,t in docs.items(): f.write(json.dumps(dict(doc_id=d,text=t))+"\n")
json.dump(report,open(OUT/"prose_prep_report.json","w"),indent=2); print(json.dumps(report,indent=2))
