"""``li-automerge`` arm: LlamaIndex ``HierarchicalNodeParser`` +
``AutoMergingRetriever`` — leaf hits merged into parents when enough
siblings hit.

Vendor path as documented: the whole node hierarchy lives in the docstore,
the vector index holds leaf nodes only, and ``AutoMergingRetriever`` wraps a
``VectorIndexRetriever`` over the leaves. Only budget packing is ours.
"""

from __future__ import annotations

import time
from typing import Any

from h2h.arms.wrappers import llama_index_embedding
from h2h.packing import BudgetPacker
from h2h.types import ArmResult, BuildStats, Embedder, Passage, PreparedCorpus, RetrievedUnit

DOC_ID_KEY = "h2h_doc_id"


class LlamaIndexAutoMergeArm:
    id = "li-automerge"

    def __init__(self) -> None:
        self._retriever: Any = None
        self._leaf_retriever: Any = None
        self._params: dict[str, Any] = {}

    def build(
        self, corpus: PreparedCorpus, embedder: Embedder, params: dict[str, Any]
    ) -> BuildStats:
        from llama_index.core import Document, StorageContext, VectorStoreIndex
        from llama_index.core.node_parser import HierarchicalNodeParser, get_leaf_nodes
        from llama_index.core.retrievers import AutoMergingRetriever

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
        parser = HierarchicalNodeParser.from_defaults(
            chunk_sizes=list(params.get("chunk_sizes", [2048, 512, 128])),
            chunk_overlap=int(params.get("chunk_overlap", 20)),  # vendor default
        )
        nodes = parser.get_nodes_from_documents(documents)
        leaves = get_leaf_nodes(nodes)
        storage_context = StorageContext.from_defaults()
        storage_context.docstore.add_documents(nodes)  # the whole hierarchy
        index = VectorStoreIndex(
            leaves, embed_model=llama_index_embedding(embedder), storage_context=storage_context
        )
        self._leaf_retriever = index.as_retriever(similarity_top_k=int(params.get("k", 6)))
        self._retriever = AutoMergingRetriever(
            self._leaf_retriever,
            storage_context,
            simple_ratio_thresh=float(params.get("simple_ratio_thresh", 0.5)),
        )
        return BuildStats(embedded_units=len(leaves), build_seconds=time.monotonic() - started)

    def retrieve(self, query: str, budget_tokens: int) -> ArmResult:
        if self._retriever is None:
            raise RuntimeError("arm li-automerge not built")
        t0 = time.monotonic()
        # Leaf hits are the retrieval record (M4/M5 attribution)...
        leaf_hits = self._leaf_retriever.retrieve(query)
        retrieved = [
            RetrievedUnit(
                doc_id=h.node.metadata.get(DOC_ID_KEY, ""),
                text=h.node.get_content(),
                locator=i,
                score=float(h.score or 0.0),
            )
            for i, h in enumerate(leaf_hits)
        ]
        # ...and the auto-merging retriever produces what the arm assembles.
        merged = self._retriever.retrieve(query)
        t1 = time.monotonic()
        passages = [
            Passage(text=n.node.get_content(), doc_id=n.node.metadata.get(DOC_ID_KEY, ""))
            for n in sorted(merged, key=lambda n: -(n.score or 0.0))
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
