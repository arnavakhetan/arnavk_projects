"""Generate FLAN-T5 candidates and select a rewrite using classifier scores and similarity."""

from common import CLASSES
import classifiers as C
from rewrite.metrics import edit_distance
from rewrite.rerank import rerank_candidates
import torch
from transformers import AutoTokenizer, AutoModelForSeq2SeqLM


GENDERS = ["male", "female"]
TARGETS = CLASSES + GENDERS
MODEL_NAME = "google/flan-t5-base"

_tokenizer = None
_model = None

def _kind(target):
    """Which classifier a target belongs to: "gender" or "emotion"."""
    return "gender" if target in GENDERS else "emotion"


def _prob(texts, target):
    """P(target) for each text, as a number in 0-1, whichever kind of target it is."""
    if _kind(target) == "emotion":
        return C.predict_emotion(texts)[:, CLASSES.index(target)]
    pf = C.predict_gender(texts)
    return pf if target == "female" else 1 - pf


def _verdict(text, target):
    """The classifier's actual top-line decision for a text, as a label string."""
    if _kind(target) == "emotion":
        return C.decide_emotion(C.predict_emotion([text])[0])
    return C.decide_gender(C.predict_gender([text])[0])


def _load_model():
    """Load FLAN-T5 once, on first use, and cache it in module-level globals."""
    global _tokenizer, _model

    if _model is None:
        print("Loading FLAN-T5...")

        _tokenizer = AutoTokenizer.from_pretrained(
            MODEL_NAME
        )

        _model = AutoModelForSeq2SeqLM.from_pretrained(
            MODEL_NAME
        )

        _model.eval()

    return _tokenizer, _model

def _prompt(text, target):
    """Build the instruction given to FLAN-T5. One wording per kind of target."""
    if _kind(target) == "emotion":
        return (
            f"Rewrite the sentence so the speaker clearly feels {target}. "
            f"Keep the same event and meaning, but make the {target} emotion "
            f"obvious through the wording. Do not just paraphrase the sentence "
            f"and do not repeat it unchanged.\n"
            f"Original: {text}\n"
            f"Rewritten:"
        )

    return (
        f"Rewrite the sentence so its writing style is more strongly "
        f"associated with {target}. Keep the same factual meaning. "
        f"You may use or adjust common gender-associated words and expressions "
        f"when they naturally help match the target style, including pronouns, "
        f"relationship terms, slang, repeated letters, punctuation, capitalization, "
        f"and expressive wording. Preserve existing stylistic cues when useful. "
        f"Do not add new people, relationships, or events, and do not "
        f"change factual details just to influence the style classifier. "
        f"Make only the smallest changes needed to shift the writing style.\n"
        f"Original: {text}\n"
        f"Rewritten:"
    )
def candidates(text, target, n=10):
    """Sample up to n distinct rewrites in a single generation call."""
    tokenizer, model = _load_model()

    prompt = _prompt(
        text,
        target
    )

    inputs = tokenizer(
        prompt,
        return_tensors="pt",
        truncation=True,
        max_length=256
    )

    with torch.no_grad():
        outputs = model.generate(
            **inputs,
            max_new_tokens=80,
            do_sample=True,
            temperature=0.9,
            top_p=0.95,
            repetition_penalty=1.1,
            num_return_sequences=n
        )

    rewrites = []

    for output in outputs:
        rewritten = tokenizer.decode(
            output,
            skip_special_tokens=True
        ).strip()

        if (
            rewritten
            and rewritten.lower() != text.strip().lower()
            and rewritten not in rewrites
        ):
            rewrites.append(rewritten)

    # Print candidates to help diagnose rewrite failures.
    print("\nGenerated candidates:")
    for i, candidate in enumerate(rewrites, 1):
        print(f"{i}. {candidate}")

    return rewrites


def rewrite(text, target, max_edits=None):
    """Rewrite `text` toward `target`, returning the winner and its measurements."""
    target = target.lower()

    assert target in TARGETS, (
        f"target must be one of {TARGETS}"
    )

    p_start = float(
        _prob([text], target)[0]
    )

    cands = candidates(
        text,
        target,
        n=10
    )

    # Return the original if generation produces no usable candidates.
    if not cands:
        cands = [text]

    scores = _prob(
        cands,
        target
    )

    best, ranked = rerank_candidates(
        text,
        cands,
        scores
    )

    out = best["text"]
    p_after = best["target_score"]

    return {
        "original": text,
        "rewritten": out,
        "target": target,
        "reached_target": (
            _verdict(out, target) == target
        ),
        "prob_before": p_start,
        "prob_after": p_after,
        "similarity": best["similarity"],
        "edit_distance": edit_distance(
            text,
            out
        )
    }
