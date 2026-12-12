"""Thirukkural AI in the web app: search and the grounded tutor from kuralai/, with honest fallbacks.

- Keyword search (BM25) is always available.
- Semantic (dense e5) and hybrid search need SEMANTIC_SEARCH=1 and the packages in requirements-ai.txt.
- The live tutor needs LLM_URL (an Ollama /api/chat endpoint). Tamil questions never need a model: the tutor answers
  with the best couplet and its classical commentary, verbatim.
- Without a live model, the page shows the nearest question from the recorded evaluation run (results/tutor.json),
  labelled as recorded.
"""
from __future__ import annotations

import json
import logging
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path

from kuralai.bm25 import BM25
from kuralai.corpus import load as load_corpus
from kuralai.search import Searcher
from kuralai.tutor import answer as tutor_answer

log = logging.getLogger(__name__)
RESULTS = Path(__file__).resolve().parents[1] / "results"
DEVANAGARI = re.compile(r"[ऀ-ॿ]")
TAMIL = re.compile(r"[஀-௿]")
METHODS = {"bm25": "Keywords (BM25)", "dense": "Semantic (multilingual e5)", "hybrid": "Hybrid (rank fusion)"}
RECORDED_CONFIG = "few_shot:qwen2.5:3b"
MAX_QUERY = 300
# Words that say nothing about the topic of a question; ignored when matching a question to a recorded one.
QUESTION_WORDS = set("about say says said tell me valluvar thiruvalluvar thirukkural kural kurals couplet couplets according "
                     "teach teaches teaching why should we our you your can could would i my explain mean means meaning "
                     "क्या है के की को में बारे कहते कहता वल्लुवर तिरुवल्लुवर हैं".split())


def detect_lang(text: str) -> str:
    if DEVANAGARI.search(text):
        return "hi"
    if TAMIL.search(text):
        return "ta"
    return "en"


@dataclass
class TutorResult:
    mode: str  # "live" | "verbatim" | "recorded" | "none"
    answer: str = ""
    cited: list[int] = field(default_factory=list)
    declined: bool = False
    lang: str = "en"
    note: str = ""
    recorded_question: str = ""
    model: str = ""
    retrieval: str = ""

    def as_dict(self) -> dict:
        return {k: getattr(self, k) for k in self.__dataclass_fields__}


class KuralAI:
    def __init__(self, semantic: bool = False, llm_url: str = "", llm_model: str = "qwen2.5:3b"):
        self.kurals = load_corpus()
        self.by_no = {k.no: k for k in self.kurals}
        self.keyword = Searcher(self.kurals, dense=False)
        self._semantic_wanted = semantic
        self._semantic: Searcher | None = None
        self._semantic_error = ""
        self._lock = threading.Lock()
        self.llm_url, self.llm_model = llm_url, llm_model
        self.recorded = self._load_recorded()
        self._recorded_index = BM25([f"{r['q']} {r['answer']}" for r in self.recorded]) if self.recorded else None

    # ---------- capabilities ----------
    @property
    def semantic(self) -> Searcher | None:
        if not self._semantic_wanted or self._semantic_error:
            return None
        if self._semantic is None:
            with self._lock:
                if self._semantic is None:
                    try:
                        self._semantic = Searcher(self.kurals, dense=True)
                    except Exception as exc:  # missing packages or model download failure
                        self._semantic_error = f"{type(exc).__name__}"
                        log.warning("Semantic search unavailable: %s", exc)
                        return None
        return self._semantic

    def methods(self) -> list[str]:
        return ["bm25", "dense", "hybrid"] if self._semantic_wanted and not self._semantic_error else ["bm25"]

    @property
    def tutor_live(self) -> bool:
        return bool(self.llm_url)

    def status(self) -> dict:
        return {"keyword": True, "semantic": self._semantic_wanted and not self._semantic_error,
                "tutor_live": self.tutor_live, "model": self.llm_model if self.tutor_live else None,
                "recorded_answers": len(self.recorded)}

    # ---------- search ----------
    def search(self, query: str, method: str = "bm25", k: int = 10) -> tuple[list[int], str]:
        """Return (couplet numbers, method actually used)."""
        query = query.strip()[:MAX_QUERY]
        if not query:
            return [], method
        if method in ("dense", "hybrid") and self.semantic is not None:
            return [x.no for x in self.semantic.search(query, method, k=k)], method
        scores = self.keyword.bm25.scores(query)
        order = sorted(range(len(scores)), key=lambda i: -scores[i])
        return [self.kurals[i].no for i in order[:k] if scores[i] > 0], "bm25"

    # ---------- tutor ----------
    def ask(self, question: str, lang: str | None = None) -> TutorResult:
        question = question.strip()[:MAX_QUERY]
        lang = lang if lang in ("en", "hi", "ta") else detect_lang(question)
        if not question:
            return TutorResult("none", lang=lang)
        method = "dense" if self.semantic is not None else "bm25"
        found, used = self.search(question, method, k=3)
        if lang == "ta":
            if not found:
                return TutorResult("none", lang=lang, note="No couplet matched these words.")
            a = tutor_answer(None, question, [self.by_no[n] for n in found], "ta")
            return TutorResult("verbatim", a.answer, a.cited, False, lang, retrieval=used,
                               note="Tamil answers are the best-matching couplet with மு. வரதராசனார்'s commentary, quoted verbatim.")
        if self.tutor_live and found:
            from kuralai.llm import ChatModel
            try:
                a = tutor_answer(ChatModel(self.llm_model, url=self.llm_url, timeout=60), question,
                                 [self.by_no[n] for n in found], lang, "few_shot", examples_ctx=self.by_no)
                if a.json_ok:
                    cited = [c for c in a.cited if c in found]
                    return TutorResult("live", a.answer, cited, a.declined, lang, model=self.llm_model, retrieval=used)
                note = "The model returned an invalid answer, so a recorded answer is shown instead."
            except Exception as exc:
                log.warning("Tutor model call failed: %s", exc)
                note = "The tutor model could not be reached, so a recorded answer is shown instead."
        else:
            note = "The live tutor is not connected on this server. This is the closest question from the recorded evaluation run."
        return self._recorded_answer(question, lang, note)

    def _recorded_answer(self, question: str, lang: str, note: str) -> TutorResult:
        if not self._recorded_index:
            return TutorResult("none", lang=lang, note=note)
        from kuralai.bm25 import tokenize
        topic = " ".join(t for t in tokenize(question) if t not in QUESTION_WORDS)
        scores = self._recorded_index.scores(topic) if topic else [0.0] * len(self.recorded)
        best = max(range(len(scores)), key=lambda i: scores[i])
        if scores[best] <= 0:
            return TutorResult("none", lang=lang, note=note + " No recorded question is close enough to show.")
        r = self.recorded[best]
        return TutorResult("recorded", r["answer"], r["cited"], r["declined"], r["lang"], note,
                           recorded_question=r["q"], model="qwen2.5:3b (recorded)")

    def recorded_examples(self, n: int = 6) -> list[dict]:
        en = [r for r in self.recorded if r["lang"] == "en" and not r["declined"] and r["cited"]][:n - 2]
        hi = [r for r in self.recorded if r["lang"] == "hi" and not r["declined"] and r["cited"]][:1]
        off = [r for r in self.recorded if r["declined"]][:1]
        return en + hi + off

    @staticmethod
    def _load_recorded() -> list[dict]:
        path = RESULTS / "tutor.json"
        if not path.exists():
            return []
        rows = json.loads(path.read_text(encoding="utf-8")).get("rows", [])
        return [{"q": r["q"], "lang": r["lang"], "answer": r["answer"], "cited": r["cited"], "declined": r["declined"]}
                for r in rows if r.get("config") == RECORDED_CONFIG and r.get("json_ok") and r.get("answer")]
