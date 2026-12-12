"""Reading routes: home, books (paals), chapters, single couplets and the jump box."""
from __future__ import annotations

from datetime import date

from flask import Blueprint, abort, current_app, redirect, render_template, request, url_for

bp = Blueprint("reader", __name__)


def lib():
    return current_app.extensions["library"]


def kural_of_the_day(day: date | None = None):
    day = day or date.today()
    return lib().kurals[(day.toordinal() % 1330) + 1]


@bp.route("/")
def index():
    library = lib()
    k = kural_of_the_day()
    return render_template("index.html", daily=k, daily_chapter=library.chapter_of(k.no),
                           stats={"kurals": len(library.kurals), "chapters": len(library.chapters),
                                  "iyals": len(library.iyals), "commentaries": 6})


@bp.route("/paal/<int:no>")
def paal(no: int):
    library = lib()
    if not 1 <= no <= len(library.paals):
        abort(404)
    return render_template("paal.html", paal=library.paal(no))


@bp.route("/chapter/<int:no>")
def chapter(no: int):
    library = lib()
    ch = library.chapters.get(no)
    if ch is None:
        abort(404)
    paal = library.paal_of_chapter(ch)
    iyal = library.iyals[ch.iyal_no]
    highlight = request.args.get("k", type=int)
    return render_template(
        "chapter.html", chapter=ch, paal=paal, iyal=iyal,
        prev=library.chapters.get(no - 1), next=library.chapters.get(no + 1),
        highlight=highlight if highlight in range(ch.start, ch.end + 1) else None,
        total=len(library.chapters),
    )


@bp.route("/kural/<int:no>")
def kural(no: int):
    library = lib()
    if no not in library.kurals:
        abort(404)
    ch = library.chapter_of(no)
    return redirect(url_for("reader.chapter", no=ch.no, k=no, _anchor=f"kural-{no}"))


@bp.route("/go")
def go():
    """Header box: a number opens that couplet, anything else searches."""
    q = (request.args.get("q") or "").strip()
    if q.isdigit():
        n = int(q)
        if 1 <= n <= 1330:
            return redirect(url_for("reader.kural", no=n))
        return render_template("error.html", code=404, title="No such couplet",
                               message="The Thirukkural has 1,330 couplets. Enter a number from 1 to 1330."), 404
    if not q:
        return redirect(url_for("reader.index"))
    return redirect(url_for("ask.ask", q=q))


@bp.route("/part/<paal_name>")
def legacy_part(paal_name: str):
    """Old URLs (/part/<Tamil paal name>?page=N&search=K): page N was chapter N, so redirect there."""
    search = (request.args.get("search") or "").strip()
    if search.isdigit() and 1 <= int(search) <= 1330:
        return redirect(url_for("reader.kural", no=int(search)), 301)
    page = request.args.get("page", type=int)
    if page and 1 <= page <= 133:
        return redirect(url_for("reader.chapter", no=page), 301)
    for p in lib().paals:
        if p.ta == paal_name:
            return redirect(url_for("reader.paal", no=p.no), 301)
    abort(404)


@bp.route("/healthz")
def healthz():
    return {"ok": True, "kurals": len(lib().kurals)}
