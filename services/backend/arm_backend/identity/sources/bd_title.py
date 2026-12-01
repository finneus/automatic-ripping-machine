"""Blu-ray BDMT disc-title hints (tier 4): the studio's disc name and set
position, sent by the ripper on ScanResult.bd_meta."""

from __future__ import annotations

from typing import Any

from arm_common import DiscType
from arm_common.schemas import BdDiscMeta
from arm_common.schemas.identity import JobClaim, SourceClaims

from arm_backend.identity.sources.base import Capability, JobContext
from arm_backend.identity.sources.label_parser import LabelHints, parse_label


class BdTitleSource:
    id = "bd_title"
    capability = Capability.DISC_HINT

    def applies_to(self, ctx: JobContext) -> str | None:
        if ctx.scan.disc_type != DiscType.BLURAY:
            return "not a Blu-ray"
        if ctx.scan.bd_meta is None:
            return "no BDMT disc title"
        if not _names_the_disc(parse_label(ctx.scan.bd_meta.name)):
            return "BDMT disc name names no title"
        return None

    def inputs(self, ctx: JobContext) -> dict[str, Any]:
        meta = ctx.scan.bd_meta
        return {} if meta is None else {k: v for k, v in meta.model_dump().items() if v is not None}

    def run(self, ctx: JobContext) -> SourceClaims:
        meta = ctx.scan.bd_meta
        assert meta is not None  # applies_to guarantees it
        hints = parse_label(meta.name)
        fields: dict[str, Any] = {}
        if hints.season is not None:
            fields["season"] = hints.season
        disc, total = _set_position(meta, hints)
        if disc is not None:
            fields["disc_number"] = disc
        if total is not None:
            fields["disc_total"] = total
        if hints.title and not hints.part_marker_only:
            fields["title"] = hints.title
        return SourceClaims(run_at=ctx.now, status="ok", inputs=self.inputs(ctx), job=JobClaim(**fields))


def _set_position(meta: BdDiscMeta, hints: LabelHints) -> tuple[int | None, int | None]:
    """The disc's (number, total) in its set. The BDMT set position wins,
    unless the name names a disc beyond the BDMT total: then that position is
    a placeholder (studios stamp `1 of 1` on every disc of a box) and the
    name's own disc / total markers are used instead."""
    if hints.disc_number is not None and meta.num_sets is not None and hints.disc_number > meta.num_sets:
        return hints.disc_number, hints.disc_total
    disc = meta.set_number if meta.set_number is not None else hints.disc_number
    total = meta.num_sets if meta.num_sets is not None else hints.disc_total
    return disc, total


def _names_the_disc(hints: LabelHints) -> bool:
    """True when the disc name carries a title or a season / disc marker; a name like "Blu-ray" carries none, and its
    set position is the template's too."""
    return bool(hints.title) or hints.season is not None or hints.disc_number is not None


BD_TITLE = BdTitleSource()
