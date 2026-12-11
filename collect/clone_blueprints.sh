#!/usr/bin/env bash
# Shallow-clone blueprint projects (human-written LaTeX proofs tagged with Lean names),
# then extract pairs from each. Run from the project root:  bash collect/clone_blueprints.sh
#
# The URLs below are well-known blueprint projects; if one has moved, the clone just
# fails and the loop continues. Add more from the lists in the leanblueprint README
# (github.com/PatrickMassot/leanblueprint) and github.com/pitmonticone/LeanProject.
set -u
mkdir -p repos data/raw

REPOS=(
  "pfr https://github.com/teorth/pfr"
  "flt https://github.com/ImperialCollegeLondon/FLT"
  "flt3 https://github.com/riccardobrasca/flt3"
  "carleson https://github.com/fpvandoorn/carleson"
  "pnt https://github.com/AlexKontorovich/PrimeNumberTheoremAnd"
  "unit_fractions https://github.com/b-mehta/unit-fractions"
  "sphere_packing https://github.com/thefundamentaltheor3m/Sphere-Packing-Lean"
  "equational https://github.com/teorth/equational_theories"
)

for entry in "${REPOS[@]}"; do
  name=${entry%% *}; url=${entry#* }
  if [ ! -d "repos/$name" ]; then
    git clone --depth 1 "$url" "repos/$name" || { echo "!! could not clone $url"; continue; }
  fi
  python collect/blueprint.py --repo "repos/$name" --name "$name" --out "data/raw/blueprint_$name.jsonl"
done

# Stacks Project <-> Mathlib (`@[stacks TAG]` attributes): human-written proofs, GFDL
[ -d repos/stacks ] || git clone --depth 1 https://github.com/stacks/stacks-project repos/stacks
if [ ! -d repos/mathlib4 ]; then
  git clone --depth 1 --filter=blob:none --sparse https://github.com/leanprover-community/mathlib4 repos/mathlib4
  (cd repos/mathlib4 && git sparse-checkout set Mathlib Archive docs)
fi
python collect/stacks.py --mathlib repos/mathlib4 --stacks repos/stacks --out data/raw/stacks.jsonl

# Competition problems for the eval set (collect/select_eval.py): Mathlib Archive/Imo
# (in the sparse clone above) and Compfiles (Apache-2.0)
[ -d repos/compfiles ] || git clone --depth 1 https://github.com/dwrensha/compfiles repos/compfiles
