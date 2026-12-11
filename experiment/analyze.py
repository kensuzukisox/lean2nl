"""All results of PROTOCOL.md in one run: the student's ratings, the LLM judge, and the automatic metrics.

    uv run python experiment/analyze.py                 # rated system = both; ablation = human vs herald_matched
    uv run python experiment/analyze.py --system human  # if `both` had not finished (PROTOCOL Deviation 1)

Prints everything and writes outputs/analysis/results.json + results.md (for the slides and the report).
Each part is skipped (with a note) if its inputs don't exist yet, so it can be run at any stage.

1. Student ratings (eval_human, 50 pairs; calibration pairs excluded), unblinded with data/eval/rating_key.json:
   H1 Understandability fine-tuned vs base: Wilcoxon signed-rank on the per-proof differences, two-sided.
   H2 Correctness not lower: from the LLM judge only (PROTOCOL Deviation 2: the student rates understandability
      and preference, not correctness), so it can't be validated against the student.
   H3 Preference: win/tie/loss counts and win rate = (wins + ties/2) / n with a bootstrap 95% CI.
   Per subject: means (descriptive).
2. LLM judge: the two orders of each pair are combined (scores averaged; preference kept only if both orders
   agree, otherwise a tie). Per set: mean scores, win/tie/loss, Wilcoxon (exploratory), "follows the Lean".
   Validation against the student (eval_human): Spearman rho on understandability (pass >= 0.5) and Cohen's
   kappa on preference (pass >= 0.4). Ablation: the two fine-tuned systems compared through their judge scores.
3. Automatic: render-failure rate (exact McNemar, paired) and token-limit hits, per set.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median

from scipy.stats import binomtest, spearmanr, wilcoxon

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prompt import ROOT  # noqa: E402

sys.path.insert(0, str(ROOT / "collect"))
from latex import latex_problems  # noqa: E402

SETS = ["eval_human", "eval_llm", "test_blueprint"]
SCALES = ["correctness", "understandability"]   # what the LLM judge scores
STUDENT_SCALES = ["understandability"]          # what the student rates (Deviation 2: correctness by the judge only)
N_BOOT = 10_000
SKIPPED: list[str] = []  # eval pairs the student skipped as "can't judge" (filled by student_ratings)


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()] if path.exists() else []


def bootstrap_ci(values: list[float], stat, seed: int = 42) -> tuple[float, float]:
    """95% percentile bootstrap CI of stat(values): resample the proofs with replacement."""
    rng = random.Random(seed)
    boots = sorted(stat([rng.choice(values) for _ in values]) for _ in range(N_BOOT))
    return boots[int(0.025 * N_BOOT)], boots[int(0.975 * N_BOOT) - 1]


def wilcoxon_p(diffs: list[float]) -> float | None:
    """Two-sided Wilcoxon signed-rank p-value (zero differences dropped); None if every difference is 0."""
    if not any(diffs):
        return None
    return float(wilcoxon(diffs, zero_method="wilcox", alternative="two-sided").pvalue)


def win_rate(prefs: list[str]) -> float:
    """prefs are 'ft' / 'base' / 'tie' -> (wins + ties/2) / n for the fine-tuned system."""
    return (prefs.count("ft") + 0.5 * prefs.count("tie")) / len(prefs)


def cohen_kappa(a: list[str], b: list[str]) -> float:
    """Agreement between two raters beyond chance: (p_observed - p_chance) / (1 - p_chance)."""
    n = len(a)
    p_obs = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    p_chance = sum(ca[k] * cb[k] for k in set(a) | set(b)) / n ** 2
    return (p_obs - p_chance) / (1 - p_chance) if p_chance < 1 else 1.0


# ---------------------------------------------------------------------------
# 1. Student ratings
# ---------------------------------------------------------------------------

def student_ratings(system: str) -> dict | None:
    """{proof id: {"base": {...}, "ft": {...}, "pref": "ft"/"base"/"tie", "domain": ...}} for complete eval pairs."""
    key_path, ratings_path = ROOT / "data/eval/rating_key.json", ROOT / "data/eval/ratings.jsonl"
    if not key_path.exists() or not ratings_path.exists():
        return None
    key = json.loads(key_path.read_text())
    if system not in key["system_vs"]:
        sys.exit(f"the rating key compares {key['system_vs']}, not {system}")
    items = {it["item"]: it for it in json.loads((ROOT / "data/eval/rating_items.json").read_text())}
    latest = {}
    for r in read_jsonl(ratings_path):  # append-only log: later entries update earlier ones
        latest.setdefault(r["item"], {}).update({k: v for k, v in r.items() if v not in (None, "")})
    out = {}
    for item_id, r in latest.items():
        if items[item_id]["kind"] != "eval":
            continue  # calibration pairs are practice, not analyzed
        if r.get("skip") is True:
            SKIPPED.append(key["key"][item_id]["id"])  # "Can't judge this pair": left out, count reported
            continue
        if not all(f in r for f in ("A_understandability", "B_understandability", "preference")):
            continue
        k = key["key"][item_id]
        side = {k["A"]: "A", k["B"]: "B"}  # system -> side
        ft_side, base_side = side[system], side["base"]
        pref = "tie" if r["preference"] == "tie" else ("ft" if r["preference"] == ft_side else "base")
        out[k["id"]] = {"domain": items[item_id]["domain"], "pref": pref,
                        "ft": {s: r[f"{ft_side}_{s}"] for s in STUDENT_SCALES},
                        "base": {s: r[f"{base_side}_{s}"] for s in STUDENT_SCALES}}
    return out


def paired_summary(per: dict, scales: list[str]) -> dict:
    """Base vs fine-tuned on the given scales + preference, for a {id: {...}} table."""
    res = {"n": len(per)}
    for s in scales:
        diffs = [p["ft"][s] - p["base"][s] for p in per.values()]
        res[s] = {"mean_base": mean(p["base"][s] for p in per.values()),
                  "mean_ft": mean(p["ft"][s] for p in per.values()),
                  "mean_diff": mean(diffs), "median_diff": median(diffs),
                  "median_diff_ci95": bootstrap_ci(diffs, median), "mean_diff_ci95": bootstrap_ci(diffs, mean),
                  "wilcoxon_p": wilcoxon_p(diffs), "n_nonzero": sum(d != 0 for d in diffs)}
    prefs = [p["pref"] for p in per.values()]
    res["preference"] = {"ft_wins": prefs.count("ft"), "ties": prefs.count("tie"), "base_wins": prefs.count("base"),
                         "win_rate": win_rate(prefs), "win_rate_ci95": bootstrap_ci(prefs, win_rate)}
    return res


# ---------------------------------------------------------------------------
# 2. LLM judge
# ---------------------------------------------------------------------------

def judge_table(system: str, set_name: str) -> dict:
    """Combine the two orders of every judged pair -> {id: {"base": {...}, "ft": {...}, "pref", "follows"}}."""
    rows = read_jsonl(ROOT / "outputs/judge" / f"{system}_vs_base" / f"{set_name}.jsonl")
    by_id = defaultdict(dict)
    for r in rows:
        by_id[r["id"]][r["order"]] = r
    out = {}
    for pid, orders in by_id.items():
        if set(orders) != {"1A", "2A"}:
            continue  # only pairs judged in both orders
        scores = {"base": defaultdict(list), "ft": defaultdict(list)}
        prefs, follows = [], {"base": [], "ft": []}
        for r in orders.values():
            name = {r["A"]: "A", r["B"]: "B"}
            for who, sysname in (("base", "base"), ("ft", system)):
                v = r[f"proof_{name[sysname]}"]
                for s in SCALES:
                    scores[who][s].append(v[s])
                follows[who].append(v["follows_lean"])
            p = r["preference"]
            prefs.append("tie" if p == "tie" else ("ft" if r[p] == system else "base"))
        out[pid] = {"base": {s: mean(scores["base"][s]) for s in SCALES},
                    "ft": {s: mean(scores["ft"][s]) for s in SCALES},
                    "pref": prefs[0] if prefs[0] == prefs[1] else "tie",  # flipped with the order -> tie
                    "follows": follows}
    return out


def judge_validation(student: dict, judge: dict) -> dict | None:
    """Does the judge agree with the student on eval_human? (PROTOCOL: rho >= 0.5 per scale, kappa >= 0.4)."""
    ids = [i for i in student if i in judge]
    if len(ids) < 10:
        return None
    res = {"n_pairs": len(ids)}
    for s in STUDENT_SCALES:  # every rated output (base and fine-tuned) is one point
        xs = [student[i][w][s] for i in ids for w in ("base", "ft")]
        ys = [judge[i][w][s] for i in ids for w in ("base", "ft")]
        rho = spearmanr(xs, ys).statistic
        res[s] = {"spearman_rho": float(rho), "pass": bool(rho >= 0.5)}
    kappa = cohen_kappa([student[i]["pref"] for i in ids], [judge[i]["pref"] for i in ids])
    res["preference"] = {"cohen_kappa": kappa, "pass": kappa >= 0.4}
    res["pass"] = all(res[s]["pass"] for s in STUDENT_SCALES) and res["preference"]["pass"]
    return res


# ---------------------------------------------------------------------------
# 3. Automatic metrics
# ---------------------------------------------------------------------------

def automatic(systems: list[str]) -> dict:
    """Render failures and token-limit hits per system and set; McNemar for base vs each other system."""
    res = {}
    for set_name in SETS:
        outs = {s: {o["id"]: o for o in read_jsonl(ROOT / "outputs" / s / f"{set_name}.jsonl")} for s in systems}
        if not outs["base"]:
            continue
        res[set_name] = {}
        for s, o in outs.items():
            if not o:
                continue
            fails = {i: bool(latex_problems(x["output"])) for i, x in o.items()}
            res[set_name][s] = {"n": len(o), "render_fail": sum(fails.values()),
                                "render_fail_rate": sum(fails.values()) / len(o),
                                "hit_limit": sum(x["hit_token_limit"] for x in o.values()),
                                "median_tokens": median(x["n_output_tokens"] for x in o.values()),
                                "_fails": fails}
        for s in systems[1:]:
            if s not in res[set_name]:
                continue
            fb, fs = res[set_name]["base"]["_fails"], res[set_name][s]["_fails"]
            ids = [i for i in fb if i in fs]
            only_base = sum(fb[i] and not fs[i] for i in ids)   # fails for base only
            only_s = sum(fs[i] and not fb[i] for i in ids)      # fails for the fine-tuned system only
            p = binomtest(only_base, only_base + only_s, 0.5).pvalue if only_base + only_s else None
            res[set_name][f"mcnemar_base_vs_{s}"] = {"n_paired": len(ids), "base_only_fails": only_base,
                                                     f"{s}_only_fails": only_s, "exact_p": p}
        for s in list(res[set_name]):
            res[set_name][s].pop("_fails", None) if isinstance(res[set_name][s], dict) else None
    return res


# ---------------------------------------------------------------------------

def fmt_ci(ci) -> str:
    return f"[{ci[0]:+.2f}, {ci[1]:+.2f}]"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--system", default="both", help="the fine-tuned system the student rated")
    ap.add_argument("--ablation", nargs=2, default=["human", "herald_matched"], metavar=("SYS1", "SYS2"),
                    help="the two fine-tuned systems compared in the data ablation (LLM judge only)")
    a = ap.parse_args()
    abl1, abl2 = a.ablation
    systems = list(dict.fromkeys([a.system, abl1, abl2]))  # every fine-tuned system, no repeats
    results, md = {"system": a.system, "ablation_systems": a.ablation}, [f"# Results: base vs {a.system}\n"]

    # 1. student
    student = student_ratings(a.system)
    if student:
        s = paired_summary(student, STUDENT_SCALES)
        results["student"] = s
        s["n_skipped"] = len(SKIPPED)
        md.append(f"## Student ratings (eval_human, n = {s['n']} pairs; {len(SKIPPED)} skipped as \"can't judge\")\n")
        md.append("| Scale | base mean | fine-tuned mean | mean diff [95% CI] | median diff [95% CI] | Wilcoxon p |")
        md.append("|---|---|---|---|---|---|")
        for sc in STUDENT_SCALES:
            x = s[sc]
            p = "n/a" if x["wilcoxon_p"] is None else f"{x['wilcoxon_p']:.4f}"
            md.append(f"| {sc} | {x['mean_base']:.2f} | {x['mean_ft']:.2f} | {x['mean_diff']:+.2f} "
                      f"{fmt_ci(x['mean_diff_ci95'])} | {x['median_diff']:+.1f} {fmt_ci(x['median_diff_ci95'])} | {p} |")
        pr = s["preference"]
        md.append(f"\nPreference: fine-tuned {pr['ft_wins']} / tie {pr['ties']} / base {pr['base_wins']}; "
                  f"win rate {pr['win_rate']:.2f} {fmt_ci(pr['win_rate_ci95'])}\n")
        by_dom = defaultdict(dict)
        for pid, p in student.items():
            by_dom[p["domain"]][pid] = p
        md.append("| Subject | n | understandability base → ft | ft / tie / base |")
        md.append("|---|---|---|---|")
        results["student_by_subject"] = {}
        for d, per in sorted(by_dom.items()):
            u = (mean(p["base"]["understandability"] for p in per.values()), mean(p["ft"]["understandability"] for p in per.values()))
            pc = Counter(p["pref"] for p in per.values())
            results["student_by_subject"][d] = {"n": len(per), "understandability": u, "pref": dict(pc)}
            md.append(f"| {d} | {len(per)} | {u[0]:.2f} → {u[1]:.2f} | "
                      f"{pc['ft']} / {pc['tie']} / {pc['base']} |")
        md.append("")
    else:
        md.append("_Student ratings: not available yet._\n")

    # 2. judge
    results["judge"] = {}
    for system in systems:
        for set_name in SETS:
            table = judge_table(system, set_name)
            if not table:
                continue
            s = paired_summary(table, SCALES)
            fl = {w: Counter(x for p in table.values() for x in p["follows"][w]) for w in ("base", "ft")}
            s["follows_lean"] = {w: dict(c) for w, c in fl.items()}
            results["judge"].setdefault(system, {})[set_name] = s
            md.append(f"## LLM judge: base vs {system} on {set_name} (n = {s['n']} pairs, both orders)\n")
            md.append("| Scale | base mean | fine-tuned mean | mean diff [95% CI] | Wilcoxon p (exploratory) |")
            md.append("|---|---|---|---|---|")
            for sc in SCALES:
                x = s[sc]
                p = "n/a" if x["wilcoxon_p"] is None else f"{x['wilcoxon_p']:.4f}"
                md.append(f"| {sc} | {x['mean_base']:.2f} | {x['mean_ft']:.2f} | {x['mean_diff']:+.2f} {fmt_ci(x['mean_diff_ci95'])} | {p} |")
            pr = s["preference"]
            md.append(f"\nPreference: fine-tuned {pr['ft_wins']} / tie {pr['ties']} / base {pr['base_wins']}; "
                      f"win rate {pr['win_rate']:.2f} {fmt_ci(pr['win_rate_ci95'])}. "
                      f"Follows the Lean (yes/partly/no): base {s['follows_lean']['base']}, fine-tuned {s['follows_lean']['ft']}\n")
            if system == a.system and set_name == "eval_human" and student:
                v = judge_validation(student, table)
                if v:
                    results["judge_validation"] = v
                    md.append(f"**Judge validation vs the student** (n = {v['n_pairs']}): Spearman ρ understandability "
                              f"{v['understandability']['spearman_rho']:.2f}; "
                              f"Cohen's κ preference {v['preference']['cohen_kappa']:.2f} → "
                              f"**{'PASS' if v['pass'] else 'FAIL (judge results are exploratory only)'}**. "
                              f"Judge correctness can't be validated (the student didn't rate it: Deviation 2).\n")
    # ablation: the two fine-tuned systems, through their judge scores on the same proofs
    for set_name in SETS:
        t1, t2 = judge_table(abl1, set_name), judge_table(abl2, set_name)
        ids = [i for i in t1 if i in t2]
        if len(ids) < 10:
            continue
        abl = {"n": len(ids)}
        md.append(f"## Ablation (LLM judge, {set_name}, n = {len(ids)}): {abl1} vs {abl2}\n")
        md.append(f"| Scale | {abl1} mean | {abl2} mean | diff | Wilcoxon p (exploratory) |")
        md.append("|---|---|---|---|---|")
        for sc in SCALES:
            diffs = [t1[i]["ft"][sc] - t2[i]["ft"][sc] for i in ids]
            p = wilcoxon_p(diffs)
            abl[sc] = {"mean_1": mean(t1[i]["ft"][sc] for i in ids), "mean_2": mean(t2[i]["ft"][sc] for i in ids),
                       "mean_diff": mean(diffs), "wilcoxon_p": p}
            md.append(f"| {sc} | {abl[sc]['mean_1']:.2f} | {abl[sc]['mean_2']:.2f} | {abl[sc]['mean_diff']:+.2f} | "
                      f"{'n/a' if p is None else f'{p:.4f}'} |")
        md.append("")
        results.setdefault("ablation", {})[set_name] = abl

    # 3. automatic
    auto = automatic(["base"] + systems)
    results["automatic"] = auto
    md.append("## Automatic metrics\n")
    md.append("| Set | System | n | render failures | hit token limit | median tokens |")
    md.append("|---|---|---|---|---|---|")
    for set_name, per in auto.items():
        for s, x in per.items():
            if s.startswith("mcnemar"):
                continue
            md.append(f"| {set_name} | {s} | {x['n']} | {x['render_fail']} ({100 * x['render_fail_rate']:.1f}%) | "
                      f"{x['hit_limit']} | {x['median_tokens']:.0f} |")
    for set_name, per in auto.items():
        for s, x in per.items():
            if s.startswith("mcnemar") and x["exact_p"] is not None:
                md.append(f"\n{set_name}, {s.replace('mcnemar_', '')}: exact McNemar p = {x['exact_p']:.4f} "
                          f"(n = {x['n_paired']}, discordant {list(x.values())[1]} vs {list(x.values())[2]})")

    out_dir = ROOT / "outputs/analysis"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "results.json").write_text(json.dumps(results, indent=2, default=list))
    (out_dir / "results.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))
    print(f"\nwritten: {out_dir / 'results.md'} and results.json")


if __name__ == "__main__":
    main()
