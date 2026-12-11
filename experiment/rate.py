"""The student's blinded A/B rating page (PROTOCOL.md: "Human rating procedure").

    uv run python experiment/rate.py calibration            # once: pick the 5 calibration statements
    uv run python experiment/rate.py setup --system human   # once: build the blinded pairs (base vs human)
    uv run python experiment/rate.py                        # open the rating page (any time; it resumes)

Steps 1-2 are done by Claude; the student only uses the last command.

The page shows one Lean proof at a time with two English proofs, "Proof A" and "Proof B". Which system wrote
which is random (seed 42) and stored in data/eval/rating_key.json, which the student must not open until all
ratings are in. The page itself never receives system names. The 5 calibration pairs come first (one per
subject, from approved statements that weren't drawn) and are not analyzed; then the 50 eval_human pairs in a
shuffled order. Every click is saved at once to data/eval/ratings.jsonl, so the page can be closed and reopened.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import sys
import threading
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prompt import ROOT, lean_for_prompt  # noqa: E402  (the Lean exactly as the models saw it)

EVAL = ROOT / "data/eval"
CALIBRATION = EVAL / "calibration.jsonl"
ITEMS = EVAL / "rating_items.json"     # what the page shows (no system names)
KEY = EVAL / "rating_key.json"         # which system is A / B: DON'T OPEN until all ratings are in
RATINGS = EVAL / "ratings.jsonl"       # the student's ratings (append-only log; the last entry per item counts)
DOMAINS = ["algebra", "real_analysis", "complex_analysis", "topology", "linear_algebra"]
LOCK = threading.Lock()


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()] if path.exists() else []


def make_calibration(seed: int) -> None:
    """One approved-but-not-drawn statement per subject (PROTOCOL: calibration pairs, not analyzed)."""
    if CALIBRATION.exists():
        sys.exit(f"{CALIBRATION} already exists; not changing it")
    with (EVAL / "screening.csv").open(encoding="utf-8-sig", newline="") as f:
        approved = {r["cand_id"] for r in csv.DictReader(f) if r["approve"] == "y"}
    drawn = {r["id"] for r in read_jsonl(EVAL / "human_pool.jsonl")}
    candidates = [r for r in read_jsonl(EVAL / "candidates.jsonl")
                  if r["meta"].get("cand_id") in approved and r["id"] not in drawn]
    rng = random.Random(seed)
    chosen = []
    for d in DOMAINS:
        pool = sorted((r for r in candidates if r["meta"]["domain"] == d), key=lambda r: r["id"])
        chosen.append(rng.choice(pool))
    with CALIBRATION.open("w", encoding="utf-8") as f:
        for r in chosen:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"wrote {CALIBRATION}: " + ", ".join(f"{r['meta']['domain']} {r['id']}" for r in chosen))


def setup(system: str, seed: int) -> None:
    """Build the blinded pairs: base vs `system`, calibration first, then the 50 eval proofs shuffled."""
    if read_jsonl(RATINGS):
        sys.exit(f"{RATINGS} already has ratings; refusing to rebuild the pairs (never overwrite the student's work)")
    rng = random.Random(seed)
    items, key = [], {}
    for kind, set_name, path in (("calibration", "calibration", CALIBRATION),
                                 ("eval", "eval_human", EVAL / "human_pool.jsonl")):
        records = read_jsonl(path)
        outputs = {}
        for s in ("base", system):
            out = {o["id"]: o["output"] for o in read_jsonl(ROOT / "outputs" / s / f"{set_name}.jsonl")}
            missing = [r["id"] for r in records if r["id"] not in out]
            if missing:
                sys.exit(f"outputs/{s}/{set_name}.jsonl is missing {len(missing)} proofs: generate them first")
            outputs[s] = out
        if kind == "eval":
            rng.shuffle(records)  # subjects mixed
        for r in records:
            item_id = f"{kind}-{len(items) + 1:02d}"
            a, b = (["base", system] if rng.random() < 0.5 else [system, "base"])
            key[item_id] = {"id": r["id"], "A": a, "B": b}
            items.append({"item": item_id, "kind": kind, "domain": r["meta"]["domain"],
                          "lean": lean_for_prompt(r["lean"]), "A": outputs[a][r["id"]], "B": outputs[b][r["id"]]})
    ITEMS.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    KEY.write_text(json.dumps({"system_vs": ["base", system], "seed": seed, "key": key}, indent=1), encoding="utf-8")
    print(f"wrote {ITEMS} ({len(items)} pairs) and {KEY} (the student must not open it)")


def latest_ratings() -> dict:
    """The last saved rating of every item."""
    return {r["item"]: r for r in read_jsonl(RATINGS)}


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>Proof rating</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.css">
<script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.js"></script>
<script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/contrib/auto-render.min.js"></script>
<style>
  :root { --bg:#f7f7f5; --card:#fff; --ink:#1d1d1f; --muted:#6b6b70; --line:#e3e3e0; --accent:#2f5fb3; --ok:#1f7a4d; }
  @media (prefers-color-scheme: dark) {
    :root { --bg:#161617; --card:#1f1f21; --ink:#ececec; --muted:#9a9aa0; --line:#333336; --accent:#7aa2e8; --ok:#3fae78; } }
  * { box-sizing: border-box; }
  body { margin:0; background:var(--bg); color:var(--ink); font: 16px/1.55 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }
  .wrap { max-width: 1400px; margin: 0 auto; padding: 18px 20px 60px; }
  h1 { font-size: 18px; margin: 0 0 4px; }
  .sub { color: var(--muted); font-size: 14px; margin: 0 0 10px; }
  .bar { height: 6px; background: var(--line); border-radius: 3px; overflow: hidden; margin-bottom: 8px; }
  .bar > div { height: 100%; background: var(--accent); width: 0; }
  .tag { display:inline-block; font-size: 12px; font-weight: 600; letter-spacing: .04em; text-transform: uppercase;
         color: var(--accent); margin-right: 10px; }
  .tag.cal { color: #b26b00; }
  details.rubric, details.leanbox { background: var(--card); border: 1px solid var(--line); border-radius: 10px;
         padding: 10px 14px; margin: 10px 0; }
  summary { cursor: pointer; color: var(--muted); font-size: 14px; }
  pre { background: var(--bg); border: 1px solid var(--line); border-radius: 8px; padding: 12px; overflow-x: auto;
        font: 13px/1.5 "SF Mono", Menlo, monospace; white-space: pre-wrap; margin: 8px 0 0; }
  .pair { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
  @media (max-width: 900px) { .pair { grid-template-columns: 1fr; } }
  .card { background: var(--card); border: 1px solid var(--line); border-radius: 12px; padding: 18px; min-width: 0; }
  .card h2 { font-size: 16px; margin: 0 0 10px; }
  .proof { white-space: pre-wrap; overflow-x: auto; font-size: 16px; max-height: 65vh; overflow-y: auto;
           border-bottom: 1px solid var(--line); padding-bottom: 10px; }
  .scale { margin-top: 12px; }
  .scale .lbl { font-size: 14px; font-weight: 600; }
  .scale .hint { font-size: 12px; color: var(--muted); }
  .opts { display: flex; gap: 6px; margin-top: 4px; }
  button { font: inherit; border-radius: 8px; border: 1px solid var(--line); background: var(--card); color: var(--ink);
           padding: 7px 14px; cursor: pointer; }
  .opts button { min-width: 44px; }
  button.sel { background: var(--accent); border-color: var(--accent); color: #fff; }
  .pref { background: var(--card); border: 1px solid var(--line); border-radius: 12px; padding: 16px 18px; margin-top: 16px; }
  .pref .opts button { min-width: 110px; }
  input { width: 100%; margin-top: 10px; font: inherit; padding: 8px 12px; border-radius: 8px; border: 1px solid var(--line);
          background: var(--card); color: var(--ink); }
  nav { display: flex; justify-content: space-between; align-items: center; margin-top: 14px; color: var(--muted); font-size: 14px; }
  .next { background: var(--ok); border-color: var(--ok); color: #fff; font-weight: 600; padding: 10px 22px; }
  .next:disabled { opacity: .4; cursor: default; }
  .saved { font-size: 13px; color: var(--muted); min-height: 1.2em; }
  .done { text-align: center; padding: 40px 10px; }
</style></head>
<body><div class="wrap">
  <h1>Proof rating (blind)</h1>
  <p class="sub">Rate how understandable each English proof is, then choose which you prefer. Every click is saved.
  You can close the page and come back later.</p>
  <div class="bar"><div id="bar"></div></div>
  <details class="rubric"><summary>Rubric (click to show)</summary>
    <p>Correctness is rated by the LLM judge only (PROTOCOL Deviation 2), so you don't need to check every step.</p>
    <p><b>Understandability (1–5):</b> could a student who has finished the first semester of this subject follow it?
    <br>5 = could follow it and explain it back.<br>3 = could follow it with effort, or it has gaps.<br>1 = can't follow it.</p>
    <p>Math that fails to render is shown as written: rate it as it appears. A proof that stops in the middle is
    rated as it is. A and B are in random order.</p>
  </details>
  <div id="main"></div>
</div>
<script>
const NAMES = {algebra:"Abstract algebra", real_analysis:"Real analysis", complex_analysis:"Complex analysis",
               topology:"Topology", linear_algebra:"Linear algebra"};
let items = [], ratings = {}, i = 0;
const $ = id => document.getElementById(id);
// Correctness was dropped from the page on 2026-12-09 (PROTOCOL Deviation 2: rated by the LLM judge only).
const FIELDS = ["A_understandability", "B_understandability", "preference"];
// A pair counts as done when it's fully rated, or skipped with "Can't judge this pair" (left out of the analysis).
const complete = r => r && (r.skip === true || FIELDS.every(f => r[f]));

function math(el) {
  if (window.renderMathInElement) renderMathInElement(el, {throwOnError: false, delimiters: [
    {left:"$$", right:"$$", display:true}, {left:"\\[", right:"\\]", display:true},
    {left:"\\(", right:"\\)", display:false}, {left:"$", right:"$", display:false}]});
}

function progress() {
  const n = items.filter(it => complete(ratings[it.item])).length;
  $("bar").style.width = (100 * n / items.length) + "%";
  return n;
}

function scale(side, name, label, hint) {
  const r = ratings[items[i].item] || {};
  const f = side + "_" + name;
  let html = `<div class="scale"><div class="lbl">${label}</div><div class="hint">${hint}</div><div class="opts">`;
  for (let v = 1; v <= 5; v++)
    html += `<button class="${r[f] == v ? "sel" : ""}" onclick="pick('${f}', ${v})">${v}</button>`;
  return html + "</div></div>";
}

function render() {
  const n = progress();
  const m = $("main");
  if (i >= items.length) {
    const left = items.findIndex(it => !complete(ratings[it.item]));
    m.innerHTML = `<div class="card done"><h2>${left < 0 ? "All done, thank you!" : "End of the list"}</h2>
      <p class="sub">${left < 0 ? "Every rating is saved. You can close this tab and tell Claude you're done."
        : (items.length - n) + " pairs still incomplete."}</p>
      <button onclick="i=${left < 0 ? items.length - 1 : left};render()">${left < 0 ? "Review the last one" : "Go to the first incomplete pair"}</button></div>`;
    return;
  }
  const it = items[i], r = ratings[it.item] || {};
  const cal = it.kind === "calibration";
  m.innerHTML = `
    <div><span class="tag ${cal ? "cal" : ""}">${cal ? "Calibration (practice, not analyzed)" : "Pair " + (i + 1 - items.filter(x => x.kind === "calibration").length)}</span>
         <span class="tag">${NAMES[it.domain] || it.domain}</span></div>
    <details class="leanbox" open><summary>Lean proof (machine-checked)</summary><pre id="lean"></pre></details>
    <div class="pair">
      <div class="card"><h2>Proof A</h2><div class="proof" id="pA"></div>
        ${scale("A", "understandability", "Understandability", "5 = could follow and explain back · 3 = with effort / gaps · 1 = can't follow")}</div>
      <div class="card"><h2>Proof B</h2><div class="proof" id="pB"></div>
        ${scale("B", "understandability", "Understandability", "5 = could follow and explain back · 3 = with effort / gaps · 1 = can't follow")}</div>
    </div>
    <div class="pref"><div class="lbl"><b>Which do you prefer?</b></div><div class="opts">
      ${["A", "tie", "B"].map(v => `<button class="${r.preference === v ? "sel" : ""}" onclick="pick('preference', '${v}')">${v === "tie" ? "Tie" : "Proof " + v}</button>`).join("")}
      </div>
      <input id="note" placeholder="Optional note (saved with your ratings)">
      <div class="saved" id="saved"></div>
      <div style="margin-top:10px">${r.skip === true
        ? `<b>You skipped this pair</b> (left out of the analysis). <button onclick="skipPair(false)">Undo skip</button>`
        : `<button onclick="skipPair(true)">Can't judge this pair (skip)</button>
           <span class="sub">Only if you can't judge the math. If a proof is hard to follow, rate it 1 instead.</span>`}</div></div>
    <nav><button onclick="go(-1)">← Back</button><span>${i + 1} of ${items.length} · ${n} complete</span>
      <button class="next" id="next" onclick="go(1)" ${complete(r) ? "" : "disabled"}>Next →</button></nav>`;
  $("lean").textContent = it.lean;
  $("pA").textContent = it.A || "(empty)";
  $("pB").textContent = it.B || "(empty)";
  $("note").value = r.note || "";
  $("note").addEventListener("change", () => save({note: $("note").value}));
  math($("pA")); math($("pB"));
  window.scrollTo(0, 0);
}

async function save(change) {
  const it = items[i];
  const r = Object.assign({}, ratings[it.item] || {}, change);
  try {
    const res = await fetch("/api/rate", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify(Object.assign({item: it.item}, r))});
    if (!res.ok) throw new Error(await res.text());
    ratings[it.item] = r;
    return true;
  } catch (e) {
    $("saved").textContent = "Could not save: is the terminal program still running? (" + e.message + ")";
    return false;
  }
}

async function pick(field, value) {
  const y = window.scrollY;
  if (await save({[field]: value})) { render(); window.scrollTo(0, y); $("saved").textContent = "Saved"; }
}
async function skipPair(v) {
  if (await save({skip: v})) { if (v) go(1); else render(); }
}
function go(d) { i = Math.max(0, Math.min(items.length, i + d)); render(); }

window.addEventListener("load", async () => {
  [items, ratings] = await Promise.all([(await fetch("/api/items")).json(), (await fetch("/api/ratings")).json()]);
  i = items.findIndex(it => !complete(ratings[it.item]));
  if (i < 0) i = items.length;
  render();
});
</script></body></html>
"""

ALLOWED = {"A_correctness": {1, 2, 3, 4, 5}, "A_understandability": {1, 2, 3, 4, 5},
           "B_correctness": {1, 2, 3, 4, 5}, "B_understandability": {1, 2, 3, 4, 5},
           "preference": {"A", "B", "tie"}, "skip": {True, False}}  # skip = "Can't judge this pair"


def make_handler(items: list[dict]):
    item_ids = {it["item"] for it in items}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args) -> None:  # keep the terminal quiet
            pass

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            if self.path == "/":
                self._send(200, PAGE.encode(), "text/html; charset=utf-8")
            elif self.path == "/api/items":
                self._send(200, json.dumps(items, ensure_ascii=False).encode(), "application/json")
            elif self.path == "/api/ratings":
                with LOCK:
                    body = json.dumps(latest_ratings(), ensure_ascii=False).encode()
                self._send(200, body, "application/json")
            else:
                self._send(404, b"not found", "text/plain")

        def do_POST(self) -> None:
            if self.path != "/api/rate":
                return self._send(404, b"not found", "text/plain")
            try:
                data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                if data.get("item") not in item_ids:
                    raise ValueError("unknown item")
                row = {"item": data["item"]}
                for f, ok in ALLOWED.items():
                    if data.get(f) is not None:
                        if data[f] not in ok:
                            raise ValueError(f"bad value for {f}")
                        row[f] = data[f]
                row["note"] = str(data.get("note", ""))[:1000]
                row["time"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
                with LOCK, RATINGS.open("a", encoding="utf-8") as f:  # append-only: nothing is ever overwritten
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
            except (ValueError, KeyError, json.JSONDecodeError) as e:
                return self._send(400, str(e).encode(), "text/plain")
            self._send(200, b"ok", "text/plain")

    return Handler


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", nargs="?", default="serve", choices=["serve", "calibration", "setup"])
    ap.add_argument("--system", default="human", help="with setup: the fine-tuned system compared with base")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--port", type=int, default=8766)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    if a.command == "calibration":
        return make_calibration(a.seed)
    if a.command == "setup":
        return setup(a.system, a.seed)

    if not ITEMS.exists():
        sys.exit("The rating pairs aren't ready yet (Claude runs `rate.py setup` first).")
    items = json.loads(ITEMS.read_text(encoding="utf-8"))
    server = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(items))
    url = f"http://127.0.0.1:{a.port}"
    print(f"Rating page: {url}\nEvery click is saved to {RATINGS}. Press Ctrl+C here to stop.")
    if not a.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")


if __name__ == "__main__":
    main()
