"""Screen eval statements in the browser instead of editing screening.csv by hand.

    python collect/screen.py

Opens a page at http://127.0.0.1:8765 that shows one statement at a time (math
rendered), with Yes / No buttons. Every click is saved straight into
data/eval/screening.csv, so you can close the page and come back later.
Stop the server with Ctrl+C in the terminal. Only reachable from this computer.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

FIELDS = ["row", "cand_id", "domain", "english_statement", "lean_statement", "approve", "note"]
LOCK = threading.Lock()


def read_rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_rows(path: Path, rows: list[dict]) -> None:
    tmp = path.with_suffix(".csv.tmp")
    with tmp.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows({k: r.get(k, "") for k in FIELDS} for r in rows)
    os.replace(tmp, path)  # atomic: a crash never leaves a half-written sheet


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>Eval screening</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.css">
<script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.js"></script>
<script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/contrib/auto-render.min.js"></script>
<style>
  :root { --bg:#f7f7f5; --card:#fff; --ink:#1d1d1f; --muted:#6b6b70; --line:#e3e3e0;
          --yes:#1f7a4d; --no:#a33a2b; --accent:#2f5fb3; }
  @media (prefers-color-scheme: dark) {
    :root { --bg:#161617; --card:#1f1f21; --ink:#ececec; --muted:#9a9aa0; --line:#333336;
            --yes:#3fae78; --no:#d0604f; --accent:#7aa2e8; } }
  * { box-sizing: border-box; }
  body { margin:0; background:var(--bg); color:var(--ink);
         font: 16px/1.55 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }
  .wrap { max-width: 860px; margin: 0 auto; padding: 24px 20px 60px; }
  h1 { font-size: 18px; margin: 0 0 4px; }
  .sub { color: var(--muted); font-size: 14px; margin: 0 0 16px; }
  .bar { height: 6px; background: var(--line); border-radius: 3px; overflow: hidden; }
  .bar > div { height: 100%; background: var(--accent); width: 0; transition: width .2s; }
  .counts { display: flex; flex-wrap: wrap; gap: 8px; margin: 12px 0 20px; font-size: 13px; }
  .chip { border: 1px solid var(--line); border-radius: 999px; padding: 3px 10px; color: var(--muted); }
  .chip.ok { color: var(--yes); border-color: var(--yes); }
  .card { background: var(--card); border: 1px solid var(--line); border-radius: 12px; padding: 24px; }
  .domain { display:inline-block; font-size: 12px; font-weight: 600; letter-spacing: .04em;
            text-transform: uppercase; color: var(--accent); margin-bottom: 6px; }
  .q { color: var(--muted); margin: 0 0 16px; font-size: 15px; }
  .eng { font-size: 17px; white-space: pre-wrap; overflow-x: auto; }
  details { margin-top: 18px; }
  summary { cursor: pointer; color: var(--muted); font-size: 14px; }
  pre { background: var(--bg); border: 1px solid var(--line); border-radius: 8px; padding: 12px;
        overflow-x: auto; font: 13px/1.5 "SF Mono", Menlo, monospace; white-space: pre-wrap; }
  .buttons { display: flex; gap: 12px; margin-top: 22px; }
  button { font: inherit; border-radius: 8px; border: 1px solid var(--line); background: var(--card);
           color: var(--ink); padding: 10px 18px; cursor: pointer; }
  .big { flex: 1; font-size: 17px; font-weight: 600; padding: 14px; }
  .yes { border-color: var(--yes); color: var(--yes); }
  .no  { border-color: var(--no);  color: var(--no); }
  .yes.sel { background: var(--yes); color: #fff; }
  .no.sel  { background: var(--no);  color: #fff; }
  input { width: 100%; margin-top: 14px; font: inherit; padding: 9px 12px; border-radius: 8px;
          border: 1px solid var(--line); background: var(--card); color: var(--ink); }
  nav { display: flex; justify-content: space-between; align-items: center; margin-top: 16px;
        color: var(--muted); font-size: 14px; }
  .saved { font-size: 13px; color: var(--muted); min-height: 1.2em; margin-top: 8px; }
  .done { text-align: center; padding: 40px 10px; }
  kbd { font: 12px "SF Mono", Menlo, monospace; border: 1px solid var(--line); border-radius: 4px;
        padding: 1px 5px; }
</style></head>
<body><div class="wrap">
  <h1>Eval screening</h1>
  <p class="sub">For each statement: would a student who has finished the first semester of this subject
  understand it? Judge the <b>statement only</b>. Keys: <kbd>Y</kbd> yes, <kbd>N</kbd> no,
  <kbd>←</kbd> <kbd>→</kbd> move.</p>
  <div class="bar"><div id="bar"></div></div>
  <div class="counts" id="counts"></div>
  <div id="main"></div>
</div>
<script>
const NAMES = {algebra:"Abstract algebra", real_analysis:"Real analysis", complex_analysis:"Complex analysis",
               topology:"Topology", linear_algebra:"Linear algebra", competition:"Competition problem"};
let rows = [], i = 0;
const $ = id => document.getElementById(id);

function math(el) {
  if (window.renderMathInElement) renderMathInElement(el, {throwOnError: false, delimiters: [
    {left:"\\[", right:"\\]", display:true}, {left:"$$", right:"$$", display:true},
    {left:"\\(", right:"\\)", display:false}, {left:"$", right:"$", display:false}]});
}

function counts() {
  const answered = rows.filter(r => r.approve).length;
  $("bar").style.width = (100 * answered / rows.length) + "%";
  const by = {};
  for (const r of rows) {
    by[r.domain] ??= {yes: 0, total: 0};
    by[r.domain].total++;
    if (r.approve === "y") by[r.domain].yes++;
  }
  $("counts").innerHTML = "";
  for (const [d, c] of Object.entries(by)) {
    const s = document.createElement("span");
    s.className = "chip" + (c.yes >= 10 ? " ok" : "");
    s.textContent = `${NAMES[d] || d}: ${c.yes} yes${c.yes >= 10 ? " ✓" : ""}`;
    $("counts").append(s);
  }
  const s = document.createElement("span");
  s.className = "chip"; s.textContent = `${answered} / ${rows.length} answered`;
  $("counts").append(s);
}

function render() {
  counts();
  const m = $("main");
  if (i >= rows.length) {
    const left = rows.filter(r => !r.approve).length;
    m.innerHTML = `<div class="card done"><h2>${left ? "End of the list" : "All done"}</h2>
      <p class="sub">${left ? left + " statements still unanswered. Use ← to go back, or "
        : "Everything is saved. "}You can close this tab and tell Claude you're done.</p>
      <button onclick="i=${left ? "rows.findIndex(r=>!r.approve)" : "rows.length-1"};render()">
        ${left ? "Go to first unanswered" : "Review the last one"}</button></div>`;
    return;
  }
  const r = rows[i];
  m.innerHTML = `<div class="card">
    <div class="domain"></div>
    <p class="q">Is this at first-semester level for <b class="dn"></b>?</p>
    <div class="eng" id="eng"></div>
    <details><summary>Show the Lean statement</summary><pre id="lean"></pre></details>
    <div class="buttons">
      <button class="big yes ${r.approve === "y" ? "sel" : ""}" onclick="answer('y')">Yes</button>
      <button class="big no ${r.approve === "n" ? "sel" : ""}" onclick="answer('n')">No</button>
    </div>
    <input id="note" placeholder="Optional note (saved with your answer)">
    <div class="saved" id="saved"></div>
    <nav><button onclick="go(-1)">← Back</button><span>${i + 1} of ${rows.length}</span>
      <button onclick="go(1)">Skip →</button></nav></div>`;
  m.querySelector(".domain").textContent = NAMES[r.domain] || r.domain;
  m.querySelector(".dn").textContent = (NAMES[r.domain] || r.domain).toLowerCase();
  $("eng").textContent = r.english_statement;
  $("lean").textContent = r.lean_statement;
  $("note").value = r.note || "";
  $("note").addEventListener("change", () => save(r, r.approve || "", $("note").value, false));
  math($("eng"));
}

async function save(r, approve, note, advance) {
  try {
    const res = await fetch("/api/answer", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({cand_id: r.cand_id, approve, note})});
    if (!res.ok) throw new Error(await res.text());
    r.approve = approve; r.note = note;
    if (advance) { i++; render(); } else { counts(); $("saved").textContent = "Saved"; }
  } catch (e) {
    $("saved").textContent = "Could not save: is the terminal program still running? (" + e.message + ")";
  }
}

function answer(v) { const r = rows[i]; save(r, v, $("note") ? $("note").value : (r.note || ""), true); }
function go(d) { i = Math.max(0, Math.min(rows.length, i + d)); render(); }

document.addEventListener("keydown", e => {
  if (e.target.tagName === "INPUT" || e.metaKey || e.ctrlKey) return;
  if (i < rows.length && (e.key === "y" || e.key === "Y")) answer("y");
  else if (i < rows.length && (e.key === "n" || e.key === "N")) answer("n");
  else if (e.key === "ArrowLeft") go(-1);
  else if (e.key === "ArrowRight") go(1);
});

window.addEventListener("load", async () => {
  rows = await (await fetch("/api/rows")).json();
  i = rows.findIndex(r => !r.approve);
  if (i < 0) i = rows.length;
  render();
});
</script></body></html>
"""


def make_handler(sheet: Path):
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
            elif self.path == "/api/rows":
                with LOCK:
                    rows = read_rows(sheet)
                self._send(200, json.dumps(rows, ensure_ascii=False).encode(), "application/json")
            else:
                self._send(404, b"not found", "text/plain")

        def do_POST(self) -> None:
            if self.path != "/api/answer":
                return self._send(404, b"not found", "text/plain")
            try:
                data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                approve = data.get("approve", "")
                if approve not in ("y", "n", ""):
                    raise ValueError("approve must be y, n or empty")
                with LOCK:
                    rows = read_rows(sheet)
                    row = next(r for r in rows if r["cand_id"] == data["cand_id"])
                    row["approve"], row["note"] = approve, str(data.get("note", ""))[:500]
                    write_rows(sheet, rows)
            except (ValueError, KeyError, StopIteration, json.JSONDecodeError) as e:
                return self._send(400, str(e).encode(), "text/plain")
            self._send(200, b"ok", "text/plain")

    return Handler


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sheet", default="data/eval/screening.csv")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    sheet = Path(a.sheet)
    if not sheet.exists():
        raise SystemExit(f"{sheet} not found - run `python collect/select_eval.py candidates` first")
    server = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(sheet))
    url = f"http://127.0.0.1:{a.port}"
    print(f"Screening page: {url}\nAnswers save to {sheet} on every click. Press Ctrl+C here to stop.")
    if not a.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")


if __name__ == "__main__":
    main()
