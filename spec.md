Product Spec: Span-Tracked RAG Preprocessing Library
Working title: TBD. Status: draft v0.2. Scope: Python package for RAG ingest and context preprocessing.
1. Summary
A dependency-free Python library that sits between a parser or splitter and a vector store (ingest), and between the vector store and the LLM prompt (context assembly). It gives every chunk a stable identity and an exact position in one canonical text, then uses position to assemble clean, ordered, budgeted context with page and section labels.
The thesis: spans are the spine. Once every chunk records where it sits in the canonical text and which page and section it came from, stitching, labelling, stable IDs and lint follow cheaply and deterministically, with no LLM calls.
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
Deterministic chunk IDs. Hash over normalized chunk text, canonical_hash and schema version. Versioned schema, with golden-vector tests.
Document store. Interface for canonical text, segment table and boundary index keyed by canonical_hash. The primary implementations colocate documents with the chunks: they are instantiated with the caller's existing database client or connection (pgvector, MongoDB Atlas Vector Search, Qdrant, Chroma), so canonical text lives in the same database as the vectors and the core takes no new dependency — it never creates connections itself. An in-memory store serves development and tests, and a standalone SQLite store is the fallback for vector databases that cannot hold document blobs. Documents are immutable.
Boundary index. Sentence, paragraph and heading offsets, and the section tree, computed from canonical text and the segment table.
stitch(). Inputs: retrieved chunks with scores, a document resolver and a policy.
Group by (doc_id, canonical_hash) and union spans.
Bridge gaps under a threshold, capped per passage, never across footnote or page header and footer segments.
Snap outward to sentence or paragraph boundaries.
Order passages by position within a document and by best score across documents.
Enforce a token budget, labels included, by dropping whole passages from the low-score end.
Emit each passage with a label from a configurable template, using a page range, with optional inline page markers at page breaks.
Insert a configurable marker between non-contiguous passages of one document.
Hash check on resolve. A canonical_hash mismatch raises an error.
Zero required dependencies. Python 3.10 or newer, typed, tested on Linux, macOS and Windows.
P1: v0.2
Label handles. Short stable handles such as [1] mapped to chunk IDs and persistable per conversation, so a label still resolves in later turns.
Passage resolver tool. read_passage(label, expand) as a plain function with a JSON schema. It returns canonical text expanded to a boundary, section or neighbours under a hard token cap, so a model can re-read a cited passage with wider context.
Citation validation. Check that labels in a model answer exist in the context that was sent.
Explain mode for stitch(). Per passage, why each chunk was included, bridged or expanded.
Embed-model profiles. Query and passage prefixes, real tokenizer max length and truncation flags. Tokenizers sit behind optional extras.
Chunk lint. Mid-sentence starts, tiny chunks, split tables and unclosed code fences (reusing existing heuristics where possible), plus standalone-ness: dangling references and leading pronouns.
Embed and LLM text templating. Section breadcrumb and title in embed_text without changing display_text.
Span-based dedup. Exact overlap removal at context-assembly time.
P2: later
Document cross-reference links. Detect [12], "see Table 4", "§3.2" and footnote markers at ingest, store typed links between spans, and follow them in stitch() within budget.
Provenance flags at ingest. Injection patterns, secret and PII detection, and cross-document boilerplate.
Span-based retrieval evaluation. Score against source ranges so chunking changes compare fairly; interoperate with SPANCHOR.
Optional bounding-box passthrough. Store parser bboxes on chunks; never compute on them.
Embedding-model migration planning. Which chunks need re-embedding after a model or parameter change.
8. API sketch
from lib import build_canonical, align, stitch, DocStore, Policy, Chunk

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
Benchmarks: stitch latency on a 10k-document corpus, and answer quality against a small-to-big retriever on one real corpus.
11. Risks and open questions
Differentiation. Positional stitching may not clearly beat existing small-to-big retrievers. Mitigation: benchmark before building P1.
Alignment. Splitters that rewrite text can align ambiguously. Mitigation: confidence scores and explicit failure.
Page numbers. PDF index and printed label differ, so the label template must state which it uses.
Parser quality. Reading-order and layout errors carry into pages, sections and item types.
Gap bridging. Heuristics need per-corpus tuning and can add irrelevant text. Mitigation: caps, conservative defaults and explain mode in v0.2.
Label cost. Labels consume tokens, so templates stay compact and the budget counts them.
Footnotes. Tagged and excluded from bridging, but not linked to their reference sentence until P2.
Cleaning over-deletion. A cleaning rule that drops real content is invisible downstream. The default cleaner is conservative, aggressive rules are opt-in profiles, and a cleaning report counts removals per rule.
Scope creep. Features that use neither spans nor the chunk type stay out of the core.
Open: package name, license, the fuzzy-alignment algorithm and the default label template. Resolved: document storage colocates with the vector store via caller-supplied clients; SQLite ships in core as a standalone fallback.
12. Milestones
M1: canonical builder with default cleaner, segment table and boundary index.
M2: chunk type, IDs and payload helpers.
M3: adapters for semchunk, Chonkie and LangChain.
M4: document store and stitch() with labels. Release v0.1.
M5: label handles, passage resolver, citation validation and explain mode.
M6: embed-model profiles, lint and span-based dedup. Release v0.2.
