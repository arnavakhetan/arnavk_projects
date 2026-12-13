"""Shared paths, emotion label groups and data helpers."""
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RESULTS = ROOT / "results"

# Keep class order consistent across labels, model outputs and results.

GROUPS = {
    "joy": ["joy", "amusement", "excitement", "love"],
    "sadness": ["sadness", "disappointment", "grief", "remorse", "embarrassment"],
    "anger": ["anger", "annoyance", "disapproval"],
    "fear": ["fear", "nervousness"],
    "neutral": ["neutral"],
}
CLASSES = list(GROUPS)
TO_CORE = {e: core for core, es in GROUPS.items() for e in es}


def core_classes(emotion_text):
    """'joy,love,sadness' -> {'joy','sadness'}. Labels outside the 5 groups are ignored."""
    return {TO_CORE[e.strip()] for e in str(emotion_text).split(",") if e.strip() in TO_CORE}


def multi_hot(emotion_series):
    """DataFrame of 0/1 columns, one per core class."""
    sets = emotion_series.map(core_classes)
    # Bind the current class in each lambda.
    return pd.DataFrame({c: sets.map(lambda s, c=c: int(c in s)) for c in CLASSES}, index=emotion_series.index)


def synthetic_texts():
    """Set of the generated fear sentences (listed in synthetic_fear.csv at the repo root)."""
    return set(pd.read_csv(ROOT / "synthetic_fear.csv")["text"])
