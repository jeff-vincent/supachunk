# Arm fidelity

For every competitor arm: the vendor documentation URL for the pinned version,
the verified import path, the exact classes used, and **every deviation from
the vendor's documented usage** (SPEC section 12, rule 3). Jeff reviews this
file before the P3 freeze.

Import paths and signatures below were verified by installation at the pinned
versions (see `prep/manifests/corpora.json` and the addendum A6); behavioral
verification happens in T6's toy-document tests.

## Environment deviations from the prep manifest

The prep sandbox verified `langchain-core==1.9.4`, `pypdf==6.17.0`,
`numpy==2.5.4`, `transformers==5.27.1`. This repo's harness pins the versions
already proven in its own benchmark runs (`langchain-core==1.9.3`,
`pypdf==7.3.1`, `numpy==2.5.5`, `transformers==5.27.0`) — same import paths,
re-verified locally at T0. The M6.2 PDF gate ran with `pypdf==7.3.1`, so the
naive PDF arm's input matches the earlier results.

T2 validation on the real FinanceBench data (84/84 PDFs, 189 evidence items,
0 pages out of range — zero-indexing confirmed): strict-folded evidence
reproducibility pymupdf 65.1% (prep audit: 65.1%) and soft@0.8 96.3%/97.4%
(prep: 96.3%/97.4%) match the prep audit exactly; pypdf strict is 55.0% vs
the prep's 53.4%, attributable to the pypdf 7.3.1 vs 6.17.0 difference.
`cryptography==51.0.1` is pinned because several SEC filings are
AES-encrypted (empty password) and pypdf needs it to decrypt them.

## naive — LangChain `RecursiveCharacterTextSplitter`

- Package: `langchain-text-splitters==1.2.0`; import `langchain_text_splitters`.
- Used via `RecursiveCharacterTextSplitter.from_tiktoken_encoder(encoding_name="cl100k_base", ...)`
  so chunk sizes share the budget's token units. Packing: shared `BudgetPacker`
  (the vendor splitter has no budget mechanism).

## li-window — LlamaIndex `SentenceWindowNodeParser`

- Package: `llama-index-core==0.14.26`.
- Docs: https://docs.llamaindex.ai/en/stable/examples/node_postprocessor/MetadataReplacementDemo/
- Imports: `llama_index.core.node_parser.SentenceWindowNodeParser`,
  `llama_index.core.postprocessor.MetadataReplacementPostProcessor`,
  default in-memory `SimpleVectorStore` via `VectorStoreIndex`.
- As documented: `from_defaults(window_size=..., window_metadata_key="window",
  original_text_metadata_key="original_text")`; retrieval over single-sentence
  embeddings; `MetadataReplacementPostProcessor(target_metadata_key="window")`
  replaces each retrieved sentence with its window (toy test asserts this).
- Deviations: the shared `CachedEmbedder` is wrapped as a `BaseEmbedding`
  (parity item 1); a `h2h_doc_id` metadata key is added and excluded from
  embedding and LLM text; budget packing is the shared `BudgetPacker`.

## li-automerge — LlamaIndex `HierarchicalNodeParser` + `AutoMergingRetriever`

- Package: `llama-index-core==0.14.26`.
- Docs: https://docs.llamaindex.ai/en/stable/examples/retrievers/auto_merging_retriever/
- As documented: hierarchy in `StorageContext.from_defaults().docstore`,
  vector index over `get_leaf_nodes(nodes)`, `AutoMergingRetriever(vector
  _retriever, storage_context, simple_ratio_thresh=...)` (toy test asserts a
  merged parent is returned when sibling leaves hit).
- Deviations: as li-window (shared embedder, doc-id metadata, shared packer).
  The leaf retriever is also queried directly for the M4/M5 retrieval record
  (one extra exact in-memory search; does not affect what the arm assembles).

## lc-parent — LangChain `ParentDocumentRetriever` (legacy in 1.x)

- Package: `langchain-classic==1.1.0` (moved out of `langchain` in 1.0).
- Docs: https://python.langchain.com/docs/how_to/parent_document_retriever/
- As documented: `ParentDocumentRetriever(vectorstore=InMemoryVectorStore,
  docstore=InMemoryStore(), child_splitter=..., parent_splitter=...,
  search_kwargs={"k": ...})`; `parent_tokens: null` means whole-document
  parents (no parent splitter). Toy test asserts the parent, not the child,
  is returned.
- Deviations: shared embedder as `Embeddings`; splitters are the shared
  tiktoken-measured recursive splitter; the vendor retriever returns parents
  without scores, so the child-hit scores from
  `vectorstore.similarity_search_with_score` form the retrieval record;
  shared packer. Reported as the pattern's reference implementation,
  labelled legacy.

## docling-hybrid — Docling parse + `HybridChunker`

- Packages: `docling==2.158.0`, `docling-core==2.110.0`.
- Docs: https://docling-project.github.io/docling/concepts/chunking/
- Import: `docling_core.transforms.chunker.hybrid_chunker.HybridChunker`
  (fields: `tokenizer`, `merge_peers`, `repeat_table_header`,
  `omit_header_on_overflow`, `always_emit_headings`; methods `chunk`,
  `contextualize`, `serialize`). `max_tokens` is carried by the tokenizer
  object, not a top-level field — pinned to
  `OpenAITokenizer(cl100k_base, max_tokens=...)` so chunk size shares the
  budget's units (toy test asserts max_tokens is respected).
- Pages come from chunk provenance (`chunk.meta.doc_items[].prov[].page_no`),
  **one-indexed**; the adapter converts to the harness's zero-indexed pages
  (toy test asserts both pages of a two-page document appear zero-indexed).
- Deviations: embedding text is a grid parameter (`raw` chunk text or
  `contextualize(chunk)` per the vendor's RAG guidance); returned text is
  always the contextualized form; conversions are disk-cached as
  `<file>.dldoc.json`; shared embedder, exact index and packer.
