"""Command-line interface for text analysis and controlled rewriting."""
import argparse
import re
from common import CLASSES
import classifiers as C
from rewrite.generate import rewrite, TARGETS


def show_analysis(text):
    """Print the five emotion scores, the verdict, and the gender-style reading."""
    if not C.has_text(text):
        print("\nNo text to analyze (need at least some letters).\n")
        return
    pe = C.emotion_multilabel([text])[0]
    pf = C.predict_gender([text])[0]
    print("\nEmotion")
    for i in np_argsort_desc(pe):
        print(f"  {CLASSES[i]:<8} {pe[i] * 100:5.1f}%  {'#' * int(pe[i] * 30)}")
    print(f"  -> {C.decide_emotion(pe)}")
    print(f"Gender style\n  male {100 * (1 - pf):.1f}% / female {100 * pf:.1f}%  -> {C.decide_gender(pf)}\n")


def np_argsort_desc(p):
    """Indices of p, largest value first. Plain Python so numpy is not needed here."""
    return sorted(range(len(p)), key=lambda i: -p[i])


def show_rewrite(text, target):
    """Rewrite toward `target` and print the before/after emotion table and edit counts."""
    if not C.has_text(text):
        print("\nNo text to rewrite (need at least some letters).\n")
        return
    r = rewrite(text, target)
    e = r["edit_distance"]
    print(f"\nOriginal : {r['original']}")
    print(f"Rewritten: {r['rewritten']}")
    # Show the best attempt even when the target is missed.
    print(f"Target '{target}' reached: {'yes' if r['reached_target'] else 'no (best attempt shown)'}")
    before_emotions = C.emotion_multilabel([r["original"]])[0]
    after_emotions = C.emotion_multilabel([r["rewritten"]])[0]
    print("\nEmotion probabilities")
    print(f"{'Emotion':<10} {'Before':>8} {'After':>8}")
    for i, emotion in enumerate(CLASSES):
        print(
            f"{emotion:<10} "
            f"{before_emotions[i] * 100:7.1f}% "
            f"{after_emotions[i] * 100:7.1f}%"
        )
    print(f"Edit distance: {e['word_edits']} word edits ({e['word_change_pct']}% of words), "
          f"{e['char_edits']} character edits ({e['char_change_pct']}%)\n")


def interactive():
    """REPL: a bare line is analysed, `rewrite <target> ...` is rewritten."""
    print(f"Type text to analyze, or 'rewrite <target>' where target is one of: {', '.join(TARGETS)}. 'quit' to exit.")
    while True:
        try:
            line = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not line:
            continue
        if line.lower() in ("quit", "exit"):
            break
        # Accept rewrite commands with optional colon or hyphen separators.
        m = re.match(r"^rewrite\s+(\w+)\s*[:\-]?\s*(.*)$", line, re.I)
        if m:
            target, text = m.group(1).lower(), m.group(2)
            if target not in TARGETS:
                print(f"Unknown target '{target}'. Choose from: {', '.join(TARGETS)}")
                continue
            show_rewrite(text or input("Text to rewrite: ").strip(), target)
        else:
            show_analysis(line)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("analyze").add_argument("text")
    rw = sub.add_parser("rewrite"); rw.add_argument("target", type=str.lower, choices=TARGETS); rw.add_argument("text")
    a = ap.parse_args()
    if a.cmd == "analyze":
        show_analysis(a.text)
    elif a.cmd == "rewrite":
        show_rewrite(a.text, a.target)
    else:
        interactive()
