"""Eval harness: ask a model for scene specs and measure how often they are usable, with and without repair.

Run:  .venv/bin/python scripts/scene_eval.py --provider kimi --model k3 --n 36 [--verify] [--out /tmp/ev.jsonl]

Per prompt, one conversation: the model's first reply is scored (first try = no check_scene); if it is not ok,
the check_scene result is fed back and the model repairs, up to 3 rounds (after repair). Scores:
  parsed    a JSON object could be extracted
  valid     the normaliser accepts it
  ok        check_scene ok (normaliser + semantic rules)
  verified  scene_verify browser pipeline verdict == pass (only with --verify; slow, one run per distinct final spec)
Never prints or logs keys; a provider with no key is reported and skipped.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import signal
from collections import Counter

from eklavya.providers import build_chat_model, get_provider
from eklavya.scene_spec import cheatsheet, validate_scene
from eklavya.tools import check_scene

MAX_REPAIRS = 3
VERIFY_STAGES = ["load", "motion", "geometry"]   # browser stages that catch what a human sees; keeps a run to ~1 min per spec

# (tier, prompt). template = a named template fits; custom = needs hand-built objects; longtail = stretches the engine
PROMPTS = [
    ("template", "Show how changing the slope and intercept moves a line y = m*x + b."),
    ("template", "Plot y = a*x^2 + b*x + c and let me drag the coefficients."),
    ("template", "Show how a 2x2 matrix transforms the unit square."),
    ("template", "What does the matrix [[0,-1],[1,0]] do to the vector (2,1)?"),
    ("template", "Show how the normal distribution changes with its mean and standard deviation."),
    ("template", "Show an exponential distribution and how the rate changes its shape."),
    ("template", "Show a small neural network forward pass with 3 inputs, 4 hidden units and 2 outputs."),
    ("template", "Animate the data flow through a 2-layer MLP."),
    ("template", "Show self-attention weights as a heatmap for the sentence 'the cat sat on the mat'."),
    ("template", "Visualise which tokens attend to which in 'she gave him the book'."),
    ("template", "Show how BFS visits the nodes of a small graph starting from A."),
    ("template", "Walk through DFS on a 6-node graph."),
    ("template", "Explain bubble sort on [5, 2, 4, 1, 3]."),
    ("template", "Show insertion sort on [9, 3, 7, 1, 5]."),
    ("template", "Show gradient descent on a bowl-shaped loss surface with a learning-rate slider."),
    ("template", "Show how a too-large learning rate makes gradient descent overshoot a minimum."),
    ("custom", "Show sin(x) and cos(x) together and a slider for the phase shift of cos."),
    ("custom", "Show how the mean and median of a skewed data set differ using bars."),
    ("custom", "Compare linear and quadratic growth as n increases, with a table of values."),
    ("custom", "Show the sigmoid function and its derivative together."),
    ("custom", "Show the dot product of two 2D vectors geometrically with a slider for the angle."),
    ("custom", "Show a simple moving average over a noisy time series."),
    ("custom", "Show a finite state machine for a traffic light as a graph with steps."),
    ("custom", "Show the bias-variance tradeoff as two curves with a model-complexity slider."),
    ("custom", "Show precision and recall for a classifier as a threshold slider moves."),
    ("custom", "Show binary search on a sorted array of 8 numbers step by step."),
    ("custom", "Show the code of a for-loop summing 1..n and highlight each line as it runs."),
    ("custom", "Show Bayes' rule with a table of prior, likelihood and posterior and sliders for the prior."),
    ("longtail", "Show the architecture of a RAG system: user, retriever, vector store, LLM, answer, as a graph."),
    ("longtail", "Show a sequence of messages between a client, an API gateway and a database with a retry."),
    ("longtail", "Show 2D word embeddings where king - man + woman lands near queen."),
    ("longtail", "Show how a stack and a heap are laid out in memory for a small function call."),
    ("longtail", "Show the Pythagorean theorem proof by rearranging squares."),
    ("longtail", "Show eigenvectors of a 2x2 matrix staying on their line while other vectors rotate."),
    ("longtail", "Show the central limit theorem: bars of sample means getting more bell-shaped as n grows."),
    ("longtail", "Show cross-entropy loss as a function of predicted probability for the true class."),
]


def extract_json(text: str):
    fenced = re.search(r"```(?:scene|json)?\s*(\{.*\})\s*```", text, re.S)
    body = fenced.group(1) if fenced else text[text.find("{"): text.rfind("}") + 1]
    return json.loads(body)


def score(reply: str) -> dict:
    """parsed / valid / ok for one reply, plus the errors that blocked it."""
    row = {"parsed": False, "valid": False, "ok": False, "errors": [], "spec": None}
    try:
        raw = extract_json(reply)
    except Exception as e:  # noqa: BLE001 - not JSON is the finding
        row["errors"] = ["no JSON object found in reply"]
        # Keep why (no braces at all vs. a JSON syntax error) and the reply itself, so the
        # cause can be told apart afterwards instead of being collapsed into one message.
        row["parse_error"] = f"{type(e).__name__}: {str(e)[:100]}"
        row["reply_head"], row["reply_tail"] = reply[:400], reply[-200:]
        row["reply_chars"] = len(reply)
        return row
    row["parsed"] = True
    result = json.loads(check_scene(json.dumps(raw)))
    row["ok"] = result["ok"]
    row["errors"] = result["errors"]
    row["valid"] = validate_scene(raw)[0] is not None
    row["spec"] = raw
    row["feedback"] = result
    return row


def run_prompt(model, system: str, tier: str, prompt: str) -> dict:
    messages = [("system", system), ("human", prompt)]
    first = score(model.invoke(messages).text)
    final, rounds = first, 0
    while not final["ok"] and rounds < MAX_REPAIRS:
        rounds += 1
        feedback = final.get("feedback") or {"ok": False, "errors": final["errors"]}
        messages += [("ai", json.dumps(final["spec"]) if final["spec"] else "(no JSON)"),
                     ("human", "check_scene result: " + json.dumps({k: feedback.get(k) for k in ("ok", "errors", "warnings", "repair_hints")})
                      + "\nFix every error and reply with ONLY the corrected JSON scene spec.")]
        final = score(model.invoke(messages).text)
    return {"tier": tier, "prompt": prompt, "first": {k: first[k] for k in ("parsed", "valid", "ok", "errors")},
            "final": {k: final[k] for k in ("parsed", "valid", "ok", "errors")}, "repairs": rounds,
            "first_spec": first["spec"], "final_spec": final["spec"]}


def verified(spec, cache: dict) -> tuple[bool, list]:
    """(passed, failing findings). The findings say which check failed, not just that one did."""
    from eklavya.scene_spec import normalise_scene
    from eklavya.scene_verify import verify_scene

    key = json.dumps(spec, sort_keys=True)
    if key not in cache:
        report = verify_scene(normalise_scene(spec)[0], only=VERIFY_STAGES)
        failing = [{"stage": st["stage"], **{k: f.get(k) for k in ("check", "message")}}
                   for st in report["stages"] if st["status"] == "fail" for f in st["findings"]
                   if f.get("severity", "fail") == "fail"][:6]
        cache[key] = (report["verdict"] == "pass", failing)
    return cache[key]


def failure_kind(error: str) -> str:
    """Collapse an error message to a type so counts group across prompts."""
    return re.sub(r"'[^']*'|\"[^\"]*\"|\d+(\.\d+)?|\[[^\]]*\]", "_", error)[:90]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", default=None)
    ap.add_argument("--model", default=None)
    ap.add_argument("--n", type=int, default=len(PROMPTS))
    ap.add_argument("--verify", action="store_true", help="also run the browser verifier on first-try and final specs (slow)")
    ap.add_argument("--out", default=None, help="write per-prompt rows as JSON lines")
    ap.add_argument("--max-tokens", type=int, default=4000, help="output cap per reply (thinking tokens count against it)")
    ap.add_argument("--resume", action="store_true", help="skip prompts already in --out and append the rest")
    ap.add_argument("--timeout", type=int, default=900, help="seconds allowed per prompt, repairs and verify included")
    args = ap.parse_args()

    provider = get_provider(args.provider)
    if not provider.is_configured():
        print(f"{provider.label}: no API key configured (set {provider.token_env[0]}); skipping")
        return
    model = build_chat_model(args.provider, args.model, max_tokens=args.max_tokens)
    system = "Reply with ONLY one JSON scene spec, no prose.\n\n" + cheatsheet()
    rows, cache = [], {}
    already = set()
    if args.resume and args.out and os.path.exists(args.out):
        with open(args.out) as f:
            rows = [r for r in map(json.loads, filter(str.strip, f)) if "first" in r]  # re-run error rows
        already = {r["prompt"] for r in rows}
        with open(args.out, "w") as f:
            f.writelines(json.dumps(r) + "\n" for r in rows)

    def on_timeout(signum, frame):
        raise TimeoutError(f"no result within {args.timeout}s")

    signal.signal(signal.SIGALRM, on_timeout)
    for tier, prompt in PROMPTS[: args.n]:
        if prompt in already:
            continue
        signal.alarm(args.timeout)  # a hung API call or browser step must not stall the whole run
        try:
            row = run_prompt(model, system, tier, prompt)
            if args.verify and row.get("final_spec") is not None:
                # An invalid first-try spec cannot be normalised, so it is never sent to the verifier.
                first_ok, row["first_verify_failures"] = (
                    verified(row["first_spec"], cache) if row["first"]["valid"] else (False, []))
                final_ok, row["final_verify_failures"] = verified(row["final_spec"], cache)
                row["first_verified"] = first_ok
                row["final_verified"] = row["final"]["ok"] and final_ok
        except Exception as e:  # noqa: BLE001 - report and keep going
            row = {"tier": tier, "prompt": prompt, "error": f"{type(e).__name__}: {str(e)[:120]}"}
        signal.alarm(0)
        rows.append(row)
        print(json.dumps({k: v for k, v in row.items() if not k.endswith("_spec")}), flush=True)
        if args.out:
            with open(args.out, "a") as f:
                f.write(json.dumps(row) + "\n")

    done = [r for r in rows if "first" in r]
    print(f"\n{provider.label} {args.model or provider.default_model}: {len(done)}/{len(rows)} prompts answered")
    for label, pick in (("first try", "first"), ("after repair", "final")):
        counts = "  ".join(f"{k} {sum(r[pick][k] for r in done)}/{len(done)}" for k in ("parsed", "valid", "ok"))
        extra = ""
        if args.verify:
            extra = f"  verified {sum(bool(r.get('first_verified' if pick == 'first' else 'final_verified')) for r in done)}/{len(done)}"
        print(f"{label:13s} {counts}{extra}")
    print("top failures:", Counter(failure_kind(e) for r in done for e in r["first"]["errors"]).most_common(5))


if __name__ == "__main__":
    main()
