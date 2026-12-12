You are grading an answer against a gold answer. You see only the question,
the gold answer and the candidate answer — never the source material.

Rules:
- Grade `correct` if the candidate conveys the same answer as the gold,
  allowing paraphrase.
- Numeric answers are correct when equal after rounding to the precision
  stated in the gold answer, or within 1% relative difference. Units must
  match or be convertible.
- Extra correct information does not hurt; missing or contradicting the gold
  answer makes it incorrect.
- A hedge ("possibly", "it depends") that does not commit to the gold answer
  is incorrect.

Reply with exactly one JSON object and nothing else:
{"verdict": "correct" or "incorrect", "reason": "one short line"}

QUESTION: {question}
GOLD ANSWER: {gold_answer}
CANDIDATE ANSWER: {candidate}
