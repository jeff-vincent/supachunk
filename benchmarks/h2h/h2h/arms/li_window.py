"""``li-window`` arm: LlamaIndex ``SentenceWindowNodeParser`` +
``MetadataReplacementPostProcessor`` — the vendor sentence-window retriever.

Vendor path as documented: one embedding per sentence (window and original
text in metadata, excluded from embedding by the parser), retrieval over the
framework's default in-memory ``SimpleVectorStore``, and each retrieved
sentence replaced by its window at query time. Only budget packing is ours
(the vendor has no budget mechanism; SPEC 3.1).
"""

from __future__ import annotations

import time
from typing import Any

from h2h.arms.wrappers import llama_index_embedding
from h2h.packing import BudgetPacker
from h2h.types import ArmResult, BuildStats, Embedder, Passage, PreparedCorpus, RetrievedUnit

DOC_ID_KEY = "h2h_doc_id"


class LlamaIndexWindowArm:
    id = "li-window"

    def __init__(self) -> None:
        self._retriever: Any = None
        self._postprocessor: Any = None
        self._params: dict[str, Any] = {}

    def build(
        self, corpus: PreparedCorpus, embedder: Embedder, params: dict[str, Any]
    ) -> BuildStats:
        from llama_index.core import Document, VectorStoreIndex
        from llama_index.core.node_parser import SentenceWindowNodeParser
        from llama_index.core.postprocessor import MetadataReplacementPostProcessor

        started = time.monotonic()
        self._params = dict(params)
        documents = [
            Document(
                text=doc.raw_text,
                metadata={DOC_ID_KEY: doc.doc_id},
                excluded_embed_metadata_keys=[DOC_ID_KEY],
                excluded_llm_metadata_keys=[DOC_ID_KEY],
            )
            for doc in corpus  # type: ignore[attr-defined]
        ]
        parser = SentenceWindowNodeParser.from_defaults(
            window_size=int(params.get("window_size", 3)),
            window_metadata_key="window",
            original_text_metadata_key="original_text",
        )
        nodes = parser.get_nodes_from_documents(documents)
        index = VectorStoreIndex(nodes, embed_model=llama_index_embedding(embedder))
        self._retriever = index.as_retriever(similarity_top_k=int(params.get("k", 5)))
        self._postprocessor = MetadataReplacementPostProcessor(target_metadata_key="window")
        return BuildStats(embedded_units=len(nodes), build_seconds=time.monotonic() - started)

    def retrieve(self, query: str, budget_tokens: int) -> ArmResult:
        if self._retriever is None:
            raise RuntimeError("arm li-window not built")
        t0 = time.monotonic()
        hits = self._retriever.retrieve(query)
        t1 = time.monotonic()
        retrieved = [
            RetrievedUnit(
                doc_id=h.node.metadata.get(DOC_ID_KEY, ""),
                text=h.node.metadata.get("original_text", h.node.get_content()),
                locator=i,
                score=float(h.score or 0.0),
            )
            for i, h in enumerate(hits)
        ]
        replaced = self._postprocessor.postprocess_nodes(hits)
        passages = [
            Passage(text=n.node.get_content(), doc_id=n.node.metadata.get(DOC_ID_KEY, ""))
            for n in replaced
        ]
        packer = BudgetPacker(
            self._params.get("packer", "whole"), header=self._params.get("header", "none")
        )
        packed = packer.pack(passages, budget_tokens)
        t2 = time.monotonic()
        return ArmResult(
            context=packed.context,
            passages=packed.passages,
            retrieved=retrieved,
            timings={"search_s": t1 - t0, "assemble_s": t2 - t1},
        )
