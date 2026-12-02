#!/usr/bin/env python3
"""Score the natural-voice checker on a labelled case set.

usage:
  eval_skill.py [--cases evals/voice/cases.jsonl] [--profile corpus/profile]
                [--split all|dev|regression] [--z 2.0] [--json]

Each case is one paragraph labelled in_voice (the author's own held-out prose) or
out_of_voice (neutral academic prose). The checker must not depend on the case
label: it applies the same measures it uses for `check`, and a case passes when
its number of measures beyond |z| <= --z stays at or under the rule's budget.

Budget rule, fixed before the run: a paragraph is called in_voice when at most
3 of the compare measures sit beyond the z threshold against the profile.
That budget was chosen on the dev split only.
"""

import argparse
import importlib.util
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

spec = importlib.util.spec_from_file_location("profile", ROOT / "scripts" / "profile.py")
pv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pv)

BUDGET = 3


def load_profile(path):
    files = pv.collect_files([Path(path)])
    if not files:
        sys.exit(f"no .txt files under {path}")
    return pv.aggregate([pv.measure(pv.read_text(f)) for f in files])


def predict(text, stats, z):
    draft = pv.measure(text)
    flags = 0
    zs = {}
    for key in pv.COMPARE_KEYS:
        st = stats.get(key)
        if not st or not st["sd"]:
            continue
        val = draft.get(key)
        if val is None:
            continue
        zz = (val - st["mean"]) / st["sd"]
        zs[key] = round(zz, 2)
        if abs(zz) > z:
            flags += 1
    return ("in_voice" if flags <= BUDGET else "out_of_voice"), flags, len(zs), zs


def centroid_distance(text, stats, keys, centroid):
    return pv.manhattan(pv.zvector(pv.measure(text), stats, keys), centroid)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default=str(ROOT / "evals" / "voice" / "cases.jsonl"))
    ap.add_argument("--profile", default=str(ROOT / "corpus" / "profile"))
    ap.add_argument("--split", choices=["all", "dev", "regression"], default="all")
    ap.add_argument("--z", type=float, default=2.0)
    ap.add_argument("--gate", action="store_true",
                    help="exit 1 when accuracy is under --threshold (off by default: "
                         "the paragraph set is a diagnostic, not a gate; see results.md)")
    ap.add_argument("--threshold", type=float, default=0.75)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    stats = load_profile(args.profile)
    rows = [json.loads(l) for l in Path(args.cases).read_text().splitlines() if l.strip()]
    if args.split != "all":
        rows = [r for r in rows if r.get("split") == args.split]
    if not rows:
        sys.exit(f"no cases for split {args.split}")

    keys = [k for k in pv.COMPARE_KEYS if stats.get(k) and stats[k]["sd"] > 0]
    refs = [pv.measure(pv.read_text(f)) for f in pv.collect_files([Path(args.profile)])]
    centroid = [statistics.fmean(col) for col in zip(*[pv.zvector(d, stats, keys) for d in refs])]

    start = time.time()
    details = []
    distance_by_id = {}
    for r in rows:
        pred, flags, nkeys, zs = predict(r["text"], stats, args.z)
        distance_by_id[r["id"]] = centroid_distance(r["text"], stats, keys, centroid)
        details.append({"id": r["id"], "label": r["label"], "predicted": pred,
                        "correct": pred == r["label"], "flags": flags,
                        "measures": nkeys, "worst_z": zs})
    elapsed = time.time() - start

    def rate(sel):
        hit = sum(1 for d in sel if d["correct"])
        return hit, len(sel), (hit / len(sel) if sel else 0.0)

    hit, n, acc = rate(details)
    per_tag = {}
    for r, d in zip(rows, details):
        for tag in r.get("tags", []):
            per_tag.setdefault(tag, []).append(d)
    per_label = {}
    for d in details:
        per_label.setdefault(d["label"], []).append(d)
    per_split = {}
    for r, d in zip(rows, details):
        per_split.setdefault(r["split"], []).append(d)

    detail_by_id = {d["id"]: d for d in details}
    for r in rows:
        detail_by_id[r["id"]]["distance"] = round(distance_by_id[r["id"]], 3)

    # pairwise ranking: does the author's own text sit closer to the centroid
    # than generic text does? A single accuracy figure cannot show that.
    ins = [detail_by_id[r["id"]]["distance"] for r in rows if r["label"] == "in_voice"]
    outs = [detail_by_id[r["id"]]["distance"] for r in rows if r["label"] == "out_of_voice"]
    pairs = [(a < b) for a in ins for b in outs]
    auc = (sum(pairs) / len(pairs)) if pairs else 0.0
    ties = sum(1 for a in ins for b in outs if a == b)
    auc_tie = ((sum(pairs) + 0.5 * ties) / len(pairs)) if pairs else 0.0

    out = {
        "cases": n, "accuracy": round(acc, 4),
        "ranking_auc": round(auc_tie, 4), "ranking_pairs": len(pairs),
        "distance_in_voice_mean": round(statistics.fmean(ins), 3) if ins else None,
        "distance_out_of_voice_mean": round(statistics.fmean(outs), 3) if outs else None,
        "per_tag": {t: {"n": len(v), "pass_rate": round(rate(v)[2], 4)} for t, v in per_tag.items()},
        "per_label": {t: {"n": len(v), "pass_rate": round(rate(v)[2], 4)} for t, v in per_label.items()},
        "per_split": {t: {"n": len(v), "pass_rate": round(rate(v)[2], 4)} for t, v in per_split.items()},
        "budget": BUDGET, "z": args.z,
        "latency_ms_mean": round(1000 * elapsed / n, 1),
        "failures": [d for d in details if not d["correct"]],
    }

    if args.json:
        print(json.dumps(out, indent=2))
    else:
        print(f"cases {n} (split {args.split})  accuracy {hit}/{n} = {acc:.1%}")
        print(f"rule: in_voice when at most {BUDGET} measures are beyond |z| > {args.z}")
        for label, v in per_label.items():
            h, t, a = rate(v)
            print(f"  {label:14s} {h}/{t} = {a:.1%}")
        for tag, v in per_tag.items():
            h, t, a = rate(v)
            print(f"  tag {tag:16s} {h}/{t} = {a:.1%}")
        for sp, v in per_split.items():
            h, t, a = rate(v)
            print(f"  split {sp:12s} {h}/{t} = {a:.1%}")
        print(f"pairwise ranking (author's text closer than generic): "
              f"AUC {auc_tie:.3f} over {len(pairs)} pairs; "
              f"mean distance in_voice {out['distance_in_voice_mean']} vs "
              f"out_of_voice {out['distance_out_of_voice_mean']}")
        print(f"latency {out['latency_ms_mean']} ms/case")
        for d in out["failures"]:
            worst = sorted(d["worst_z"].items(), key=lambda kv: -abs(kv[1]))[:3]
            print(f"  MISS {d['id']:<14} label {d['label']:<12} predicted {d['predicted']:<12} "
                  f"flags {d['flags']}/{d['measures']} worst {worst}")
    if args.gate:
        ok = acc >= args.threshold
        print(f"gate: accuracy {acc:.1%} against threshold {args.threshold:.0%} — "
              f"{'PASS' if ok else 'FAIL'}")
        sys.exit(0 if ok else 1)
    sys.exit(0)


if __name__ == "__main__":
    main()
