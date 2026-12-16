import math
import re
import statistics
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.modules.evals.schemas import FieldError, GroupMetrics, RunSummary
from app.modules.extraction.public import FINANCIAL_TYPES, Contract, DocType, Invoice, Penalty

COST_QUANTUM = Decimal("0.000001")
RATIO_DIGITS = 4
P95 = 0.95
AUTO = "auto"

type FieldValue = str | Decimal | date | int  # bool is an int
type Document = Invoice | Contract

# Free text the model paraphrases; risk flags are scored through the issues they raise.
_CONTRACT_FREE_TEXT = frozenset(
    {"subject", "payment_terms", "jurisdiction", "role", "text", "risk_flags"}
)
# Values the contract rules treat exactly like null.
_CONTRACT_NULL_LIKE: dict[str, object] = {"auto_renewal": False, "unilateral_termination": "none"}

_QUOTES = str.maketrans(dict.fromkeys("«»„“”‟″", '"') | dict.fromkeys("‘’‚‛′", "'"))
_LINE_INDEX = re.compile(r"\[\d+\]")


def normalize_text(value: str) -> str:
    """OCR and models differ in quote styles, spacing and case; none of it is a data error."""
    text = unicodedata.normalize("NFKC", value).translate(_QUOTES)
    return " ".join(text.split()).casefold()


def flatten(document: Document | None) -> dict[str, FieldValue]:
    """Non-null fields by path: `supplier.name`, `lines[0].net_amount`, `penalties[0].payer`..."""
    if document is None:
        return {}
    is_contract = isinstance(document, Contract)
    fields: dict[str, FieldValue] = {}

    def add(prefix: str, values: dict[str, object]) -> None:
        for name, value in values.items():
            if is_contract and (
                name in _CONTRACT_FREE_TEXT or _CONTRACT_NULL_LIKE.get(name) == value
            ):
                continue
            if isinstance(value, dict):
                add(f"{prefix}{name}.", value)
            elif isinstance(value, list):
                for index, item in enumerate(value):
                    add(f"{prefix}{name}[{index}].", item)
            elif isinstance(value, str | Decimal | date | int):
                fields[f"{prefix}{name}"] = value

    add("", document.model_dump())
    return fields


def values_equal(expected: FieldValue | None, actual: FieldValue | None) -> bool:
    if expected is None or actual is None:
        return expected is actual
    if isinstance(expected, str) and isinstance(actual, str):
        return normalize_text(expected) == normalize_text(actual)
    return expected == actual


def compare_documents(
    expected: Document | None, actual: Document | None
) -> tuple[int, list[FieldError]]:
    """Returns the number of compared fields and the wrong ones.

    Fields null on both sides are not counted; lines are compared by position, penalties by value.
    """
    if isinstance(expected, Contract) and isinstance(actual, Contract):
        actual = actual.model_copy(
            update={"penalties": align_penalties(expected.penalties, actual.penalties)}
        )
    want, got = flatten(expected), flatten(actual)
    paths = list(want) + [path for path in got if path not in want]
    errors = [
        FieldError(path=path, expected=_show(want.get(path)), actual=_show(got.get(path)))
        for path in paths
        if not values_equal(want.get(path), got.get(path))
    ]
    return len(paths), errors


def align_penalties(expected: Sequence[Penalty], actual: Sequence[Penalty]) -> list[Penalty]:
    """Reorders `actual` so each penalty equal to an expected one sits at that one's index.

    The order of clauses carries no data, and one skipped clause would otherwise shift every
    later penalty into a mismatch. The rest keep their order in the free slots.
    """
    remaining = list(actual)
    slots: list[Penalty | None] = []
    for want in expected:
        match = next((p for p in remaining if _penalty_key(p) == _penalty_key(want)), None)
        if match is not None:
            remaining.remove(match)
        slots.append(match)
    unmatched = iter(remaining)
    # An empty penalty flattens to nothing, so a gap scores as missing fields, not as a shift.
    aligned = [slot if slot is not None else next(unmatched, Penalty()) for slot in slots]
    return aligned + list(unmatched)


def _penalty_key(penalty: Penalty) -> tuple[object, ...]:
    return (penalty.payer, penalty.rate_percent, penalty.period, penalty.cap_percent)


def _show(value: FieldValue | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return str(value).lower()
    return value.isoformat() if isinstance(value, date) else str(value)


@dataclass(frozen=True)
class SampleScore:
    variant: str | None
    expected_doc_type: DocType
    doc_type: DocType | None
    fields_total: int
    field_errors: list[FieldError]
    expected_issues: list[str]
    issues: list[str]
    # Issues the same checks raise on the ground truth: findings that are not extraction errors.
    truth_issues: list[str]
    decision: str | None  # None when the extraction failed
    expected_decision: str
    cost: Decimal | None
    latency_ms: int | None

    @property
    def failed(self) -> bool:
        return self.decision is None

    @property
    def field_accuracy(self) -> float | None:
        if self.fields_total == 0:
            return None
        return _ratio(self.fields_total - len(self.field_errors), self.fields_total)

    @property
    def exact_match(self) -> bool:
        return not self.failed and self.doc_type == self.expected_doc_type and not self.field_errors

    @property
    def missed_issues(self) -> list[str]:
        return [rule for rule in self.expected_issues if rule not in self.issues]

    @property
    def unexpected_issues(self) -> list[str]:
        """False alarms: raised on the extracted data but not on the ground truth."""
        known = {*self.truth_issues, *self.expected_issues}
        return [rule for rule in dict.fromkeys(self.issues) if rule not in known]


def score_sample(
    *,
    variant: str | None,
    expected_doc_type: DocType,
    expected: Document | None,
    expected_issues: Sequence[str],
    truth_issues: Sequence[str] = (),
    expected_decision: str,
    doc_type: DocType | None,
    document: Document | None,
    issues: Sequence[str],
    decision: str | None,
    cost: Decimal | None = None,
    latency_ms: int | None = None,
) -> SampleScore:
    total, errors = compare_documents(
        _scored(expected_doc_type, expected), _scored(doc_type, document)
    )
    return SampleScore(
        variant=variant,
        expected_doc_type=expected_doc_type,
        doc_type=doc_type,
        fields_total=total,
        field_errors=errors,
        expected_issues=list(expected_issues),
        issues=list(issues),
        truth_issues=list(truth_issues),
        decision=decision,
        expected_decision=expected_decision,
        cost=cost,
        latency_ms=latency_ms,
    )


def _scored(doc_type: DocType | None, document: Document | None) -> Document | None:
    """The data used downstream: none for documents classified as `other`."""
    if doc_type is DocType.CONTRACT:
        return document if isinstance(document, Contract) else None
    return document if doc_type in FINANCIAL_TYPES and isinstance(document, Invoice) else None


def summarize(scores: Sequence[SampleScore]) -> RunSummary:
    expected_issues = sum(len(s.expected_issues) for s in scores)
    missed = Counter(rule for s in scores for rule in s.missed_issues)
    unexpected = Counter(rule for s in scores for rule in s.unexpected_issues)
    field_errors = Counter(
        _LINE_INDEX.sub("[]", error.path) for s in scores for error in s.field_errors
    )
    costs = [s.cost for s in scores if s.cost is not None]
    total_cost = sum(costs, Decimal(0)).quantize(COST_QUANTUM) if costs else None
    latencies = sorted(s.latency_ms for s in scores if s.latency_ms is not None)
    by_variant: dict[str, list[SampleScore]] = defaultdict(list)
    for score in scores:
        by_variant[score.variant or "unknown"].append(score)
    return RunSummary(
        samples=len(scores),
        failed=sum(s.failed for s in scores),
        doc_type_accuracy=_share(scores, lambda s: s.doc_type == s.expected_doc_type),
        field_accuracy=_field_accuracy(scores),
        exact_match_rate=_share(scores, lambda s: s.exact_match),
        stp_rate=_share(scores, lambda s: s.decision == AUTO),
        expected_stp_rate=_share(scores, lambda s: s.expected_decision == AUTO),
        unsafe_auto=sum(s.decision == AUTO and not s.exact_match for s in scores),
        expected_issues=expected_issues,
        detected_issues=expected_issues - missed.total(),
        issue_recall=_ratio(expected_issues - missed.total(), expected_issues),
        missed_issues=dict(missed.most_common()),
        unexpected_issues=dict(unexpected.most_common()),
        field_errors=dict(field_errors.most_common()),
        total_cost=total_cost,
        cost_per_document=(
            (total_cost / len(costs)).quantize(COST_QUANTUM) if total_cost is not None else None
        ),
        latency_ms_mean=round(statistics.fmean(latencies)) if latencies else None,
        latency_ms_p95=latencies[math.ceil(P95 * len(latencies)) - 1] if latencies else None,
        by_variant={
            variant: GroupMetrics(
                samples=len(group),
                field_accuracy=_field_accuracy(group),
                exact_match_rate=_share(group, lambda s: s.exact_match),
                stp_rate=_share(group, lambda s: s.decision == AUTO),
            )
            for variant, group in sorted(by_variant.items())
        },
    )


def _field_accuracy(scores: Iterable[SampleScore]) -> float | None:
    scores = list(scores)
    total = sum(s.fields_total for s in scores)
    return _ratio(total - sum(len(s.field_errors) for s in scores), total)


def _share[T](items: Sequence[T], predicate: Callable[[T], bool]) -> float:
    return _ratio(sum(predicate(item) for item in items), len(items)) or 0.0


def _ratio(part: int, whole: int) -> float | None:
    return round(part / whole, RATIO_DIGITS) if whole else None
