# Demo sentences for the rewriter

> **Historical record.** Measured 2026-11-28 using an earlier version of the
> FLAN-T5 candidate generation and reranking pipeline, before the similarity floor was lowered
> to 0.60. The figures below describe that earlier pipeline and are not the final success rates.
> For the final results, see Sections 7 and 8 of `Sentimentally_Unstable.ipynb`.

Measured 2026-11-28 against the code on `main` (FLAN-T5-base + reranker, no word swaps).
Every pair below was run **twice**; only pairs that reached the target **both times** are listed as
reliable. This matters: `generate.py` samples with `do_sample=True` and no fixed seed, so the same
command can succeed once and fail the next time. Do not demo anything from the "flaky" list live.

---

## Headline: no sentence reaches all five emotions

12 carrier sentences x 5 emotions, twice each. Reliable non-neutral hits: **3 out of 48**.

`neutral` "succeeded" on all 12, but that is an artefact — every sentence in the pool was already
neutral, so asking for neutral is a no-op that passes the check. Ignore it.


> ### WARNING added after testing (2026-11-28)
> Two successful runs is **not** reliability. `rewrite anger "My boss wants to see me."` was
> observed failing on a third run. Treat everything in this file as "has been seen to work",
> not "will work". Run any demo line several times before recording.
>
> **Why it fails is not random.** On the failing run FLAN-T5 produced three good angry candidates
> and the reranker threw all of them away:
>
> | P(anger) | similarity | similarity >= 0.70? | candidate |
> |---|---|---|---|
> | 85.1% | 0.505 | **REJECTED** | "I'm annoyed when my boss is busy with me." |
> | 78.9% | 0.530 | **REJECTED** | "My boss has some anger toward me." |
> | 67.4% | 0.666 | **REJECTED** | "I am angered because my boss doesn't want to see me." |
> | 0.9% | 0.853 | passed | "My boss wants me to see him." |
> | 1.0% | 0.831 | passed | "My boss is asking me to see him." |
>
> `similarity_floor = 0.70` in `rerank.py` rejected every candidate that reached the target,
> leaving two bland paraphrases. The highest combined score of the whole set (0.681, the annoyed
> one) was filtered out *before* ranking.
>
> On short sentences MiniLM similarity drops fast with any real rephrasing, so 0.70 is too strict
> here — a five-word sentence cannot gain an emotion and stay above it. This is almost certainly
> suppressing the measured success rates too. Tuning the similarity threshold was an open item
> at the time, and this is the evidence that led us to lower the hard similarity floor to
> **0.60**. In the earlier evaluation, this improved target success from 23.5% to 30.0%.
> With the final FLAN-T5 candidate generation and reranking setup, using a fixed seed,
> the final evaluation reached **32.0% target success on 200 held-out examples**.
> See Section 7 of the notebook.

## Use these three (reached target 2/2) — BUT SEE THE WARNING BELOW

| target | say this | you get |
|---|---|---|
| **fear** | `rewrite fear "I got a call from work."` | "I got a **phone** call from work." (1 edit, sim 0.96) |
| **anger** | `rewrite anger "My boss wants to see me."` | "My boss **is angry at** me." (3 edits, sim 0.54) |
| **sadness** | `rewrite sadness "I saw what they wrote."` | "I **was sad to** see what they wrote." (4 edits, sim 0.73) |

The fear one is the best single demo: one word changed, similarity 0.96, and it reads naturally.

Note the anger and sadness rewrites drop to ~0.54-0.73 similarity — they reach the target by
restating the sentence rather than editing it. That is the controllability/fidelity trade-off,
and it is worth saying out loud rather than hiding.

## Flaky — worked 1 of 2 runs, do not rely on these

| target | sentence | one observed output |
|---|---|---|
| sadness | "I read his message." | "He was upset when I read his message." |
| anger | "I read his message." | "I got angry and I just read his message." |
| fear | "I read his message." | "I was afraid to read his message." |
| joy | "He opened the letter." | "The letter opened happily." |
| fear | "He opened the letter." | "The letter was opened by the person who was afraid." |
| joy | "I thought about tomorrow." | "I felt excited about tomorrow." |

"I read his message." is the most versatile sentence in the pool — it can reach sadness, anger and
fear — but only about half the time. If you want to show range and can tolerate a retake, use it.

## No sentence reliably reaches joy

Not one of the 12 reached `joy` on both runs. If joy must appear in the demo, show it as an
**analysis** example ("I love this!" -> joy 99%) rather than a rewrite.

---

## Gender rewriting: it does not work

**0 out of 20.** Ten sentences, each asked for the opposite of what the classifier says it reads
as, twice each. Nothing reached the target.

| sentence | reads as | asked for | reached |
|---|---|---|---|
| I went to the game last night with my buddies. | male | female | 0/2 |
| Just got back from the gym, feeling wrecked. | male | female | 0/2 |
| Dude that car is absolutely insane. | male | female | 0/2 |
| We were watching the match and screaming at the TV. | male | female | 0/2 |
| Bro I can't believe they traded him. | male | female | 0/2 |
| My husband and I are going out for dinner. | female | male | 0/2 |
| I love this nail polish so much. | female | male | 0/2 |
| I'm so tired, took some pills and went to bed. | female | male | 0/2 |
| She sent me the cutest picture of her dog. | female | male | 0/2 |
| I need to get my hair done before the wedding. | female | male | 0/2 |

**Do not demo gender rewriting.** A spot check earlier looked like it worked — `rewrite male "I went
to the game last night with my buddies."` reports "Target 'male' reached: yes" — but the sentence
was already male. Asking for the gender a sentence already has passes trivially without changing
anything. Every apparent success is that artefact.

This matters because both decks promise it:
- Update 1 p2 and Update 2 p2: "Rewrite the same sentence toward a requested emotion **or gendered
  writing style**."
- Update 2 p10: "Attempt to rewrite input comments as different emotions **and opposite gender**."

Options, in order of honesty:
1. Say it in the limitations slide: the feature exists in the CLI, gender flips were measured at
   0/20, and we report that rather than quietly dropping it.
2. Run a proper gender evaluation (`evaluate_rewrites.py` only ever picks emotion targets, so there
   are no gender numbers in `results/` at all) and report the real figure.
3. Demo gender **classification** only, which works well: 0.685 balanced accuracy, 0.731 when
   allowed to abstain on 25% of comments.

Option 1 plus 3 is achievable before the video. Option 2 needs about 20 minutes of code and a run.

---

## Reproducing any line here

```bash
source venv/bin/activate     # or however your environment is activated
python src/pipeline.py rewrite fear "I got a call from work."
```

Use interactive mode (`python src/pipeline.py`) when trying several, so the models load once.
Because sampling is unseeded, run each demo line a few times before recording.
