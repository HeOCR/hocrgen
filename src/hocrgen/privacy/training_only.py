"""Training-only release scope (decision 2026-11-11, item 1; widened by the 2026-12-16 over-caution release).

Committee protocols from 1976 on may enter training lists, but their line crops, page
images and transcriptions never enter a published dataset, glyph bank, benchmark or any
other released artefact. A protocol of year *Y* is publishable from 1 January of
*Y* + 51 (state copyright: 50 years from creation, ending on 31 December), so the scope is
derived from the session date, never fixed.

Every committee line row carries ``release_scope``. :func:`refuse_training_only_release`
runs in the release export and stops it on any training-only row, and on any committee
row whose scope cannot be derived (no session date): it fails closed.

The 2026-12-16 over-caution release (``planning/decisions/2026-12-16-over-caution-release-training-only-sources.md``)
admits whole sources as training only: Reshumot ילקוט הפרסומים and bills, Knesset committee protocols from 1976 on,
Supreme Court judgments (behind :mod:`hocrgen.privacy.court_rulings`) and the two HUC Klau Library YidTakNL prints. A
source is training only when its ``settings.extra.release_scope`` is ``training_only``; every candidate it admits
carries ``release_scope: training_only`` in its metadata, and the release guard also refuses any row of a
``TRAINING_ONLY_SOURCE_IDS`` source whatever its row claims.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any, Iterable, Mapping

DECISION_PATH = "planning/decisions/2026-11-11-knesset-protocols-training-vs-release.md"
DECISION_PATH_1216 = "planning/decisions/2026-12-16-over-caution-release-training-only-sources.md"
TRAINING_ONLY = "training_only"
PUBLISHABLE = "publishable"
RELEASE_SCOPE_SETTING = "release_scope"
# Sources whose every item is training only (2026-12-16). ``validate_real_source_contract`` checks this set against the
# sources whose ``settings.extra.release_scope`` is ``training_only`` and the contract's ``training_only`` entries.
TRAINING_ONLY_SOURCE_IDS = frozenset(
    {
        "reshumot_training_only",
        "knesset_committee_protocols_1976on",
        "supreme_court_rulings",
        "yidtaknl_huc_klau",
    }
)
COMMITTEE_SOURCE_PREFIX = "knesset_committee"
COMMITTEE_UNIT_PREFIX = "committee:"
# Scanned protocols up to 1975 (period 1, publishable, screened per page under F8 decision 5): not governed here.
PRE1976_SOURCE_ID = "knesset_committee_protocols_pre1976"
_YEAR = re.compile(r"^(\d{4})")


class TrainingOnlyReleaseError(ValueError):
    """Raised when training-only material reaches a release."""


def _get(row: Any, name: str) -> Any:
    if isinstance(row, Mapping):
        value = row.get(name)
        if value is None and isinstance(row.get("metadata"), Mapping):
            value = row["metadata"].get(name)
        return value
    value = getattr(row, name, None)
    metadata = getattr(row, "metadata", None)
    if value is None and isinstance(metadata, Mapping):
        value = metadata.get(name)
    return value


def source_release_scope(source: Any) -> str:
    """``training_only`` when the source config says so (``settings.extra.release_scope``), else ``publishable``.

    Any value other than the two scopes is refused, so a typo cannot open a source to release.
    """

    settings = getattr(source, "settings", None)
    extra = getattr(settings, "extra", None) or {}
    scope = extra.get(RELEASE_SCOPE_SETTING, PUBLISHABLE)
    if scope not in (TRAINING_ONLY, PUBLISHABLE):
        raise ValueError(f"{getattr(source, 'id', '?')}: unknown release_scope {scope!r}")
    return scope


def source_is_training_only(source: Any) -> bool:
    return source_release_scope(source) == TRAINING_ONLY


def training_only_metadata(decision: str = DECISION_PATH_1216) -> dict[str, Any]:
    """The metadata every candidate of a training-only source carries; the export guard reads ``release_scope``."""

    return {"release_scope": TRAINING_ONLY, "training_only": True, "never_publish": True, "release_scope_decision": decision}


def committee_release_scope(session_date: str | date | None, *, today: date | None = None) -> str:
    """``publishable`` only when the session's year *Y* satisfies today >= 1 January *Y* + 51."""

    if session_date is None or session_date == "":
        return TRAINING_ONLY
    year = session_date.year if isinstance(session_date, date) else None
    if year is None:
        m = _YEAR.match(str(session_date).strip())
        if not m:
            return TRAINING_ONLY
        year = int(m.group(1))
    today = today or date.today()
    return PUBLISHABLE if today >= date(year + 51, 1, 1) else TRAINING_ONLY


def is_committee_row(row: Any) -> bool:
    source = str(_get(row, "source_id") or "")
    if source == PRE1976_SOURCE_ID:
        return False
    if source.startswith(COMMITTEE_SOURCE_PREFIX):
        return True
    return any(str(_get(row, name) or "").startswith(COMMITTEE_UNIT_PREFIX) for name in ("unit_id", "source_unit"))


def refuse_training_only_release(rows: Iterable[Any], *, today: date | None = None, builder: str = "release export") -> int:
    """Stop a release that holds training-only rows. Returns the number of rows checked.

    A row is refused when its ``release_scope`` (row or metadata) is ``training_only``, when its ``source_id`` is a
    ``TRAINING_ONLY_SOURCE_IDS`` source, or when it is a committee row (``source_id`` starting ``knesset_committee`` or a
    ``committee:`` unit) whose ``session_date`` does not make it publishable today, even if
    it claims otherwise.
    """

    checked, refused = 0, []
    for row in rows:
        checked += 1
        scope = _get(row, "release_scope")
        bad = scope == TRAINING_ONLY or str(_get(row, "source_id") or "") in TRAINING_ONLY_SOURCE_IDS
        if not bad and is_committee_row(row):
            bad = committee_release_scope(_get(row, "session_date"), today=today) != PUBLISHABLE
        if bad:
            refused.append(str(_get(row, "line_id") or _get(row, "item_id") or _get(row, "unit_id") or "?"))
    if refused:
        shown = ", ".join(refused[:10]) + (f" and {len(refused) - 10} more" if len(refused) > 10 else "")
        raise TrainingOnlyReleaseError(
            f"{builder}: {len(refused)} training-only row(s) cannot be released ({DECISION_PATH}; {DECISION_PATH_1216}): {shown}"
        )
    return checked
