You are drafting benchmark questions for retrieval evaluation. You are given
one EVIDENCE sentence from a documentation corpus, with its surrounding
context. Propose exactly one question that this evidence answers, and a short
answer.

Hard rules:

- The question must be answerable from the EVIDENCE alone; the context is
  only to help you understand it.
- The answer must be at most 15 words, factual, and directly supported by
  the EVIDENCE.
- Do not reuse any 6 consecutive words of the EVIDENCE in the question.
- Do not reference "the document", "the text", "this section" or similar.
- Write the question as a user would ask it, standalone, with the subject
  named explicitly (no "it"/"this").

Reply with exactly one JSON object and nothing else:
{"query": "...", "answer": "..."}

DOCUMENT: {doc_id}
CONTEXT BEFORE: {context_prev}
EVIDENCE: {evidence}
CONTEXT AFTER: {context_next}
