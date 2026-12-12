"""``lc-parent`` arm: LangChain ``ParentDocumentRetriever``
(``langchain_classic``; legacy in 1.x, still widely deployed — labelled
legacy in reports).

Vendor path as documented: children are embedded into ``InMemoryVectorStore``
through the shared cache, parents live in ``InMemoryStore``; a child hit
returns its parent chunk (or the whole document when ``parent_tokens`` is
null). The vendor retriever returns parents without scores, in child-hit
order; child-hit scores from the vector store are the retrieval record.
"""

from __future__ import annotations

import time
from typing import Any

from h2h.arms.base import token_splitter
from h2h.arms.wrappers import langchain_embedding
from h2h.packing import BudgetPacker
from h2h.types import ArmResult, BuildStats, Embedder, Passage, PreparedCorpus, RetrievedUnit

DOC_ID_KEY = "h2h_doc_id"


class LangChainParentArm:
    id = "lc-parent"

    def __init__(self) -> None:
        self._retriever: Any = None
        self._vectorstore: Any = None
        self._params: dict[str, Any] = {}

    def build(
        self, corpus: PreparedCorpus, embedder: Embedder, params: dict[str, Any]
    ) -> BuildStats:
        from langchain_classic.retrievers import ParentDocumentRetriever
        from langchain_core.documents import Document
        from langchain_core.stores import InMemoryStore
        from langchain_core.vectorstores import InMemoryVectorStore

        started = time.monotonic()
        self._params = dict(params)
        child_splitter = token_splitter(int(params.get("child_tokens", 256)))
        parent_tokens = params.get("parent_tokens", 2000)
        parent_splitter = token_splitter(int(parent_tokens)) if parent_tokens else None
        self._vectorstore = InMemoryVectorStore(embedding=langchain_embedding(embedder))
        self._retriever = ParentDocumentRetriever(
            vectorstore=self._vectorstore,
            docstore=InMemoryStore(),
            child_splitter=child_splitter,
            parent_splitter=parent_splitter,
            search_kwargs={"k": int(params.get("k", 5))},
        )
        documents = [
            Document(page_content=doc.raw_text, metadata={DOC_ID_KEY: doc.doc_id})
            for doc in corpus  # type: ignore[attr-defined]
        ]
        self._retriever.add_documents(documents)
        embedded = len(self._vectorstore.store)
        return BuildStats(embedded_units=embedded, build_seconds=time.monotonic() - started)

    def retrieve(self, query: str, budget_tokens: int) -> ArmResult:
        if self._retriever is None:
            raise RuntimeError("arm lc-parent not built")
        t0 = time.monotonic()
        child_hits = self._vectorstore.similarity_search_with_score(
            query, k=int(self._params.get("k", 5))
        )
        retrieved = [
            RetrievedUnit(
                doc_id=doc.metadata.get(DOC_ID_KEY, ""),
                text=doc.page_content,
                locator=i,
                score=float(score),
            )
            for i, (doc, score) in enumerate(child_hits)
        ]
        parents = self._retriever.invoke(query)
        t1 = time.monotonic()
        passages = [
            Passage(text=doc.page_content, doc_id=doc.metadata.get(DOC_ID_KEY, ""))
            for doc in parents  # vendor order: first child hit's parent first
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
