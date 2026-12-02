---
name: natural-voice
description: Edit a draft so it reads like the author's own writing, calibrated against a measured corpus of their prose (corpus/profile/) rather than generic style advice. Use when a draft must match a specific person's voice — statements of purpose, applications, coursework, cover letters, personal essays. Reports which measures it changed and by how much, and never claims a detector score.
---

# Natural voice

Make a draft sound like *this* writer, using measurements taken from their own
text. The target is not "less AI" and not a detection percentage — it is distance
from a measured centroid of the author's prose.

## Inputs

- `corpus/profile/` — 3+ files of the author's own unedited writing, `.txt`.
  3,000 words minimum. More files and more assignments is better: variance
  between one author's own documents is usually larger than people expect, and
  this skill is only as good as that variance allows.
- The draft to edit, as a `.txt`.
- `corpus/heldout/` — one or more documents kept out of the profile, for checking.

## Step 0 — measure the corpus

```
python3 scripts/profile.py profile corpus/profile/
```

Record the aggregate block. That is the target: each measure gets a mean and a
standard deviation, and the spread already tells you how much room there is.

If any measure has `sd = 0` (for example `exclamation_per_1k` when the author
never uses `!`), treat it as a hard rule rather than a distribution.

If `dep_depth_mean` is `null`, spaCy is not installed; either install it
(`pip install spacy && python -m spacy download en_core_web_sm`) or accept that
syntactic depth is unmeasured and say so.

## Step 1 — measure the draft

```
python3 scripts/profile.py check DRAFT.txt --profile corpus/profile --z 2.0
```

Read the deviations from the top. Each line is one measure, the draft's value,
the author's mean ± sd, and the z-score. Only look below z = 2 if nothing is there.

## Procedure — edit in this order

Order matters: structural changes move every other measure.

1. **Paragraph shape.** `words_per_paragraph`, `sentences_per_paragraph`.
   Split or merge paragraphs to land inside the author's range. Do this before
   touching sentences.
2. **Sentence length distribution.** `sent_len_mean`, `sent_len_sd`,
   `sent_len_cv`, `short_sent_ratio`, `sent_len_p90`. A high `sent_len_cv` with a
   high `short_sent_ratio` means the author mixes very short sentences into long
   ones; a low one means even pacing. Do not uniformise.
3. **Punctuation habits.** `comma_per_1k`, `dash_per_1k`, `paren_per_1k`,
   `question_per_1k`, `contraction_per_1k`. If the author's contraction rate is
   near zero, remove contractions; if it is high, add them.
4. **Lexical diversity.** `mtld`, `ttr`. Only act when the gap is large (z > 3).
   Do not swap vocabulary for its own sake; repetition is a style feature.
5. **Syntactic depth.** `dep_depth_mean`, if measured. Deep values come from
   subordinate clauses; shallow ones from chains of simple clauses.

After each pass, re-run `check`. Stop when the deviations you still have would
require inventing content to fix.

Do **not** stop on a z-score threshold. With three profile documents the SD
collapses (`sent_len_sd` sd = 0.25 in this corpus), so a one-word change can
produce z = ±30 and the rule chases noise: the pilot run oscillated between
z = −18 and z = +31 on the same measures. Judge by the **distance from the
centroid** instead, compared against the leave-one-out spread printed by
`heldout`. A rewrite at or inside that spread is as close to the author as the
author's own documents are to each other; nothing tighter is meaningful.

## Step 3 — never do these

- Do not invent facts, examples, names, dates or citations the draft does not
  contain. If a measure can only be fixed by adding content, leave it and report it.
- Do not fix the author's grammar unless they asked. Their error pattern is part
  of the profile; "correcting" it moves the text away from them.
- Do not tune against Turnitin, ZeroGPT or any other detector, and do not report
  a detection percentage as a result. Detector output is unstable across
  versions and dates and is not a measurement of authorship.
- Do not present a rewrite as the author's own work where authorship
  declarations are required.

## Step 4 — verify

```
python3 scripts/profile.py heldout --profile corpus/profile --heldout corpus/heldout
```

The rewrite is only credible if an untouched document from the same author sits
at a similar distance. Compare against the printed leave-one-out spread, never
against zero.

Apply this to whole drafts. At paragraph length the measures do not identify the
author: on 28 single-paragraph cases (14 of the author's own, 14 generic) the
checker scored 50% accuracy with a ranking AUC of 0.500, which is chance
(`python3 scripts/eval_skill.py`, recorded in results.md). Use `check` on drafts
of roughly 800 words or more, and do not read a per-paragraph verdict as evidence.

Then run the blind check: give two or three people who know the author's writing
each pair (genuine, rewritten), in randomised order, without telling them which
is which, and record how often they pick correctly. Chance is 50%. Below ~65% on
a handful of items means the check is underpowered, not that the voice is solved.
Report the count, not an adjective.

## Checklist

Run through this before and after every editing pass. Every item is measured, not
judged by ear.

- [ ] Paragraph length: `words_per_paragraph` within the author's range, not the draft's.
- [ ] Sentence count per paragraph: `sentences_per_paragraph` inside range.
- [ ] Sentence length spread: `sent_len_sd` and `sent_len_cv` in range — not flattened.
- [ ] Short sentences: `short_sent_ratio` matches; the author's stubs survive editing.
- [ ] Long-tail: `sent_len_p90` and `long_sent_ratio` agree; do not chain every clause.
- [ ] Commas: `comma_per_1k` in range — this author's rate is fixed, not optional.
- [ ] Dashes, parentheses, colons: `dash_per_1k`, `paren_per_1k`, `colon_per_1k`.
- [ ] Contractions: `contraction_per_1k`; match the author, do not impose a house style.
- [ ] Questions and exclamations: `question_per_1k`, `exclamation_per_1k` (0 here means never).
- [ ] Vocabulary: `mtld` and `ttr` in range; do not "improve" repetition.
- [ ] Syntax: `dep_depth_mean` in range, if spaCy is installed.
- [ ] Function words: `func_word_distance` reported, even when it worsens.
- [ ] Distance from centroid at or inside the leave-one-out spread.
- [ ] Nothing invented: no new facts, names, dates or citations.

## Worked examples from this corpus

Both "after" passages are verbatim, contiguous spans from the author's own files —
check them with `grep`. The "before" passages are generic machine-style versions of
the same content, written to show the pattern the edit has to remove. Copy the
pattern, never the words.

**Example 1 — the short stub after long sentences.** Word counts and CV say this
author runs five long comma-chained sentences, then a four- or five-word verdict.
A generic draft holds one moderate length throughout.

Before (generic):
> I also used contractions habitually, although the style guide discourages them,
> and I have attempted to avoid them in this submission. I intend to keep checking
> for contractions before I submit any future work.

After (verbatim, `corpus/heldout/week4.txt` lines 70–73):
> I used contractions out of habit. Then in this assignment I tried not to use them.
>
> I will not write any contractions in my future assignments.

**Example 2 — how the author cites.** Long report-then-comment chain, citation
mid-sentence, and a short verdict after it; not one citation per tidy sentence.

Before:
> Muñoz (2019) discusses sensitive periods for phonetic development. There is,
> however, no definitive research proving that puberty ends language learning.

After (verbatim, `corpus/heldout/week4.txt`):
> Muñoz (2019) mentions the idea that there might be different sensitive periods for other language properties, such as phonetics at a different age than syntax. She notes, though, that there is no definitive research that proves that puberty is the end of the learning of language.

## Reporting

Give: the measures changed and their before/after z-scores; the distance moved;
the held-out spread it is compared against; what was left unfixed and why.
Never a single headline number — it hides which measures disagree.
