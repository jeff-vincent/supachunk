Product Spec: Span-Tracked RAG Preprocessing Library
Working title: supachunk. Spec revision: r5 (spec revisions are numbered independently of package versions; the package is at 0.1.0 and P1 targets package v0.2). Scope: Python package for RAG ingest and context preprocessing.
1. Summary
A dependency-free Python library that sits between a parser or splitter and a vector store (ingest), and between the vector store and the LLM prompt (context assembly). It gives every chunk a stable identity and an exact position in one canonical text, then uses position to assemble clean, ordered, budgeted context with page and section labels.
The thesis: spans are the spine. Once every chunk records where it sits in the canonical text and which page and section it came from, stitching, labelling and stable IDs follow cheaply and deterministically, with no LLM calls (chunk lint builds on the same spine in v0.2).
The consumers are machines: the embedder and the LLM. Human-facing provenance is out of scope.
2. Problem
Chunkers discard position. Most splitters return plain strings, so a chunk no longer knows where it sat in its document or which page and section it came from.
Retrieval returns fragments. Chunk boundaries cut through answers. Common fixes fetch neighbouring chunks with a second vector-store query, or pass the whole document to the LLM.
Context carries no source labels. Without page and section markers in the prompt, the model cannot attribute claims, and passages from different documents blur together.
Embed text and LLM text are conflated. What you embed (section breadcrumb plus chunk) usually differs from what you send the LLM, and everyone hand-rolls the split with metadata hacks.
Silent embedding failures. Chunkers count tokens with one tokenizer while the embedding model truncates with another.
3. Goals and non-goals
Goals
Attach exact canonical-text spans, pages and section paths to the output of any splitter.
Stitch retrieved chunks into clean, ordered, budgeted, labelled passages with no LLM and no full-document context.
Produce deterministic, versioned chunk IDs.
Run in memory on str, with zero required dependencies.
Non-goals
A new chunking algorithm. Adapt Chonkie, semchunk, LangChain splitters and Docling.
Binary-format parsing. Accept per-page or per-item text from Docling, PyMuPDF, MarkItDown and similar.
Aggressive cleaning heuristics. Frequency-based header and footer detection, ToC detection and boilerplate patterns are opt-in profiles only; tools such as TextPraline plug in through the cleaning callable.
Human-facing provenance: raw-text storage, raw-offset mapping, bounding boxes and highlighting.
A vector store, embedder, retriever or LLM judge.
4. Target users
Engineers building RAG pipelines who want position-aware chunks and labelled context.
Teams with living corpora who want stable chunk identity across re-ingests.
Developers comparing chunking strategies who want results that survive boundary changes (v0.2 and later).
5. Landscape
From one search session (December 2026). Rows marked unverified come from memory; check them before committing to scope.
Area
Existing tools
What remains open
Stable incremental indexing
Steadlith (content-defined chunking, content-addressed IDs, SQLite)
Not an in-memory layer over arbitrary splitters
Chunk linting
ChunkLint, chaffer, rag-chunk-audit
No standalone-ness scoring
Context packing and dedup
context-forge-py, context-dedup, TokenPack-RAG
None use chunk positions
Extraction cleanup
TextPraline, rag-scrubber
Plug in through the cleaning callable; core ships a conservative default
Tables
table2rules
Integrate
Citation and quote verification
sentinel-proof, verbatim-citation-gate, RAGGround
Integrate if needed
Small-to-big retrieval (unverified)
LangChain ParentDocumentRetriever, LlamaIndex auto-merging and sentence-window retrievers
Rely on stored parent links, not splitter-agnostic position arithmetic
Page provenance (unverified)
Docling chunk metadata, per-page loaders
No splitter-agnostic page provenance for chunks that cross pages

Not found: a library-agnostic typed chunk that separates embed text from LLM text, and token-limit guards against the embedding model’s own tokenizer. The advantage over small-to-big retrievers is unproven and needs a benchmark (section 11).
6. Core concepts
Canonical text: one string per document, built by cleaning each parser page or item and concatenating with fixed separators. All spans index into it. Stored once, keyed by canonical_hash.
Span: half-open interval [start, end). canonical[start:end] yields the text.
Segment table: ordered ranges of canonical text, each tagged with page (PDF index and printed label where known), section path and item type (paragraph, heading, table, footnote, caption). Built while concatenating.
Chunk: embed_text, display_text (what goes into the LLM prompt), doc_id, canonical_hash, span, pages, section_path, a deterministic chunk_id, and optional metadata and flags.
Boundary index: sentence, paragraph and heading offsets plus the section tree, computed at ingest from canonical text and the segment table.
Passage: a stitched slice of canonical text from one document, produced at query time.
Label: a compact source header on a passage, for example [Doc A · p.4–5 · §2.3 Pricing].
7. Requirements
P0: v0.1
Canonical text builder. Input: per-page or per-item text from a parser, with page, section and item-type metadata, plus an optional per-item cleaning callable that overrides the built-in default cleaner. Output: the canonical string, the segment table and canonical_hash. Cleaning runs before concatenation, so spans never need remapping. Page records carry both the PDF page index and the printed page label when the parser supplies them. The default cleaner is conservative and deterministic: Unicode normalization, control and zero-width character removal, whitespace collapsing, removal of (cid:NNN) and glyph artifacts, de-hyphenation of line-broken words, and removal of items the parser typed as page header, page footer or page number. Rules that infer removals without parser types (repeated header and footer frequency, ToC detection, boilerplate patterns) are opt-in profiles, off by default. A cleaning report counts removals per rule.
Chunk type with the fields in section 6, plus to_payload() and from_payload() for plain dicts, with documented mappings for Qdrant, pgvector, Chroma and MongoDB Atlas Vector Search.
Splitter adapters. Align each chunk from a splitter to a span in canonical text. Exact match when chunks are verbatim slices; a documented fuzzy fallback with an alignment_confidence field, and an explicit error when alignment fails. Pages and section path come from the segment table by bisect, and a chunk that crosses a page break carries every page it touches. Initial targets: semchunk, Chonkie and LangChain text splitters.
Deterministic chunk IDs. Hash over normalized chunk text, canonical_hash, an occurrence ordinal and the schema version. The ordinal (schema v2) counts prior chunks with identical normalized text in the same document, so repeated boilerplate gets distinct IDs and ID-keyed upserts keep every location; it is stable under edits elsewhere, with the caveat that adding or removing an earlier duplicate of the same text shifts the ordinals of later duplicates in that group. Versioned schema, with golden-vector tests per version.
Document store. Interface for canonical text, segment table and boundary index keyed by canonical_hash. The primary implementations colocate documents with the chunks: they are instantiated with the caller's existing database client or connection (pgvector, MongoDB Atlas Vector Search, Qdrant, Chroma), so canonical text lives in the same database as the vectors and the core takes no new dependency — it never creates connections itself. An in-memory store serves development and tests, and a standalone SQLite store is the fallback for vector databases that cannot hold document blobs. Documents are immutable.
Boundary index. Sentence, paragraph and heading offsets, and the section tree, computed from canonical text and the segment table.
stitch(). Inputs: retrieved chunks with scores, a document resolver and a policy.
Group by (doc_id, canonical_hash) and union spans.
Bridge gaps under a threshold, capped per passage, never across footnote or page header and footer segments.
Snap outward to sentence or paragraph boundaries.
Order passages by position within a document and by best score across documents.
Enforce a token budget, labels included, by dropping whole passages from the low-score end. The default token counter reserves a separator allowance per passage so the joined context respects the budget. Optionally (expand_to_budget, default off) regrow surviving passages paragraph-by-paragraph into unused budget — best score first, never across footnote or furniture segments, never overlapping a sibling passage.
Emit each passage with a label from a configurable template, using a page range, with optional inline page markers at page breaks.
Insert a configurable marker between non-contiguous passages of one document.
Hash check on resolve. A canonical_hash mismatch raises an error.
Zero required dependencies. Python 3.10 or newer, typed, tested on Linux, macOS and Windows.
P1: v0.2
Label handles. Short stable handles such as [1] mapped to chunk IDs and persistable per conversation, so a label still resolves in later turns.
Passage resolver tool. read_passage(label, expand) as a plain function with a JSON schema. It returns canonical text expanded to a boundary, section or neighbours under a hard token cap, so a model can re-read a cited passage with wider context.
Citation validation. Check that labels in a model answer exist in the context that was sent.
Explain mode for stitch(). Per passage, why each chunk was included, bridged or expanded.
Passage admission policy. Landed (default off): relative_score_floor and max_passages_per_doc in Policy. Snapping and bridging complete sentences for wrong-document hits too, raising cross-document value confusion (56% vs the naive baseline's 38% on the synthetic corpus); admission controls let callers trade recall for attribution precision. No recommended default ships until the M6.1 holdout validation — the existing floor sweep ran on the distractor-built synthetic corpus.
Footnote links. Benchmark-driven, promoted from the P2 cross-reference work: detect footnote markers at ingest and let stitch() append a footnote's span when its reference sentence is included. Footnote-held values show no improvement over any baseline (~30% parity in the current corpus revision, n=10 per category; an earlier revision read 40%) because stitching correctly refuses to bridge through footnotes.
Embed-model profiles. Query and passage prefixes, real tokenizer max length and truncation flags. Tokenizers sit behind optional extras.
Chunk lint. Mid-sentence starts, tiny chunks, split tables and unclosed code fences (reusing existing heuristics where possible), plus standalone-ness: dangling references and leading pronouns.
Embed and LLM text templating. Section breadcrumb and title in embed_text without changing display_text.
Span-based dedup. Exact overlap removal at context-assembly time.
P2: later
Document cross-reference links. Detect [12], "see Table 4" and "§3.2" at ingest, store typed links between spans, and follow them in stitch() within budget. (Footnote links moved to P1 on benchmark evidence.)
Provenance flags at ingest. Injection patterns, secret and PII detection, and cross-document boilerplate.
Span-based retrieval evaluation. Score against source ranges so chunking changes compare fairly; interoperate with SPANCHOR.
Optional bounding-box passthrough. Store parser bboxes on chunks; never compute on them.
Embedding-model migration planning. Which chunks need re-embedding after a model or parameter change.
8. API sketch
from supachunk import ParserItem, build_canonical, align, stitch, Policy, Chunk
from supachunk.store import PgvectorDocStore

store = PgvectorDocStore(conn)   # or MongoDocStore(db), QdrantDocStore(client),
                                 # ChromaDocStore(client), DocStore() in dev/tests,
                                 # SQLiteDocStore(path) standalone
doc = build_canonical(items)        # items: parser output per page or item
store.put("doc-1", doc)

chunks = align(doc, splitter(doc.text), doc_id="doc-1")
payloads = [c.to_payload() for c in chunks]           # -> vector DB

# query time
hits = [Chunk.from_payload(p) for p in vector_search(query)]
policy = Policy(gap=200, budget_tokens=2000, label="[{doc} · p.{pages} · §{section}]")
passages = stitch(hits, store, policy)
context = "\n\n".join(p.render() for p in passages)
9. Architecture
Ingest
The parser emits per-page or per-item text with page, section and item type.
build_canonical cleans each item, concatenates them and records the segment table.
A splitter chunks the canonical text. align assigns spans, pages and section paths, and IDs are computed.
Canonical text, segment table and boundary index go to the document store. Chunks go to the vector DB with span, pages, section path and canonical_hash in the payload.
Query
One vector query returns hits whose payloads carry position and provenance.
One key-value fetch per involved document loads canonical text and boundary index. Documents are immutable, so the fetch can be cached indefinitely.
stitch() merges spans, bridges gaps, snaps to boundaries, orders, applies the token budget and renders labelled passages.
Neighbouring text comes from slicing canonical text, so retrieval needs no second vector query and the LLM never sees text that cleaning removed. Page and section labels come from the segment table, not from layout geometry.
10. Quality and testing
Canonical builder: property tests over random items and separators; every segment range resolves to its item text. Cleaner rules are tested for idempotence and for never removing items the parser typed as body text.
Adapters: round-trip tests per splitter, including splitters that alter whitespace.
Page attribution: chunks inside a page, across a page break and across sections, and printed page labels that differ from PDF indexes.
IDs: golden vectors and schema-version tests.
Stitching: overlapping, adjacent, gap-bridged, footnote-blocked and cross-document cases, plus budget and ordering behaviour.
Benchmarks: stitch latency at corpus scale (done at 1k docs: p95 under 0.1ms in memory, under 0.4ms on SQLite), containment against context-expanding baselines — stand-ins for parent-document and sentence-window retrieval, not the actual LlamaIndex/LangChain implementations — on synthetic and real corpora (done, n=55), and end-to-end answer quality (open: M6.2, LLM-judged).
11. Risks and open questions
Differentiation. Partially resolved; current claims are bounded by sample size. Against a naive baseline with identical retrieval, assembly alone moves synthetic containment 46% to 86% (+36-40% across seeds) — on a corpus designed to exercise exactly these failure modes, so treat it as an upper bound. On the real corpus (n=55) the +13-point lead over naive (84% vs 71%) is expected to survive paired testing. Flow-vs-flow deltas among supachunk (84%), supachunk+expand (87%), sentence-window (80%) and neighbor (80%) are 1-4 queries at n=55 — within a roughly ±10-point 95% interval — so the supported claim is *comparable* containment, not superiority; note too that these baselines are stand-ins, not the actual LlamaIndex/LangChain retrievers. Supported positioning: comparable containment at a fraction of the tokens (229 vs 687), with exact spans, source labels and clean text, on prose documentation, at an 800-token budget. Withheld until evidence exists (M6.1/M6.2): any superiority claim over context-expanding retrievers, any claim about pages/PDFs/furniture on real parser output, any answer-quality claim, and "zero assembly losses" stated without its budget. Also noted: expand_to_budget's +3 points and the budget-counter fix were found on the same 55-query set they are scored on, so they are provisional pending a holdout.
Alignment. Splitters that rewrite text can align ambiguously. Resolved mechanism: exact match, stripped exact match, then token-exact whitespace-flexible matching at a fixed 0.99 confidence; content divergence raises. Benchmarked at 100% success across whitespace-mangling splitters.
Page numbers. PDF index and printed label differ, so the label template must state which it uses. Implemented: printed labels are used only when every touched page carries one, PDF indexes otherwise.
Parser quality. Reading-order and layout errors carry into pages, sections and item types.
Gap bridging. Heuristics need per-corpus tuning and can add irrelevant text. Benchmark evidence: containment plateaus by gap=150 on the synthetic corpus while bridged noise keeps climbing (25% of context at gap=0 to 48% at gap=1200), so conservative defaults stand; explain mode in v0.2 makes it visible per passage.
Label cost. Labels consume tokens, so templates stay compact and the budget counts them. Benchmark evidence: at a 120-token budget containment drops from 86% to 68% because labels plus whole-passage dropping underfill tight budgets (M6.1 restores these rows to the published results block). expand_to_budget addresses the underfill at generous budgets, not the tight-budget penalty.
Footnotes. Tagged and excluded from bridging. Benchmark evidence: footnote-held values show no gain over any baseline (~30% parity, n=10 per category; 40% in an earlier corpus revision), so footnote links are promoted to P1.
Distractor healing. New, from benchmarks: snapping and bridging also complete sentences for wrong-document hits, surfacing competing values the naive flow's fragments hid (confusion 56% vs 38%; 70% with expand_to_budget). Mitigations, cheapest first: sentence-granularity chunks (42% confusion at identical containment in the benchmarks), the admission knobs (landed, default off), and labels attributing every passage in the meantime.
Boilerplate ID collisions. Resolved by ID schema v2: the occurrence ordinal gives identical repeated paragraphs distinct IDs (collisions measured at 0, previously 2.4% of chunks), so ID-keyed upserts keep every location. Remaining caveat, documented: adding or removing an earlier duplicate of the same text shifts the ordinals of later duplicates in that group.
Cleaning over-deletion. A cleaning rule that drops real content is invisible downstream. The default cleaner is conservative, aggressive rules are opt-in profiles, and a cleaning report counts removals per rule.
Scope creep. Features that use neither spans nor the chunk type stay out of the core.
Open (the evidence for the headline claims, sequenced in M6.1/M6.2): the holdout gold set from a different documentation project; paired significance tests for every claimed comparison; the Docling PDF run (pages, furniture and cross-page handling on real parser output); the LLM-judged answer-accuracy metric; and fair-assembly overlap merging in the stand-in baselines. Resolved: package name (supachunk) and license (MIT); document storage colocates with the vector store via caller-supplied clients, with SQLite in core as a standalone fallback; the fuzzy-alignment algorithm (token-exact, whitespace-flexible, fixed 0.99 confidence); the default label template ("[{doc} · p.{pages} · §{section}]"); ID occurrence ordinals (schema v2).
12. Milestones
Note: section 7's P1 is a single bucket while M7-M9 sequence it; reconcile the two before the v0.2 release.
Done
M1: canonical builder with default cleaner, segment table and boundary index. Done.
M2: chunk type, IDs and payload helpers, with golden-vector tests. Done.
M3 (partial): semchunk adapter with exact and fuzzy alignment. Done.
M4 (partial): in-memory, SQLite and MongoDB document stores; stitch() with bridging, snapping, ordering, budgets and labels. Done.
M4.5: comparative benchmark suite (benchmarks/): parallel naive-vs-supachunk flows on MongoDB Atlas Local with voyage-4-nano embeddings, covering containment, cleanliness, confusion, budget, gap and chunk-size sweeps, scale latency, alignment stress and ID stability. Done; found and fixed the fuzzy-confidence bug and produced the P1 items above.
M5: finish M3 and M4 breadth — Chonkie and LangChain adapters; pgvector, Qdrant and Chroma stores, all wrapping caller-supplied clients. Done; one shared contract suite covers all six stores (pgvector against a real Postgres service in CI, Qdrant local mode, Chroma ephemeral), and the Chonkie adapter trusts native offsets only after verifying them against canonical text. Released as v0.1.0.
M6: benchmark rigor. Done: same-cleaner control, ±1-neighbor and sentence-window baselines (stand-ins for parent-document and sentence-window retrieval, not the actual LlamaIndex/LangChain implementations), a sentence-granularity supachunk flow, multi-seed variance, edit-position-controlled ID stability with a content-hash control, a 55-query real-corpus harness with retrieval-vs-assembly miss attribution, and a Docling PDF harness (awaiting a prepared corpus). Raw numbers at n=55: supachunk+expand 87%, supachunk/supachunk-sent 84%, sentence-window/neighbor 80%, naive 71%; supachunk at a third of sentence-window's tokens. Flow-vs-flow orderings are within sampling noise pending M6.1's paired tests. Landed in the library: ID schema v2, admission knobs, expand_to_budget, and a separator-aware default token counter (saturated contexts previously overran budgets by a few tokens).

Next
M6.1: statistical honesty and baseline fairness — no new features until the existing numbers are sound.
Paired significance tests (McNemar or paired bootstrap on per-query outcomes) for every comparison the write-ups claim; report intervals; demote any delta that does not survive to "comparable". Expectation: the +13 vs naive survives, the flow-vs-flow deltas do not.
Fair-assembly baselines: merge and dedupe overlapping ±2 sentence windows and ±1 neighbor expansions before budgeting — overlap merging is exactly what stitch() does, so baselines lacking it are weaker than a competent implementation, and sentence-window's 4 assembly misses are partly that artifact.
Attach budgets to claims: restore the tight-budget (120/240-token) rows to the results block and state "zero assembly losses" as "at an 800-token budget" wherever it appears.
Define the retrieval-miss rule and make it straddle-aware: evidence that spans two retrieved units must count as retrieved (stitching reconstructs exactly those cases); state the rule in the benchmarks README.
Holdout discipline: author a fresh gold set from a different documentation project, used once for final numbers. Defaults for relative_score_floor and expand_to_budget are chosen on the existing dev sets (synthetic + FastAPI) and validated on the holdout; nothing tuned on the evaluation set ships as a default. The floor sweep run on the distractor-built synthetic corpus must be re-run on real holdout data before any recommended value is documented.

M6.2: the unevidenced core claims — pages, PDFs and answer quality.
Run the Docling PDF corpus: install docling, prepare 5-10 permissively licensed PDFs with page-anchored gold evidence, and measure page labels, furniture cleaning and cross-page handling on real parser output. These are the product's headline claims and are currently tested only on synthetic data.
LLM-judged end-to-end answer accuracy (opt-in, env-gated judge): containment proves evidence arrived, not that a model answers correctly. This gates two things — whether confusion (56% default, 70% with expand, vs 38% naive) actually damages answers, and whether expand_to_budget deserves to be recommended at all.

M7: benchmark-driven stitch() hardening — footnote links (every flow stuck at ~30% parity on footnote-held values) and explain mode; widen fuzzy alignment toward content-normalizing splitters (currently loud failure by design). Admission knobs are already in.
M8: agent and retrieval ergonomics — label handles, passage resolver tool, citation validation.
M9: embed-model profiles, chunk lint, embed/LLM text templating and span-based dedup. Release v0.2.
