import hashlib
import json
import random
from collections.abc import Iterator, Mapping
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import date
from functools import partial
from pathlib import Path
from typing import Any

from faker import Faker

from generator import noise
from generator.contract import (
    CONTRACT_EXPECTED_ISSUES,
    contract_context,
    contract_truth,
    make_contract,
    pick_defects,
)
from generator.model import EXPECTED_ISSUES, Defect, Party, Variant, invoice_truth
from generator.profiles import PROFILES, Profile
from generator.render import (
    DOCUMENT_TEMPLATES,
    TEMPLATES,
    InvoiceTemplate,
    invoice_context,
    other_context,
    reference_context,
    render_pdf,
)
from generator.spec import contract_reference, make_invoice, make_party

GENERATOR_VERSION = 4

DEFAULT_PROFILES = {"ru": 0.45, "by": 0.15, "en": 0.2, "de": 0.2}
DEFAULT_VARIANTS = {Variant.TEXT: 0.5, Variant.SCAN: 0.35, Variant.PHOTO: 0.15}
CONTRACT = "contract"
DOCUMENT_TYPES = (*DOCUMENT_TEMPLATES, CONTRACT)


@dataclass(frozen=True)
class Options:
    count: int
    seed: int
    reference_date: date
    profiles: Mapping[str, float] = field(default_factory=lambda: DEFAULT_PROFILES)
    variants: Mapping[Variant, float] = field(default_factory=lambda: DEFAULT_VARIANTS)
    defect_rate: float = 0.25
    other_rate: float = 0.05
    mixed_rate_share: float = 0.25
    max_lines: int = 40
    # With a pool, suppliers repeat across samples and keep their profile, details and template.
    supplier_pool: int = 0
    # Weights of document types besides "invoice" (act, upd, waybill, contract); only Russian
    # profiles have them. Empty keeps the random stream, and so existing datasets, unchanged.
    document_types: Mapping[str, float] = field(default_factory=dict)
    # Share of Russian-language financial documents that name the contract they are issued under.
    contract_reference_rate: float = 0.0


@dataclass(frozen=True)
class Sample:
    id: str
    filename: str
    data: bytes
    truth: dict[str, Any]


def sample_seed(seed: int, index: int) -> int:
    """Each sample has its own seed, so it does not change when the dataset size changes."""
    digest = hashlib.sha256(f"{seed}:{index}".encode()).digest()
    return int.from_bytes(digest[:4]) >> 1  # fits a C int (OpenCV seeds)


def _pick[T](rng: random.Random, weights: Mapping[T, float]) -> T:
    return rng.choices(list(weights), weights=list(weights.values()))[0]


def _printed(truth: dict[str, Any], doc_type: str) -> dict[str, Any]:
    if doc_type != "invoice":  # these layouts print no bank details
        truth["supplier"]["bank_account"] = None
    return truth


def _output(pdf: bytes, variant: Variant, seed: int) -> tuple[Variant, bytes, str]:
    if variant is Variant.PHOTO and noise.page_count(pdf) > 1:
        variant = Variant.SCAN  # a phone photo shows one page
    match variant:
        case Variant.TEXT:
            return variant, pdf, "pdf"
        case Variant.SCAN:
            return variant, noise.scan_pdf(pdf, seed), "pdf"
        case Variant.PHOTO:
            return variant, noise.photo_jpeg(pdf, seed), "jpg"


@dataclass(frozen=True)
class PoolSupplier:
    profile: Profile
    party: Party
    template: str


def make_pool_supplier(options: Options, index: int) -> PoolSupplier:
    seed = sample_seed(options.seed, -1 - index)
    rng = random.Random(seed)
    profile = PROFILES[_pick(rng, options.profiles)]
    fake = Faker(profile.faker_locale)
    fake.seed_instance(seed)
    return PoolSupplier(
        profile, make_party(fake, rng, profile, supplier=True), rng.choice(sorted(TEMPLATES))
    )


def make_sample(index: int, options: Options) -> Sample:
    seed = sample_seed(options.seed, index)
    rng = random.Random(seed)
    pool_supplier: PoolSupplier | None = None
    if options.supplier_pool:
        pool_supplier = make_pool_supplier(options, rng.randrange(options.supplier_pool))
        profile = pool_supplier.profile
    else:
        profile = PROFILES[_pick(rng, options.profiles)]
    fake = Faker(profile.faker_locale)
    fake.seed_instance(seed)
    variant = _pick(rng, options.variants)
    sample_id = f"{index:05d}"

    if rng.random() < options.other_rate:
        pdf = render_pdf("other", other_context(fake, profile, rng, options.reference_date))
        truth: dict[str, Any] = {
            "doc_type": "other",
            "invoice": None,
            "expected_issues": ["not_invoice"],
            "template": "other",
            "defects": [],
        }
    else:
        template = TEMPLATES[
            pool_supplier.template if pool_supplier else rng.choice(sorted(TEMPLATES))
        ]
        doc_type = "invoice"
        if options.document_types and profile.language == "ru":
            weights = {"invoice": max(0.0, 1 - sum(options.document_types.values()))}
            doc_type = _pick(rng, weights | dict(options.document_types))
            if doc_type in DOCUMENT_TEMPLATES:
                template = DOCUMENT_TEMPLATES[doc_type]
        if doc_type == CONTRACT:
            truth, pdf = _contract_sample(fake, rng, profile, options)
        else:
            truth, pdf = _invoice_sample(
                fake, rng, profile, template, options, pool_supplier=pool_supplier, seed=seed
            )
    variant, data, ext = _output(pdf, variant, seed)

    filename = f"samples/{sample_id}.{ext}"
    return Sample(
        id=sample_id,
        filename=filename,
        data=data,
        truth={
            "id": sample_id,
            "file": filename,
            "profile": profile.key,
            "variant": str(variant),
            "pages": noise.page_count(pdf),
            "seed": seed,
        }
        | truth,
    )


def _invoice_sample(
    fake: Faker,
    rng: random.Random,
    profile: Profile,
    template: InvoiceTemplate,
    options: Options,
    *,
    pool_supplier: PoolSupplier | None,
    seed: int,
) -> tuple[dict[str, Any], bytes]:
    defects: list[Defect] = []
    if rng.random() < options.defect_rate:
        allowed = [
            d
            for d in Defect
            if (d is not Defect.INVALID_TAX_ID or profile.has_checksum)
            and (d is not Defect.DUE_BEFORE_ISSUE or template.doc_type == "invoice")
        ]
        defects.append(rng.choice(allowed))
    invoice = make_invoice(
        fake,
        rng,
        profile,
        options.reference_date,
        max_lines=options.max_lines,
        mixed_rates=template.per_line_rate and rng.random() < options.mixed_rate_share,
        defects=defects,
        supplier=pool_supplier.party if pool_supplier else None,
    )
    if template.doc_type != "invoice":
        invoice = replace(invoice, due_date=None)
    reference: dict[str, Any] = {}
    # A separate stream: turning references on leaves the rest of each sample unchanged.
    reference_rng = random.Random(f"{seed}:contract-reference")
    if profile.language == "ru" and reference_rng.random() < options.contract_reference_rate:
        number, signed = contract_reference(reference_rng, invoice.issue_date)
        invoice = replace(invoice, contract_number=number, contract_date=signed)
        reference = reference_context(invoice, template, reference_rng)
    pdf = render_pdf(template.name, invoice_context(invoice, template, profile, rng, reference))
    truth = {
        "doc_type": template.doc_type,
        "invoice": _printed(invoice_truth(invoice, template.columns), template.doc_type),
        "expected_issues": [EXPECTED_ISSUES[d] for d in defects],
        "template": template.name,
        "defects": [str(d) for d in defects],
    }
    return truth, pdf


def _contract_sample(
    fake: Faker, rng: random.Random, profile: Profile, options: Options
) -> tuple[dict[str, Any], bytes]:
    defects = pick_defects(rng) if rng.random() < options.defect_rate else []
    contract = make_contract(fake, rng, profile, options.reference_date, defects)
    pdf = render_pdf(CONTRACT, contract_context(contract, rng, profile))
    truth = {
        "doc_type": CONTRACT,
        "invoice": None,
        "contract": contract_truth(contract),
        "expected_issues": [CONTRACT_EXPECTED_ISSUES[d] for d in defects],
        "template": CONTRACT,
        "defects": [str(d) for d in defects],
    }
    return truth, pdf


def _samples(options: Options, workers: int) -> Iterator[Sample]:
    build = partial(make_sample, options=options)
    if workers <= 1:
        yield from map(build, range(options.count))
        return
    with ProcessPoolExecutor(workers) as pool:
        yield from pool.map(build, range(options.count), chunksize=4)


def generate(options: Options, out_dir: Path, workers: int = 1) -> list[dict[str, Any]]:
    """Writes `samples/`, `manifest.jsonl` (ground truth per sample) and `dataset.json`."""
    (out_dir / "samples").mkdir(parents=True, exist_ok=True)
    truths = []
    for sample in _samples(options, workers):
        (out_dir / sample.filename).write_bytes(sample.data)
        truths.append(sample.truth)
    with (out_dir / "manifest.jsonl").open("w", encoding="utf-8") as manifest:
        for truth in truths:
            manifest.write(json.dumps(truth, ensure_ascii=False) + "\n")
    meta = {
        "generator_version": GENERATOR_VERSION,
        "count": options.count,
        "seed": options.seed,
        "reference_date": options.reference_date.isoformat(),
        "profiles": dict(options.profiles),
        "variants": {str(k): v for k, v in options.variants.items()},
        "defect_rate": options.defect_rate,
        "other_rate": options.other_rate,
        "supplier_pool": options.supplier_pool,
        "document_types": dict(options.document_types),
        "contract_reference_rate": options.contract_reference_rate,
    }
    (out_dir / "dataset.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return truths
