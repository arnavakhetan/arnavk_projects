"""Run several rewrite attempts for one sentence and report the best result."""
import argparse
import contextlib
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import classifiers as C
# Reuse the rewriter internals to inspect individual candidates.
from rewrite.generate import candidates, _prob, _verdict, TARGETS
from rewrite.rerank import rerank_candidates
from rewrite.metrics import edit_distance


def one_run(text, target, n_candidates):
    """One sampling round: every candidate, and the one the reranker picks."""
    with contextlib.redirect_stdout(io.StringIO()):      # candidates() prints its own list
        cands = candidates(text, target, n=n_candidates)
    if not cands:
        cands = [text]
    scores = _prob(cands, target)
    best, ranked = rerank_candidates(text, cands, scores)
    by_text = {r["text"]: r for r in ranked}
    return {
        "candidates": [{"text": c, "p": float(s),
                        "similarity": by_text.get(c, {}).get("similarity"),
                        "selected": c == best["text"]}
                       for c, s in zip(cands, scores)],
        "selected": best["text"],
        "p_after": float(best["target_score"]),
        "similarity": float(best.get("similarity", 1.0)),
        "edits": edit_distance(text, best["text"]),
        # Check the classifier verdict rather than probability alone.
        "reached": _verdict(best["text"], target) == target,
    }


def rank_runs(runs):
    """Rank by target reached, target probability and then fewest word edits."""
    return sorted(range(len(runs)),
                  key=lambda i: (not runs[i]["reached"],
                                 -runs[i]["p_after"],
                                 runs[i]["edits"]["word_edits"]))


def main():
    ap = argparse.ArgumentParser(description="Run the rewriter N times and keep the best result.")
    ap.add_argument("target", type=str.lower, choices=TARGETS)
    ap.add_argument("text")
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--candidates", type=int, default=10, help="candidates per run (FLAN-T5 n)")
    a = ap.parse_args()

    if not C.has_text(a.text):
        print("No text to rewrite (it needs some letters).")
        return

    p_before = float(_prob([a.text], a.target)[0])
    print(f'\nOriginal : "{a.text}"')
    print(f"Target   : {a.target}   (P({a.target}) before = {p_before * 100:.1f}%)")
    print(f"Runs     : {a.runs}\n")

    # Individual runs
    runs = []
    for i in range(1, a.runs + 1):
        print(f"{'=' * 72}\nRUN {i} of {a.runs}")
        r = one_run(a.text, a.target, a.candidates)
        runs.append(r)
        print(f"  candidates generated ({len(r['candidates'])}):")
        for j, c in enumerate(r["candidates"], 1):
            mark = " <- selected" if c["selected"] else ""
            sim = f", sim {c['similarity']:.2f}" if c["similarity"] is not None else ""
            print(f"    {j:>2}. [{c['p'] * 100:5.1f}%{sim}] {c['text']}{mark}")
        e = r["edits"]
        print(f"  selected : \"{r['selected']}\"")
        print(f"  result   : {'TARGET REACHED' if r['reached'] else 'not reached'} | "
              f"P({a.target}) {p_before * 100:.1f}% -> {r['p_after'] * 100:.1f}% | "
              f"{e['word_edits']} word edits | similarity {r['similarity']:.2f}\n")

    # Ranked summary
    order = rank_runs(runs)
    best_i = order[0]
    best = runs[best_i]
    hits = sum(r["reached"] for r in runs)

    print("=" * 72)
    print(f"SUMMARY — {hits} of {a.runs} runs reached '{a.target}'\n")
    for rank, i in enumerate(order, 1):
        r = runs[i]
        print(f"  {rank}. run {i + 1}: {'reached' if r['reached'] else 'missed ':<8} "
              f"P {r['p_after'] * 100:5.1f}% | {r['edits']['word_edits']} edits | "
              f"sim {r['similarity']:.2f} | \"{r['selected']}\"")

    e = best["edits"]
    print(f"\nBEST OF {a.runs}  (run {best_i + 1})")
    print(f'  "{a.text}"')
    print(f'  -> "{best["selected"]}"')
    print(f"  {'TARGET REACHED' if best['reached'] else 'target not reached'} | "
          f"P({a.target}) {p_before * 100:.1f}% -> {best['p_after'] * 100:.1f}% | "
          f"{e['word_edits']} word edits ({e['word_change_pct']}% of words) | "
          f"similarity {best['similarity']:.2f}")

    # Report the observed target hit rate across these runs.
    if hits == 0:
        print(f"\n  No run reached the target. The rewriter misses this sentence consistently,")
        print(f"  not by bad luck — a different sentence or target is likely needed.")
    elif hits < a.runs:
        print(f"\n  Note: only {hits}/{a.runs} runs reached the target, so a single run of")
        print(f"  'python src/pipeline.py rewrite {a.target} ...' would miss it about "
              f"{100 * (a.runs - hits) // a.runs}% of the time.")


if __name__ == "__main__":
    main()
