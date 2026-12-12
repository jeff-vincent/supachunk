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
- To document at T5: splitter params, length function, and the packer used.

## li-window — LlamaIndex `SentenceWindowNodeParser`

- Package: `llama-index-core==0.14.26`.
- Imports: `llama_index.core.node_parser.SentenceWindowNodeParser`,
  `llama_index.core.postprocessor.MetadataReplacementPostProcessor`,
  `llama_index.core.vector_stores.SimpleVectorStore`.
- Verified signature: `SentenceWindowNodeParser.from_defaults(window_size=3,
  window_metadata_key="window", original_text_metadata_key="original_text", ...)`.
- To document at T6: embedding-class wrapper, retriever wiring, packer.

## li-automerge — LlamaIndex `HierarchicalNodeParser` + `AutoMergingRetriever`

- Package: `llama-index-core==0.14.26`.
- Imports: `llama_index.core.node_parser.HierarchicalNodeParser`,
  `llama_index.core.node_parser.get_leaf_nodes`,
  `llama_index.core.retrievers.AutoMergingRetriever`.
- Verified: `AutoMergingRetriever(vector_retriever, storage_context,
  simple_ratio_thresh=0.5, ...)` needs a `VectorIndexRetriever` over leaf nodes
  and a `StorageContext` whose docstore holds the whole node hierarchy.

## lc-parent — LangChain `ParentDocumentRetriever` (legacy in 1.x)

- Package: `langchain-classic==1.1.0` (moved out of `langchain` in 1.0).
- Import: `langchain_classic.retrievers.ParentDocumentRetriever`; takes
  `vectorstore`, `docstore`, `child_splitter`, `parent_splitter`,
  `search_kwargs`. Vector store: `langchain_core.vectorstores.InMemoryVectorStore`.
- Reported as the pattern's reference implementation, labelled legacy.

## docling-hybrid — Docling parse + `HybridChunker`

- Packages: `docling==2.158.0`, `docling-core==2.110.0`.
- Import: `docling_core.transforms.chunker.hybrid_chunker.HybridChunker`
  (fields: `tokenizer`, `merge_peers`, `repeat_table_header`,
  `omit_header_on_overflow`, `always_emit_headings`; methods `chunk`,
  `contextualize`, `serialize`). `max_tokens` is carried by the tokenizer
  object, not a top-level field.
- Docling provenance pages are **one-indexed**; the adapter converts to the
  harness's zero-indexed pages.
