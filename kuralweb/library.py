"""The book: 1,330 couplets in 133 chapters, 13 iyals (groups) and 3 paals (books), with six Tamil commentaries.

Everything is read once from data/ and kept in memory (about 6 MB). Each chapter has exactly ten couplets.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"

# Commentators in data/thirukkural_meanings.json, in the order the reader offers them.
COMMENTATORS: dict[str, dict[str, str]] = {
    "mu_varadha": {"ta": "மு. வரதராசனார்", "en": "M. Varadarajan"},
    "salaman_papa": {"ta": "சாலமன் பாப்பையா", "en": "Solomon Pappaiah"},
    "mu_karunanidhi": {"ta": "மு. கருணாநிதி", "en": "M. Karunanidhi"},
    "v_munusami": {"ta": "வீ. முனிசாமி", "en": "V. Munisamy"},
    "mani_kudavar": {"ta": "மணக்குடவர்", "en": "Manakkudavar"},
    "pari_melakar": {"ta": "பரிமேலழகர்", "en": "Parimelazhagar"},
}
DEFAULT_COMMENTATOR = "mu_varadha"


@dataclass
class Paal:
    no: int
    ta: str
    en: str
    translit: str
    iyals: list[Iyal] = field(default_factory=list)

    @property
    def chapters(self) -> list[Chapter]:
        return [c for i in self.iyals for c in i.chapters]

    @property
    def first(self) -> int:
        return self.chapters[0].no

    @property
    def last(self) -> int:
        return self.chapters[-1].no

    @property
    def kural_count(self) -> int:
        return sum(len(c.kurals) for c in self.chapters)


@dataclass
class Iyal:
    no: int
    ta: str
    en: str
    paal_no: int
    chapters: list[Chapter] = field(default_factory=list)


@dataclass
class Chapter:
    no: int
    ta: str
    en: str
    translit: str
    start: int
    end: int
    iyal_no: int
    paal_no: int
    kurals: list[Kural] = field(default_factory=list)


@dataclass
class Kural:
    no: int
    line1: str
    line2: str
    translation: str  # English verse (G. U. Pope et al.)
    explanation: str  # English prose explanation
    commentaries: dict[str, str]  # commentator key -> Tamil text (label prefix removed)
    chapter_no: int

    @property
    def text(self) -> str:
        return f"{self.line1} {self.line2}"

    def commentary(self, key: str) -> str:
        return self.commentaries.get(key) or next(iter(self.commentaries.values()), "")


@dataclass
class Library:
    paals: list[Paal]
    chapters: dict[int, Chapter]
    kurals: dict[int, Kural]
    iyals: dict[int, Iyal]

    def chapter_of(self, kural_no: int) -> Chapter:
        return self.chapters[self.kurals[kural_no].chapter_no]

    def paal(self, no: int) -> Paal:
        return self.paals[no - 1]

    def paal_of_chapter(self, chapter: Chapter) -> Paal:
        return self.paal(chapter.paal_no)


def _strip_label(text: str) -> str:
    """'மு.வரதராசனார் உரை: …' -> '…'"""
    text = (text or "").strip()
    head, sep, rest = text.partition(":")
    return rest.strip() if sep and "உரை" in head else text


@lru_cache(maxsize=1)
def load_library(data_dir: Path = DATA) -> Library:
    raw = json.loads((data_dir / "thirukkural.json").read_text(encoding="utf-8"))["kural"]
    meanings = json.loads((data_dir / "thirukkural_meanings.json").read_text(encoding="utf-8"))
    detail = json.loads((data_dir / "detail.json").read_text(encoding="utf-8"))
    detail = detail[0] if isinstance(detail, list) else detail

    paals: list[Paal] = []
    chapters: dict[int, Chapter] = {}
    iyals: dict[int, Iyal] = {}
    chapter_by_kural: dict[int, int] = {}
    for p in detail["section"]["detail"]:
        paal = Paal(p["number"], p["name"].strip(), p["translation"].strip(), p.get("transliteration", "").strip())
        for g in p["chapterGroup"]["detail"]:
            iyal = Iyal(len(iyals) + 1, g["name"].strip(), g["translation"].strip(), paal.no)
            for c in g["chapters"]["detail"]:
                ch = Chapter(c["number"], c["name"].strip(), c["translation"].strip(), c.get("transliteration", "").strip(),
                             c["start"], c["end"], iyal.no, paal.no)
                iyal.chapters.append(ch)
                chapters[ch.no] = ch
                for n in range(ch.start, ch.end + 1):
                    chapter_by_kural[n] = ch.no
            iyals[iyal.no] = iyal
            paal.iyals.append(iyal)
        paals.append(paal)

    kurals: dict[int, Kural] = {}
    for k in raw:
        n = int(k["Number"])
        m = meanings.get(str(n), {})
        commentaries = {key: _strip_label(m[key]) for key in COMMENTATORS if (m.get(key) or "").strip()}
        kural = Kural(n, k["Line1"].strip(), k["Line2"].strip(), (m.get("translation") or "").strip(),
                      (m.get("explanation") or k.get("explanation") or "").strip(), commentaries, chapter_by_kural[n])
        kurals[n] = kural
        chapters[kural.chapter_no].kurals.append(kural)
    return Library(paals, chapters, kurals, iyals)
