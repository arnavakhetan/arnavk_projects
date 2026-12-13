# Sentimentally Unstable

**Emotion and gender-style classification, and controlled rewriting.**

USF CS 467 — Natural Language Processing, Fall 2026
Omyaasree Balaji · Arnav Khetan

---

Given a sentence, this project predicts its emotion and its gender style, then rewrites it
toward a target emotion while changing as little as possible.

| | Component | Output |
|---|---|---|
| 1 | **Emotion classifier** | probabilities over `joy`, `sadness`, `anger`, `fear`, `neutral` |
| 2 | **Gender-style classifier** | P(female), with a *"cannot be determined"* band |
| 3 | **Controlled rewriter** | rewrites toward a target emotion, minimally |

## How to run

### 1. Set up the environment (once)

```bash
cd Sentimentally-Unstable
python3 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
python src/data_prep.py           # builds data/ from the raw CSVs
```

Run everything below from the repo root with the venv active. Without fine-tuned checkpoints
in `models/` the classifiers fall back to the TF-IDF baselines automatically, so it all still
runs — you just get the baseline numbers rather than the DistilBERT ones.

### 2. Analyse a sentence

```bash
python src/pipeline.py analyze "i hate my boss."
python src/pipeline.py analyze "I am so scared of tomorrow."
python src/pipeline.py analyze "I am going out with my boyfriend."
```

| Input | Emotion | Gender style |
|---|---|---|
| `i hate my boss.` | anger **97.3%** | 54.6% female → *cannot be determined* |
| `I am so scared of tomorrow.` | fear **99.8%** | 89.0% female |
| `I am going out with my boyfriend.` | neutral **91.4%** | 88.5% female |

The first one shows the abstention band working: 54.6% is not confident enough to call, so the
model declines rather than guessing.

### 3. Rewrite toward a target

Targets: `joy`, `sadness`, `anger`, `fear`, `neutral`, `male`, `female`.

```bash
python src/pipeline.py rewrite joy "I got horrible grades on my test."
python src/pipeline.py rewrite sadness "I am incredibly happy today."
python src/pipeline.py rewrite anger "I love my boss."
```

| Target | Rewrite | Target probability | Edits |
|---|---|---|---|
| joy | "I got great grades in my test." | 1.0% → **97.7%** | 2 words |
| sadness | "I am incredibly sad today." | 0.7% → **98.8%** | 1 word |
| anger | "I hate my boss." | 0.9% → **97.3%** | 1 word |

Generation is stochastic and unseeded, so repeated runs give different candidates. These three
are the reliable single-word cases; harder sentences often miss. To run one sentence five times
and keep the best attempt:

```bash
python src/rewrite_best_of.py anger "I love my boss."
```

### Interactive mode

```bash
python src/pipeline.py
```

Type any text for its probabilities, or `rewrite fear: the text` for a rewrite. `quit` exits.

`analyze` takes about 3 seconds; a rewrite takes around 25 while FLAN-T5 loads.

## Start here

**[`Sentimentally_Unstable.ipynb`](Sentimentally_Unstable.ipynb)** — the full write-up: problem,
data, exploration with saved outputs, every measured result, and an honest account of what did
not work. It renders directly on GitHub; nothing needs to be installed to read it.

## Headline results

**Classifiers** (test set, thresholds tuned on validation)

| Task | Metric | Baseline | DistilBERT |
|---|---|---|---|
| Emotion | macro-F1 | 0.730 | **0.781** |
| Emotion | macro-F1, synthetic fear rows excluded | 0.656 | **0.736** |
| Gender style | balanced accuracy | 0.637 | **0.685** |
| Gender style | balanced accuracy, 0.10 abstention band | 0.698 | **0.731** |

**Rewriting** (final seeded evaluation, 200 held-out sentences)

| Metric | Result |
|---|---|
| Target reached | **32.0%** |
| Mean P(target) before | 0.093 |
| Mean P(target) after | 0.320 |
| Mean similarity | 0.866 |
| Mean word edits | 5.02 |

The final rewriter uses FLAN-T5 candidate generation followed by classifier-based reranking with a 0.60 hard similarity floor and a 0.75 target-score weight. Section 8 of the notebook gives the full evaluation and limitations.

Target reached is what the emotion classifier says, not a quality judgement: a rewrite can
cross the threshold and still read badly, or lose the original meaning.
`docs/manual_rewrite_review.md` scores 15 rewrites by hand.

## Layout

| Path | What |
|---|---|
| `Sentimentally_Unstable.ipynb` | the write-up — start here |
| `src/common.py` | paths, the GoEmotions 27 → 5 label map |
| `src/data_prep.py` | builds the modelling splits into `data/` |
| `src/baseline_emotion.py`, `src/baseline_gender.py` | TF-IDF + logistic regression |
| `src/train_emotion.py`, `src/train_gender.py` | DistilBERT fine-tuning |
| `src/classifiers.py` | the inference API both halves share |
| `src/rewrite/` | candidate generation, metrics, reranking |
| `src/pipeline.py` | the CLI |
| `src/rewrite_best_of.py` | 5 runs, every candidate, best overall |
| `src/evaluate_classifiers.py`, `src/evaluate_rewrites.py` | the evaluation scripts |
| `results/` | every number quoted above |
| `docs/manual_rewrite_review.md` | 15 rewrites scored by hand — the project's human evaluation |
| `docs/demo_sentences.md` | measured demo lines, the similarity-floor diagnosis, the 0/20 gender table |
| `*_clean_emotions.csv`, `*_gender.csv*` | the datasets |
| `SentimentallyUnstable.pptx` | the final presentation, 20 slides |
| `NLP - P03 - Final Project Update.pdf` | the assignment spec |
| `Sentimentally Unstable - Project Group Contract .pdf` | the signed group contract |

## Note on the gender component

This classifies **gender style** — statistical regularities in how self-reporting male and female Reddit authors write. It is not a claim to detect anyone's gender. The abstention band exists because a confident wrong answer is worse than none. Gender *rewriting* was not reliable in our manual test (0 of 20 opposite-style attempts reached the target), so it is reported as a limitation rather than presented as a successful feature.