"""F8h: the 2026-12-16 over-caution release. Four training-only sources, the court screen, and the release guard.

Every ruling text below is invented for the test; no real ruling is vendored.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest
import yaml
from PIL import Image

from hocrgen.config.loader import load_and_validate_bundle, load_config_bundle, package_root, validate_real_source_contract
from hocrgen.core.errors import ConfigValidationError
from hocrgen.fetchers.base import StageOptions
from hocrgen.fetchers.court_rulings import (
    CourtRulingsImporter,
    court_entry_exclusion_reasons,
    court_screen_summary,
    screen_snapshot,
)
from hocrgen.fetchers.government_print import (
    KnessetCommitteeImporter,
    knesset_entry_exclusion_reasons,
    load_government_print_snapshot,
    reshumot_entry_exclusion_reasons,
)
from hocrgen.fetchers.yidtaknl import FAITHFUL_PD_SCAN_BASIS, yidtaknl_entry_exclusion_reason
from hocrgen.manifests.models import ItemRecord
from hocrgen.privacy.court_rulings import page_names_a_minor, screen_ruling
from hocrgen.privacy.training_only import (
    TRAINING_ONLY,
    TRAINING_ONLY_SOURCE_IDS,
    TrainingOnlyReleaseError,
    refuse_training_only_release,
    source_is_training_only,
)

RESHUMOT_ROOT = package_root() / "data" / "reshumot" / "snapshot"
KNESSET_ROOT = package_root() / "data" / "knesset_committees" / "snapshot"
YIDTAKNL_ROOT = package_root() / "data" / "yidtaknl" / "snapshot"
SH_P2 = "sefer_hachukim_2580__p0002"
K1975_P2 = "knesset_committee_430997__p0002"
K1976 = "knesset_committee_430999__p0001"
HUC_ENTRY = "huc_rbr_o_128__p0006"


def _source(bundle, source_id: str):
    return next(source for source in bundle.source_registry.sources if source.id == source_id)


def _copy(entry: dict) -> dict:
    return json.loads(json.dumps(entry))


def _entries(root: Path) -> dict[str, dict]:
    _, entries = load_government_print_snapshot(root)
    return {entry["entry_id"]: entry for entry in entries}


# --- config: one flag in three places ---------------------------------------------------------------------------


def test_training_only_sources_agree_across_config_contract_and_guard() -> None:
    bundle = load_and_validate_bundle()
    scoped = {source.id for source in bundle.source_registry.sources if source_is_training_only(source)}
    flagged = {entry.source_id for entry in bundle.real_source_contract.sources if entry.training_only}
    assert scoped == flagged == set(TRAINING_ONLY_SOURCE_IDS) == {
        "reshumot_training_only", "knesset_committee_protocols_1976on", "supreme_court_rulings", "yidtaknl_huc_klau"}
    for source_id in scoped:
        source = _source(bundle, source_id)
        entry = bundle.real_source_contract.entry(source_id)
        assert source.default_public_release is False
        assert entry.promotion.value == "not_promoted" and entry.floor == 0 and entry.counts_toward_modality_floors is False
        assert all(source_id not in profile.include_sources for profile in bundle.profiles.values() if profile.publish_targets)


@pytest.mark.parametrize(
    ("mutate", "problem"),
    [
        (lambda b: _source(b, "reshumot_training_only").settings.extra.pop("release_scope"), "training_only_scope_mismatch"),
        (lambda b: _source(b, "reshumot_born_digital").settings.extra.update(release_scope="training_only"), "training_only_scope_mismatch"),
        (lambda b: _source(b, "reshumot_training_only").settings.extra.update(release_scope="maybe"), "unknown_release_scope"),
        (lambda b: setattr(_source(b, "supreme_court_rulings"), "default_public_release", True), "training_only_source_is_default_public"),
        (lambda b: b.profiles["profile_open_v1"].include_sources.append("yidtaknl_huc_klau"), "training_only_source_in_publishing_profile"),
    ],
)
def test_config_validation_refuses_a_loose_training_only_flag(mutate, problem: str) -> None:
    bundle = load_config_bundle()
    mutate(bundle)
    with pytest.raises(ConfigValidationError) as caught:
        validate_real_source_contract(bundle)
    assert any(detail.get("problem") == problem for detail in caught.value.details)


def test_contract_refuses_a_promoted_or_floored_training_only_entry() -> None:
    from hocrgen.config.models import RealSourceContract

    data = yaml.safe_load((package_root() / "config" / "real_source_contract.yaml").read_text(encoding="utf-8"))
    entry = next(s for s in data["sources"] if s["source_id"] == "supreme_court_rulings")
    entry["promotion"] = "promoted"
    with pytest.raises(ValueError, match="training-only source is not_promoted"):
        RealSourceContract.model_validate(data)


# --- Reshumot: ילקוט הפרסומים and bills -----------------------------------------------------------------------------


@pytest.mark.parametrize(("folder_type", "series"), [("2", "yalkut_hapirsumim"), ("6", "hatzaot_hok_memshala"), ("8", "hatzaot_hok_knesset_vememshala")])
def test_reshumot_training_only_source_admits_yalkut_and_bills_only(folder_type: str, series: str) -> None:
    bundle = load_and_validate_bundle()
    public, training = _source(bundle, "reshumot_born_digital"), _source(bundle, "reshumot_training_only")
    page = _copy(_entries(RESHUMOT_ROOT)[SH_P2])
    page["booklet"].update(folder_type=folder_type, series=series)
    assert reshumot_entry_exclusion_reasons(page, training, RESHUMOT_ROOT) == []
    assert reshumot_entry_exclusion_reasons(page, public, RESHUMOT_ROOT) == ["series_training_only"]
    page["booklet"]["series"] = "sefer_hachukim"
    assert reshumot_entry_exclusion_reasons(page, training, RESHUMOT_ROOT) == ["series_folder_type_mismatch"]


def test_reshumot_training_only_source_never_takes_laws_or_other_series() -> None:
    bundle = load_and_validate_bundle()
    training = _source(bundle, "reshumot_training_only")
    page = _entries(RESHUMOT_ROOT)[SH_P2]
    assert reshumot_entry_exclusion_reasons(page, training, RESHUMOT_ROOT) == ["section_6_series_in_training_only_source"]
    other = _copy(page)
    other["booklet"]["folder_type"] = "4"
    assert reshumot_entry_exclusion_reasons(other, training, RESHUMOT_ROOT) == ["series_not_admitted"]
    old = _copy(page)
    old["booklet"].update(folder_type="2", series="yalkut_hapirsumim", publish_date="2004-12-31")
    assert reshumot_entry_exclusion_reasons(old, training, RESHUMOT_ROOT) == ["before_born_digital_era"]


# --- Knesset committee protocols from 1976 on -----------------------------------------------------------------------


def test_committee_protocols_from_1976_enter_only_the_training_only_source() -> None:
    bundle = load_and_validate_bundle()
    public, training = _source(bundle, "knesset_committee_protocols_pre1976"), _source(bundle, "knesset_committee_protocols_1976on")
    entries = _entries(KNESSET_ROOT)
    assert knesset_entry_exclusion_reasons(entries[K1976], public) == ["post_1975_committee_protocol_training_only"]
    # The fixture's 1976 entry is metadata-only (no scan), so it stops at the asset gate of the training-only source.
    assert knesset_entry_exclusion_reasons(entries[K1976], training) == ["no_raster_asset"]
    assert knesset_entry_exclusion_reasons(entries[K1975_P2], training) == ["pre_1976_committee_protocol_publishable"]
    assert knesset_entry_exclusion_reasons(entries[K1975_P2], public) == []
    later = _as_1976(entries[K1975_P2])
    assert knesset_entry_exclusion_reasons(later, training) == []
    assert knesset_entry_exclusion_reasons(later, public) == ["post_1975_committee_protocol_training_only"]
    later["session"]["start_date"] = "2012-03-05"
    assert knesset_entry_exclusion_reasons(later, training) == ["session_date_mismatch"]


def _as_1976(entry: dict) -> dict:
    """A scanned 1975 fixture page moved to a 1976 session (its name date too), for the gate only."""

    moved = _copy(entry)
    moved["session"]["start_date"] = "1976-01-06"
    moved["document"]["document_name"] = moved["document"]["document_name"].replace("31/12/1975", "06/01/1976")
    return moved


def test_training_only_candidates_are_marked_and_the_release_export_refuses_them(tmp_path: Path) -> None:
    bundle = load_and_validate_bundle()
    root = tmp_path / "knesset"
    shutil.copytree(KNESSET_ROOT, root)
    rows = [json.loads(line) for line in (root / "entries.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    rows = [_as_1976(row) if row["entry_id"] == K1975_P2 else row for row in rows]
    (root / "entries.jsonl").write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
    source = _source(bundle, "knesset_committee_protocols_1976on").model_copy(deep=True)
    source.settings.extra["government_print_snapshot_root"] = str(root)
    importer = KnessetCommitteeImporter()
    candidates = importer.discover_candidates(source, bundle, StageOptions())
    assert [c.source_item_id for c in candidates] == [K1975_P2]
    enriched = importer.fetch_candidate_metadata(source, bundle, candidates, StageOptions())
    metadata = enriched[0].metadata
    assert metadata["release_scope"] == TRAINING_ONLY and metadata["training_only"] is True and metadata["never_publish"] is True
    with pytest.raises(TrainingOnlyReleaseError):
        refuse_training_only_release(enriched)
    # The guard also refuses a row of a training-only source that claims to be publishable.
    with pytest.raises(TrainingOnlyReleaseError):
        refuse_training_only_release([{"line_id": "x", "source_id": "reshumot_training_only", "release_scope": "publishable"}])
    public = _source(bundle, "knesset_committee_protocols_pre1976")
    public_rows = importer.fetch_candidate_metadata(public, bundle, importer.discover_candidates(public, bundle, StageOptions()), StageOptions())
    assert public_rows and all("release_scope" not in row.metadata for row in public_rows)
    assert refuse_training_only_release(public_rows) == len(public_rows)


# --- HUC Klau Library YidTakNL prints ------------------------------------------------------------------------------


def test_huc_klau_prints_enter_only_the_training_only_source() -> None:
    bundle = load_and_validate_bundle()
    public, training = _source(bundle, "yidtaknl_vaybertaytsh_gt"), _source(bundle, "yidtaknl_huc_klau")
    entries = {e["entry_id"]: e for e in (json.loads(line) for line in (YIDTAKNL_ROOT / "entries.jsonl").read_text(encoding="utf-8").splitlines() if line.strip())}
    huc = entries[HUC_ENTRY]
    assert huc["scan"]["training_rights_basis"] == FAITHFUL_PD_SCAN_BASIS
    assert yidtaknl_entry_exclusion_reason(huc, public, YIDTAKNL_ROOT) == "scan_rights_not_open"
    # The fixture vendors no HUC text or image (metadata only), so it stops at the text gate; with both it is admitted.
    assert yidtaknl_entry_exclusion_reason(huc, training, YIDTAKNL_ROOT) == "no_pinned_text"
    with_image = _copy(huc)
    with_image["text"].update(local_path="text/huc_rbr_o_128__p0006.txt", sha256="0" * 64)
    assert yidtaknl_entry_exclusion_reason(with_image, training, YIDTAKNL_ROOT) == "no_raster_asset"
    with_image["files"] = [{"local_path": "assets/huc_rbr_o_128__p0006.jpg", "mime_type": "image/jpeg", "sha256": "0" * 64}]
    assert yidtaknl_entry_exclusion_reason(with_image, training, YIDTAKNL_ROOT) is None
    unrecorded = _copy(with_image)
    unrecorded["scan"].pop("training_rights_basis")
    assert yidtaknl_entry_exclusion_reason(unrecorded, training, YIDTAKNL_ROOT) == "faithful_pd_scan_basis_unrecorded"
    other_huc = _copy(with_image)
    other_huc["scan"]["record_id"] = "RBR X 1"
    assert yidtaknl_entry_exclusion_reason(other_huc, training, YIDTAKNL_ROOT) == "not_a_huc_klau_training_only_scan"
    nli = next(e for e in entries.values() if e["entry_id"] != HUC_ENTRY)
    assert yidtaknl_entry_exclusion_reason(nli, training, YIDTAKNL_ROOT) == "not_a_huc_klau_training_only_scan"


# --- the court screen ----------------------------------------------------------------------------------------------

RULING = {"ruling_id": "r1", "document_type": "פסק-דין", "case_type": 'ע"א', "case_name": "חברת הדוגמה בע\"מ נ' רשות המסים",
          "parties": ["חברת הדוגמה בע\"מ", "רשות המסים"]}
CLEAN = "המערערת טוענת כי השומה בטלה. דין הערעור להידחות, והמערערת תישא בהוצאות."


@pytest.mark.parametrize(
    ("change", "pages", "reason"),
    [
        ({"document_type": "החלטה"}, None, "not_a_judgment"),
        ({"case_type": 'ע"פ'}, None, "case_type_out_of_scope"),
        ({"case_type": 'בע"מ'}, None, "case_type_out_of_scope"),
        ({"case_type": 'רע"פ'}, None, "case_type_out_of_scope"),
        ({"case_name": "פלוני נ' משרד הפנים", "parties": ["פלוני", "משרד הפנים"]}, None, "anonymised_party"),
        ({"parties": ["אלמונית", "משרד הפנים"]}, None, "anonymised_party"),
        ({"anonymised": True}, None, "anonymised_party"),
        ({"parties": ["א' ב'", "משרד הרווחה"]}, None, "initials_only_party"),
        ({"parties": ["ש.ל.", "משרד הרווחה"]}, None, "initials_only_party"),
        ({"parties": ['א"ב', "משרד הרווחה"]}, None, "initials_only_party"),
        ({"flags": ["חסוי"]}, None, "publication_ban"),
        ({}, {1: CLEAN, 2: "ניתן היום. אסור בפרסום שמות הצדדים."}, "publication_ban"),
        ({}, {1: "פורסם בהיתר בית המשפט. " + CLEAN}, "publication_ban"),
        ({}, {1: "הותר לפרסום בהשמטת פרטים מזהים. " + CLEAN}, "publication_ban"),
        ({}, {1: "הותרה לפרסום. " + CLEAN}, "publication_ban"),
        ({}, {1: "מותר לפרסום. " + CLEAN}, "publication_ban"),
        ({}, {1: "ניתן צו איסור פרסום. " + CLEAN}, "publication_ban"),
        ({}, {1: "חל איסור לפרסם את שם העותר. " + CLEAN}, "publication_ban"),
        ({}, {1: "הדיון התקיים בדלתיים סגורות. " + CLEAN}, "publication_ban"),
        ({}, {1: "נאסר פרסום כל פרט מזהה. " + CLEAN}, "publication_ban"),
        ({}, {1: "חָסוּי. " + CLEAN}, "publication_ban"),  # pointed text is folded
        ({}, {1: "העתירה נוגעת לעבירות מין. " + CLEAN}, "protected_category"),
        ({}, {1: "הערעור עוסק בהליך אימוץ. " + CLEAN}, "protected_category"),
        ({}, {1: "לפי חוק הנוער (טיפול והשגחה). " + CLEAN}, "protected_category"),
        ({}, {1: "אשפוז כפוי לפי חוק טיפול בחולי נפש. " + CLEAN}, "protected_category"),
        ({}, {1: "דמי מזונות. " + CLEAN}, "protected_category"),
        ({}, {1: "והותר לפרסום. " + CLEAN}, "publication_ban"),
    ],
)
def test_court_screen_drops_the_whole_ruling(change: dict, pages, reason: str) -> None:
    result = screen_ruling({**RULING, **change}, pages or {1: CLEAN, 2: CLEAN})
    assert result.dropped and result.drop_reason == reason
    assert result.kept_pages == []


def test_court_screen_keeps_clean_pages_and_drops_pages_that_name_a_minor() -> None:
    pages = {1: CLEAN, 2: "העדה, הקטינה, מסרה כי לא נכחה.", 3: "בנו, בן 12, נכח בדיון.", 4: "העותר, בן 45, הגיש תצהיר.",
             5: "הילדים לא נכחו.", 6: CLEAN}
    result = screen_ruling(RULING, pages)
    assert not result.dropped
    assert result.kept_pages == [1, 4, 6]
    assert result.dropped_pages == {2: "names_a_minor", 3: "names_a_minor", 5: "names_a_minor"}


@pytest.mark.parametrize(
    ("text", "minor"),
    [("הקטין", True), ("קטינים", True), ("כבת 16", True), ("בגיל 9", True), ("נער", True), ("בן 18", False), ("בת 30", False),
     ("בשנת 1990", False), ("בית המשפט המחוזי", False), (CLEAN, False)],
)
def test_minor_detection(text: str, minor: bool) -> None:
    assert page_names_a_minor(text) is minor


def test_court_screen_fails_closed_without_text_or_metadata() -> None:
    assert screen_ruling(RULING, {}).drop_reason == "no_text_or_metadata"
    assert screen_ruling({}, {1: CLEAN}).drop_reason == "no_text_or_metadata"
    assert screen_ruling({**RULING, "case_type": 'בג"ץ'}, {1: CLEAN}).kept_pages == [1]
    assert screen_ruling({**RULING, "case_type": 'עע"מ'}, {1: CLEAN}).kept_pages == [1]


def _court_snapshot(root: Path, rulings: dict[str, tuple[dict, dict[int, str]]]) -> None:
    (root / "text").mkdir(parents=True)
    (root / "assets").mkdir()
    rows = []
    for ruling_id, (ruling, pages) in rulings.items():
        for index, text in pages.items():
            stem = f"{ruling_id}__p{index:04d}"
            (root / "text" / f"{stem}.txt").write_text(text, encoding="utf-8")
            Image.new("L", (8, 8), 255).save(root / "assets" / f"{stem}.png")
            rows.append({
                "entry_id": stem, "title": f"{ruling_id} page {index}", "content_type": "printed_modern", "languages": ["he"],
                "ruling": {**ruling, "ruling_id": ruling_id}, "page": {"pdf_page_index": index},
                "text": {"local_path": f"text/{stem}.txt", "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                         "text_provenance": "born_digital_pdf_text"},
                "files": [{"local_path": f"assets/{stem}.png", "mime_type": "image/png",
                           "sha256": hashlib.sha256((root / "assets" / f"{stem}.png").read_bytes()).hexdigest()}],
                "rights": {"license_expression": "PD-IL"},
            })
    (root / "snapshot.yaml").write_text("version: 1\nentries_path: entries.jsonl\ncaptured_at: '2026-12-16'\n", encoding="utf-8")
    (root / "entries.jsonl").write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")


def test_court_importer_screens_rulings_before_discovery_and_marks_training_only(tmp_path: Path) -> None:
    root = tmp_path / "court"
    _court_snapshot(root, {
        "clean": (RULING, {1: CLEAN, 2: "הקטין העיד.", 3: CLEAN}),
        "banned": (RULING, {1: CLEAN, 2: "אסור בפרסום."}),
        "criminal": ({**RULING, "case_type": 'ע"פ'}, {1: CLEAN}),
        "tampered": (RULING, {1: CLEAN}),
    })
    (root / "text" / "tampered__p0001.txt").write_text("changed", encoding="utf-8")
    bundle = load_and_validate_bundle()
    source = _source(bundle, "supreme_court_rulings").model_copy(deep=True)
    source.settings.extra["court_rulings_snapshot_root"] = str(root)
    importer = CourtRulingsImporter()
    candidates = importer.discover_candidates(source, bundle, StageOptions())
    assert [c.source_item_id for c in candidates] == ["clean__p0001", "clean__p0003"]
    enriched = importer.fetch_candidate_metadata(source, bundle, candidates, StageOptions())
    assert all(row.metadata["release_scope"] == TRAINING_ONLY and row.metadata["never_publish"] for row in enriched)
    items = [ItemRecord(**row.model_dump(), item_id=row.candidate_id, normalized_license="PD-IL",
                        rights_classification="restricted_review_only", eligibility="review_required",
                        eligibility_reason="training-only fixture") for row in enriched]
    acquired = importer.acquire_items(source, bundle, items, tmp_path / "out", StageOptions())
    assert len(acquired) == 2
    with pytest.raises(TrainingOnlyReleaseError):
        refuse_training_only_release(enriched)
    _, entries = (None, [json.loads(line) for line in (root / "entries.jsonl").read_text(encoding="utf-8").splitlines()])
    summary = court_screen_summary(screen_snapshot(entries, root))
    assert summary == {"screen": "court_rulings_screen.v2", "pages_dropped_names_a_minor": 1,
                       "rulings": {"case_type_out_of_scope": 1, "kept": 1, "no_text_or_metadata": 1, "publication_ban": 1}}
    public = source.model_copy(deep=True)
    public.settings.extra.pop("release_scope")
    assert court_entry_exclusion_reasons(entries[0], public, root) == ["court_rulings_require_training_only_source"]
    assert importer.discover_candidates(public, bundle, StageOptions()) == []


# --- review fixes on #215 (court_rulings_screen.v2): each closes a fail-open path ---------------------------------


def _rewrite_rows(root: Path, change) -> None:
    rows = [json.loads(line) for line in (root / "entries.jsonl").read_text(encoding="utf-8").splitlines()]
    rows = change(rows)
    (root / "entries.jsonl").write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")


def _court_source(root: Path):
    bundle = load_and_validate_bundle()
    source = _source(bundle, "supreme_court_rulings").model_copy(deep=True)
    source.settings.extra["court_rulings_snapshot_root"] = str(root)
    return bundle, source


def _snapshot_entries(root: Path) -> list[dict]:
    return [json.loads(line) for line in (root / "entries.jsonl").read_text(encoding="utf-8").splitlines()]


def test_court_screen_drops_a_ruling_whose_rows_repeat_a_page_index(tmp_path: Path) -> None:
    root = tmp_path / "court"
    _court_snapshot(root, {"dup": (RULING, {1: "אסור בפרסום.", 2: CLEAN})})
    # The banned page and a clean page share index 1: neither may hide the other.
    _rewrite_rows(root, lambda rows: [rows[0], {**rows[1], "page": {"pdf_page_index": 1}}])
    results = screen_snapshot(_snapshot_entries(root), root)
    assert results["dup"].drop_reason == "duplicate_page_index"
    bundle, source = _court_source(root)
    assert CourtRulingsImporter().discover_candidates(source, bundle, StageOptions()) == []
    _rewrite_rows(root, lambda rows: [rows[0], {**rows[1], "page": {}}])  # a missing index fails closed too
    assert screen_snapshot(_snapshot_entries(root), root)["dup"].drop_reason == "duplicate_page_index"


@pytest.mark.parametrize(
    "change",
    [{"flags": ["חסוי"]}, {"anonymised": True}, {"parties": ["א' ב'", "רשות המסים"]}, {"case_name": "פלוני נ' רשות המסים"}],
)
def test_court_screen_drops_a_ruling_whose_rows_disagree_on_metadata(tmp_path: Path, change: dict) -> None:
    root = tmp_path / "court"
    _court_snapshot(root, {"mixed": (RULING, {1: CLEAN, 2: CLEAN})})
    _rewrite_rows(root, lambda rows: [rows[0], {**rows[1], "ruling": {**rows[1]["ruling"], **change}}])
    assert screen_snapshot(_snapshot_entries(root), root)["mixed"].drop_reason == "inconsistent_ruling_metadata"
    bundle, source = _court_source(root)
    assert CourtRulingsImporter().discover_candidates(source, bundle, StageOptions()) == []


@pytest.mark.parametrize("name", ["פלונים", "אלמונים", "פלוניות", "אלמוניות", "פלוניים", "פלונית", "אלמוני", "והפלונים"])
def test_court_screen_matches_every_anonymised_form(name: str) -> None:
    assert screen_ruling({**RULING, "parties": [name, "משרד הפנים"]}, {1: CLEAN}).drop_reason == "anonymised_party"
    assert screen_ruling({**RULING, "case_name": f"{name} נ' משרד הפנים", "parties": ["משרד הפנים"]},
                         {1: CLEAN}).drop_reason == "anonymised_party"


@pytest.mark.parametrize("text", ["והקטין העיד.", "ובן 12 נכח.", "ובגיל 9 עבר.", "שהקטינה מסרה.", "וכבת 15.", "לילדיו.", "ובן-12."])
def test_minor_detection_takes_the_hebrew_prefixes(text: str) -> None:
    assert page_names_a_minor(text) is True


@pytest.mark.parametrize("pages", [{1: ""}, {1: CLEAN, 2: "   \n\t"}, {1: CLEAN, 2: "ְִ"}])
def test_court_screen_fails_closed_on_an_empty_page(pages: dict) -> None:
    result = screen_ruling(RULING, pages)
    assert result.drop_reason == "empty_page_text" and result.kept_pages == []


@pytest.mark.parametrize("parties", [None, [], [""]])
def test_court_screen_parses_parties_from_the_case_name_when_metadata_has_none(parties) -> None:
    ruling = {key: value for key, value in RULING.items() if key != "parties"}
    if parties is not None:
        ruling["parties"] = parties
    assert screen_ruling({**ruling, "case_name": "א' ב' נ' רשות המסים"}, {1: CLEAN}).drop_reason == "initials_only_party"
    assert screen_ruling({**ruling, "case_name": "ע\"א 1234/20 א.ב. נגד רשות המסים"}, {1: CLEAN}).drop_reason == "initials_only_party"
    assert screen_ruling({**ruling, "case_name": "חברת הדוגמה בע\"מ, ג' ד' נ' רשות המסים"}, {1: CLEAN}).drop_reason == "initials_only_party"
    assert screen_ruling(ruling, {1: CLEAN}).kept_pages == [1]  # the clean case name parses to two named parties
    assert screen_ruling({**ruling, "case_name": "בקשה לעיון"}, {1: CLEAN}).drop_reason == "parties_unknown"
    assert screen_ruling({**ruling, "case_name": ""}, {1: CLEAN}).drop_reason == "parties_unknown"


def test_source_health_inspects_the_court_rulings_snapshot(tmp_path: Path) -> None:
    from hocrgen.source_ops import _inspect_source

    root = tmp_path / "court"
    _court_snapshot(root, {"clean": (RULING, {1: CLEAN, 2: "הקטין העיד."}), "banned": (RULING, {1: "אסור בפרסום."})})
    bundle, source = _court_source(root)
    checks, candidates, assets = _inspect_source(source, bundle)
    assert (candidates, assets) == (1, 1)
    assert all(check["status"] == "ok" for check in checks), checks
    by_name = {check["name"]: check for check in checks}
    assert by_name["court_rulings_entry_exclusions"]["actual"] == {"court_screen:page_dropped": 1, "court_screen:publication_ban": 1}
    assert by_name["court_rulings_screen"]["actual"]["rulings"] == {"kept": 1, "publication_ban": 1}
    packaged_checks, packaged, _ = _inspect_source(_source(bundle, "supreme_court_rulings"), bundle)
    assert packaged == 0 and not any(check["name"] == "known_fetcher" for check in packaged_checks)
