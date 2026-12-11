"""Unblinded side-by-side view of the rated pairs (base vs a fine-tuned system), for after the rating is done.

    uv run python experiment/view_outputs.py              # -> outputs/analysis/pairs_both.html, opened in the browser
    uv run python experiment/view_outputs.py --system human --no-open

Per proof: the Lean, the human reference English (collapsed), the base and fine-tuned outputs (math rendered with
KaTeX 0.16.11, same delimiters as the rating page), the student's understandability ratings, preference and note
(unblinded with data/eval/rating_key.json), and the LLM judge's scores (averaged over both A/B orders).
Do NOT run this before the student has finished rating: it reveals which system wrote which proof.
"""
import argparse
import json
import sys
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from analyze import judge_table, read_jsonl  # noqa: E402
from prompt import ROOT  # noqa: E402


def student_view(system: str) -> dict:
    """{proof id: {"base_u", "ft_u", "pref" ("base"/"ft"/"tie"), "skip", "note"}} from the latest ratings."""
    key = json.loads((ROOT / "data/eval/rating_key.json").read_text())["key"]
    latest = {}
    for r in read_jsonl(ROOT / "data/eval/ratings.jsonl"):  # append-only: later rows update earlier ones
        latest.setdefault(r["item"], {}).update({k: v for k, v in r.items() if v not in (None, "")})
    out = {}
    for item, r in latest.items():
        if not item.startswith("eval"):
            continue
        k = key[item]
        side = {k["A"]: "A", k["B"]: "B"}  # system -> side it was shown on
        pref = r.get("preference")
        out[k["id"]] = {"base_u": r.get(f"{side['base']}_understandability"),
                        "ft_u": r.get(f"{side[system]}_understandability"),
                        "pref": None if pref is None else ("tie" if pref == "tie" else ("ft" if pref == side[system] else "base")),
                        "skip": r.get("skip") is True, "note": r.get("note", "")}
    return out


PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Unblinded pairs</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.css">
<script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.js"></script>
<script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/contrib/auto-render.min.js"></script>
<style>
 body{margin:0;background:#f7f7f5;color:#1d1d1f;font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
 .wrap{max-width:1500px;margin:0 auto;padding:16px 20px 60px}
 .bar{position:sticky;top:0;background:#f7f7f5;padding:8px 0;border-bottom:1px solid #e3e3e0;z-index:2}
 select,button{font:inherit;padding:4px 8px}
 .pair{background:#fff;border:1px solid #e3e3e0;border-radius:10px;padding:14px 16px;margin:16px 0}
 .meta{color:#6b6b70;font-size:14px;margin-bottom:6px}
 .tag{display:inline-block;padding:1px 8px;border-radius:10px;background:#eef;margin-right:6px;font-size:13px}
 .cols{display:grid;grid-template-columns:1fr 1fr;gap:14px}
 .col h3{margin:4px 0;font-size:15px} .proof{white-space:pre-wrap;font-size:14px;max-height:520px;overflow:auto;
   border:1px solid #eee;border-radius:6px;padding:8px}
 pre{white-space:pre-wrap;font-size:12px;background:#fafafa;padding:8px;border-radius:6px;max-height:260px;overflow:auto}
 .win{outline:3px solid #1f7a4d} .note{background:#fff8e1;padding:6px 10px;border-radius:6px;margin-top:8px}
</style></head><body><div class="wrap">
<h1>Unblinded pairs: base vs __SYSTEM__ (eval_human)</h1>
<div class="bar">Show: <select id="f">
 <option value="all">all 50</option><option value="note">with a note</option><option value="base">you preferred base</option>
 <option value="ft">you preferred fine-tuned</option><option value="tie">ties</option><option value="skip">skipped</option></select>
 &nbsp;Sort: <select id="s"><option value="id">subject</option><option value="gap">largest understandability gap</option></select>
 <span id="n"></span></div>
<div id="list"></div></div>
<script id="data" type="application/json">__DATA__</script>
<script>
const D = JSON.parse(document.getElementById("data").textContent);
const fmt = x => x == null ? "–" : (Math.round(x * 100) / 100);
function render(){
  const f = document.getElementById("f").value, s = document.getElementById("s").value;
  let rows = D.filter(r => f === "all" || (f === "note" ? r.st.note : f === "skip" ? r.st.skip : (!r.st.skip && r.st.pref === f)));
  if (s === "gap") rows.sort((a, b) => Math.abs((b.st.base_u||0)-(b.st.ft_u||0)) - Math.abs((a.st.base_u||0)-(a.st.ft_u||0)));
  document.getElementById("n").textContent = " · " + rows.length + " pairs";
  const L = document.getElementById("list"); L.innerHTML = "";
  for (const r of rows) {
    const d = document.createElement("div"); d.className = "pair";
    const you = r.st.skip ? "you skipped this pair" :
      `you: understandability base ${fmt(r.st.base_u)} · FT ${fmt(r.st.ft_u)} · preferred <b>${r.st.pref}</b>`;
    const j = r.j ? `judge: correctness base ${fmt(r.j.base.correctness)} · FT ${fmt(r.j.ft.correctness)};
      understandability base ${fmt(r.j.base.understandability)} · FT ${fmt(r.j.ft.understandability)}; preferred <b>${r.j.pref}</b>` : "";
    d.innerHTML = `<div class="meta"><span class="tag">${r.domain}</span><span class="tag">${r.id}</span>${you}<br>${j}</div>
      <details><summary>Lean proof</summary><pre class="lean"></pre></details>
      <details><summary>Human reference English (from the dataset)</summary><div class="proof ref"></div></details>
      <div class="cols"><div class="col ${!r.st.skip && r.st.pref==='base'?'win':''}"><h3>Base (${r.base_tokens} tokens${r.base_limit?', hit limit':''})</h3><div class="proof b"></div></div>
      <div class="col ${!r.st.skip && r.st.pref==='ft'?'win':''}"><h3>Fine-tuned: __SYSTEM__ (${r.ft_tokens} tokens${r.ft_limit?', hit limit':''})</h3><div class="proof t"></div></div></div>
      ${r.st.note ? '<div class="note"></div>' : ""}`;
    d.querySelector(".lean").textContent = r.lean;
    d.querySelector(".ref").textContent = r.ref;
    d.querySelector(".b").textContent = r.base;
    d.querySelector(".t").textContent = r.ft;
    if (r.st.note) d.querySelector(".note").textContent = "Your note: " + r.st.note;
    L.appendChild(d);
  }
  if (window.renderMathInElement) for (const el of L.querySelectorAll(".proof"))
    renderMathInElement(el, {throwOnError:false, delimiters:[{left:"$$",right:"$$",display:true},{left:"\\[",right:"\\]",display:true},
      {left:"\\(",right:"\\)",display:false},{left:"$",right:"$",display:false}]});
}
document.getElementById("f").onchange = render; document.getElementById("s").onchange = render;
window.addEventListener("load", render);
</script></body></html>"""


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--system", default="both")
    ap.add_argument("--no-open", action="store_true")
    a = ap.parse_args()
    pool = read_jsonl(ROOT / "data/eval/human_pool.jsonl")
    base = {o["id"]: o for o in read_jsonl(ROOT / "outputs/base/eval_human.jsonl")}
    ft = {o["id"]: o for o in read_jsonl(ROOT / "outputs" / a.system / "eval_human.jsonl")}
    st, judge = student_view(a.system), judge_table(a.system, "eval_human")
    rows = []
    for r in sorted(pool, key=lambda r: (r["meta"]["domain"], r["id"])):
        rows.append({"id": r["id"], "domain": r["meta"]["domain"], "lean": r["lean"], "ref": r["english"],
                     "base": base[r["id"]]["output"], "ft": ft[r["id"]]["output"],
                     "base_tokens": base[r["id"]]["n_output_tokens"], "ft_tokens": ft[r["id"]]["n_output_tokens"],
                     "base_limit": base[r["id"]]["hit_token_limit"], "ft_limit": ft[r["id"]]["hit_token_limit"],
                     "st": st.get(r["id"], {"skip": False, "note": ""}),
                     "j": {k: judge[r["id"]][k] for k in ("base", "ft", "pref")} if r["id"] in judge else None})
    data = json.dumps(rows, ensure_ascii=False).replace("</", "<\\/")  # can't close the <script> tag early
    out = ROOT / "outputs/analysis" / f"pairs_{a.system}.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(PAGE.replace("__SYSTEM__", a.system).replace("__DATA__", data), encoding="utf-8")
    print(f"wrote {out} ({len(rows)} pairs)")
    if not a.no_open:
        webbrowser.open(out.as_uri())


if __name__ == "__main__":
    main()
