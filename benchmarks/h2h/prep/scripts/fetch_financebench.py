"""Fetch FinanceBench data and ONLY the 84 PDFs the open sample references (~165 MB of the repo's ~674 MB).
Pinned commit; run once. Usage: python fetch_financebench.py DEST_DIR"""
import json, subprocess, sys
from pathlib import Path
SHA="cc39aeb4afdf33909ee1412188bf89035950c2eb"; dest=Path(sys.argv[1]); dest.mkdir(parents=True,exist_ok=True)
run=lambda *a,**k: subprocess.run(a,check=True,cwd=k.get("cwd"))
run("git","clone","--filter=blob:none","--no-checkout","https://github.com/patronus-ai/financebench",str(dest))
run("git","sparse-checkout","init","--no-cone",cwd=dest); run("git","checkout",SHA,cwd=dest)
run("git","sparse-checkout","set","--no-cone","data/",cwd=dest)
qs=[json.loads(l) for l in open(dest/"data/financebench_open_source.jsonl")]
docs=sorted({q["doc_name"] for q in qs}); print(len(docs),"PDFs referenced")
run("git","sparse-checkout","set","--no-cone","data/",*[f"pdfs/{d}.pdf" for d in docs],cwd=dest)
