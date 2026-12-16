"""Publication-ban and privacy screen for Supreme Court rulings (training only).

Decisions: ``planning/decisions/2026-11-11-court-rulings-scope.md`` (the scope, accepted by the maintainer) and
``planning/decisions/2026-12-16-over-caution-release-training-only-sources.md`` (rulings admitted for training only,
never published, behind this screen).

The screen runs on a ruling's metadata and on the text of every page before any page becomes a candidate, and it fails
closed: a ruling with no text or no metadata is dropped.

Ruling level (the whole ruling is dropped; first matching rule wins). Before the rules: a page whose text is empty or
whitespace drops the ruling (``empty_page_text``), and a ruling whose ``parties`` are missing and cannot be parsed from
the case name (split on נ' / נגד) is dropped (``parties_unknown``). The importer also drops a ruling whose rows repeat a
page index (``duplicate_page_index``) or disagree on the ruling metadata (``inconsistent_ruling_metadata``).

1. ``not_a_judgment``: the document is not a judgment (פסק-דין / פסק דין); interim decisions, orders and summaries are
   out.
2. ``case_type_out_of_scope``: the case type is not one of עע"מ, ע"א, בג"ץ (criminal ע"פ / רע"פ / דנ"פ, family
   בע"מ and every other type are out).
3. ``anonymised_party``: the case name or a party is פלוני / פלונית / פלונים / פלוניות (and the same forms of
   אלמוני), or is marked anonymised.
4. ``initials_only_party``: a party is named by initials only (e.g. ``א' ב'``, ``א.ב.``, ``א"ב``): the anonymisation
   used in family, minors and sexual-offence cases.
5. ``publication_ban``: the metadata or the text of any page carries publication-ban wording: חסוי, אסור בפרסום,
   איסור פרסום, חל איסור לפרסם, נאסר פרסום / נאסר לפרסם, בדלתיים סגורות, פורסם בהיתר / פורסם ברשות, הותר לפרסום /
   הותר בפרסום / מותר לפרסום (any wording that publication was permitted implies it was restricted), צו איסור פרסום.
6. ``protected_category``: the metadata or the text of any page names a protected category: family and adoption
   matters, sexual offences, minors' proceedings (חוק הנוער), mental-health proceedings.

Page level (the page is dropped, the rest of the ruling stays): ``names_a_minor``: the page mentions a minor (קטין,
קטינה, קטינים, קטינות, הקטין, ...), a child or young person by role (ילד / ילדה / ילדים of a party, נער, נערה,
בן / בת followed by an age under 18), or an age under 18 (``בן 12``, ``בת 16``, ``כבן 9``, ``גיל 15``).

Every word may carry up to two one-letter Hebrew prefixes (ו, ב, ל, ה, ש, מ, כ). Text is compared after removing niqqud and cantillation, folding geresh / gershayim (׳ ״) to ASCII quotes and maqaf to
a hyphen, and collapsing whitespace.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping

SCREEN_ID = "court_rulings_screen.v2"
JUDGMENT_TYPES = frozenset({"פסק-דין", "פסק דין"})
ALLOWED_CASE_TYPES = frozenset({'עע"מ', 'ע"א', 'בג"ץ'})

_MARKS = re.compile(r"[֑-ׇ]")
_SPACE = re.compile(r"\s+")

# Initials only: one or two Hebrew letters, each followed by a quote or dot (א' ב', א.ב., א"ב), with nothing else.
INITIALS_ONLY = re.compile(r"^\s*(?:[א-ת]\s*['.]\s*){1,3}$|^\s*[א-ת]{1,2}\"[א-ת]\.?\s*$")

# A Hebrew word may carry up to two one-letter prefixes (ו, ב, ל, ה, ש, מ, כ), as in "לעבירות", "והותר", "שאסור".
_PREFIX = r"(?<![א-ת])(?:[ובלהשמכ]{1,2})?"

# פלוני / פלונית / פלונים / פלוניים / פלוניות and the same forms of אלמוני, built from the stems, with the prefixes.
ANONYMISED_NAMES = re.compile(_PREFIX + r"((?:פלונ|אלמונ)(?:י|ית|ים|יים|יות|ות))(?![א-ת])")

PUBLICATION_BAN = re.compile(
    _PREFIX + r"("
    r"חסוי(?:ה|ים|ות)?"
    r"|אסור(?:ה|ים|ות)? (?:ב|ל)פרסום"
    r"|(?:צו )?איסור(?:י)? (?:ה)?פרסום"
    r"|חל איסור (?:על )?(?:ה)?פרסום|חל איסור לפרסם"
    r"|נאסר(?:ה)? (?:ה)?פרסום|נאסר(?:ה)? לפרסם|נאסר(?:ה)? בפרסום"
    r"|בדלתיים סגורות"
    r"|(?:פורסם|פורסמה|מתפרסם|מתפרסמת) (?:ב)?(?:היתר|רשות)"
    r"|(?:הותר|הותרה|מותר|מותרת|ניתן היתר) (?:ל|ב)?פרסום"
    r"|(?:הותר|הותרה) לפרסם"
    r"|היתר (?:ל|ב)?פרסום"
    r")(?![א-ת])"
)

PROTECTED_CATEGORY = re.compile(
    _PREFIX + r"("
    r"עביר(?:ה|ות|ת) (?:ה)?מין|עבירות מיניות|עבירה מינית"
    r"|אינוס|(?:ה)?מעשה מגונה|מעשים מגונים|בעילה אסורה|תקיפה מינית|הטרדה מינית|ניצול מיני|מעשה סדום"
    r"|אימוץ|(?:ה)?מאומצ(?:ת|ים)?|משמורת|הסדרי ראייה|ענייני משפחה|לענייני משפחה|יחסי ממון|מזונות|גירושין|גט"
    r"|אפוטרופסות|אפוטרופוס(?:ה)? לגוף|חוק הנוער|בית משפט לנוער|נוער בסיכון"
    r"|בריאות הנפש|אשפוז כפוי|טיפול כפוי|חוק טיפול בחולי נפש"
    r")(?![א-ת])"
)

MINOR_TERMS = re.compile(
    _PREFIX + r"("
    r"קטינ(?:ה|ים|ות)?|קטין"
    r"|ילד(?:ה|ים|ות|יו|יה|יהם|יהן)?"
    r"|נער(?:ה|ים|ות)?|פעוט(?:ה|ות)?|תינוק(?:ת|ות)?"
    r")(?![א-ת])"
)
# בן / בת / בנות / גיל followed by an age; the prefixes cover כבן, ובן, בגיל, ובגיל.
AGE = re.compile(_PREFIX + r"(?:בן|בת|בנות|גיל)[\s-]*(\d{1,2})(?!\d)")
MINOR_AGE_LIMIT = 18


def normalize(text: str | None) -> str:
    text = unicodedata.normalize("NFC", str(text or ""))
    text = _MARKS.sub("", text)
    text = text.replace("׳", "'").replace("״", '"').replace("”", '"').replace("“", '"')
    text = text.replace("’", "'").replace("־", "-").replace("–", "-").replace("‑", "-")
    return _SPACE.sub(" ", text).strip()


def page_names_a_minor(text: str) -> bool:
    text = normalize(text)
    if MINOR_TERMS.search(text):
        return True
    return any(int(match.group(1)) < MINOR_AGE_LIMIT for match in AGE.finditer(text))


@dataclass
class ScreenResult:
    """``drop_reason`` set means the whole ruling is dropped; ``dropped_pages`` maps a page index to its reason."""

    ruling_id: str
    drop_reason: str | None = None
    matched: str | None = None
    dropped_pages: dict[int, str] = field(default_factory=dict)
    kept_pages: list[int] = field(default_factory=list)

    @property
    def dropped(self) -> bool:
        return self.drop_reason is not None

    def as_record(self) -> dict[str, Any]:
        return {"screen": SCREEN_ID, "ruling_id": self.ruling_id, "drop_reason": self.drop_reason,
                "dropped_pages": {str(k): v for k, v in sorted(self.dropped_pages.items())}, "kept_pages": self.kept_pages}


_VERSUS = re.compile(r"\s+(?:נ'|נ\.|נגד)\s+")
_CASE_NUMBER = re.compile(r"^(?:\S+\s+)?\d+[/-]\d+\s*")


def parties_from_case_name(case_name: str) -> list[str] | None:
    """Split ``case_name`` on נ' / נגד (and commas within a side); None when it has no two non-empty sides."""

    name = _CASE_NUMBER.sub("", normalize(case_name))
    sides = _VERSUS.split(name)
    if len(sides) < 2:
        return None
    parties = [normalize(part) for side in sides for part in side.split(",")]
    return parties if all(parties) else None


def _parties(ruling: Mapping[str, Any]) -> list[str] | None:
    """The ruling's parties; when the metadata has none, parsed from the case name; None when neither works."""

    parties = ruling.get("parties")
    if isinstance(parties, str):
        parties = [parties]
    parties = [normalize(p) for p in parties or [] if normalize(p)]
    return parties or parties_from_case_name(str(ruling.get("case_name") or ""))


def screen_ruling(ruling: Mapping[str, Any], pages: Mapping[int, str] | Iterable[tuple[int, str]]) -> ScreenResult:
    """Screen one ruling: ``ruling`` is its metadata (``ruling_id``, ``document_type``, ``case_type``, ``case_name``,
    ``parties``, optional ``flags`` / ``anonymised``), ``pages`` its page texts by page index."""

    pages = dict(pages.items() if isinstance(pages, Mapping) else pages)
    result = ScreenResult(ruling_id=str(ruling.get("ruling_id") or "?"))

    def drop(reason: str, matched: str | None = None) -> ScreenResult:
        result.drop_reason, result.matched = reason, matched
        return result

    if not pages or not ruling:
        return drop("no_text_or_metadata")
    texts = {index: normalize(text) for index, text in pages.items()}
    if any(not text for text in texts.values()):
        return drop("empty_page_text")  # a page with no text cannot be screened
    if normalize(ruling.get("document_type")) not in JUDGMENT_TYPES:
        return drop("not_a_judgment")
    if normalize(ruling.get("case_type")) not in ALLOWED_CASE_TYPES:
        return drop("case_type_out_of_scope")
    case_name = normalize(ruling.get("case_name"))
    parties = _parties(ruling)
    if parties is None:
        return drop("parties_unknown")  # no party metadata and none parseable from the case name
    if ruling.get("anonymised") or any(ANONYMISED_NAMES.search(name) for name in [case_name, *parties]):
        return drop("anonymised_party")
    if any(INITIALS_ONLY.match(name) for name in parties if name):
        return drop("initials_only_party")
    metadata_text = " ".join([case_name, *parties, *(normalize(flag) for flag in ruling.get("flags") or [])])
    for haystack in [metadata_text, *texts.values()]:
        found = PUBLICATION_BAN.search(haystack)
        if found:
            return drop("publication_ban", found.group(1))
    for haystack in [metadata_text, *texts.values()]:
        found = PROTECTED_CATEGORY.search(haystack)
        if found:
            return drop("protected_category", found.group(1))
    for index in sorted(texts):
        if page_names_a_minor(texts[index]):
            result.dropped_pages[index] = "names_a_minor"
        else:
            result.kept_pages.append(index)
    return result
