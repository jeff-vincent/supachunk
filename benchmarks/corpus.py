"""Deterministic synthetic corpus with designed failure modes — for both sides.

Each document describes one industrial product with distinctive vocabulary so
retrieval is discriminative. Every document plants five query targets:

- *midsentence*: one long sentence whose key value sits at the end, so
  word-budget chunkers cut it in half (supachunk should recover via snapping);
- *bridge*: a short generic value sentence sandwiched between two heavily
  product-branded sentences, so its chunk is rarely retrieved directly
  (supachunk should recover via gap bridging);
- *control*: a compact single-sentence fact that fits in one chunk — neither
  flow should have an edge, and any supachunk regression here is a finding;
- *footnote*: the value lives in a footnote that supachunk deliberately never
  bridges into — a designed weakness probing the P2 footnote-linking gap;
- *crosspage*: a sentence split across a page break, where the naive flow
  interleaves page furniture with the answer text.

Noise: every page carries a running header and footer, one page has a
hyphenated line-break artifact, an identical safety warning appears twice per
document, and an identical legal disclaimer appears in every document.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from supachunk import ItemType, ParserItem

HEADER = "ACME INDUSTRIAL SYSTEMS — CONFIDENTIAL"
SAFETY_WARNING = (
    "Always de-energize the equipment and wear rated gloves before opening any "
    "access panel on this unit."
)
DISCLAIMER = (
    "This manual is provided for reference only and may be superseded without "
    "notice; consult the document control system for the active revision."
)

_NAMES = [
    "Orion",
    "Nimbus",
    "Vega",
    "Zephyr",
    "Atlas",
    "Lyra",
    "Sable",
    "Quartz",
    "Ember",
    "Falcon",
]
_UNITS = [
    "pump",
    "compressor",
    "turbine",
    "valve",
    "actuator",
    "gearbox",
    "manifold",
    "injector",
    "condenser",
    "regulator",
]

CATEGORIES = ("midsentence", "bridge", "control", "footnote", "crosspage")


@dataclass(frozen=True)
class BenchQuery:
    text: str
    doc_id: str
    category: str
    required_phrases: tuple[str, ...]  # all must appear in the final context
    confusable_phrases: tuple[str, ...] = ()  # other docs' values for this category
    expected_pages: tuple[int, ...] = ()  # page-anchored gold (PDF corpus)


@dataclass(frozen=True)
class BenchDoc:
    doc_id: str
    product: str
    items: list[ParserItem]
    raw_pages: list[str]


def _filler(rng: random.Random, topic: str) -> str:
    openers = [
        "Routine records for the site are archived quarterly and reviewed by the operations group",
        "General housekeeping around the equipment bay follows the posted facility guidelines",
        "Shift handover notes must summarise any unusual readings observed during the period",
        "Standard lockout procedures apply to all powered equipment in this building",
    ]
    middles = [
        "and discrepancies are escalated through the normal reporting chain",
        "with copies retained by the quality office for later audits",
        "so that trends can be identified before they become failures",
        "and training refreshers are scheduled twice a year for all technicians",
    ]
    return f"{rng.choice(openers)} regarding {topic}, {rng.choice(middles)}."


def _values(i: int, seed: int) -> dict[str, str]:
    base = i + 3 * (seed % 5)
    return {
        "flow": f"{110 + 7 * base} liters per minute",
        "torque": f"{12 + 3 * base} newton meters",
        "interval": f"{250 + 50 * base} operating hours",
        "warranty_code": f"EW-{1000 + 17 * base}",
        "months": f"for {12 + 2 * base} months",
    }


def build_corpus(num_docs: int = 10, seed: int = 7) -> tuple[list[BenchDoc], list[BenchQuery]]:
    rng = random.Random(seed)
    docs: list[BenchDoc] = []
    queries: list[BenchQuery] = []
    all_values = [_values(i, seed) for i in range(num_docs)]

    for i in range(num_docs):
        product = f"{_NAMES[(i + seed) % len(_NAMES)]}-{i + 3} {_UNITS[(i + seed) % len(_UNITS)]}"
        doc_id = f"doc-s{seed}-{i}"
        val = all_values[i]

        intro = (
            f"The {product} is installed in the east wing processing line and is known for "
            f"high per-\nformance operation across a wide range of ambient temperatures, "
            f"which keeps commissioning simple for new sites."
        )
        spec = (
            f"The {product} was benchmarked during site acceptance alongside the legacy units "
            f"it replaces, and after the commissioning engineers completed calibration the "
            f"acceptance log recorded a sustained delivery of {val['flow']}. Quarterly "
            f"performance reviews confirm the acceptance figures in continuous service."
        )
        maint_a = (
            f"Seal replacement on the {product} starts by isolating the {product} supply "
            f"line and verifying that residual pressure at the inlet port has fully dissipated."
        )
        maint_b = f"The fastener beneath the access cover is then tightened to {val['torque']}."
        maint_c = (
            f"Once reassembled, the {product} must pass a leak inspection at the outlet port "
            f"before the {product} supply line is returned to service."
        )
        footnote = (
            f"[1] Torque values assume dry threads; extended warranty registration "
            f"code {val['warranty_code']} applies."
        )
        control = f"Scheduled service for the {product} is due every {val['interval']}."
        crosspage_head = f"Under the standard agreement the {product} warranty remains valid"
        crosspage_tail = (
            f"{val['months']} provided that inspections of the {product} are logged on schedule."
        )

        pages: list[tuple[str, list[tuple[str, ItemType]]]] = [
            (
                "1. Overview",
                [(intro, ItemType.PARAGRAPH), (_filler(rng, "installation"), ItemType.PARAGRAPH)],
            ),
            (
                "2. Specifications",
                [
                    (spec, ItemType.PARAGRAPH),
                    (SAFETY_WARNING, ItemType.PARAGRAPH),
                    (_filler(rng, "benchmarking"), ItemType.PARAGRAPH),
                ],
            ),
            (
                "3. Maintenance",
                [
                    (f"{maint_a} {maint_b} {maint_c}", ItemType.PARAGRAPH),
                    (footnote, ItemType.FOOTNOTE),
                    (SAFETY_WARNING, ItemType.PARAGRAPH),
                ],
            ),
            (
                "4. Operations",
                [
                    (control, ItemType.PARAGRAPH),
                    (_filler(rng, "operations"), ItemType.PARAGRAPH),
                    (crosspage_head, ItemType.PARAGRAPH),
                ],
            ),
            (
                "5. Warranty",
                [(crosspage_tail, ItemType.PARAGRAPH), (DISCLAIMER, ItemType.PARAGRAPH)],
            ),
        ]

        items: list[ParserItem] = []
        raw_pages: list[str] = []
        total = len(pages)
        for page, (heading, body) in enumerate(pages):
            items.append(ParserItem(HEADER, item_type=ItemType.PAGE_HEADER, page_index=page))
            items.append(
                ParserItem(
                    heading,
                    item_type=ItemType.HEADING,
                    page_index=page,
                    page_label=str(page + 1),
                    section_path=(heading,),
                )
            )
            for text, item_type in body:
                items.append(
                    ParserItem(
                        text,
                        item_type=item_type,
                        page_index=page,
                        page_label=str(page + 1),
                        section_path=(heading,),
                    )
                )
            items.append(
                ParserItem(
                    f"Page {page + 1} of {total}", item_type=ItemType.PAGE_FOOTER, page_index=page
                )
            )
            raw_pages.append(
                "\n".join([HEADER, heading, *[t for t, _ in body], f"Page {page + 1} of {total}"])
            )

        docs.append(BenchDoc(doc_id=doc_id, product=product, items=items, raw_pages=raw_pages))

        def confusables(key: str, current: int = i) -> tuple[str, ...]:
            return tuple(v[key] for j, v in enumerate(all_values) if j != current)

        queries.extend(
            [
                BenchQuery(
                    text=(
                        f"What sustained delivery did the acceptance log record for the {product}?"
                    ),
                    doc_id=doc_id,
                    category="midsentence",
                    required_phrases=(val["flow"],),
                    confusable_phrases=confusables("flow"),
                ),
                BenchQuery(
                    text=(
                        f"What torque is applied during seal replacement on the {product} "
                        f"before its leak inspection and return to service?"
                    ),
                    doc_id=doc_id,
                    category="bridge",
                    required_phrases=(val["torque"],),
                    confusable_phrases=confusables("torque"),
                ),
                BenchQuery(
                    text=f"How often is scheduled service due for the {product}?",
                    doc_id=doc_id,
                    category="control",
                    required_phrases=(val["interval"],),
                    confusable_phrases=confusables("interval"),
                ),
                BenchQuery(
                    text=(
                        f"What extended warranty registration code applies to torque work "
                        f"on the {product}?"
                    ),
                    doc_id=doc_id,
                    category="footnote",
                    required_phrases=(val["warranty_code"],),
                    confusable_phrases=confusables("warranty_code"),
                ),
                BenchQuery(
                    text=(
                        f"How long does the {product} warranty remain valid under the "
                        f"standard agreement?"
                    ),
                    doc_id=doc_id,
                    category="crosspage",
                    required_phrases=(val["months"],),
                    confusable_phrases=confusables("months"),
                ),
            ]
        )

    return docs, queries


def edited_copy(doc: BenchDoc) -> BenchDoc:
    """The same document after a realistic edit: one value changed and one
    sentence added early (shifting every later position)."""
    new_items: list[ParserItem] = []
    for item in doc.items:
        text = item.text
        if "sustained delivery of" in text:
            text = text.replace("liters per minute", "liters per minute (revised)")
        if text.startswith(f"The {doc.product} is installed"):
            text = "Revision B of this manual supersedes all earlier copies. " + text
        new_items.append(
            ParserItem(
                text,
                item_type=item.item_type,
                page_index=item.page_index,
                page_label=item.page_label,
                section_path=item.section_path,
            )
        )
    new_raw = [
        page.replace("liters per minute", "liters per minute (revised)").replace(
            f"The {doc.product} is installed",
            "Revision B of this manual supersedes all earlier copies. "
            f"The {doc.product} is installed",
        )
        for page in doc.raw_pages
    ]
    return BenchDoc(doc_id=doc.doc_id, product=doc.product, items=new_items, raw_pages=new_raw)
