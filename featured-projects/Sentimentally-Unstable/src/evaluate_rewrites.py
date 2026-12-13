"""Evaluate controlled emotion rewriting on held-out test comments."""

import argparse
import json
import random

import pandas as pd
from transformers import set_seed
from common import CLASSES, DATA, RESULTS
import classifiers as C
from rewrite.generate import rewrite


def choose_target(row, rng, exclude=None):
    """Choose an emotion that is not already a true label for this sentence."""
    current = {c for c in CLASSES if int(row[c]) == 1} | set(exclude or [])
    choices = [c for c in CLASSES if c not in current]

    if not choices:
        return None

    return rng.choice(choices)


# Demo cases with opposing target emotions.
DEMO_TESTS = [
    ("She told me the excellent news.", "sadness"),
    ("She told me the horrible news.", "joy"),
    ("I'm not afraid.", "fear"),
    ("I am happy.", "anger"),
    ("I got horrendous grades on my test.", "joy"),
]


NON_NEUTRAL = [c for c in CLASSES if c != "neutral"]


def expressive_pool(te, min_conf=0.9):
    """Rows that genuinely carry one clear emotion."""
    # Require a single non-neutral label and a confident classifier prediction.
    one = te[CLASSES].sum(axis=1) == 1
    te = te[one & (te["neutral"] == 0)]
    conf = C.emotion_multilabel(te.text.astype(str).tolist())
    keep = conf[:, [CLASSES.index(c) for c in NON_NEUTRAL]].max(axis=1) >= min_conf
    return te[keep]


def sample_tests(n, rng, expressive=False):
    """n (text, target) pairs sampled from the held-out emotion test set."""
    # Use held-out comments between 4 and 40 words.
    te = pd.read_csv(DATA / "emotion_test.csv")
    te = te[te["text"].astype(str).str.split().str.len().between(4, 40)]
    if expressive:
        te = expressive_pool(te)
        print(f"expressive pool: {len(te)} sentences with one clear non-neutral emotion")
    idx = list(te.index)
    rng.shuffle(idx)
    out = []
    for i in idx:
        row = te.loc[i]
        # Exclude neutral targets in expressive mode.
        target = choose_target(row, rng, exclude=["neutral"] if expressive else None)
        if target is None:
            continue
        out.append((str(row["text"]), target))
        if len(out) >= n:
            break
    return out


def evaluate(n=200, seed=42, demo=False, expressive=False):
    # Seed generation and test-case sampling separately.
    set_seed(seed)
    rng = random.Random(seed)
    tests = DEMO_TESTS if demo else sample_tests(n, rng, expressive)
    print(f"evaluating {len(tests)} sentences" + (" (demo set)" if demo else f" sampled from the test set, seed {seed}"))

    # Use separate output files for evaluation variants.
    RESULTS.mkdir(exist_ok=True)
    tag = "_expressive" if expressive else ""
    csv_path = RESULTS / f"rewrite_evaluation{tag}.csv"
    summary_path = RESULTS / f"rewrite_evaluation{tag}_summary.json"

    rows = []

    for i, (text, target) in enumerate(tests):

        if target is None:
            continue

        print(f"\n[{i + 1}/{len(tests)}] target={target}")
        print(f"Original: {text}")

        try:
            result = rewrite(text, target)
            edits = result["edit_distance"]
            before_emotions = C.emotion_multilabel([result["original"]])[0]
            after_emotions = C.emotion_multilabel([result["rewritten"]])[0]

            record = {
                "original": result["original"],
                "target": result["target"],
                "rewritten": result["rewritten"],
                "reached_target": bool(result["reached_target"]),
                "prob_before": float(result["prob_before"]),
                "prob_after": float(result["prob_after"]),
                "prob_change": float(result["prob_after"] - result["prob_before"]),
                "similarity": float(result["similarity"]),
                "word_edits": int(edits["word_edits"]),
                "char_edits": int(edits["char_edits"]),
                "word_change_pct": float(edits["word_change_pct"]),
                "char_change_pct": float(edits["char_change_pct"]),
                "error": "",
            }
            for i, emotion in enumerate(CLASSES):
                record[f"{emotion}_before"] = float(before_emotions[i])
                record[f"{emotion}_after"] = float(after_emotions[i])

            print(f"Rewritten: {record['rewritten']}")
            print("\nEmotion probabilities")
            print(f"{'Emotion':<10} {'Before':>8} {'After':>8}")
            for i, emotion in enumerate(CLASSES):
                print(
                    f"{emotion:<10} "
                    f"{before_emotions[i] * 100:7.1f}% "
                    f"{after_emotions[i] * 100:7.1f}%"
                )

        # Record failed examples and exclude them from the summary.
        except Exception as exc:
            record = {
                "original": text,
                "target": target,
                "rewritten": "",
                "reached_target": False,
                "prob_before": None,
                "prob_after": None,
                "prob_change": None,
                "similarity": None,
                "word_edits": None,
                "char_edits": None,
                "word_change_pct": None,
                "char_change_pct": None,
                "error": str(exc),
            }
            print(f"ERROR: {exc}")

        rows.append(record)

        # Save progress after each example.
        pd.DataFrame(rows).to_csv(csv_path, index=False)

    # Summarize completed rewrites and count errors separately.
    results = pd.DataFrame(rows)
    valid = results[results["error"] == ""].copy()

    if len(valid) == 0:
        summary = {
            "requested_examples": len(tests),
            "completed_examples": 0,
            "errors": len(results),
        }
    else:
        summary = {
            "requested_examples": len(tests),
            "completed_examples": int(len(valid)),
            "errors": int(len(results) - len(valid)),
            "target_success_rate": float(valid["reached_target"].mean()),
            "mean_prob_before": float(valid["prob_before"].mean()),
            "mean_prob_after": float(valid["prob_after"].mean()),
            "mean_prob_change": float(valid["prob_change"].mean()),
            "mean_similarity": float(valid["similarity"].mean()),
            "mean_word_edits": float(valid["word_edits"].mean()),
            "mean_char_edits": float(valid["char_edits"].mean()),
            "mean_word_change_pct": float(valid["word_change_pct"].mean()),
            "mean_char_change_pct": float(valid["char_change_pct"].mean()),
        }

    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print("\n=== Rewrite evaluation summary ===")
    for key, value in summary.items():
        if isinstance(value, float):
            print(f"{key}: {value:.4f}")
        else:
            print(f"{key}: {value}")

    print(f"\nSaved: {csv_path}")
    print(f"Saved: {summary_path}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--n",
        type=int,
        default=200,
        help="number of held-out sentences to evaluate (default: 200)",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="random seed for sentence sampling and target choice",
    )
    parser.add_argument(
        "--expressive",
        action="store_true",
        help="only sentences with one clear non-neutral emotion, and never 'neutral' as a target",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="use the 5 hand-picked adversarial sentences instead of sampling the test set",
    )
    args = parser.parse_args()
    evaluate(n=args.n, seed=args.seed, demo=args.demo, expressive=args.expressive)


if __name__ == "__main__":
    main()
