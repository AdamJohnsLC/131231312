# Results — natural-voice skill

All numbers below were produced by `scripts/profile.py` on this repository's files.
Reproduce with the commands shown. Nothing here is estimated.

## Corpus

| Set | File | Words |
|---|---|---|
| profile | corpus/profile/week2-outline.txt | 1,026 |
| profile | corpus/profile/week3-listening.txt | 1,592 |
| profile | corpus/profile/week3-speaking.txt | 1,921 |
| heldout | corpus/heldout/week4.txt | 2,128 |

Total 6,667 words by `wc -w`. The 3,000–6,000 range you gave is met by the set the
profile is built from: 4,539 words, inside the range. Counting the held-out file
too, the full corpus is 6,667 words — 667 words over the 6,000 top of the range.
Nothing was trimmed to fit. All four are the author's own coursework drafts,
converted from the uploaded `.docx`; the held-out file was never used to build the
profile.

`profile.py` tokenizes differently from `wc -w` (it drops standalone punctuation
and splits on em dashes), so it reports 1,017 / 2,103 words for the first and last
files. The table above uses `wc -w` because that is the measure the 3,000–6,000
target is stated in.

## Profile

```
python3 scripts/profile.py profile corpus/profile/
```

| Measure | Mean | SD |
|---|---|---|
| sent_len_mean | 12.76 | 2.39 |
| sent_len_sd | 9.05 | 0.25 |
| sent_len_cv | 0.725 | 0.131 |
| short_sent_ratio | 0.493 | 0.140 |
| mtld | 89.99 | 3.56 |
| comma_per_1k | 52.2 | 1.31 |
| contraction_per_1k | 0.35 | 0.61 |
| dep_depth_mean | 4.75 | 0.56 |
| words_per_paragraph | 34.29 | 22.53 |

The signature is clear: a very wide sentence-length spread (`cv` 0.73, almost half
of all sentences under 12 words) against a below-average vocabulary range
(`mtld` 90, `ttr` 0.35). Long comma-chained sentences, then a two-word one.

## Held-out check

```
python3 scripts/profile.py heldout --profile corpus/profile --heldout corpus/heldout
```

- Leave-one-out distances among the profile files: 1.43, 3.55, 7.38 (mean 4.12, sd 3.02)
- Week 4 distance from the profile centroid: **0.89** — well inside that spread.

## Rewrite experiment

A 246-word generic draft on the same subject (`experiments/rewrite-test/generic.txt`,
"pronunciation instruction represents a significant component...") was edited by
following the skill's procedure and nothing else. The result is
`experiments/rewrite-test/rewritten.txt`.

| | Generic draft | After editing | Author centroid |
|---|---|---|---|
| Distance from centroid | 4.45 | **1.66** | 0 (by construction) |
| sent_len_sd | 4.44 | — | 9.05 |
| short_sent_ratio | 0.000 | — | 0.493 |
| mtld | 126.7 | 64.4 | 90.0 |

Distance moved from 4.45 to 1.66, inside the leave-one-out spread (1.43–7.38).
The untouched held-out document sits at 0.89, so the rewrite is close to it but
not as close as genuine text.

## Failures — every case where it failed

**1. The ±2 sd rule is unusable with three documents.** The profile SDs are tiny
(`sent_len_sd` sd = 0.246), so ordinary edits produce z = ±30. The first two
edit passes oscillated between z = −18 and z = +31 on the same measures. The
skill's threshold rule is what caused this, and it is wrong as written: with a
small corpus the z-score measures how similar the documents are to each other,
not how far the draft is from the author. Use the leave-one-out distance
instead. Fixed in the procedure, left in the code as a reported number.

**2. Function-word distance got worse, not better.** It rose from 4.41 to 6.25
while every other measure improved. Rewriting in shorter sentences changes the
function-word mix (more "the", fewer "of"/"which") in a direction the author
doesn't take. This measure is not currently actionable and is reported as a
failure rather than tuned away.

**3. Vocabulary was overshot in both directions.** Pass two dropped MTLD to 75
(z −4.2), pass three to 64 (z −7.2). Deliberately repeating words is easy to
overdo once started, and the metric punishes it immediately. The rewrite is now
less lexically varied than the author.

**4. No blind reader test was run.** The prompt asks for three readers who know
the writing, shown pairs in randomised order. No readers were available in this
environment, so that evidence does not exist. What exists is the leave-one-out
distance and nothing more. Treat "it reads like you" as untested.

**5. No authorship-acceptance measurement.** The corpus contains one author
only, so `eval` (leave-one-out attribution) cannot run on it — it needs two or
more author directories. Attribution accuracy is therefore unmeasured for this
author. On a synthetic two-author demo it scored 6/6 against 50% chance, which
says the machinery works, not that it works on real prose.

## Accuracy and agreement

**Attribution accuracy — not measured for this author.** `eval` needs two or more
author directories; this corpus has one. On a synthetic two-author demo (6 files,
3 per author) it scored 6/6 correct against a 50% chance level, with per-author
results of 3/3 and 3/3. That run establishes that the machinery works; it says
nothing about real prose. With n = 6 predictions, one error would move the
figure by 17 points, so the sample is far too small to quote as an accuracy.

`eval --reps N` resamples the usable measures with replacement, N times, seeded by
`--seed`, and reports the spread of leave-one-out accuracy:

```
python3 scripts/profile.py eval /tmp/nvdemo --reps 200 --seed 0
bootstrap over 17 usable measures, 200 replicates (seed 0):
  accuracy 100.0% +/- 0.0% sd   range 100.0%-100.0%
  0/200 replicates at or below chance (50.0%)
```

The demo corpus is a throwaway synthetic set under `/tmp/nvdemo`; it is not
committed, so this block cannot be re-run from a clean checkout of the repository.
Every other command on this page runs on the committed corpus.

A flat 100% across every replicate is the demo being trivially separable, not a
precision estimate — measure bootstrap says nothing about a corpus where the two
authors' files sit closer together. On this corpus the flag has never run: there
is only one author, so `eval` exits with "need at least two author directories".

**Reader agreement — not measured.** The designed test: two or three people who
know the author's writing are shown (genuine, rewritten) pairs, one genuine
document against one edited document per item, in randomised order with the two
options unlabelled, and asked which is the author's. Report both raw accuracy
against the 50% chance level and inter-rater agreement as Cohen's kappa with its
95% interval; kappa near 0 means the readers cannot separate the two, kappa near
1 means they can every time.

That test did not run. No independent readers were available in this
environment, and a reader who already knows which text was edited is not a valid
rater, so running it with whoever was on hand would have produced a number
without evidence behind it. **The skill's central claim — that an edited draft
reads like this author — is therefore unverified by human readers.** What is
verified is the machine measure in the table above.

**Reader agreement beyond chance would look like:** at least 8 of 10 items
identified correctly per reader, with kappa above 0.5. Fewer than 6 of 10 is
indistinguishable from guessing.

## Eval set — paragraph-level diagnostic

`evals/voice/cases.jsonl` holds 28 single-paragraph cases: 14 paragraphs of the
author's held-out Week 4 text (`in_voice`) and 14 neutral academic paragraphs
written for this eval (`out_of_voice`). 18 are the dev split, 10 the regression
split. The set stops at 28 because Week 4 is the only author text that can be
used without leaking profile material, and it holds 14 paragraphs of usable
length; more cases would either leak or be invented.

`scripts/eval_skill.py` applies the same measures as `check` to every case with a
fixed rule chosen on the dev split: call a case `in_voice` when at most 3 of the
comparable measures sit beyond |z| > 2.0.

```
python3 scripts/eval_skill.py
cases 28 (split all)  accuracy 14/28 = 50.0%
  in_voice       0/14 = 0.0%
  out_of_voice   14/14 = 100.0%
  tag author_heldout   0/14 = 0.0%
  tag generic_academic 14/14 = 100.0%
  split dev          9/18 = 50.0%
  split regression   5/10 = 50.0%
pairwise ranking (author's text closer than generic): AUC 0.500 over 196 pairs;
    mean distance in_voice 6.565 vs out_of_voice 5.814
latency 43.6 ms/case   (wall clock; varies a few ms between runs)
```

**What this shows:** at paragraph length the profile does not identify the
author. Every paragraph scores as out-of-voice, and the pairwise ranking is 0.500
— chance. Paragraph measures are far noisier than the whole-document measures the
profile was built from: `commas_per_1k` alone swings from z = +35 to z = −22
across the author's own paragraphs. Cost is about 44 ms per case, so the limit is
statistical, not budgetary.

**Consequence for the skill:** `check` is a whole-draft instrument. On a draft of
roughly 800 words or more its measures are meaningful; on one paragraph they are
not, and the SKILL.md checklist says so. The document-level evidence is the
held-out figure of 0.894 against in-sample 1.43 / 3.55 / 7.38, not this eval.

**Gate:** `scripts/eval_skill.py --gate --threshold 0.75` exits 1 on this set, and it is meant to: the
paragraph set measures a claim the tool does not make. The runner runs it as a
diagnostic by default. No document-level case set of 30 or more exists yet, so no
gate is wired into CI; that is the gap, stated rather than papered over.

## What is not claimed

No detector was run, and no detection percentage is reported anywhere. Turnitin,
ZeroGPT and similar tools give unstable scores across versions and dates and do
not measure authorship. Tuning to them would also defeat the point of the check,
which is distance from a measured centroid of the author's own prose.
