"""Supreme Court judgments, training only (2026-12-16 over-caution release), as a fixture-backed snapshot importer.

Each snapshot entry is one page of one ruling: the ruling's metadata, the page's born-digital text (by reference and
sha256) and a page render. Before any page becomes a candidate, every ruling is screened as a whole by
:func:`hocrgen.privacy.court_rulings.screen_ruling` (publication bans, anonymised or initials-only parties, protected
categories, out-of-scope document and case types: the whole ruling is dropped) and page by page (a page naming a minor
is dropped). The screen fails closed: a ruling whose page text is missing or changed is dropped whole.

The source must be training only (``settings.extra.release_scope: training_only``): every candidate carries
``release_scope: training_only`` and the release export refuses it. Nothing from a ruling is published.
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path, PurePosixPath
from typing import Any

from hocrgen.config.loader import ConfigBundle
from hocrgen.config.models import SourceConfig
from hocrgen.core.errors import StageExecutionError
from hocrgen.fetchers.base import StageOptions
from hocrgen.fetchers.snapshot_records import load_snapshot, snapshot_root_setting
from hocrgen.manifests.models import AcquiredAsset, AcquiredItemRecord, AssetReference, CandidateRecord, EnrichedCandidateRecord
from hocrgen.privacy.court_rulings import SCREEN_ID, ScreenResult, screen_ruling
from hocrgen.privacy.training_only import source_is_training_only, training_only_metadata
from hocrgen.utils.hashing import sha256_file
from hocrgen.utils.io import copy_file

COURT_RULINGS_SNAPSHOT_SETTING = "court_rulings_snapshot_root"
RASTER_MEDIA_TYPES = {"image/png", "image/jpeg"}


def court_rulings_snapshot_root(source: SourceConfig, bundle: ConfigBundle) -> Path:
    return snapshot_root_setting(source, bundle, COURT_RULINGS_SNAPSHOT_SETTING)


def court_entry_asset(entry: dict[str, Any]) -> dict[str, Any] | None:
    for file in entry.get("files") or []:
        if file.get("mime_type") in RASTER_MEDIA_TYPES and file.get("local_path") and file.get("sha256"):
            return file
    return None


def court_page_text(entry: dict[str, Any], root: Path) -> str | None:
    """The page's pinned text, or None when it is missing or its sha256 does not match (the screen then fails closed)."""

    text = entry.get("text") or {}
    path = root / str(text.get("local_path", ""))
    if not text.get("local_path") or not path.is_file() or sha256_file(path) != text.get("sha256"):
        return None
    return path.read_text(encoding="utf-8")


def court_entry_exclusion_reasons(entry: dict[str, Any], source: SourceConfig, root: Path) -> list[str]:
    """Per-page checks that do not need the rest of the ruling; the screen runs separately, per ruling."""

    if not source_is_training_only(source):
        return ["court_rulings_require_training_only_source"]
    rights = entry.get("rights") or {}
    if rights.get("license_expression") not in source.rights_strategy.values:
        return ["license_not_in_source_lane"]
    if entry.get("content_type") not in source.allowed_content_types:
        return ["content_type_not_allowed"]
    if not (entry.get("ruling") or {}).get("ruling_id"):
        return ["ruling_id_missing"]
    if court_entry_asset(entry) is None:
        return ["no_raster_asset"]
    return []


RULING_SCREEN_FIELDS = ("document_type", "case_type", "case_name", "parties", "flags", "anonymised")


def _page_index(entry: dict[str, Any]) -> int | None:
    value = (entry.get("page") or {}).get("pdf_page_index")
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _screened_metadata(entry: dict[str, Any]) -> str:
    ruling = entry.get("ruling") or {}
    return json.dumps({key: ruling.get(key) for key in RULING_SCREEN_FIELDS}, ensure_ascii=False, sort_keys=True)


def screen_snapshot(entries: list[dict[str, Any]], root: Path) -> dict[str, ScreenResult]:
    """Screen every ruling of a snapshot. Fails closed: a ruling is dropped whole when any page is unreadable, when two
    rows share a page index or a page index is missing, or when its rows disagree on the screened ruling metadata."""

    by_ruling: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for entry in entries:
        by_ruling[str((entry.get("ruling") or {}).get("ruling_id") or "")].append(entry)
    results: dict[str, ScreenResult] = {}
    for ruling_id, pages in sorted(by_ruling.items()):
        indices = [_page_index(page) for page in pages]
        if None in indices or len(set(indices)) != len(indices):
            results[ruling_id] = ScreenResult(ruling_id=ruling_id or "?", drop_reason="duplicate_page_index")
            continue
        if len({_screened_metadata(page) for page in pages}) != 1:
            results[ruling_id] = ScreenResult(ruling_id=ruling_id or "?", drop_reason="inconsistent_ruling_metadata")
            continue
        texts = {index: court_page_text(page, root) for index, page in zip(indices, pages)}
        ruling = dict(pages[0].get("ruling") or {})
        if not ruling_id or any(text is None for text in texts.values()):
            results[ruling_id] = screen_ruling(ruling, {})
        else:
            results[ruling_id] = screen_ruling(ruling, texts)  # type: ignore[arg-type]
    return results


def court_screen_summary(results: dict[str, ScreenResult]) -> dict[str, Any]:
    rulings: dict[str, int] = defaultdict(int)
    pages = 0
    for result in results.values():
        rulings[result.drop_reason or "kept"] += 1
        pages += len(result.dropped_pages)
    return {"screen": SCREEN_ID, "rulings": dict(sorted(rulings.items())), "pages_dropped_names_a_minor": pages}


class CourtRulingsImporter:
    """Training-only Supreme Court judgment pages, screened per ruling and per page before discovery."""

    fetcher_key = "court_rulings"

    def discover_candidates(self, source: SourceConfig, bundle: ConfigBundle, options: StageOptions) -> list[CandidateRecord]:
        root = court_rulings_snapshot_root(source, bundle)
        snapshot, entries = load_snapshot(root)
        screened = screen_snapshot(entries, root)
        candidates: list[CandidateRecord] = []
        for entry in sorted(entries, key=lambda record: record["entry_id"]):
            if court_entry_exclusion_reasons(entry, source, root):
                continue
            result = screened[str(entry["ruling"]["ruling_id"])]
            if result.dropped or _page_index(entry) not in result.kept_pages:
                continue
            if options.max_items is not None and len(candidates) >= options.max_items:
                break
            candidates.append(
                CandidateRecord(
                    candidate_id=f"{source.id}:{entry['entry_id']}",
                    source_id=source.id,
                    source_item_id=entry["entry_id"],
                    source_url=str(entry["ruling"].get("document_url") or ""),
                    discovery_method="court_rulings_snapshot_importer",
                    title=entry["title"],
                    raw_metadata={"snapshot_root": str(root), "captured_at": str(snapshot.get("captured_at")), "entry": entry,
                                  "screen": result.as_record()},
                )
            )
        return candidates

    def fetch_candidate_metadata(self, source: SourceConfig, bundle: ConfigBundle, candidates, options: StageOptions) -> list[EnrichedCandidateRecord]:
        enriched: list[EnrichedCandidateRecord] = []
        for candidate in candidates:
            entry = candidate.raw_metadata["entry"]
            root = Path(candidate.raw_metadata["snapshot_root"])
            asset = court_entry_asset(entry) or {}
            ruling = entry["ruling"]
            text = entry["text"]
            enriched.append(
                EnrichedCandidateRecord(
                    **candidate.model_dump(),
                    raw_rights_text=entry["rights"]["license_expression"],
                    asset_references=[AssetReference(reference=asset["local_path"], resolved_path=str((root / asset["local_path"]).resolve()),
                                                     media_type=asset["mime_type"])],
                    metadata={
                        "collection": "Supreme Court of Israel, judgments",
                        "period": "modern",
                        "content_type": entry["content_type"],
                        "languages": entry.get("languages", ["he"]),
                        "created": ruling.get("verdict_date"),
                        "source_group_id": f"court_ruling:{ruling['ruling_id']}",
                        "court_case_type": ruling.get("case_type"),
                        "court_document_type": ruling.get("document_type"),
                        "pdf_page_index": entry["page"]["pdf_page_index"],
                        "is_scan": False,
                        "text_reference": text["local_path"],
                        "expected_text_sha256": text["sha256"],
                        "text_provenance": text.get("text_provenance"),
                        "reference_eligible": False,
                        "court_screen": candidate.raw_metadata["screen"]["screen"],
                        "expected_asset_sha256": asset.get("sha256"),
                        **training_only_metadata(),
                    },
                )
            )
        return enriched

    def acquire_items(self, source: SourceConfig, bundle: ConfigBundle, items, output_dir, options: StageOptions) -> list[AcquiredItemRecord]:
        acquired: list[AcquiredItemRecord] = []
        for item in items:
            asset = item.asset_references[0]
            resolved = Path(asset.resolved_path or "")
            snapshot_root = resolved.parents[len(PurePosixPath(asset.reference).parts) - 1]
            text_path = snapshot_root / str(item.metadata.get("text_reference", ""))
            if not text_path.is_file() or sha256_file(text_path) != item.metadata.get("expected_text_sha256"):
                raise StageExecutionError(f"court ruling text checksum mismatch or missing text for {item.item_id}")
            destination = output_dir / item.item_id / resolved.name
            copy_file(resolved, destination)
            digest = sha256_file(destination)
            if item.metadata.get("expected_asset_sha256") and digest != item.metadata["expected_asset_sha256"]:
                raise StageExecutionError(f"court ruling asset checksum mismatch for {item.item_id}")
            acquired.append(AcquiredItemRecord(**item.model_dump(), acquired_assets=[
                AcquiredAsset(item_id=item.item_id, path=str(destination), sha256=digest, media_type=asset.media_type)]))
        return acquired
