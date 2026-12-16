import os
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Annotated

import typer

from generator.dataset import (
    DEFAULT_PROFILES,
    DEFAULT_VARIANTS,
    DOCUMENT_TYPES,
    Options,
    generate,
)
from generator.model import Variant
from generator.profiles import PROFILES

DEFAULT_OUT = Path(__file__).resolve().parents[1] / "data" / "generated"


def _parse_weights(raw: str) -> dict[str, float]:
    weights = {}
    for part in raw.split(","):
        name, _, value = part.partition("=")
        if name.strip() not in PROFILES:
            raise typer.BadParameter(f"unknown profile {name!r}")
        weights[name.strip()] = float(value or 1)
    return weights


def _parse_shares(raw: str | None) -> dict[str, float]:
    shares: dict[str, float] = {}
    for part in (raw or "").split(","):
        if part.strip():
            name, _, value = part.partition("=")
            if name.strip() not in DOCUMENT_TYPES:
                raise typer.BadParameter(f"unknown document type {name!r}")
            shares[name.strip()] = float(value)
    if sum(shares.values()) > 1:
        raise typer.BadParameter("shares must add up to at most 1")
    return shares


app = typer.Typer(add_completion=False)


@app.command()
def main(
    name: Annotated[str, typer.Option(help="Dataset directory name under data/generated")] = (
        "synthetic"
    ),
    count: Annotated[int, typer.Option(min=1)] = 100,
    seed: Annotated[int, typer.Option()] = 1,
    reference_date: Annotated[
        str | None, typer.Option(help="Latest issue date (ISO), default today")
    ] = None,
    variants: Annotated[
        str | None, typer.Option(help="Comma-separated subset of text,scan,photo")
    ] = None,
    profiles: Annotated[
        str | None, typer.Option(help="Profile weights, e.g. ru=3,by=1 (default: all)")
    ] = None,
    defect_rate: Annotated[float, typer.Option(min=0, max=1)] = 0.25,
    other_rate: Annotated[float, typer.Option(min=0, max=1)] = 0.05,
    suppliers: Annotated[
        int, typer.Option(min=0, help="Reuse this many suppliers across samples (0: all unique)")
    ] = 0,
    document_types: Annotated[
        str | None,
        typer.Option(
            help="Share of act,upd,waybill,contract among Russian samples, e.g. act=0.1,contract=1"
        ),
    ] = None,
    contract_reference_rate: Annotated[
        float,
        typer.Option(
            min=0, max=1, help="Share of Russian-language documents naming their contract"
        ),
    ] = 0.0,
    workers: Annotated[int, typer.Option(min=1)] = max(1, (os.cpu_count() or 2) // 2),
    out: Annotated[Path, typer.Option(help="Base output directory")] = DEFAULT_OUT,
) -> None:
    """Generates synthetic documents with ground truth for extraction evals."""
    selected = DEFAULT_VARIANTS
    if variants:
        keys = {Variant(v.strip()) for v in variants.split(",")}
        selected = {v: w for v, w in DEFAULT_VARIANTS.items() if v in keys}
    options = Options(
        count=count,
        seed=seed,
        reference_date=date.fromisoformat(reference_date) if reference_date else date.today(),
        variants=selected,
        defect_rate=defect_rate,
        profiles=_parse_weights(profiles) if profiles else DEFAULT_PROFILES,
        other_rate=other_rate,
        supplier_pool=suppliers,
        document_types=_parse_shares(document_types),
        contract_reference_rate=contract_reference_rate,
    )
    out_dir = out / name
    truths = generate(options, out_dir, workers)
    summary = Counter(f"{t['profile']}/{t['variant']}/{t['template']}" for t in truths)
    defects = Counter(d for t in truths for d in t["defects"])
    typer.echo(f"{len(truths)} samples in {out_dir}")
    for key, n in sorted(summary.items()):
        typer.echo(f"  {key}: {n}")
    typer.echo(f"defects: {dict(defects) or 'none'}")


if __name__ == "__main__":
    app()
