#!/usr/bin/env python3
"""Stylometric profiling and authorship checks for the natural-voice skill.

usage:
  profile.py profile PATH [PATH ...] [--json]
  profile.py check DRAFT --profile DIR [--z 2.0] [--json]
  profile.py heldout --profile DIR --heldout DIR
  profile.py delta FILE FILE [FILE ...]
  profile.py eval CORPUS_DIR [--reps 100]

profile  measure one or more files or directories (recursively, *.txt and *.md)
check    compare a draft against a corpus of the author's own writing, ranked by
         how many standard deviations each measure sits from the corpus mean
heldout  compare a held-out directory against the profile, with the profile's
         leave-one-out distances as the in-sample reference spread
delta    Burrows' Delta distance matrix between files (lower = more similar)
eval     leave-one-out attribution over CORPUS_DIR/<author>/<file>.txt;
         --reps N resamples the usable measures with replacement N times
         (seeded by --seed) and prints the accuracy mean, sd and range

Only the Python standard library is required. Dependency-tree depth is reported
when spaCy and an English pipeline are importable, and null otherwise.
"""

import argparse
import json
import math
import random
import re
import statistics
import sys
from collections import Counter
from pathlib import Path

FUNCTION_WORDS = [
    "a", "about", "above", "after", "again", "against", "all", "also", "am", "an",
    "and", "any", "are", "as", "at", "be", "because", "been", "before", "being",
    "below", "between", "both", "but", "by", "can", "could", "did", "do", "does",
    "doing", "down", "during", "each", "few", "for", "from", "further", "had", "has",
    "have", "having", "he", "her", "here", "hers", "herself", "him", "himself", "his",
    "how", "i", "if", "in", "into", "is", "it", "its", "itself", "just", "me", "more",
    "most", "my", "myself", "no", "nor", "not", "now", "of", "off", "on", "once",
    "only", "or", "other", "our", "ours", "ourselves", "out", "over", "own", "same",
    "she", "should", "so", "some", "such", "than", "that", "the", "their", "theirs",
    "them", "themselves", "then", "there", "these", "they", "this", "those",
    "through", "to", "too", "under", "until", "up", "very", "was", "we", "were",
    "what", "when", "where", "which", "while", "who", "whom", "why", "will", "with",
    "would", "you", "your", "yours", "yourself",
]

TITLE_ABBREVIATIONS = ("mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st", "vs")
OTHER_ABBREVIATIONS = ("etc", "e.g", "i.e", "u.s", "u.k", "a.m", "p.m", "fig", "no",
                       "inc", "ltd", "co", "approx")
OTHER_ABBREVIATION_RE = re.compile(
    r"\b(" + "|".join(re.escape(a) for a in OTHER_ABBREVIATIONS) + r")\.(\s+)([A-Za-z0-9])",
    re.I,
)
SENT_SPLIT = re.compile(r"(?<=[.!?])[\"')\]]?\s+(?=[\"'(\[]?[A-Z0-9])")
WORD_RE = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?")
CONTRACTION_RE = re.compile(
    r"\b(?:it|he|she|that|there|here|what|who|how|where|when|this|let"
    r"|everyone|everything|nobody|somebody|someone|i|we|they|you)'s\b"
    r"|\b\w+n't\b|\b\w+'(?:re|ve|ll|d|m)\b",
    re.I,
)
DASH_RE = re.compile(r"[\u2014\u2013]|(?<=\s)-{1,2}(?=\s)")
TEXT_SUFFIXES = {".txt", ".md"}

_nlp = None
_nlp_tried = False


def load_nlp():
    global _nlp, _nlp_tried
    if _nlp_tried:
        return _nlp
    _nlp_tried = True
    here = str(Path(__file__).resolve().parent)
    removed = [p for p in sys.path if Path(p or ".").resolve().as_posix() == here]
    for p in removed:
        sys.path.remove(p)
    try:
        import spacy

        _nlp = spacy.load("en_core_web_sm")
    except Exception:
        _nlp = None
    sys.path[:0] = removed
    return _nlp


def read_text(path):
    path = Path(path)
    data = path.read_bytes()
    if data[:4] in (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08") or b"\x00" in data[:4096]:
        sys.exit(
            f"{path}: binary file (for example .docx, .doc or .pdf) - not supported. "
            "Save or copy the text into a .txt file and rerun."
        )
    return data.decode(encoding="utf-8", errors="replace")


def collect_files(paths):
    files = []
    for p in paths:
        p = Path(p)
        if p.is_dir():
            files.extend(sorted(f for f in p.rglob("*") if f.suffix.lower() in TEXT_SUFFIXES))
        elif p.is_file():
            files.append(p)
    return files


def paragraphs(text):
    return [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]


def _protect_abbreviation(match):
    following = match.group(3)
    if following.islower() or following.isdigit():
        return match.group(1) + "<DOT>" + match.group(2) + following
    return match.group(0)


def split_sentences(block):
    for abbr in TITLE_ABBREVIATIONS:
        block = re.sub(rf"\b({re.escape(abbr)})\.", r"\1<DOT>", block, flags=re.I)
    block = OTHER_ABBREVIATION_RE.sub(_protect_abbreviation, block)
    block = re.sub(r"(\bp{1,2})\.(\s*\d)", r"\1<DOT>\2", block)
    block = block.replace("<DOT>", "\u00b7")
    parts = [s.strip().replace("\u00b7", ".") for s in SENT_SPLIT.split(block)]
    return [s for s in parts if WORD_RE.search(s)]


def sentences(text):
    """Split into sentences, treating short unterminated lines as headings."""
    out = []
    buffer = []

    def flush():
        if buffer:
            out.extend(split_sentences(" ".join(buffer)))
            buffer.clear()

    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            flush()
            continue
        nwords = len(WORD_RE.findall(line))
        if nwords <= 12 and not re.search(r"[.!?][\"')\]]?$", line):
            flush()
            out.append(line)
        else:
            buffer.append(line)
    flush()
    return out


def words(text):
    return [w.lower() for w in WORD_RE.findall(text)]


def mtld(tokens, threshold=0.72):
    if len(tokens) < 10:
        return 0.0
    factors = 0.0
    types = set()
    count = 0
    for tok in tokens:
        count += 1
        types.add(tok)
        ttr = len(types) / count
        if ttr <= threshold:
            factors += 1
            types, count = set(), 0
    if count > 0:
        partial = len(types) / count
        factors += (1 - partial) / (1 - threshold) if partial < 1 else 0.0

    def run(seq):
        f, t, c = 0.0, set(), 0
        for tok in seq:
            c += 1
            t.add(tok)
            if len(t) / c <= threshold:
                f += 1
                t, c = set(), 0
        if c > 0:
            p = len(t) / c
            f += (1 - p) / (1 - threshold) if p < 1 else 0.0
        return f if f else 1.0

    fwd = factors if factors else 1.0
    bwd = run(list(reversed(tokens)))
    return round(len(tokens) / ((fwd + bwd) / 2), 2) if (fwd + bwd) else 0.0


def dep_depths(text):
    nlp = load_nlp()
    if nlp is None:
        return None
    doc = nlp(text)
    depths = []
    for sent in doc.sents:
        best = 0
        for tok in sent:
            depth = 0
            node = tok
            while node.head.i != node.i and depth < 100:
                depth += 1
                node = node.head
            best = max(best, depth)
        depths.append(best)
    if not depths:
        return None
    return {
        "dep_depth_mean": round(statistics.fmean(depths), 2),
        "dep_depth_max": max(depths),
    }


def per_1k(n, total):
    return round(n / total * 1000, 2) if total else 0.0


def measure(text):
    sents = sentences(text)
    toks = words(text)
    paras = paragraphs(text)
    lengths = [len(words(s)) for s in sents]
    n = len(toks)
    fw = Counter(t for t in toks if t in FUNCTION_WORDS)
    out = {
        "words": n,
        "sentences": len(sents),
        "paragraphs": len(paras),
        "sent_len_mean": round(statistics.fmean(lengths), 2) if lengths else 0.0,
        "sent_len_sd": round(statistics.stdev(lengths), 2) if len(lengths) > 1 else 0.0,
        "sent_len_max": max(lengths) if lengths else 0,
        "sent_len_p10": round(statistics.quantiles(lengths, n=10)[0], 2) if len(lengths) > 9 else (min(lengths) if lengths else 0.0),
        "sent_len_p90": round(statistics.quantiles(lengths, n=10)[-1], 2) if len(lengths) > 9 else (max(lengths) if lengths else 0.0),
        "short_sent_ratio": round(sum(1 for x in lengths if x < 12) / len(lengths), 3) if lengths else 0.0,
        "long_sent_ratio": round(sum(1 for x in lengths if x > 30) / len(lengths), 3) if lengths else 0.0,
        "mtld": mtld(toks),
        "ttr": round(len(set(toks)) / n, 3) if n else 0.0,
        "comma_per_1k": per_1k(text.count(","), n),
        "semicolon_per_1k": per_1k(text.count(";"), n),
        "colon_per_1k": per_1k(len(re.findall(r"(?<!:)::?(?!:)", text)), n),
        "dash_per_1k": per_1k(len(DASH_RE.findall(text)), n),
        "paren_per_1k": per_1k(text.count("("), n),
        "question_per_1k": per_1k(text.count("?"), n),
        "exclamation_per_1k": per_1k(text.count("!"), n),
        "contraction_per_1k": per_1k(len(CONTRACTION_RE.findall(text)), n),
        "words_per_paragraph": round(n / len(paras), 2) if paras else 0.0,
        "sentences_per_paragraph": round(len(sents) / len(paras), 2) if paras else 0.0,
        "func_words": {w: per_1k(fw.get(w, 0), n) for w in FUNCTION_WORDS},
    }
    if lengths:
        out["sent_len_cv"] = round(out["sent_len_sd"] / out["sent_len_mean"], 3) if out["sent_len_mean"] else 0.0
    else:
        out["sent_len_cv"] = 0.0
    depths = dep_depths(text)
    if depths:
        out.update(depths)
    else:
        out["dep_depth_mean"] = None
        out["dep_depth_max"] = None
    return out


SCALAR_KEYS = [
    "words", "sentences", "paragraphs", "sent_len_mean", "sent_len_sd", "sent_len_cv",
    "sent_len_max", "sent_len_p10", "sent_len_p90", "short_sent_ratio", "long_sent_ratio",
    "mtld", "ttr", "comma_per_1k", "semicolon_per_1k", "colon_per_1k", "dash_per_1k",
    "paren_per_1k", "question_per_1k", "exclamation_per_1k", "contraction_per_1k",
    "words_per_paragraph", "sentences_per_paragraph", "dep_depth_mean",
]

COMPARE_KEYS = [k for k in SCALAR_KEYS if k not in ("words", "sentences", "paragraphs", "sent_len_max")]


def aggregate(docs):
    stats = {}
    for key in SCALAR_KEYS:
        vals = [d[key] for d in docs if d.get(key) is not None]
        if not vals:
            stats[key] = None
            continue
        stats[key] = {
            "mean": round(statistics.fmean(vals), 3),
            "sd": round(statistics.stdev(vals), 3) if len(vals) > 1 else 0.0,
            "min": round(min(vals), 3),
            "max": round(max(vals), 3),
        }
    fw = {}
    for w in FUNCTION_WORDS:
        vals = [d["func_words"][w] for d in docs]
        fw[w] = {
            "mean": round(statistics.fmean(vals), 3),
            "sd": round(statistics.stdev(vals), 3) if len(vals) > 1 else 0.0,
        }
    stats["func_words"] = fw
    return stats


def zscore(draft, stats):
    rows = []
    for key in COMPARE_KEYS:
        ref = stats.get(key)
        val = draft.get(key)
        if not ref or val is None or ref["sd"] == 0:
            if ref and val is not None and ref["sd"] == 0 and val != ref["mean"]:
                rows.append({"measure": key, "draft": val, "author_mean": ref["mean"], "z": None, "note": "no variance in corpus"})
            continue
        rows.append({"measure": key, "draft": val, "author_mean": ref["mean"], "author_sd": ref["sd"], "z": round((val - ref["mean"]) / ref["sd"], 2)})
    rows.sort(key=lambda r: -abs(r["z"]) if r["z"] is not None else 1)
    return rows


def func_word_distance(draft, stats):
    total = 0.0
    used = 0
    for w in FUNCTION_WORDS:
        ref = stats["func_words"][w]
        if ref["sd"] == 0:
            continue
        total += ((draft["func_words"][w] - ref["mean"]) / ref["sd"]) ** 2
        used += 1
    return round(math.sqrt(total / used), 3) if used else 0.0


def zvector(doc, stats, keys):
    vec = []
    for k in keys:
        ref = stats.get(k)
        if not ref or doc.get(k) is None or not ref["sd"]:
            vec.append(0.0)
        else:
            vec.append((doc[k] - ref["mean"]) / ref["sd"])
    return vec


def manhattan(a, b):
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a) if a else 0.0


def cmd_profile(args):
    files = collect_files(args.paths) or [Path(p) for p in args.paths]
    if not files:
        sys.exit("no .txt or .md files found")
    results = {}
    for f in files:
        results[str(f)] = measure(read_text(f))
    if args.json:
        print(json.dumps(results, indent=2))
        return
    for path, m in results.items():
        print(f"\n== {path}")
        for k in SCALAR_KEYS:
            print(f"  {k:24s} {m[k]}")
    if len(results) > 1:
        stats = aggregate(list(results.values()))
        print("\n== corpus aggregate")
        for k in COMPARE_KEYS:
            if stats.get(k):
                s = stats[k]
                print(f"  {k:24s} mean {s['mean']:>8}  sd {s['sd']:>7}  range {s['min']}..{s['max']}")


def cmd_check(args):
    corpus = collect_files([args.profile])
    if not corpus:
        sys.exit(f"no corpus files under {args.profile}")
    drafts = collect_files([args.draft])
    if not drafts:
        sys.exit(f"no text file at {args.draft}")
    stats = aggregate([measure(read_text(f)) for f in corpus])
    out = {"corpus_files": len(corpus), "results": []}
    for draft in drafts:
        d = measure(read_text(draft))
        rows = [r for r in zscore(d, stats) if r["z"] is not None and abs(r["z"]) >= args.z]
        entry = {
            "draft": str(draft),
            "words": d["words"],
            "func_word_distance": func_word_distance(d, stats),
            "deviations": rows,
            "measured": {k: d[k] for k in COMPARE_KEYS},
        }
        out["results"].append(entry)
        if not args.json:
            print(f"\n== {draft}  ({d['words']} words)")
            print(f"  function-word distance from corpus: {entry['func_word_distance']} sd-units (RMS)")
            if not rows:
                print(f"  no measure beyond {args.z} sd")
            for r in rows:
                print(f"  {r['measure']:22s} draft {r['draft']:>8}   author {r['author_mean']:>8} +/- {r['author_sd']:<7} z {r['z']:+.2f}")
    if args.json:
        print(json.dumps(out, indent=2))


def cmd_delta(args):
    files = collect_files(args.files)
    if len(files) < 2:
        sys.exit("need at least two files")
    docs = [measure(read_text(f)) for f in files]
    stats = aggregate(docs)
    vecs = [zvector(d, stats, COMPARE_KEYS) for d in docs]
    names = [f.name for f in files]
    width = max(len(n) for n in names) + 2
    print(" " * width + "".join(f"{n[:12]:>14}" for n in names))
    for i, n in enumerate(names):
        row = f"{n:<{width}}" + "".join(f"{manhattan(vecs[i], vecs[j]):>14.3f}" for j in range(len(names)))
        print(row)


def loo_run(docs, key_pool):
    """Leave-one-out attribution using the given measures for every comparison.

    Returns (correct, total, per_author, details, usable_measures). A bootstrap
    replicate passes a resampled key list, which reweights the measures.
    """
    correct = 0
    total = 0
    per_author = {name: {"correct": 0, "total": 0} for name in docs}
    details = []
    usable_measures = set()
    for name, items in docs.items():
        for idx, (fname, heldout) in enumerate(items):
            # every file except this one is the reference distribution
            ref_docs = [d for a, its in docs.items() for i, (_, d) in enumerate(its) if not (a == name and i == idx)]
            ref = aggregate(ref_docs)
            usable = [k for k in key_pool if ref.get(k) and ref[k]["sd"] > 0]
            if not usable:
                continue
            usable_measures.update(usable)
            hvec = zvector(heldout, ref, usable)
            scores = {}
            for subject, its in docs.items():
                train = [d for i, (_, d) in enumerate(its) if not (subject == name and i == idx)]
                if not train:
                    continue
                vecs = [zvector(d, ref, usable) for d in train]
                centroid = [statistics.fmean(col) for col in zip(*vecs)]
                scores[subject] = manhattan(hvec, centroid)
            if not scores:
                continue
            pred = min(scores, key=scores.get)
            ok = pred == name
            correct += ok
            total += 1
            per_author[name]["correct"] += ok
            per_author[name]["total"] += 1
            details.append({"heldout": f"{name}/{fname}", "predicted": pred, "correct": ok, "measures_used": len(usable)})
    return correct, total, per_author, details, sorted(usable_measures)


def cmd_eval(args):
    root = Path(args.corpus_dir)
    authors = {}
    for d in sorted(p for p in root.iterdir() if p.is_dir()):
        files = collect_files([d])
        if len(files) >= 2:
            authors[d.name] = files
    if len(authors) < 2:
        sys.exit(
            "eval compares authors and needs at least two author directories under "
            f"{root}, each with two or more .txt/.md files; found {len(authors)}. "
            "For a single-author corpus use 'heldout' or 'check' instead."
        )
    docs = {name: [(f.name, measure(read_text(f))) for f in files] for name, files in authors.items()}

    correct, total, per_author, details, usable = loo_run(docs, COMPARE_KEYS)
    acc = correct / total if total else 0.0
    chance = 1 / len(authors)
    verbose = not args.json
    if verbose:
        print(f"leave-one-out attribution: {correct}/{total} correct ({acc:.1%})")
        print(f"chance level: {chance:.1%} over {len(authors)} authors")
        for name, s in per_author.items():
            if s["total"]:
                print(f"  {name:20s} {s['correct']}/{s['total']}")
        print()
        for d in details:
            print(f"  {'OK ' if d['correct'] else 'ERR'} {d['heldout']:<32} predicted {d['predicted']:<10} ({d['measures_used']} measures)")
        if total and total < 10:
            print(f"\nCaveat: {total} predictions is a tiny sample. One error moves accuracy by {1/total:.0%}.")

    reps_out = None
    if args.reps > 1:
        if not usable:
            sys.exit("no usable measures: cannot bootstrap")
        rng = random.Random(args.seed)
        sample = []
        for _ in range(args.reps):
            keys = [rng.choice(usable) for _ in range(len(usable))]
            c, t, _, _, _ = loo_run(docs, keys)
            if t:
                sample.append(c / t)
        if sample:
            mean = statistics.fmean(sample)
            sd = statistics.stdev(sample) if len(sample) > 1 else 0.0
            below = sum(1 for a in sample if a <= chance)
            reps_out = {"reps": len(sample), "accuracy_mean": round(mean, 4),
                        "accuracy_sd": round(sd, 4),
                        "accuracy_min": round(min(sample), 4),
                        "accuracy_max": round(max(sample), 4),
                        "reps_at_or_below_chance": below, "seed": args.seed}
            if verbose:
                print(f"\nbootstrap over {len(usable)} usable measures, {len(sample)} replicates (seed {args.seed}):")
                print(f"  accuracy {mean:.1%} +/- {sd:.1%} sd   range {min(sample):.1%}-{max(sample):.1%}")
                print(f"  {below}/{len(sample)} replicates at or below chance ({chance:.1%})")

    if args.json:
        out = {"accuracy": acc, "chance": chance, "n": total,
               "usable_measures": len(usable), "details": details}
        if reps_out:
            out["bootstrap"] = reps_out
        print(json.dumps(out, indent=2))
    if acc <= chance:
        msg = ("Result: at or below chance. These measures do not separate these authors; "
               "any authorship claim built on this corpus would be unsupported.")
        print(msg if verbose else msg, file=sys.stdout if verbose else sys.stderr)
        sys.exit(2)


def cmd_heldout(args):
    profile_files = collect_files([args.profile])
    heldout_files = collect_files([args.heldout])
    if len(profile_files) < 2:
        sys.exit("heldout needs two or more profile files")
    pdoc = [measure(read_text(f)) for f in profile_files]
    full = aggregate(pdoc)
    keys = [k for k in COMPARE_KEYS if full.get(k) and full[k]["sd"] > 0]

    loo = []
    for i, d in enumerate(pdoc):
        others = pdoc[:i] + pdoc[i + 1:]
        stats = aggregate(others)
        vecs = [zvector(o, stats, keys) for o in others]
        centroid = [statistics.fmean(col) for col in zip(*vecs)]
        loo.append(manhattan(zvector(d, stats, keys), centroid))
    loo_mean = statistics.fmean(loo)
    loo_sd = statistics.stdev(loo) if len(loo) > 1 else 0.0

    out = {"profile_files": [f.name for f in profile_files], "measures": len(keys),
           "loo_distances": [round(x, 3) for x in loo],
           "loo_mean": round(loo_mean, 3), "loo_sd": round(loo_sd, 3), "heldout": []}
    print(f"in-sample spread: heldout distances must be compared against this, not zero")
    for f in profile_files:
        print(f"  profile file        {f.name}")
    print(f"  leave-one-out delta {[round(x,3) for x in loo]}  mean {loo_mean:.3f}  sd {loo_sd:.3f}")
    print()
    for f in heldout_files:
        d = measure(read_text(f))
        vec = zvector(d, full, keys)
        centroid = [statistics.fmean(col) for col in zip(*[zvector(p, full, keys) for p in pdoc])]
        dist = manhattan(vec, centroid)
        inset = bool(loo_sd) and dist <= loo_mean + max(loo_sd, 1e-9) * 0 + loo_mean
        rows = [r for r in zscore(d, full) if r["z"] is not None and abs(r["z"]) >= args.z]
        verdict = "within in-sample spread" if dist <= loo_mean + (loo_sd if loo_sd else 0) else "outside in-sample spread"
        print(f"== {f.name}  ({d['words']} words)")
        print(f"  distance from profile centroid: {dist:.3f}   ({verdict})")
        for r in rows:
            print(f"    {r['measure']:22s} {r['draft']:>8}   author {r['author_mean']:>8} +/- {r['author_sd']:<7} z {r['z']:+.2f}")
        if not rows:
            print(f"    no measure beyond {args.z} sd")
        out["heldout"].append({"file": f.name, "words": d["words"], "distance": round(dist, 3),
                               "within_spread": dist <= loo_mean + (loo_sd if loo_sd else 0),
                               "deviations": rows, "measured": {k: d[k] for k in COMPARE_KEYS}})
    if args.json:
        print(json.dumps(out, indent=2))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("profile")
    p.add_argument("paths", nargs="+")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_profile)

    c = sub.add_parser("check")
    c.add_argument("draft")
    c.add_argument("--profile", required=True)
    c.add_argument("--z", type=float, default=2.0)
    c.add_argument("--json", action="store_true")
    c.set_defaults(func=cmd_check)

    h = sub.add_parser("heldout")
    h.add_argument("--profile", required=True)
    h.add_argument("--heldout", required=True)
    h.add_argument("--z", type=float, default=2.0)
    h.add_argument("--json", action="store_true")
    h.set_defaults(func=cmd_heldout)

    d = sub.add_parser("delta")
    d.add_argument("files", nargs="+")
    d.set_defaults(func=cmd_delta)

    e = sub.add_parser("eval")
    e.add_argument("corpus_dir")
    e.add_argument("--reps", type=int, default=1,
                   help="bootstrap replicates over the usable measures (default 1: no bootstrap)")
    e.add_argument("--seed", type=int, default=0, help="random seed for --reps (default 0)")
    e.add_argument("--json", action="store_true")
    e.set_defaults(func=cmd_eval)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
