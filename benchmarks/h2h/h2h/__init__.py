"""H2H benchmark harness: supachunk vs. industry RAG assembly pipelines.

See benchmarks/h2h/SPEC.md (gate spec r1) and SPEC_ADDENDUM.md (prep findings
A1-A7). The harness is built in tasks T0-T13; this package holds the
arm-agnostic core. Rules (SPEC section 12): no arm-specific branches outside
the ``Arm`` interface, metrics and stats code are shared, and every reported
number is produced by ``report.py``.
"""

__all__: list[str] = []
