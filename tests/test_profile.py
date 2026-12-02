"""Acceptance checks for the natural-voice profile and its published numbers.

Run with: python3 -m unittest discover -s tests -v
"""

import importlib.util
import re
import statistics
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "profile.py"
RESULTS = ROOT / "results.md"
PROFILE_DIR = ROOT / "corpus" / "profile"
HELDOUT_DIR = ROOT / "corpus" / "heldout"

_spec = importlib.util.spec_from_file_location("profile", SCRIPT)
pv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pv)


def read_results():
    return RESULTS.read_text(encoding="utf-8")


def profile_docs():
    return [pv.measure(pv.read_text(p)) for p in sorted(PROFILE_DIR.glob("*.txt"))]


def centroid(docs):
    stats = pv.aggregate(docs)
    keys = [k for k in pv.COMPARE_KEYS if stats.get(k) and stats[k]["sd"] > 0]
    centre = [statistics.fmean(col) for col in zip(*[pv.zvector(d, stats, keys) for d in docs])]
    return stats, keys, centre


def distance(doc, stats, keys, centre):
    return pv.manhattan(pv.zvector(doc, stats, keys), centre)


class UsageContract(unittest.TestCase):
    def test_usage_block_documents_every_subcommand(self):
        for command in ("profile", "check", "heldout", "delta", "eval"):
            self.assertIn(f"profile.py {command}", pv.__doc__)

    def test_cli_help_lists_every_subcommand(self):
        out = subprocess.run(
            [sys.executable, str(SCRIPT), "--help"],
            capture_output=True, text=True, check=True,
        ).stdout
        for command in ("profile", "check", "heldout", "delta", "eval"):
            self.assertIn(command, out)


class CliErrors(unittest.TestCase):
    def test_check_on_docx_exits_with_clear_error_not_hang(self):
        import io
        import zipfile

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("word/document.xml", "<w:p/>")
        tmp = Path(__import__("tempfile").mkdtemp()) / "draft.docx"
        tmp.write_bytes(buf.getvalue())
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "check", str(tmp), "--profile", str(PROFILE_DIR)],
            capture_output=True, text=True, timeout=30, cwd=ROOT,
        )
        self.assertNotEqual(proc.returncode, 0)
        combined = proc.stdout + proc.stderr
        self.assertIn("binary file", combined)
        self.assertIn(".txt", combined)

    def test_eval_single_author_error_names_the_alternatives(self):
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "eval", str(PROFILE_DIR)],
            capture_output=True, text=True, cwd=ROOT,
        )
        self.assertNotEqual(proc.returncode, 0)
        combined = proc.stdout + proc.stderr
        self.assertIn("compares authors", combined)
        self.assertIn("heldout", combined)
        self.assertIn("check", combined)


class MeasureSemantics(unittest.TestCase):
    def test_sentence_boundaries(self):
        cases = {
            "I live in the U.S. It is big.": 2,
            "He arrived at 5 p.m. It rained.": 2,
            "Dr. Smith went home. He slept.": 2,
            "It rains, e.g. in June. Then it stops.": 2,
            "No. 5 is here. It works.": 2,
        }
        for text, expected in cases.items():
            self.assertEqual(len(pv.sentences(text)), expected, text)

    def test_sentence_measures_hand_counted(self):
        text = (
            "The author's claim isn't wrong, and it's his. We'll see. "
            "Dr. Smith paid 3.14 dollars; he left!"
        )
        m = pv.measure(text)
        self.assertEqual(m["words"], 16)
        self.assertEqual(m["sentences"], 3)
        self.assertEqual(m["sent_len_max"], 8)
        self.assertAlmostEqual(m["sent_len_mean"], 5.33, places=2)
        self.assertAlmostEqual(m["sent_len_sd"], 3.06, places=2)

    def test_punctuation_hand_counted(self):
        text = (
            "One, two; three: four (five) six \u2014 seven - eight -- nine. "
            "Don't stop; it's fine, really."
        )
        m = pv.measure(text)
        self.assertEqual(m["words"], 14)
        self.assertEqual(m["comma_per_1k"], round(2 * 1000 / 14, 2))
        self.assertEqual(m["semicolon_per_1k"], round(2 * 1000 / 14, 2))
        self.assertEqual(m["colon_per_1k"], round(1 * 1000 / 14, 2))
        self.assertEqual(m["paren_per_1k"], round(1 * 1000 / 14, 2))
        self.assertEqual(m["dash_per_1k"], round(3 * 1000 / 14, 2))

    def test_contractions_exclude_possessives(self):
        text = "The author's claim isn't wrong; it's his. We'll see."
        self.assertEqual(pv.CONTRACTION_RE.findall(text), ["isn't", "it's", "We'll"])
        self.assertEqual(pv.measure(text)["contraction_per_1k"], round(3 * 1000 / 9, 2))

    def test_measure_is_deterministic(self):
        text = (HELDOUT_DIR / "week4.txt").read_text(encoding="utf-8")
        self.assertEqual(pv.measure(text), pv.measure(text))


class PublishedNumbers(unittest.TestCase):
    def test_corpus_totals_match_files(self):
        files = sorted(PROFILE_DIR.glob("*.txt")) + sorted(HELDOUT_DIR.glob("*.txt"))
        counts = {p: len(p.read_text(encoding="utf-8").split()) for p in files}
        total = sum(counts.values())
        profile_total = sum(counts[p] for p in files if p.parent == PROFILE_DIR)
        doc = read_results()
        rows = {}
        for line in doc.splitlines():
            m = re.fullmatch(r"\| (?:profile|heldout) \| (corpus/\S+) \| ([\d,]+) \|", line)
            if m:
                rows[m.group(1)] = int(m.group(2).replace(",", ""))
        for p, count in counts.items():
            self.assertEqual(rows.get(str(p.relative_to(ROOT))), count, p.name)
        self.assertIn(f"Total {total:,} words", doc)
        self.assertIn(f"{profile_total:,} words", doc)
        self.assertIn(f"{total - 6000} words over", doc)

    def test_profile_table_matches_script(self):
        stats = pv.aggregate(profile_docs())
        rows = {}
        for line in read_results().splitlines():
            m = re.fullmatch(r"\| (\w+) \| ([\d.]+) \| ([\d.]+) \|", line)
            if m:
                rows[m.group(1)] = (float(m.group(2)), float(m.group(3)))
        self.assertTrue(rows)
        for key, (mean, sd) in rows.items():
            self.assertIn(key, stats)
            self.assertAlmostEqual(stats[key]["mean"], mean, delta=0.0051, msg=key)
            self.assertAlmostEqual(stats[key]["sd"], sd, delta=0.0051, msg=key)

    def test_heldout_claims_match_script(self):
        docs = profile_docs()
        full = pv.aggregate(docs)
        keys = [k for k in pv.COMPARE_KEYS if full.get(k) and full[k]["sd"] > 0]
        loo = []
        for i, doc in enumerate(docs):
            others = [d for j, d in enumerate(docs) if j != i]
            stats = pv.aggregate(others)
            vecs = [pv.zvector(o, stats, keys) for o in others]
            centre = [statistics.fmean(col) for col in zip(*vecs)]
            loo.append(pv.manhattan(pv.zvector(doc, stats, keys), centre))
        centre = [statistics.fmean(col) for col in zip(*[pv.zvector(d, full, keys) for d in docs])]
        heldout = pv.manhattan(
            pv.zvector(pv.measure(pv.read_text(HELDOUT_DIR / "week4.txt")), full, keys),
            centre,
        )
        doc = read_results()
        line = re.search(r"Leave-one-out distances[^:]*: ([\d., ]+) \(mean ([\d.]+), sd ([\d.]+)\)", doc)
        self.assertIsNotNone(line)
        stated = [float(x) for x in line.group(1).split(",")]
        for got, want in zip(loo, stated):
            self.assertAlmostEqual(got, want, delta=0.011)
        self.assertAlmostEqual(statistics.fmean(loo), float(line.group(2)), delta=0.011)
        self.assertAlmostEqual(statistics.stdev(loo), float(line.group(3)), delta=0.011)
        stated_heldout = float(re.search(r"Week 4 distance from the profile centroid: \*\*([\d.]+)\*\*", doc).group(1))
        self.assertAlmostEqual(heldout, stated_heldout, delta=0.011)

    def test_rewrite_distances_match_script(self):
        docs = profile_docs()
        stats, keys, centre = centroid(docs)
        doc = read_results()
        row = re.search(r"\| Distance from centroid \| ([\d.]+) \| \*\*([\d.]+)\*\* \|", doc)
        self.assertIsNotNone(row)
        for name, stated in zip(("generic.txt", "rewritten.txt"), row.groups()):
            got = distance(
                pv.measure(pv.read_text(ROOT / "experiments" / "rewrite-test" / name)),
                stats, keys, centre,
            )
            self.assertAlmostEqual(got, float(stated), delta=0.011, msg=name)

    def test_eval_block_matches_live_run(self):
        out = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "eval_skill.py")],
            capture_output=True, text=True, check=True, cwd=ROOT,
        ).stdout
        doc = read_results()
        accuracy = re.search(r"accuracy (\d+/\d+) = ([\d.]+)%", out)
        auc = re.search(r"AUC ([\d.]+) over", out)
        self.assertIsNotNone(accuracy)
        self.assertIsNotNone(auc)
        self.assertIn(f"accuracy {accuracy.group(1)} = {accuracy.group(2)}%", doc)
        self.assertIn(f"AUC {auc.group(1)} over", doc)


if __name__ == "__main__":
    unittest.main()
