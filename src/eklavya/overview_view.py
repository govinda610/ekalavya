"""The unified Overview — one cohesive progress screen (task #83).

A COMPLETE SUPERSET of the three former screens (Dashboard, Journey, Effectiveness):
every metric, number, chart, and list any of them rendered still appears here — just
regrouped into one beautiful, bento-laid page so the learner sees the headline numbers
without hunting through tabs. Nothing is dropped; where two pages showed the same signal
it is shown once.

Bands, top to bottom (each a symmetric grid; the page scrolls, cards never do):
  1. HEADLINE — rank + XP ring, streak, topics mastered, and the credibility trio
     (unaided trend, AI-off↔AI-on gap, calibration clarity).
  2. WHAT TO DO NEXT — today's quest, active quests (goals) + due reviews, and an
     "about you" summary of the profile linking to the Profile page.
  3. SKILL MASTERY — the per-pillar×axis skill map (untouched tracks folded into
     "Not started yet"), then the calibration card beside the per-axis bars.
  4. BY SUBJECT — one full-width strip per practised subject.
  5. EFFECTIVENESS — the verdict banner and the aggregate cards (benchmark θ,
     outcomes, unaided-over-time, dependency gap, Elo trajectory, strengths / where to
     invest, retention, calibration, dose).
  6. JOURNEY — milestones, activity heatmap and XP curve in one row, then achievements
     and the session chronicle.

Composition + layout + surfacing only: every number comes from the existing metric
functions (``report`` / ``effectiveness`` / ``journey`` / ``progress`` / ``benchmark``).
The dashboard's own render helpers (skill map cells, axis bars, calibration card,
achievements) are reused verbatim so the look and the numbers stay identical.
"""

from __future__ import annotations

import bisect
import html
from datetime import timedelta

from . import effectiveness, journey, priorities, report, settings, subjects
from .dashboard import (
    AXIS_COLOR, STATE_COLOR, _BOW, _CSS, _calibration, _icon, axis_label, cell_tip, state_legend,
    _pct, _rank, _rank_ring,
)
from .db import connect


# --- badge tiers -------------------------------------------------------------
# Each achievement earns a rarity from how hard its goal is — rendered as a
# distinct emblem colour + border/glow. Earned badges bloom to full colour; the
# rest stay dim silhouettes with a live progress ring toward the next unlock.
_TIER = {
    "On Fire":       ("common", "streak"),
    "Week Warrior":  ("rare",   "streak"),
    "Unbroken":      ("epic",   "streak"),
    "Committed":     ("rare",   "level"),
    "Steadfast":     ("epic",   "level"),
    "First Mastery": ("common", "mastery"),
    "Sharpened":     ("epic",   "mastery"),
    "Initiate":      ("common", "session"),
    "Devoted":       ("rare",   "session"),
}
_TIER_RANK = {"epic": 0, "rare": 1, "common": 2}
_TIER_COLOR = {                       # (rim, glow) on-brand: gold=epic, teal=rare, bronze=common
    "epic":   ("#f7d98a", "231,182,75"),
    "rare":   ("#57d3ce", "87,211,206"),
    "common": ("#c98b4b", "201,139,75"),
}

# session-mode → (icon, styled label) for the chronicle activity feed
_MODE_META = {
    "practice":   ("target",  "Practice"),
    "mock":       ("user",    "Mock interview"),
    "aiinterview": ("scale",  "Interview with AI help"),
    "gauntlet":   ("sword",   "The Gauntlet"),
    "blitz":      ("flame",   "Rapid recall"),
    "boss":       ("crown",   "Trial of mastery"),
    "takehome":   ("scroll",  "Take-home"),
    "campaign":   ("compass", "Interview campaign"),
    "chat":       ("user",    "Free chat"),
    "assess":     ("scale",   "Ability test"),
    "agent":      ("compass", "Session in another app"),
    "onboard":    ("compass", "Onboarding"),
}


def _session_ledger_xp(rows: list[dict]) -> dict[str, int]:
    """XP actually earned during each session, straight from the rewards ledger.

    ``sessions.xp`` is only backfilled when a sitting is explicitly wrapped up
    (``end_session``); an open or never-wrapped sitting stores 0 even though the
    learner earned XP — which is why the chronicle showed "+0 XP" on live rows.
    Here we sum the XP rewards whose timestamp falls inside each sitting's window
    [started_at, next-session-start) so every row shows real earned XP. Keyed by
    ``started_at`` (what the chronicle already has in hand).

    Timestamps are PARSED, not string-compared: sessions store an aware ISO stamp
    (``...T..+00:00``) while rewards default to SQLite ``datetime('now')`` (naive,
    space-separated) — comparing those as strings misattributes rewards, so we sort
    on parsed UTC datetimes."""
    from .progress import _parse_ts

    conn = connect()
    try:
        sess = conn.execute(
            "SELECT started_at FROM sessions WHERE started_at IS NOT NULL"
        ).fetchall()
        rewards = conn.execute(
            "SELECT amount, created_at FROM rewards WHERE kind IN ('xp','penalty') "
            "AND created_at IS NOT NULL"
        ).fetchall()
    finally:
        conn.close()

    # sorted (parsed-datetime, raw-start-string) bounds; skip unparseable stamps
    bounds = sorted((dt, s["started_at"]) for s in sess
                    if (dt := _parse_ts(s["started_at"])) is not None)
    starts_dt = [b[0] for b in bounds]
    earned: dict[str, int] = {s["started_at"]: 0 for s in sess}
    for r in rewards:
        ts = _parse_ts(r["created_at"])
        if ts is None:
            continue
        # the sitting a reward belongs to is the latest one that started at or before it
        i = bisect.bisect_right(starts_dt, ts) - 1
        if i >= 0:
            earned[bounds[i][1]] += (r["amount"] or 0)
    return earned


def _clarity(cal: dict) -> int | None:
    """0–100 'clarity' from a calibration bundle (lower Brier → higher clarity)."""
    if not cal or cal.get("brier") is None:
        return None
    return max(0, min(100, round((1 - cal["brier"]) * 100)))


def _spark(points: list[float], color: str, empty: str = "not enough data yet") -> str:
    """A tiny inline SVG line — the same idiom the effectiveness view uses."""
    pts = [p for p in points if p is not None]
    if len(pts) < 2:
        return f'<div class="ov-spark-empty muted">{empty}</div>'
    mx, mn = max(pts), min(pts)
    rng = (mx - mn) or 1
    poly = " ".join(f"{i/(len(pts)-1)*300:.1f},{58-((v-mn)/rng*50):.1f}"
                    for i, v in enumerate(pts))
    return (f'<svg viewBox="0 0 300 62" class="ov-spark" preserveAspectRatio="none">'
            f'<polyline points="{poly}" fill="none" stroke="{color}" stroke-width="2"/></svg>')


# --- started vs not-started tracks ---------------------------------------------
# A freshly seeded track (e.g. the "Foundations A … L" curriculum) has every cell at the
# 800 floor and no rating history. Showing it as a row of UNKNOWN cells or as a weakness
# to "invest" in floods the page, so such tracks are grouped as "Not started yet" instead.
_SEED_RATING = 800


def track_split(grid: dict) -> tuple[dict, list[str], dict]:
    """(shown, not_started, info) for a report.grid() result.

    not_started = pillars never practised whose every cell is still at the seed rating,
    unless the learner set them to Now. info maps pillar → its list_priorities() row."""
    info = {p["name"]: p for p in priorities.list_priorities()}
    shown, idle = {}, []
    for name, cells in grid["pillars"].items():
        row = info.get(name, {})
        untouched = (not row.get("practised")
                     and all(c["rating"] == _SEED_RATING for c in cells.values()))
        if untouched and row.get("horizon") != "now":
            idle.append(name)
        else:
            shown[name] = cells
    return shown, idle, info


def _focus(shown: dict) -> set[str]:
    """Where "invest here" and today's quest should look: the learner's Now pillars, else
    the practised ones (priorities.focus_pillars), else every started track."""
    focus = priorities.focus_pillars()
    return set(focus) if focus else set(shown)


def _pillar_avgs(pillars: dict) -> list[dict]:
    return [{"pillar": name, "rating": round(sum(c["rating"] for c in cells.values()) / len(cells))}
            for name, cells in pillars.items() if cells]


def _invest(pillars: dict, focus: set[str], skip: set[str] = frozenset(), k: int = 3) -> list[dict]:
    """The k weakest pillars to invest in, drawn from the focus set (never untouched tracks)."""
    pool = [p for p in _pillar_avgs(pillars) if p["pillar"] in focus and p["pillar"] not in skip]
    return sorted(pool, key=lambda p: (p["rating"], p["pillar"]))[:k]


def _heat_cell(pillar: str, axis: str, cell: dict | None) -> str:
    """A compact heat square coloured by the cell's evidence state (untested squares stay dim),
    with the plain-language reason in the tooltip, so 19 axes fit without a scrollbar."""
    if not cell:
        return '<td class="hm-c none"><i></i></td>'
    state = cell.get("state", "untested")
    col = STATE_COLOR.get(state, STATE_COLOR["untested"])
    fill = "55" if state == "untested" else "ee"
    tip = html.escape(cell_tip(pillar, axis, cell))
    return (f'<td class="hm-c" title="{tip}"><i style="background:{col}{fill};'
            f'border-color:{col}" aria-label="{tip}"></i></td>')


def skill_map(grid: dict, title: str = "Skill map") -> str:
    """The pillar × axis heat-map as a card: started tracks grouped by subject, every
    column fitted to the card width (no inner scrollbar), and untouched tracks folded
    into one "Not started yet (n)" group."""
    shown, idle, info = track_split(grid)
    axes = [a for a in grid["axes"] if any(a in cells for cells in shown.values())] or grid["axes"]
    head = "".join(f'<th class="hm-ax" title="{axis_label(a)}"><span>{axis_label(a)}</span></th>'
                   for a in axes)
    by_subject: dict[str, list[str]] = {}
    for name in shown:
        by_subject.setdefault(info.get(name, {}).get("subject") or "other", []).append(name)
    rows = ""
    for subj in sorted(by_subject):
        names = sorted(by_subject[subj])
        if len(by_subject) > 1:
            rows += (f'<tr class="hm-grp"><th colspan="{len(axes) + 1}">'
                     f'{html.escape(subj.replace("_", " "))} <span>{len(names)}</span></th></tr>')
        for name in names:
            rows += (f'<tr><th class="hm-p" scope="row">{html.escape(name)}</th>'
                     + "".join(_heat_cell(name, a, shown[name].get(a)) for a in axes) + "</tr>")
    if not rows:
        rows = f'<tr><td colspan="{len(axes) + 1}" class="muted">No skills yet — finish the setup chat first.</td></tr>'
    legend = state_legend()
    idle_html = ""
    if idle:
        chips = "".join(f'<span class="ns-chip">{html.escape(n)}</span>' for n in sorted(idle))
        idle_html = (f'<details class="ov-notstarted"><summary>Not started yet <b>({len(idle)})</b>'
                     f'<span class="muted">topics with no practice yet; they join the map '
                     f'once you practise them or set them to Now</span></summary>'
                     f'<div class="ns-list">{chips}</div></details>')
    return f"""
      <section class="card ov-map"><h2>{_icon("grid")} {title}</h2>
        <div class="legend">{legend}<span class="legend-tip">coloured by your graded answers · hover a square to see why</span></div>
        <table class="hm{' hm-few' if len(axes) <= 10 else ''}"><thead><tr><th class="hm-p"></th>{head}</tr></thead><tbody>{rows}</tbody></table>
        {idle_html}
      </section>"""


# --- headline band ----------------------------------------------------------

def _headline(ov: dict, eff: dict, strong: int) -> str:
    s = ov["stats"]
    level, xp, streak = s["level"], s["xp"], s["streak"]
    into = xp % 100
    rank = _rank(level)

    u = eff["unaided"]
    clarity = _clarity(eff["calibration"])

    if u["unaided_n"] and u["unaided_slope"] is not None:
        if u["rising"]:
            uv_cls, uv_word, uv_sub = "rising", "rising", f'{u["unaided_slope"]:+.1f}% a day'
        elif u["unaided_slope"] < 0:
            uv_cls, uv_word, uv_sub = "falling", "slipping", f'{u["unaided_slope"]:+.1f}% a day'
        else:
            uv_cls, uv_word, uv_sub = "flat", "steady", "holding"
    else:
        uv_cls, uv_word, uv_sub = "flat", "—", "no data yet"

    gap_val = f'{u["gap"]:+d}' if u["gap"] is not None else "—"
    gap_sub = (("points more with AI help" + (", and shrinking" if u["closing"] else "") if u["gap"] > 0
                else "you do as well on your own") if u["gap"] is not None else "try a check with AI help")

    # Self-reported unaided rate beside what the chat shows (only attempts logged after the help
    # signal existed carry chat data, so "n/a" is normal for older history).
    chat_rate = u.get("unaided_rate_inferred")
    assist_line = (f'you reported {u["unaided_rate_self"]}% · your chats show '
                   f'{f"{chat_rate}%" if chat_rate is not None else "n/a"}'
                   if u.get("unaided_rate_self") is not None else "")
    if u.get("mismatch_n"):
        assist_line += f' · they differ on {u["mismatch_n"]}'

    creds = (
        f'<div class="ov-cred {uv_cls}"><div class="ovc-k">On your own (no AI help)</div>'
        f'<div class="ovc-v">{uv_word}</div><div class="ovc-s">{uv_sub}</div>'
        + (f'<div class="ovc-s">{assist_line}</div>' if assist_line else "") + '</div>'
        f'<div class="ov-cred"><div class="ovc-k">What AI help adds</div>'
        f'<div class="ovc-v">{gap_val}</div><div class="ovc-s">{gap_sub}</div></div>'
        f'<div class="ov-cred"><div class="ovc-k">Knowing what you know</div>'
        f'<div class="ovc-v">{clarity if clarity is not None else "—"}</div>'
        f'<div class="ovc-s">{"out of 100" if clarity is not None else "rate your confidence on answers"}</div></div>'
    )

    return f"""
  <header class="ov-hero">
    <div class="ov-hero-l">
      <div class="rank-medallion">{_rank_ring(level, into)}
        <div class="rmlabel"><div class="rmnum">{level}</div><div class="rmtag">LEVEL</div></div>
      </div>
      <div class="ov-hero-id">
        <div class="rank">{rank}</div>
        <div class="prog-line">Level <b>{level}</b> · <b>{into}%</b> to level {level + 1}
          <span class="prog-xp">{xp:,} total XP</span></div>
        <div class="chips">
          <span class="chip flame">{_icon("flame")} {streak} day streak</span>
          <span class="chip">{_icon("gem")} {strong} topics mastered</span>
          <span class="chip">✦ {into} / 100 XP to next level</span>
        </div>
      </div>
    </div>
    <div class="ov-creds">{creds}</div>
  </header>"""


# --- quest banner + goals ---------------------------------------------------

def _quest_band(ov: dict, shown: dict, focus: set[str]) -> str:
    # weakest cell among the pillars in focus → today's quest (the dashboard's prescriptive line)
    weakest = None
    for pillar, cells in shown.items():
        if pillar not in focus:
            continue
        for axis, cell in cells.items():
            if weakest is None or cell["rating"] < weakest[2]:
                weakest = (pillar, axis, cell["rating"])
    if weakest:
        quest = (f"Sharpen <b>{html.escape(weakest[0])} · "
                 f"{html.escape(axis_label(weakest[1]))}</b> — your weakest skill right now.")
    else:
        quest = "Finish your first-time setup chat with Ekalavya to map your skills — then your quests appear here."
    due = (f"<button type='button' class='ov-go' onclick='if(parent!==window&&parent.startReviews)parent.startReviews()'>"
           f"Start reviews ({ov['due']} due)</button>" if ov.get("due")
           else "<span class='muted'>no reviews due — learn something new</span>")

    goals = "".join(
        f'<div class="quest" onclick="this.classList.toggle(\'open\')" title="click to expand">'
        f'<span class="hz {html.escape(x["horizon"])}">{html.escape(x["horizon"])}</span>'
        f'<span class="qtext">{html.escape(x["text"])}</span>'
        + (f'<span class="muted qd">· {html.escape(x["deadline"])}</span>' if x.get("deadline") else "")
        + "</div>"
        for x in ov["goals"]
    ) or '<span class="muted">No goals yet: tell Ekalavya what you are aiming for.</span>'

    return f"""
  <section class="ov-band">
    <div class="ov-band-head"><span class="ov-band-t">{_icon("compass")} What to do next</span>
      <span class="muted ov-band-s">today's quest · your goals · who Ekalavya thinks you are</span></div>
    <section class="quest-banner">
      <div class="qtitle">{_icon("sword")} TODAY'S QUEST</div>
      <div class="qbody">{quest}</div>
      <div class="qmeta">{due}</div>
    </section>
    <div class="ov-next">
      <section class="card ov-quests"><h2>{_icon("target")} Your goals</h2>
        <div class="quests">{goals}</div></section>
      {_about_card()}
    </div>
    {_doubts_card()}
  </section>"""


def _doubts_card() -> str:
    """What they keep asking about, from their chats and papers. Nothing until there is a question."""
    from . import doubts

    topics = doubts.by_topic()
    if not topics:
        return ""
    rows = "".join(
        f'<details class="dbt"><summary><b>{html.escape(t["topic"])}</b><span class="muted">{len(t["questions"])} '
        f'question{"" if len(t["questions"]) == 1 else "s"}</span></summary>'
        + "".join(f'<p>{html.escape(q["question"])} <button type="button" data-doubt="{q["id"]}">I get this now</button></p>'
                  for q in t["questions"][:6])
        + f'<button type="button" class="dbt-go" data-topic="{html.escape(t["topic"])}">Go over this with Ekalavya</button></details>'
        for t in topics)
    return f"""<section class="card ov-doubts"><h2>What you have been asking about</h2>
      <p class="muted">Questions from your chats and papers that are still open. Ekalavya comes back to them.</p>{rows}
      <script>document.querySelector('.ov-doubts').addEventListener('click',e=>{{ const b=e.target.closest('button'); if(!b) return;
        if(b.dataset.doubt) fetch('/api/doubts/'+b.dataset.doubt+'/clear',{{method:'POST'}}).then(r=>{{ if(r.ok) b.closest('p').remove(); }});
        else parent.lnChat('Let’s go over '+b.dataset.topic+'. I have asked about it before and it is still not clear. Start from what I asked.'); }});</script></section>"""


def _about_card() -> str:
    """A short "about you" summary of the learner profile, linking to the Profile page."""
    from .profileview import profile_summary
    title, lead, n = profile_summary()
    if title or lead:
        body = (f'<div class="ab-name">{html.escape(title or "Your profile")}</div>'
                f'<p class="ab-lead">{html.escape(lead)}</p>'
                f'<div class="ab-meta">{n} section{"s" if n != 1 else ""} saved</div>')
    else:
        body = ('<p class="ab-lead muted">No profile yet. Finish onboarding and Ekalavya fills it in, '
                'or write one yourself.</p>')
    # inside the app this page is an iframe: switch the parent to its Profile view
    go = "if(parent!==window&&parent.railGo){parent.railGo('profile');return false}"
    return f"""<section class="card ov-about"><h2>{_icon("user")} About you</h2>{body}
        <a class="ab-link" href="/profile" onclick="{go}">Open your profile →</a></section>"""


# --- skill-mastery band (skill map + calibration card + axis bars) ------------

def _mastery_band(ov: dict, shown: dict) -> str:
    g = ov["grid"]
    calibration = _calibration(ov["stats"].get("calibration") or {})

    # axis averages over started tracks only (untouched seeds would drag every bar to the floor)
    axes = [a for a in g["axes"] if any(a in cells for cells in shown.values())] or g["axes"]
    sums: dict[str, list] = {a: [] for a in axes}
    for cells in shown.values():
        for a, cell in cells.items():
            sums.setdefault(a, []).append(cell["rating"])  # tolerate any off-catalog axis (never 500)
    bars = ""
    for a in axes:
        vals = sums[a]
        avg = sum(vals) / len(vals) if vals else 800
        col = AXIS_COLOR.get(a, "#5ef2b8")
        bars += (f'<div class="barwrap" title="average skill rating {round(avg)}"><div class="barlabel">{axis_label(a)}</div>'
                 f'<div class="bartrack"><div class="bar" style="width:{_pct(avg)}%;'
                 f'background:linear-gradient(90deg,{col}55,{col});box-shadow:0 0 10px {col}66">'
                 f'</div></div></div>')

    return f"""
  <details class="ov-band ov-fold" open>
    <summary class="ov-band-head"><span class="ov-band-t">{_icon("grid")} Skill mastery</span>
      <span class="muted ov-band-s">what you know, and how well you know what you know</span></summary><div class="ov-fold-b">
    {skill_map(g)}
    <div class="ov-pair">
      <section class="card b-cal ov-cal"><h2>{_icon("scale")} Knowing what you know</h2>
        {calibration}</section>
      <section class="card ov-axes"><h2>{_icon("bars")} Your skills</h2>
        <div class="bars">{bars}</div></section>
    </div>
  </div></details>"""


# --- effectiveness band (aggregate cards + per-subject strips) ---------------

_TAKE_TEST = ('<button type="button" class="ov-go" onclick="if(parent!==window&&parent.pickChooserMode)'
              "parent.pickChooserMode('assess')\">Take the ability test</button>"
              '<span class="muted" style="font-size:12px"> 8 questions, about 15 minutes, no help</span>')


def _effectiveness_band(eff: dict, shown: dict, focus: set[str]) -> str:
    u, el, cal, ret, ds = (eff["unaided"], eff["elo"], eff["calibration"],
                           eff["retention"], eff["dose"])
    bm = eff["benchmark"]

    # verdict banner (the guardrail headline)
    if u["unaided_n"] and u["unaided_slope"] is not None:
        if u["rising"]:
            vcls, vtitle = "rising", "Your skill on your own is RISING"
            vbody = (f"Your score without AI help is going up ({u['unaided_slope']:+.1f}% per active day). "
                     "That is real ability, not leaning on the AI.")
        elif u["unaided_slope"] < 0:
            vcls, vtitle = "falling", "Your skill on your own is slipping"
            vbody = (f"Your score without AI help is going down ({u['unaided_slope']:+.1f}% per active day). "
                     "Practise more without AI help — this is the number that matters.")
        else:
            vcls, vtitle = "flat", "Your skill on your own is holding steady"
            vbody = "Your score without AI help is flat. Keep your streak going — more practice on your own moves it."
    else:
        vcls, vtitle = "flat", "Not enough data yet on your own work"
        vbody = "Answer a few questions without AI help and your real trend appears here."

    unaided_spark = _spark([t["rate"] for t in u["trend"]], "#57d3ce")
    elo_spark = _spark([e["rating"] for e in el["series"]], "#e7b64b")

    # benchmark θ (frozen ruler)
    if bm["n_assessments"] >= 1 and bm["current_theta"] is not None:
        theta_spark = _spark([p["theta"] for p in bm["series"]], "#c9a24b")
        delta = None
        if bm["baseline_theta"] is not None and bm["n_assessments"] >= 2:
            delta = bm["current_theta"] - bm["baseline_theta"]
        slope_txt = (f"{bm['slope']:+.2f} per test" if bm["slope"] is not None else "tested once so far")
        delta_txt = (f' · {delta:+.2f} since your first test' if delta is not None else "")
        bm_html = (
            f'{theta_spark}'
            f'<div class="efrow" style="margin-top:8px">'
            f'  <div class="efstat"><b>{bm["current_theta"]:+.2f}</b><span>ability score</span></div>'
            f'  <div class="efstat"><b>{bm["n_assessments"]}</b><span>times tested</span></div>'
            f'  <div class="efstat"><b>{bm["bank_size"]}</b><span>fixed questions</span></div>'
            f'</div>'
            f'<div class="muted" style="font-size:12px;margin-top:6px">'
            f'Ability score on a fixed set of questions, answered without AI help · {slope_txt}{delta_txt} · '
            f'the tutor never teaches these questions, so the score stays fair</div>'
        )
    else:
        bm_html = ('<div class="ov-empty"><span class="ov-dash">—</span>'
                   f'<span>No ability score yet — a short test, with no AI help, of {bm["bank_size"]} fixed '
                   f'questions you retake now and then to see real progress.</span></div>')
    bm_html += _TAKE_TEST

    # dependency gap
    if u["gap"] is not None:
        gap_word = "shrinking" if u["closing"] else ("not shrinking yet" if u["gap"] > 0 else "nothing lost on your own")
        gap_html = (
            f'<div class="efrow">'
            f'  <div class="efstat"><b>{u["unaided_rate"]}%</b><span>on your own</span></div>'
            f'  <div class="efstat"><b>{u["assisted_rate"] if u["assisted_rate"] is not None else "—"}%</b>'
            f'    <span>with AI</span></div>'
            f'  <div class="efstat gap"><b>{u["gap"]:+d}</b><span>difference · {gap_word}</span></div>'
            f'</div>'
        )
    else:
        gap_html = ('<div class="ov-empty"><span class="ov-dash">—</span>'
                    '<span>Do a check with AI help to see the difference between your score with '
                    'AI help and on your own.</span></div>')

    # strengths / weaknesses (aggregate per-pillar Elo)
    def _pill_rows(items: list[dict], cls: str) -> str:
        if not items:
            return '<div class="muted">No topics rated yet.</div>'
        return "".join(
            f'<div class="efpill {cls}"><span class="efpn">{html.escape(p["pillar"])}</span>'
            f'<span class="efpr">{p["rating"]}</span></div>' for p in items
        )
    strengths = _pill_rows(el["strengths"], "strong")
    weaknesses = _pill_rows(_invest(shown, focus, {p["pillar"] for p in el["strengths"]}), "weak")

    # retention
    if ret["rate"] is not None:
        ret_html = (f'<div class="efbig">{ret["rate"]}%</div>'
                    f'<div class="muted">remembered when quizzed again · {ret["recalled"]}/{ret["n"]} cards</div>')
    else:
        ret_html = ('<div class="ov-empty"><span class="ov-dash">—</span>'
                    '<span>Nothing has been quizzed again after a gap yet · keep practising.</span></div>')

    # calibration (clarity headline)
    if cal.get("brier") is not None:
        clarity = max(0, min(100, round((1 - cal["brier"]) * 100)))
        cw = cal.get("confidently_wrong", 0)
        cal_html = (f'<div class="efbig">{clarity}</div>'
                    f'<div class="muted">out of 100 · {cw} {"time" if cw == 1 else "times"} you were sure, yet wrong</div>')
    else:
        cal_html = ('<div class="ov-empty"><span class="ov-dash">—</span>'
                    '<span>Answer drills with a confidence level to see how well you know '
                    'what you know.</span></div>')

    # dose / effort
    dose_cells = [
        ("hourglass", "Minutes", f'{ds["minutes"]:,}'),
        ("target", "Sessions", str(ds["sessions"])),
        ("activity", "Attempts", str(ds["attempts"])),
        ("calendar", "Active days", str(ds["active_days"])),
        ("flame", "Streak", f'{ds["streak"]}d'),
    ]
    dose_html = "".join(
        f'<div class="dcell"><div class="dico">{_icon(ic, 16)}</div>'
        f'<div class="dval">{val}</div><div class="dlabel">{lbl}</div></div>'
        for ic, lbl, val in dose_cells
    )

    # real-world outcomes
    outs = eff.get("outcomes") or []
    if outs:
        outcomes = "".join(
            f'<div class="ocrow"><span class="ockind">{html.escape(o["kind"])}</span>'
            f'<span class="oclabel">{html.escape(o["label"])}'
            + (f' · {html.escape(o["value"])}' if o.get("value") else "")
            + '</span>'
            + f'<span class="ocwhen">{html.escape((o.get("occurred_at") or o["created_at"])[:10])}</span>'
            + '</div>'
            for o in outs
        )
    else:
        outcomes = ('<div class="ov-empty"><span class="ov-dash">—</span>'
                    '<span>Log real wins as they happen — an interview passed, an offer, a '
                    'problem solved unaided at work (terminal app: <code>eklavya outcome</code>).</span></div>')

    return f"""
  <details class="ov-band ov-fold" open>
    <summary class="ov-band-head"><span class="ov-band-t">{_icon("trend")} Am I actually getting better?</span>
      <span class="muted ov-band-s">an honest look · on your own, not with AI help</span></summary><div class="ov-fold-b">
    <section class="verdict {vcls}">
      <div class="vtitle">{_icon("trend")} {vtitle}</div>
      <div class="vbody">{vbody}</div>
    </section>
    <div class="efgrid">
      <section class="card ef-bench"><h2>{_icon("trend")} Ability score (fixed questions)</h2>{bm_html}</section>
      <section class="card ef-unaided"><h2>{_icon("trend")} Score on your own over time</h2>
        {unaided_spark}
        <div class="muted" style="font-size:12px;margin-top:6px">right answers without AI help · recent active days · {u["unaided_n"]} attempts</div></section>
      <section class="card ef-gap"><h2>{_icon("scale")} With and without AI help</h2>{gap_html}</section>
      <section class="card ef-elo"><h2>{_icon("bars")} Skill rating over time</h2>
        {elo_spark}
        <div class="muted" style="font-size:12px;margin-top:6px">average rating over time · overall {el["overall_rating"] if el["overall_rating"] is not None else "—"} across {el["n_pillars"]} topics</div></section>
      <section class="card ef-strong"><h2>{_icon("gem")} Strengths</h2><div class="efpills">{strengths}</div></section>
      <section class="card ef-weak"><h2>{_icon("target")} Where to focus</h2><div class="efpills">{weaknesses}</div></section>
      <section class="card ef-ret"><h2>{_icon("prayer")} What you remember</h2>{ret_html}</section>
      <section class="card ef-cal"><h2>{_icon("scale")} Knowing what you know</h2>{cal_html}</section>
      <section class="card ef-dose"><h2>{_icon("flame")} Effort so far</h2><div class="drow">{dose_html}</div></section>
      <section class="card ef-out"><h2>{_icon("medal")} Real-world outcomes</h2>{outcomes}</section>
    </div>
  </div></details>"""


def _subject_name(key: str) -> str:
    s = subjects.get(key)
    return s.name if s else key.replace("_", " ").capitalize()


def _subjects_band(eff: dict, shown: dict, focus: set[str]) -> str:
    per = eff["per_subject"]
    # a subject with no attempts and no started track is grouped, not given an empty strip
    idle = [k for k, d in per.items() if not d["dose"]["attempts"]
            and not any(n in shown for n in report.grid(k)["pillars"])]
    if per:
        strips = "".join(_subject_strip(subj, d, shown, focus)
                         for subj, d in per.items() if subj not in idle)
        if idle:
            names = "".join(f'<span class="ns-chip">{html.escape(_subject_name(k))}</span>' for k in idle)
            strips += (f'<details class="ov-notstarted"><summary>Not started yet <b>({len(idle)})</b>'
                       f'<span class="muted">subjects with no practice yet; each gets its own row '
                       f'after your first attempt</span></summary><div class="ns-list">{names}</div></details>')
        subjects_html = f'<div class="ov-subjects">{strips}</div>'
    else:
        subjects_html = ('<div class="ov-empty"><span class="ov-dash">—</span>'
                         '<span>Practise a subject without AI help and its row '
                         '(ability score, progress on your own, strengths &amp; weak spots) appears here.</span></div>')
    return f"""
  <details class="ov-band ov-fold" open>
    <summary class="ov-band-head"><span class="ov-band-t">{_icon("layers")} By subject</span>
      <span class="muted ov-band-s">each subject is scored on its own, so don't compare them with each other</span></summary><div class="ov-fold-b">
    {subjects_html}
  </div></details>"""


def _subject_strip(subject: str, d: dict, shown: dict, focus: set[str]) -> str:
    u = d["unaided"]
    el = d["elo"]
    bm = d["benchmark"]
    clarity = _clarity(d["calibration"])
    ret = d["retention"]
    dz = d["dose"]

    if bm["n_assessments"] >= 1 and bm["current_theta"] is not None:
        theta_spark = _spark([p["theta"] for p in bm["series"]], "#c9a24b",
                             empty="tested once so far")
        theta_head = (f'<span class="ss-theta">ability score {bm["current_theta"]:+.2f}</span>'
                      f'<span class="muted ss-theta-s">tested {bm["n_assessments"]}× · {bm["bank_size"]} fixed questions</span>')
    else:
        theta_spark = ('<div class="ov-spark-empty muted">no ability score yet — '
                       'take the ability test below</div>')
        theta_head = '<span class="ss-theta muted">ability score —</span>'

    if u["unaided_n"] and u["unaided_slope"] is not None:
        if u["rising"]:
            v_cls, v_word = "rising", "rising"
        elif u["unaided_slope"] < 0:
            v_cls, v_word = "falling", "slipping"
        else:
            v_cls, v_word = "flat", "steady"
        v_detail = f'{u["unaided_rate"]}% right on your own · {u["unaided_slope"]:+.1f}% a day'
    else:
        v_cls, v_word, v_detail = "flat", "—", "not enough practice on your own yet"

    gap_txt = (f'{u["gap"]:+d} points with AI help' + (" · shrinking" if u["closing"] else "")
               if u["gap"] is not None else "not yet compared with AI help")
    ret_txt = (f'{ret["rate"]}% remembered later' if ret["rate"] is not None else "memory not tested yet")
    clar_txt = (f'knows what they know: {clarity} of 100' if clarity is not None else "rate your confidence on answers")
    dose_txt = f'{dz["attempts"]} attempts · {dz["active_days"]} day{"" if dz["active_days"] == 1 else "s"}'

    subj_pillars = {n: c for n, c in report.grid(subject)["pillars"].items() if n in shown}
    invest = _invest(subj_pillars, focus, {p["pillar"] for p in el["strengths"]})

    def _pills(items: list[dict], cls: str, empty: str = "—") -> str:
        if not items:
            return f'<span class="muted ss-none">{empty}</span>'
        return "".join(
            f'<span class="ss-pill {cls}">{html.escape(p["pillar"])} '
            f'<b>{p["rating"]}</b></span>' for p in items[:3]
        )

    strengths = [p for p in el["strengths"] if p["pillar"] in shown]
    return f"""
    <section class="card subject-strip">
      <div class="ss-id">
        <div class="ss-name">{_icon("layers")} {html.escape(_subject_name(subject))}</div>
        <div class="ss-verdict {v_cls}"><span class="ss-vword">{v_word}</span>
          <span class="muted ss-vdetail">{v_detail}</span></div>
        <div class="ss-meta"><span class="ss-tag {v_cls}">{gap_txt}</span>
          <span class="ss-tag">{ret_txt}</span><span class="ss-tag">{clar_txt}</span>
          <span class="ss-tag">{dose_txt}</span></div>
      </div>
      <div class="ss-bench">
        <div class="ss-theta-row">{theta_head}</div>
        {theta_spark}
      </div>
      <div class="ss-elo-col"><div class="ss-elo-k">{_icon("gem")} Strengths</div>
        <div class="ss-pills">{_pills(strengths, "strong")}</div></div>
      <div class="ss-elo-col"><div class="ss-elo-k">{_icon("target")} Work on these</div>
        <div class="ss-pills">{_pills(invest, "weak", "no practised topic here yet")}</div></div>
    </section>"""


# --- achievement badges + chronicle feed ------------------------------------

def _badge_ring(pct: int, rgb: str) -> str:
    """A circular progress ring (r=26, C≈163) — richer than the old thin bar."""
    C = 163.4
    off = f"{C * (1 - pct / 100):.1f}"
    return (
        f'<svg class="bring" viewBox="0 0 60 60" aria-hidden="true">'
        f'<circle cx="30" cy="30" r="26" fill="none" stroke="rgba(255,255,255,.07)" stroke-width="4"/>'
        f'<circle class="bring-arc" cx="30" cy="30" r="26" fill="none" stroke="rgba({rgb},.85)" '
        f'stroke-width="4" stroke-linecap="round" stroke-dasharray="{C}" stroke-dashoffset="{off}" '
        f'transform="rotate(-90 30 30)"/></svg>'
    )


def _badges(achs: list[dict]) -> str:
    """Achievements as real game BADGES: a distinctive emblem, a rarity tier
    (epic/rare/common via colour + glow), a circular progress ring for the locked
    ones, and an obviously-different full-colour "unlocked" state. Earned float to
    the front, then hardest tier first — so the trophy shelf reads at a glance."""
    if not achs:
        return '<div class="bempty muted">No badges yet — your first session earns one.</div>'

    def _sortkey(a):
        tier, _ = _TIER.get(a["title"], ("common", ""))
        return (0 if a["earned"] else 1, _TIER_RANK[tier], -(a["cur"] / max(a["goal"], 1)))

    n_earned = sum(1 for a in achs if a["earned"])
    cells = ""
    for a in sorted(achs, key=_sortkey):
        tier, _ = _TIER.get(a["title"], ("common", ""))
        rim, rgb = _TIER_COLOR[tier]
        title = html.escape(a["title"])
        desc = html.escape(a["desc"])
        if a["earned"]:
            cells += (
                f'<div class="badge earned tier-{tier}" style="--rim:{rim};--rgb:{rgb}" '
                f'title="{title} · {desc} · {tier}">'
                f'<div class="bemblem"><div class="bemblem-in">{_icon(a["icon"], 26)}</div>'
                f'<span class="btick">{_icon("trend", 11)}</span></div>'
                f'<div class="bmeta"><b>{title}</b><span class="bdesc">{desc}</span>'
                f'<span class="btag">{tier} · unlocked</span></div></div>'
            )
        else:
            pct = round(100 * a["cur"] / a["goal"]) if a["goal"] else 0
            cells += (
                f'<div class="badge locked tier-{tier}" style="--rim:{rim};--rgb:{rgb}" '
                f'title="{title} · {desc} · {a["cur"]}/{a["goal"]} · {tier}">'
                f'<div class="bemblem">{_badge_ring(pct, rgb)}'
                f'<div class="bemblem-in">{_icon(a["icon"], 24)}</div></div>'
                f'<div class="bmeta"><b>{title}</b><span class="bdesc">{desc}</span>'
                f'<span class="btag">{a["cur"]}/{a["goal"]} · {pct}%</span></div></div>'
            )
    total = len(achs)
    tally = (f'<div class="btally"><b>{n_earned}</b> of {total} unlocked · '
             '<span class="muted">gold epic · teal rare · bronze common</span></div>')
    return f'{tally}<div class="badgegrid">{cells}</div>'


def _chronicle(sessions: list[dict]) -> str:
    """A richer activity feed (not a bare table): a session-type emblem per row,
    the mode name styled, XP as a prominent pill, plus tags — duration, the day,
    and how the XP was sourced. XP is taken LIVE from the rewards ledger so open /
    never-wrapped sittings no longer show a false "+0 XP"."""
    if not sessions:
        return '<div class="chron-empty muted">No sessions yet — your first session appears here.</div>'

    ledger = _session_ledger_xp(sessions)
    rows = ""
    for x in sessions:
        mode = x["mode"] or "practice"
        icon, label = _MODE_META.get(mode, ("target", mode.capitalize()))
        started = (x["started_at"] or "")
        at = settings.learner_time(started)
        day, clock = (at.strftime("%Y-%m-%d"), at.strftime("%H:%M")) if at else (html.escape(started[:10]), "")
        end = settings.learner_time(x["ended_at"])
        dur = f'{max(1, round((end - at).total_seconds() / 60))} min' if at and end and end >= at else ''

        stored = int(x["xp"] or 0)
        live = int(ledger.get(started, 0))
        xp = live if live else stored          # live ledger wins; stored is the fallback
        xp_cls = "xp-pos" if xp > 0 else ("xp-neg" if xp < 0 else "xp-zero")
        sign = "+" if xp >= 0 else ""

        tags = ((f'<span class="ctag">{_icon("hourglass", 11)} {dur}</span>' if dur else '') +
                f'<span class="ctag">{_icon("calendar", 11)} {day}</span>')

        rows += (
            f'<div class="crow">'
            f'  <div class="cemblem mode-{mode}">{_icon(icon, 18)}</div>'
            f'  <div class="cbody">'
            f'    <div class="cline"><span class="cmode">{html.escape(label)}</span>'
            f'      <span class="cwhen">{clock}</span></div>'
            f'    <div class="ctags">{tags}</div>'
            f'  </div>'
            f'  <div class="cxp {xp_cls}">{sign}{xp}<span>XP</span></div>'
            f'</div>'
        )
    return f'<div class="chronfeed">{rows}</div>'


# --- journey band (timeline + achievements + heatmap + XP curve + chronicle) -

def _activity_card(acts: dict[str, int]) -> str:
    """The last 12 weeks as a week-by-weekday grid that fills the card, with month marks
    above and the numbers that matter below (active days, longest run, this week)."""
    from .settings import learner_today

    today = learner_today()
    start = today - timedelta(days=today.weekday() + 7 * 11)  # a Monday, 12 weeks back
    days = [start + timedelta(days=i) for i in range((today - start).days + 1)]
    maxn = max((acts.get(d.isoformat(), 0) for d in days), default=0) or 1
    cells = ""
    for d in days:
        n = acts.get(d.isoformat(), 0)
        lvl = 0 if n == 0 else 1 + min(3, int(3 * n / maxn))
        cells += (f'<div class="hc l{lvl}" title="{d.strftime("%a %d %b")}: '
                  f'{n} {"activity" if n == 1 else "activities"}"></div>')
    months = ""
    for w in range(12):
        monday = start + timedelta(weeks=w)
        label = monday.strftime("%b") if w == 0 or monday.day <= 7 else ""
        months += f'<span>{label}</span>'
    active = [d for d in days if acts.get(d.isoformat(), 0)]
    best = run = 0
    for d in days:
        run = run + 1 if acts.get(d.isoformat(), 0) else 0
        best = max(best, run)
    week = sum(1 for d in days[-(today.weekday() + 1):] if acts.get(d.isoformat(), 0))
    return (f'<div class="act-grid"><div class="act-months">{months}</div>'
            f'<div class="act-days"><span>Mon</span><span></span><span>Wed</span><span></span>'
            f'<span>Fri</span><span></span><span></span></div><div class="act-cells">{cells}</div></div>'
            f'<div class="act-stats"><div><b>{len(active)}</b><span>active days</span></div>'
            f'<div><b>{best}</b><span>longest run</span></div>'
            f'<div><b>{week}</b><span>this week</span></div></div>'
            f'<div class="muted ov-note">last 12 weeks · each square is a day · brighter = more practice</div>')


def _xp_card(curve: list[tuple[str, int]]) -> str:
    """Cumulative XP as a filled area with its scale, dates and recent gain."""
    if len(curve) < 2:
        return '<div class="ov-spark-empty muted">your XP curve starts with your first graded drill</div>'
    total = curve[-1][1]
    from .settings import learner_today

    cutoff = (learner_today() - timedelta(days=30)).isoformat()
    before = [xp for stamp, xp in curve if stamp[:10] < cutoff]
    gained = total - (before[-1] if before else 0)
    w, h = 300, 120
    from datetime import datetime

    def _t(stamp: str) -> float:
        try:
            return datetime.fromisoformat(stamp[:19].replace(" ", "T")).timestamp()
        except ValueError:
            return 0.0
    t0, t1 = _t(curve[0][0]), _t(curve[-1][0])
    span = (t1 - t0) or 1
    # x by date, so a month-long gap shows as a flat stretch, not as steady growth
    pts = [((_t(stamp) - t0) / span * w, h - 6 - xp / (total or 1) * (h - 16)) for stamp, xp in curve]
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    area = f"0,{h} " + line + f" {w},{h}"
    grid = "".join(f'<line x1="0" x2="{w}" y1="{h - 6 - f * (h - 16):.1f}" y2="{h - 6 - f * (h - 16):.1f}" '
                   f'class="xp-gl"/>' for f in (0.5, 1.0))
    first, last = curve[0][0][:10], curve[-1][0][:10]
    return (f'<div class="xp-head"><b>{total:,}</b><span>XP total</span>'
            f'<em>+{gained:,} in the last 30 days</em></div>'
            f'<div class="xp-chart"><span class="xp-y top">{total:,}</span><span class="xp-y mid">{total // 2:,}</span>'
            f'<svg viewBox="0 0 {w} {h}" preserveAspectRatio="none" aria-label="XP over time">'
            f'<defs><linearGradient id="xpfill" x1="0" y1="0" x2="0" y2="1">'
            f'<stop offset="0" stop-color="#e7b64b" stop-opacity=".38"/>'
            f'<stop offset="1" stop-color="#e7b64b" stop-opacity="0"/></linearGradient></defs>{grid}'
            f'<polygon points="{area}" fill="url(#xpfill)"/>'
            f'<polyline points="{line}" fill="none" stroke="#e7b64b" stroke-width="2" vector-effect="non-scaling-stroke"/>'
            f'</svg></div><div class="xp-x"><span>{first}</span><span>{last}</span></div>')


def _journey_band(ov: dict) -> str:
    ms = journey.milestones()
    acts = journey.activity()
    achs = journey.achievements()
    curve = journey.xp_curve()

    if ms:
        miles = [
            f'<div class="mile"><div class="mdot">{_icon(ic, 18)}</div>'
            f'<div class="mbody"><b>{html.escape(lbl)}</b><span class="muted">{dt}</span></div></div>'
            for dt, ic, lbl in reversed(ms[-30:])
        ]
        # the latest few stay in view; older ones fold away so this card matches its row-mates
        timeline = "".join(miles[:5])
        if len(miles) > 5:
            timeline += (f'<details class="ov-more"><summary>{len(miles) - 5} earlier milestones</summary>'
                         + "".join(miles[5:]) + '</details>')
    else:
        timeline = '<span class="muted">Your journey begins with your first session.</span>'

    ach_html = _badges(achs)

    activity_html = _activity_card(acts)
    xp_html = _xp_card(curve)

    chronicle = _chronicle(ov["sessions"])

    return f"""
  <details class="ov-band ov-fold" open>
    <summary class="ov-band-head"><span class="ov-band-t">{_icon("hourglass")} Your journey</span>
      <span class="muted ov-band-s">milestones · achievements · how often you practise</span></summary><div class="ov-fold-b">
    <div class="ov-trio">
      <section class="card ov-timeline"><h2>{_icon("hourglass")} Milestones</h2>
        <div class="timeline">{timeline}</div></section>
      <section class="card ov-activity"><h2>{_icon("calendar")} Activity</h2>{activity_html}</section>
      <section class="card ov-xp"><h2>{_icon("trend")} XP over time</h2>{xp_html}</section>
    </div>
    <section class="card ov-ach"><h2>{_icon("medal")} Achievements</h2>
      <div class="achgrid">{ach_html}</div></section>
    <section class="card ov-chron"><h2>{_icon("scroll")} Past sessions</h2>
      {chronicle}</section>
  </div></details>"""


def render() -> str:
    ov = report.overview()
    eff = effectiveness.summary()
    # "topics mastered" = the forest's BLOSSOMING grove count (report.mastered_groves),
    # so the headline can't diverge from the forest map. Previously this counted strong
    # grid CELLS (rating-based, per axis) which is a different aggregation entirely and
    # showed 0 while the forest showed blossoming groves.
    strong = ov["mastered_groves"]
    shown, _idle, _info = track_split(ov["grid"])
    focus = _focus(shown)

    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Overview · Ekalavya</title>
<link rel="stylesheet" href="/static/fonts.css">
<style>{_CSS}{journey._JCSS}{effectiveness._EFCSS}{MAP_CSS}{_OVCSS}</style></head><body><div class="wrap ov-wrap">
  <header class="ov-title">
    <div class="brand"><div class="logo"><span class="bowmark">{_BOW}</span> <span class="g">YOUR PROGRESS</span></div>
      <div class="creed" style="font-family:var(--f-serif);font-style:italic">one glance · how far you've come, and whether it's real</div></div>
  </header>
  {_headline(ov, eff, strong)}
  {_quest_band(ov, shown, focus)}
  {_mastery_band(ov, shown)}
  {_subjects_band(eff, shown, focus)}
  {_effectiveness_band(eff, shown, focus)}
  {_journey_band(ov)}
  <script>if(matchMedia('(max-width:700px)').matches)document.querySelectorAll('.ov-fold').forEach(d=>d.open=false)</script>
  <footer class="foot">Ekalavya · the archer who mastered it alone</footer>
</div></body></html>"""


_OVCSS = """
/* ===== Unified Overview (#83) — a COMPLETE SUPERSET of Dashboard + Journey + Effectiveness ===== */
.ov-wrap{gap:32px;max-width:1200px}
.ov-title .brand{display:flex;flex-direction:column;gap:2px}

/* questions still open, by topic */
.dbt{border-top:1px solid var(--line-soft);padding:4px 0}
.dbt summary{display:flex;justify-content:space-between;align-items:center;gap:12px;min-height:44px;cursor:pointer;font-family:var(--f-title);font-size:16px}
.dbt summary b{font-weight:400;color:var(--parch)}
.dbt p{display:flex;justify-content:space-between;align-items:center;gap:14px;margin:0 0 8px;font-size:15px;line-height:1.5;color:var(--parch-dim)}
.dbt button{flex:none;min-height:38px;padding:6px 14px;border-radius:999px;border:1px solid var(--line-gold);background:rgba(9,12,24,.5);color:var(--parch);font:14px var(--f-body);cursor:pointer}
.dbt button:hover{border-color:var(--gold-bright);color:var(--gold-bright)}
.dbt .dbt-go{margin:4px 0 12px;background:linear-gradient(180deg,var(--gold-bright),var(--gold));border-color:var(--gold);color:#2a1c07;font-weight:600}
.dbt .dbt-go:hover{color:#2a1c07}
/* headline: rank/XP identity on the left, the credibility trio on the right */
.ov-hero{background:var(--hero-aura),linear-gradient(120deg,rgba(46,38,30,.85),rgba(12,10,20,.92));
  border:var(--card-edge);border-radius:12px;padding:22px 26px;
  box-shadow:var(--card-lift),0 0 70px -34px rgba(231,182,75,.5),var(--sh-carve);
  display:flex;justify-content:space-between;align-items:center;gap:24px;flex-wrap:wrap;position:relative}
.ov-hero::before,.ov-hero::after{content:"";position:absolute;width:15px;height:15px;border:1.5px solid var(--gold);opacity:.6}
.ov-hero::before{top:8px;left:8px;border-right:0;border-bottom:0}
.ov-hero::after{bottom:8px;right:8px;border-left:0;border-top:0}
.ov-hero-l{display:flex;align-items:center;gap:18px}
.ov-hero-id{min-width:220px}
.ov-creds{display:grid;grid-template-columns:repeat(3,minmax(120px,1fr));gap:12px;flex:1;min-width:300px}
.ov-cred{background:var(--panel-inner);box-shadow:var(--panel-inner-lift);border:1px solid var(--line-soft);
  border-radius:12px;padding:12px 15px;display:flex;flex-direction:column;gap:3px;border-top:2px solid var(--gold-deep)}
.ov-cred.rising{border-top-color:var(--forest-lit)}
.ov-cred.falling{border-top-color:var(--vermilion-glow)}
.ov-cred.flat{border-top-color:var(--peacock-bright)}
.ovc-k{font-family:var(--f-mono);font-size:12px;letter-spacing:.06em;text-transform:uppercase;color:var(--parch-mute)}
.ovc-v{font-family:var(--f-display);font-size:26px;font-weight:800;line-height:1;color:var(--gold-bright);
  font-variant-numeric:tabular-nums;text-transform:capitalize}
.ov-cred.rising .ovc-v{color:var(--forest-lit)}
.ov-cred.falling .ovc-v{color:var(--vermilion-glow)}
.ov-cred.flat .ovc-v{color:var(--peacock-bright)}
.ovc-s{font-family:var(--f-mono);font-size:12px;color:var(--parch-dim)}
@media(max-width:900px){.ov-hero-id{min-width:0}.ov-creds{grid-template-columns:repeat(3,minmax(0,1fr));min-width:0;flex-basis:100%}}
@media(max-width:520px){.ov-creds{grid-template-columns:1fr}.ov-hero-l{width:100%}}

/* what to do next: quests (2/3) beside the "about you" card (1/3), one shared height */
.ov-next{display:grid;grid-template-columns:minmax(0,2fr) minmax(0,1fr);gap:16px;align-items:stretch}
.ov-quests,.ov-about{display:flex;flex-direction:column}
.ov-about .ab-name{font-family:var(--f-title);font-size:16px;color:var(--parch);margin-bottom:6px}
.ov-about .ab-lead{font-family:var(--f-body);font-size:14px;line-height:1.55;color:var(--parch-dim);margin:0 0 10px}
.ov-about .ab-meta{font-family:var(--f-mono);font-size:12px;color:var(--parch-mute);letter-spacing:.04em}
.ov-about .ab-link{margin-top:auto;padding-top:14px;align-self:flex-start;font-family:var(--f-mono);font-size:12px;
  color:var(--gold-bright);text-decoration:none;border-bottom:1px solid var(--gold-deep)}
.ov-about .ab-link:hover,.ov-about .ab-link:focus-visible{color:var(--parch);border-bottom-color:var(--gold-bright)}
@media(max-width:900px){.ov-next{grid-template-columns:minmax(0,1fr)}}

/* labelled band: groups a section of cards under one gold rule */
.ov-band{display:flex;flex-direction:column;gap:16px}
.ov-band-head{display:flex;align-items:baseline;gap:14px;flex-wrap:wrap;
  padding-bottom:10px;border-bottom:1px solid var(--line-soft)}
.ov-fold-b{display:flex;flex-direction:column;gap:16px;padding-top:16px}
summary.ov-band-head{cursor:pointer;list-style:none;min-height:44px}
summary.ov-band-head::-webkit-details-marker{display:none}
summary.ov-band-head::after{content:"";width:8px;height:8px;margin:0 6px 0 auto;align-self:center;flex:none;border-right:1.5px solid var(--gold);
  border-bottom:1.5px solid var(--gold);transform:rotate(45deg);transition:transform .2s cubic-bezier(.22,.7,.25,1)}
.ov-fold[open]>summary::after{transform:rotate(225deg)}
summary.ov-band-head:hover .ov-band-t{color:var(--gold-bright)}
@media(max-width:700px){   /* long sections start closed on a phone; the subtitle says what is inside */
  .ov-wrap{gap:22px}
  summary.ov-band-head{display:grid;grid-template-columns:1fr auto;gap:2px 14px}
  summary.ov-band-head .ov-band-s{grid-row:2}
  summary.ov-band-head::after{grid-row:1/3;grid-column:2}
}
.ov-band-t{font-family:var(--f-title);font-size:19px;color:var(--parch);display:flex;align-items:center;gap:10px}
.ov-band-t.sm{font-size:16px}
.ov-band-t .ic{color:var(--gold-bright);width:18px;height:18px}
.ov-band-s{font-family:var(--f-body);font-style:italic;font-size:13.5px}

/* calibration beside the axis bars, one shared height */
.ov-pair{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:16px;align-items:stretch}
.ov-pair>.card{grid-area:auto}
.ov-axes{display:flex;flex-direction:column}
.ov-axes .bars{flex:1;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px 18px;align-content:space-evenly}
@media(max-width:900px){.ov-pair{grid-template-columns:minmax(0,1fr)}}
@media(max-width:560px){.ov-axes .bars{grid-template-columns:minmax(0,1fr)}}

/* by subject: one full-width row per subject (identity · benchmark · strengths · invest),
   so any number of subjects tiles evenly — no uneven heights, no orphan cells */
.ov-subjects{display:flex;flex-direction:column;gap:14px}
.subject-strip{display:grid;gap:18px 22px;align-items:start;
  grid-template-columns:minmax(0,1.25fr) minmax(0,1fr) minmax(0,1fr) minmax(0,1fr)}
.ss-id{display:flex;flex-direction:column;gap:8px}
.ss-bench{display:flex;flex-direction:column;gap:8px}
.ss-none{font-family:var(--f-body);font-style:italic;font-size:12.5px}
@media(max-width:1000px){.subject-strip{grid-template-columns:minmax(0,1fr) minmax(0,1fr)}}
@media(max-width:560px){.subject-strip{grid-template-columns:minmax(0,1fr)}}
.ss-head{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap}
.ss-name{font-family:var(--f-title);font-size:18px;color:var(--parch);display:flex;align-items:center;gap:9px}
.ss-name .ic{color:var(--gold-bright)}
.ss-verdict{display:flex;align-items:baseline;flex-wrap:wrap;gap:2px 10px}
.ss-vword{font-family:var(--f-title);font-size:15px;color:var(--gold-bright);text-transform:capitalize}
.ss-verdict.rising .ss-vword{color:var(--forest-lit)}
.ss-verdict.falling .ss-vword{color:var(--vermilion-glow)}
.ss-verdict.flat .ss-vword{color:var(--peacock-bright)}
.ss-vdetail{font-family:var(--f-mono);font-size:12px}
.ss-theta-row{display:flex;align-items:baseline;gap:10px;flex-wrap:wrap}
.ss-theta{font-family:var(--f-display);font-size:18px;font-weight:700;color:var(--gold-bright);font-variant-numeric:tabular-nums}
.ss-theta.muted{color:var(--parch-mute)}
.ss-theta-s{font-family:var(--f-mono);font-size:12px}
.ov-spark{width:100%;height:52px}
.ov-spark-empty{min-height:52px;font-family:var(--f-mono);font-size:12px;line-height:1.6;
  background:var(--panel-inner);box-shadow:var(--panel-inner-lift);border-radius:8px;padding:14px}
.ov-spark-empty code{white-space:nowrap}
.ss-meta{display:flex;flex-wrap:wrap;gap:8px}
.ss-tag{font-family:var(--f-mono);font-size:12px;letter-spacing:.02em;color:var(--parch-dim);
  background:var(--panel-inner);box-shadow:var(--panel-inner-lift);border:1px solid var(--line-soft);
  border-radius:20px;padding:4px 11px}
.ss-tag.rising{color:var(--forest-lit);border-color:rgba(82,160,97,.4)}
.ss-tag.falling{color:var(--vermilion-glow);border-color:rgba(214,59,42,.4)}
.ss-elo-k{font-family:var(--f-mono);font-size:12px;letter-spacing:.05em;text-transform:uppercase;color:var(--parch-mute);
  display:flex;align-items:center;gap:6px;margin-bottom:7px}
.ss-elo-k .ic{width:13px;height:13px;color:var(--gold-bright)}
.ss-pills{display:flex;flex-direction:column;gap:6px}
.ss-pill{font-family:var(--f-title);font-size:12.5px;color:var(--parch-dim);background:var(--panel-inner);
  box-shadow:var(--panel-inner-lift);border:1px solid var(--line-soft);border-radius:7px;padding:6px 10px;
  display:flex;justify-content:space-between;gap:8px}
.ss-pill b{font-family:var(--f-mono);font-variant-numeric:tabular-nums;flex:none}
.ss-pill.strong{border-color:rgba(231,182,75,.28)}.ss-pill.strong b{color:var(--gold-bright)}
.ss-pill.weak{border-color:rgba(214,59,42,.28)}.ss-pill.weak b{color:var(--vermilion-glow)}

/* journey: three equal cards in one row, then achievements and the chronicle full width */
.ov-trio{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px;align-items:stretch}
.ov-trio .card{display:flex;flex-direction:column}
.ov-trio .ov-activity{overflow:visible}
.ov-xp .ov-spark-empty{margin:auto 0}
.act-grid{display:grid;grid-template-columns:auto 1fr;grid-template-rows:auto 1fr;gap:4px 8px;margin-top:6px}
.act-months{grid-column:2;display:grid;grid-template-columns:repeat(12,1fr);gap:4px;font-family:var(--f-mono);font-size:12px;color:var(--parch-mute)}
.act-days{grid-row:2;display:grid;grid-template-rows:repeat(7,1fr);gap:4px;font-family:var(--f-mono);font-size:12px;line-height:1;color:var(--parch-mute);align-items:center}
.act-cells{grid-row:2;grid-column:2;display:grid;grid-template-rows:repeat(7,1fr);grid-auto-flow:column;grid-template-columns:repeat(12,1fr);gap:4px}
.act-cells .hc{aspect-ratio:1;width:100%;border-radius:3px;background:rgba(231,182,75,.07);border:1px solid rgba(231,182,75,.10)}
.act-cells .hc.l1{background:rgba(231,182,75,.35)}.act-cells .hc.l2{background:rgba(231,182,75,.55)}
.act-cells .hc.l3{background:rgba(231,182,75,.78)}.act-cells .hc.l4{background:#f7d98a;box-shadow:0 0 8px rgba(247,217,138,.45)}
.act-stats,.xp-head{display:flex;gap:10px;margin-top:14px}
.act-stats div{flex:1;background:var(--panel-inner);border:1px solid var(--line-soft);border-radius:8px;padding:8px 10px;display:flex;flex-direction:column;gap:2px}
.act-stats b,.xp-head b{font-family:var(--f-display);font-size:20px;color:var(--gold-bright);font-variant-numeric:tabular-nums}
.act-stats span,.xp-head span{font-family:var(--f-mono);font-size:12px;letter-spacing:.04em;color:var(--parch-mute)}
.xp-head{align-items:baseline;margin:6px 0 10px}
.xp-head b{font-size:26px}
.xp-head em{margin-left:auto;font-style:normal;font-family:var(--f-mono);font-size:12px;color:var(--peacock-bright)}
.xp-chart{position:relative;flex:1;min-height:120px;padding-left:44px}
.xp-chart svg{width:100%;height:100%;min-height:120px;display:block;border-bottom:1px solid var(--line-soft)}
.xp-gl{stroke:rgba(231,182,75,.12);stroke-dasharray:3 4;vector-effect:non-scaling-stroke}
.xp-y{position:absolute;left:0;font-family:var(--f-mono);font-size:12px;color:var(--parch-mute)}
.xp-y.top{top:0}.xp-y.mid{top:calc(50% - 6px)}
.xp-x{display:flex;justify-content:space-between;padding-left:44px;margin-top:4px;font-family:var(--f-mono);font-size:12px;color:var(--parch-mute)}
.ov-note{font-size:12px;margin-top:8px}
.ov-ach .achgrid{display:block}
.ov-ach .badgegrid{grid-template-columns:repeat(3,minmax(0,1fr))}
.ov-chron .chronfeed{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px 16px}
@media(max-width:900px){.ov-trio{grid-template-columns:minmax(0,1fr) minmax(0,1fr)}.ov-timeline{grid-column:1/-1}}
@media(max-width:700px){.ov-ach .badgegrid,.ov-chron .chronfeed{grid-template-columns:minmax(0,1fr)}}
@media(max-width:560px){.ov-trio{grid-template-columns:minmax(0,1fr)}}

/* effectiveness: pair the benchmark with outcomes so no card spans a whole row half-empty */
@media(min-width:821px){.ov-wrap .efgrid{grid-template-areas:
  "bench bench bench out out out" "unaided unaided unaided gap gap gap" "elo elo elo elo elo elo"
  "strong strong strong weak weak weak" "ret ret cal cal dose dose"}}

/* empty-state pill shared across the effectiveness + subject cards */
.ov-empty{display:flex;align-items:center;gap:14px;min-height:52px;padding:12px 16px;
  background:var(--panel-inner);box-shadow:var(--panel-inner-lift);border:1px solid var(--line-soft);border-radius:9px}
.ov-empty .ov-dash{font-family:var(--f-display);font-weight:800;font-size:34px;color:var(--parch-mute);line-height:1;flex:none}
.ov-empty>span:last-child{font-family:var(--f-body);font-size:13px;line-height:1.45;color:var(--parch-dim)}

/* ===== HUD polish: hero medallion pulse + credibility hover ===== */
.ov-hero{overflow:hidden}
.ov-hero .rank-medallion{position:relative}
.ov-hero .rank-medallion::after{content:"";position:absolute;inset:-6px;border-radius:50%;
  background:radial-gradient(circle,rgba(231,182,75,.22),transparent 70%);z-index:-1;opacity:.7}
.chip{transition:border-color .15s ease,color .15s ease}
.chip:hover{border-color:var(--gold-deep);color:var(--gold-bright)}

/* ===== Achievement BADGES — a trophy shelf, not a checklist ===== */
.ov-ach .btally{font-family:var(--f-mono);font-size:12px;color:var(--parch-dim);margin:-4px 0 14px}
.ov-ach .btally b{font-family:var(--f-display);font-size:16px;color:var(--gold-bright);font-weight:800}
.badgegrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(196px,1fr));gap:13px}
.badge{position:relative;display:flex;gap:13px;align-items:center;border-radius:14px;padding:13px 15px;
  background:var(--panel-inner);box-shadow:var(--panel-inner-lift);border:1px solid var(--line-soft);
  transition:box-shadow .15s ease,border-color .15s ease;overflow:hidden}
/* the emblem: a coin-like disc that carries the tier colour */
.bemblem{position:relative;width:52px;height:52px;flex:none;display:grid;place-items:center}
.bemblem-in{position:absolute;inset:9px;border-radius:50%;display:grid;place-items:center;
  border:1.5px solid var(--rim);background:radial-gradient(circle at 50% 32%,rgba(var(--rgb),.18),rgba(6,9,20,.55));}
.bemblem-in .ic{color:var(--rim)}
.bring{position:absolute;inset:0;width:52px;height:52px}
.bring-arc{transition:stroke-dashoffset .8s cubic-bezier(.22,.7,.25,1)}
/* LOCKED: dim silhouette + the progress ring toward the next unlock */
.badge.locked{filter:grayscale(.35);opacity:.82}
.badge.locked .bemblem-in{background:rgba(6,9,20,.5)}
.badge.locked .bemblem-in .ic{color:var(--parch-mute)}
.badge.locked .btag{color:var(--parch-mute)}
/* EARNED: full colour, a tier-tinted rim glow, and an unlocked flourish tick */
.badge.earned{border-color:color-mix(in srgb,var(--rim) 55%,transparent);
  background:linear-gradient(150deg,rgba(var(--rgb),.14),var(--panel-inner));
  box-shadow:var(--panel-inner-lift),0 0 22px -8px rgba(var(--rgb),.55),inset 0 0 24px -18px rgba(var(--rgb),.9)}
.badge.earned .bemblem-in{border-width:2px;background:radial-gradient(circle at 50% 30%,rgba(var(--rgb),.34),rgba(6,9,20,.55));
  box-shadow:0 0 16px -4px rgba(var(--rgb),.7),inset 0 0 10px -4px rgba(var(--rgb),.9)}
.badge.earned .btag{color:var(--rim)}
.btick{position:absolute;right:-1px;bottom:-1px;width:17px;height:17px;border-radius:50%;
  display:grid;place-items:center;background:var(--rim);box-shadow:0 0 8px -1px rgba(var(--rgb),.9)}
.btick .ic{color:#12100a;width:11px;height:11px;stroke-width:2.4}
.badge:hover{border-color:var(--rim);
  box-shadow:var(--panel-inner-lift),0 10px 24px -12px rgba(var(--rgb),.6)}
.bmeta{min-width:0;display:flex;flex-direction:column;gap:1px}
.bmeta b{font-family:var(--f-title);font-size:13.5px;color:var(--parch);line-height:1.15}
.badge.earned .bmeta b{color:var(--gold-bright)}
.bdesc{font-family:var(--f-mono);font-size:12px;color:var(--parch-dim);line-height:1.3}
.btag{font-family:var(--f-mono);font-size:12px;letter-spacing:.05em;text-transform:uppercase;margin-top:3px}
.bempty{font-family:var(--f-mono);font-size:12px;padding:14px 0}
/* a sheen crosses an epic earned coin once, when it is pointed at */
.badge.earned.tier-epic .bemblem::before{content:"";position:absolute;inset:0;border-radius:50%;
  background:conic-gradient(from 0deg,transparent 0deg,rgba(255,255,255,.28) 24deg,transparent 60deg);
  opacity:0;pointer-events:none;mix-blend-mode:screen}
@media(hover:hover) and (pointer:fine){.badge.earned.tier-epic:hover .bemblem::before{animation:ovSheen 1.1s cubic-bezier(.22,.7,.25,1)}}
@keyframes ovSheen{from{opacity:1}to{opacity:0;transform:rotate(360deg)}}

/* ===== Chronicle — a richer activity feed ===== */
.chronfeed{display:flex;flex-direction:column;gap:9px}
.crow{display:flex;align-items:center;gap:13px;padding:10px 13px;border-radius:12px;
  background:var(--panel-inner);box-shadow:var(--panel-inner-lift);border:1px solid var(--line-soft);
  border-left:3px solid var(--gold-deep);transition:border-color .15s ease}
.crow:hover{border-left-color:var(--gold)}
.cemblem{width:38px;height:38px;flex:none;border-radius:10px;display:grid;place-items:center;
  color:var(--gold-bright);background:radial-gradient(circle at 50% 32%,rgba(231,182,75,.16),rgba(6,9,20,.5));
  border:1px solid var(--line-gold)}
.cemblem .ic{color:var(--gold-bright)}
/* mode-tinted emblems so the feed reads by shape AND colour */
.cemblem.mode-boss{color:var(--vermilion-glow);border-color:rgba(214,59,42,.4);
  background:radial-gradient(circle at 50% 32%,rgba(214,59,42,.16),rgba(6,9,20,.5))}
.cemblem.mode-boss .ic{color:var(--vermilion-glow)}
.cemblem.mode-blitz,.cemblem.mode-gauntlet{color:var(--peacock-bright);border-color:rgba(87,211,206,.4);
  background:radial-gradient(circle at 50% 32%,rgba(87,211,206,.15),rgba(6,9,20,.5))}
.cemblem.mode-blitz .ic,.cemblem.mode-gauntlet .ic{color:var(--peacock-bright)}
.cbody{flex:1;min-width:0}
.cline{display:flex;align-items:baseline;justify-content:space-between;gap:8px}
.cmode{font-family:var(--f-title);font-size:13.5px;color:var(--parch)}
.cwhen{font-family:var(--f-mono);font-size:12px;color:var(--parch-mute);flex:none}
.ctags{display:flex;flex-wrap:wrap;gap:6px;margin-top:5px}
.ctag{font-family:var(--f-mono);font-size:12px;color:var(--parch-dim);display:inline-flex;align-items:center;gap:4px;
  background:rgba(6,9,20,.4);border:1px solid var(--line-soft);border-radius:20px;padding:2px 8px}
.ctag .ic{width:11px;height:11px;color:var(--parch-mute)}
.ov-go{min-height:40px;padding:8px 16px;margin-top:8px;border-radius:999px;border:1px solid var(--line-gold);background:none;color:var(--gold-bright);font:600 14px var(--f-title);cursor:pointer}
.ov-go:hover{border-color:var(--gold-bright)}
/* XP: a prominent pill, not a table cell */
.cxp{flex:none;font-family:var(--f-display);font-size:19px;font-weight:800;font-variant-numeric:tabular-nums;
  line-height:1;padding:8px 12px;border-radius:10px;display:flex;align-items:baseline;gap:3px;
  color:var(--gold-bright);background:rgba(231,182,75,.10);border:1px solid var(--line-gold)}
.cxp span{font-family:var(--f-mono);font-size:12px;font-weight:500;letter-spacing:.08em;color:var(--parch-mute)}
.cxp.xp-neg{color:var(--vermilion-glow);background:rgba(214,59,42,.10);border-color:rgba(214,59,42,.35)}
.cxp.xp-zero{color:var(--parch-mute);background:rgba(6,9,20,.4);border-color:var(--line-soft)}
.chron-empty{font-family:var(--f-mono);font-size:12px;padding:14px 0}
@media(max-width:420px){.cxp{font-size:16px;padding:7px 10px}.cemblem{width:34px;height:34px}}
"""

# Skill-map CSS, shared with the Profile page (profileview) so both maps look the same.
MAP_CSS = """
/* skill map: a heat-map that fits its card at every width (no inner scrollbar) */
.ov-map .legend{margin:0 0 10px;gap:8px 16px}
.legend-tip{color:var(--parch-mute);text-transform:none;letter-spacing:0}
@media(hover:none){.legend-tip{display:none}}
table.hm{width:100%;table-layout:fixed;border-collapse:separate;border-spacing:3px}
.hm th.hm-p{width:30%;text-align:left;font-family:var(--f-body);font-weight:400;font-size:13px;color:var(--parch);
  line-height:1.25;padding:2px 10px 2px 0;overflow-wrap:anywhere}
.hm th.hm-ax{vertical-align:bottom;height:128px;padding:0 0 4px;font-weight:400}
.hm th.hm-ax span{display:inline-block;writing-mode:vertical-rl;transform:rotate(180deg);white-space:nowrap;
  font-family:var(--f-mono);font-size:12px;letter-spacing:.04em;text-transform:uppercase;color:var(--parch-mute)}
/* few, wide columns: labels lie flat once every column can hold its longest label */
.ov-map{container-type:inline-size}
@container (min-width:1060px){
  .hm-few th.hm-ax{height:auto;padding:0 2px 8px}
  .hm-few th.hm-ax span{writing-mode:horizontal-tb;transform:none;white-space:nowrap;line-height:1.3}
}
.hm td.hm-c{padding:0;height:24px}
.hm td.hm-c i{display:block;height:100%;border-radius:4px;border:1px solid;border-color:transparent}
.hm td.hm-c.none i{border:1px dashed var(--line-soft);opacity:.45}
.hm td.hm-c:hover i{outline:1px solid var(--gold-bright);outline-offset:1px}
.hm tr.hm-grp th{text-align:left;padding:12px 0 4px;font-family:var(--f-mono);font-size:12px;font-weight:400;
  letter-spacing:.08em;text-transform:uppercase;color:var(--gold-bright);border-bottom:1px solid var(--line-soft)}
.hm tr.hm-grp th span{color:var(--parch-mute);margin-left:6px}
.hm tbody tr:not(.hm-grp):hover th.hm-p{color:var(--gold-bright)}
.ov-more,.ov-notstarted{margin-top:14px;border:1px solid var(--line-soft);border-radius:10px;background:var(--panel-inner)}
.ov-more>summary,.ov-notstarted>summary{cursor:pointer;list-style:none;padding:11px 14px;display:flex;flex-wrap:wrap;
  align-items:baseline;gap:4px 10px;font-family:var(--f-title);font-size:14px;color:var(--parch)}
.ov-more>summary::-webkit-details-marker,.ov-notstarted>summary::-webkit-details-marker{display:none}
.ov-more>summary::before,.ov-notstarted>summary::before{content:"";width:7px;height:7px;border-right:1.5px solid var(--gold-deep);
  border-bottom:1.5px solid var(--gold-deep);transform:rotate(-45deg);transition:transform .2s;align-self:center}
.ov-more[open]>summary::before,.ov-notstarted[open]>summary::before{transform:rotate(45deg)}
.ov-more>summary:hover,.ov-notstarted>summary:hover{color:var(--gold-bright)}
.ov-notstarted summary b{color:var(--gold-bright);font-family:var(--f-mono);font-size:13px}
.ov-notstarted summary .muted{font-family:var(--f-body);font-style:italic;font-size:13px;flex-basis:100%;padding-left:17px}
.ns-list{display:flex;flex-wrap:wrap;gap:8px;padding:2px 14px 14px}
.ns-chip{font-family:var(--f-body);font-size:13px;color:var(--parch-dim);border:1px solid var(--line-soft);
  border-radius:999px;padding:4px 12px;background:rgba(6,9,20,.4)}
.ov-more{margin-top:8px}.ov-more>summary{font-family:var(--f-mono);font-size:12px;color:var(--parch-dim)}
.ov-more .mile:first-of-type{margin-top:0}
@media(max-width:560px){
  table.hm{border-spacing:1px}
  .hm th.hm-p{width:36%;font-size:12px;padding-right:6px}
  .hm th.hm-ax{height:140px}.hm th.hm-ax span{letter-spacing:0}
  .hm td.hm-c{height:20px}.hm td.hm-c i{border-radius:2px}
}
"""
