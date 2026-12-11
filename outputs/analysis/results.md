# Results: base vs both

## Student ratings (eval_human, n = 39 pairs; 11 skipped as "can't judge")

| Scale | base mean | fine-tuned mean | mean diff [95% CI] | median diff [95% CI] | Wilcoxon p |
|---|---|---|---|---|---|
| understandability | 4.54 | 3.85 | -0.69 [-1.13, -0.26] | -1.0 [-1.00, +0.00] | 0.0047 |

Preference: fine-tuned 4 / tie 12 / base 23; win rate 0.26 [+0.15, +0.36]

| Subject | n | understandability base → ft | ft / tie / base |
|---|---|---|---|
| algebra | 9 | 4.56 → 4.22 | 1 / 3 / 5 |
| complex_analysis | 6 | 4.00 → 3.50 | 2 / 1 / 3 |
| linear_algebra | 8 | 4.50 → 4.25 | 1 / 3 / 4 |
| real_analysis | 9 | 4.67 → 3.56 | 0 / 3 / 6 |
| topology | 7 | 4.86 → 3.57 | 0 / 2 / 5 |

## LLM judge: base vs both on eval_human (n = 50 pairs, both orders)

| Scale | base mean | fine-tuned mean | mean diff [95% CI] | Wilcoxon p (exploratory) |
|---|---|---|---|---|
| correctness | 1.71 | 2.32 | +0.61 [+0.23, +0.98] | 0.0028 |
| understandability | 2.57 | 2.55 | -0.02 [-0.43, +0.37] | 0.9648 |

Preference: fine-tuned 31 / tie 4 / base 15; win rate 0.66 [+0.53, +0.78]. Follows the Lean (yes/partly/no): base {'no': 56, 'partly': 38, 'yes': 6}, fine-tuned {'yes': 53, 'partly': 45, 'no': 2}

**Judge validation vs the student** (n = 39): Spearman ρ understandability 0.41; Cohen's κ preference 0.12 → **FAIL (judge results are exploratory only)**. Judge correctness can't be validated (the student didn't rate it: Deviation 2).

## LLM judge: base vs both on eval_llm (n = 240 pairs, both orders)

| Scale | base mean | fine-tuned mean | mean diff [95% CI] | Wilcoxon p (exploratory) |
|---|---|---|---|---|
| correctness | 1.36 | 2.12 | +0.76 [+0.61, +0.90] | 0.0000 |
| understandability | 2.13 | 2.41 | +0.28 [+0.13, +0.42] | 0.0003 |

Preference: fine-tuned 174 / tie 21 / base 45; win rate 0.77 [+0.72, +0.82]. Follows the Lean (yes/partly/no): base {'partly': 183, 'no': 279, 'yes': 18}, fine-tuned {'partly': 240, 'yes': 218, 'no': 22}

## LLM judge: base vs human on eval_llm (n = 240 pairs, both orders)

| Scale | base mean | fine-tuned mean | mean diff [95% CI] | Wilcoxon p (exploratory) |
|---|---|---|---|---|
| correctness | 1.55 | 1.29 | -0.26 [-0.39, -0.13] | 0.0001 |
| understandability | 2.22 | 1.89 | -0.33 [-0.47, -0.18] | 0.0000 |

Preference: fine-tuned 48 / tie 48 / base 144; win rate 0.30 [+0.25, +0.35]. Follows the Lean (yes/partly/no): base {'partly': 282, 'no': 169, 'yes': 29}, fine-tuned {'no': 367, 'partly': 101, 'yes': 12}

## LLM judge: base vs herald_matched on eval_llm (n = 240 pairs, both orders)

| Scale | base mean | fine-tuned mean | mean diff [95% CI] | Wilcoxon p (exploratory) |
|---|---|---|---|---|
| correctness | 1.42 | 1.69 | +0.27 [+0.13, +0.40] | 0.0000 |
| understandability | 2.19 | 2.12 | -0.08 [-0.22, +0.06] | 0.4345 |

Preference: fine-tuned 130 / tie 52 / base 58; win rate 0.65 [+0.60, +0.70]. Follows the Lean (yes/partly/no): base {'partly': 199, 'no': 261, 'yes': 20}, fine-tuned {'partly': 337, 'yes': 126, 'no': 17}

## Ablation (LLM judge, eval_llm, n = 240): human vs herald_matched

| Scale | human mean | herald_matched mean | diff | Wilcoxon p (exploratory) |
|---|---|---|---|---|
| correctness | 1.29 | 1.69 | -0.40 | 0.0000 |
| understandability | 1.89 | 2.12 | -0.22 | 0.0009 |

## Automatic metrics

| Set | System | n | render failures | hit token limit | median tokens |
|---|---|---|---|---|---|
| eval_human | base | 50 | 4 (8.0%) | 5 | 410 |
| eval_human | both | 50 | 2 (4.0%) | 2 | 642 |
| eval_human | human | 50 | 1 (2.0%) | 2 | 124 |
| eval_llm | base | 240 | 16 (6.7%) | 30 | 494 |
| eval_llm | both | 240 | 7 (2.9%) | 9 | 654 |
| eval_llm | human | 240 | 13 (5.4%) | 20 | 158 |
| eval_llm | herald_matched | 240 | 10 (4.2%) | 19 | 662 |
| test_blueprint | base | 142 | 34 (23.9%) | 37 | 716 |

eval_human, base_vs_both: exact McNemar p = 0.6875 (n = 50, discordant 4 vs 2)

eval_human, base_vs_human: exact McNemar p = 0.3750 (n = 50, discordant 4 vs 1)

eval_llm, base_vs_both: exact McNemar p = 0.0931 (n = 240, discordant 16 vs 7)

eval_llm, base_vs_human: exact McNemar p = 0.7111 (n = 240, discordant 16 vs 13)

eval_llm, base_vs_herald_matched: exact McNemar p = 0.2863 (n = 240, discordant 14 vs 8)
