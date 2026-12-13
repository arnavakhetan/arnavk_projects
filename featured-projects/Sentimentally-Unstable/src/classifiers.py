"""Classifier inference, sentence aggregation and abstention, with TF-IDF fallback."""
import torch
from transformers import AutoTokenizer, AutoModelForSequenceClassification
import json
import pickle
import re
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.multiclass import OneVsRestClassifier
from common import ROOT, DATA, CLASSES

MODEL_FILE = ROOT / "models" / "baseline.pkl"
CLOSE_RATIO = 0.60          # top / (top + runner-up) below this -> "cannot be determined" (60/40 rule)

# Cache models and tokenizers on first use.
_models = None
_emotion_tokenizer = None
_emotion_model = None
_gender_tokenizer = None
_gender_model = None

GENDER_MODEL_DIR = ROOT / "models" / "gender_distilbert"
# Abstain within this distance of the tuned gender threshold.
GENDER_BAND = 0.10


# TF-IDF fallback and cache

def _fingerprint():
    """Return training file sizes and modification times for cache invalidation."""
    return [(p.stat().st_size, int(p.stat().st_mtime)) for p in (DATA / "emotion_train.csv", DATA / "gender_train.csv")]


def has_text(text):
    """False for empty / punctuation-only / number-only input."""
    return bool(re.search(r"[A-Za-z]", str(text)))


def _train():
    """Fit both TF-IDF fallback classifiers."""
    emo = pd.read_csv(DATA / "emotion_train.csv")
    gen = pd.read_csv(DATA / "gender_train.csv")
    ev = TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True)
    ec = OneVsRestClassifier(LogisticRegression(max_iter=1000, class_weight="balanced", C=2.0))
    ec.fit(ev.fit_transform(emo.text), emo[CLASSES].values)
    gv = TfidfVectorizer(ngram_range=(1, 2), min_df=3, sublinear_tf=True)
    gc = LogisticRegression(max_iter=1000, class_weight="balanced").fit(gv.fit_transform(gen.body), gen.gender)
    return {"emo_vec": ev, "emo_clf": ec, "gen_vec": gv, "gen_clf": gc, "fingerprint": _fingerprint()}


def models():
    """The TF-IDF pair: from memory, else from the pickle, else trained and pickled."""
    global _models
    if _models is None:
        if MODEL_FILE.exists():
            _models = pickle.load(open(MODEL_FILE, "rb"))
            if _models.get("fingerprint") != _fingerprint():
                _models = None                              # data changed since it was cached
        if _models is None:
            print("Training baseline models (first run, or the data changed)...")
            _models = _train()
            MODEL_FILE.parent.mkdir(exist_ok=True)
            pickle.dump(_models, open(MODEL_FILE, "wb"))
    return _models


# Sentence splitting and aggregation

def split_sentences(text):
    """Split on sentence-ending punctuation, keeping the punctuation attached."""
    parts = [s.strip() for s in re.split(r"(?<=[.!?])\s+", str(text).strip()) if s.strip()]
    return parts or [str(text)]


def _aggregate(texts, fn, split):
    """Classify each sentence of each text, then average per text, weighted by length."""
    flat, owner, weight = [], [], []
    for i, t in enumerate(texts):
        for s in (split_sentences(t) if split else [str(t)]):
            flat.append(s); owner.append(i); weight.append(max(len(s.split()), 1))
    P = np.asarray(fn(flat), dtype=float)
    owner, weight = np.array(owner), np.array(weight, dtype=float)
    out = np.zeros((len(texts),) + P.shape[1:])
    for i in range(len(texts)):
        m = owner == i
        out[i] = np.average(P[m], axis=0, weights=weight[m])
    return out


# Emotion classification

EMOTION_MODEL_DIR = ROOT / "models" / "emotion_distilbert"
MAX_LEN = 64                # must match what train_emotion.py used


def use_transformer():
    """True when a fine-tuned emotion checkpoint exists; otherwise fall back to TF-IDF."""
    return (EMOTION_MODEL_DIR / "config.json").exists()


def emotion_multilabel(sentences):
    """Return independent per-class emotion scores, without normalization."""
    global _emotion_tokenizer, _emotion_model
    if not use_transformer():                      # no checkpoint -> one-vs-rest TF-IDF scores
        m = models()
        return m["emo_clf"].predict_proba(m["emo_vec"].transform(sentences))
    if _emotion_tokenizer is None:
        print("Loading DistilBERT emotion classifier...")
        _emotion_tokenizer = AutoTokenizer.from_pretrained(EMOTION_MODEL_DIR)
        _emotion_model = AutoModelForSequenceClassification.from_pretrained(EMOTION_MODEL_DIR)
        _emotion_model.eval()
    inputs = _emotion_tokenizer(list(sentences), return_tensors="pt",
                                padding=True, truncation=True, max_length=MAX_LEN)
    with torch.no_grad():
        return torch.sigmoid(_emotion_model(**inputs).logits).cpu().numpy()


def _emotion_raw(sentences):
    """Normalize emotion scores so each row sums to one."""
    if use_transformer():
        p = emotion_multilabel(sentences)
    else:                                               # no checkpoint yet -> TF-IDF baseline
        m = models()
        p = m["emo_clf"].predict_proba(m["emo_vec"].transform(sentences))
    return p / p.sum(axis=1, keepdims=True).clip(min=1e-9)


# Gender classification

def use_gender_transformer():
    """True when a fine-tuned gender checkpoint exists; otherwise fall back to TF-IDF."""
    return (GENDER_MODEL_DIR / "config.json").exists()


def gender_threshold():
    """Decision threshold on P(female), tuned on validation by train_gender.py."""
    if use_gender_transformer():
        try:
            return float(json.load(open(GENDER_MODEL_DIR / "threshold.json"))["threshold"])
        except Exception:
            pass
    return 0.5


def _gender_raw(sentences):
    """P(female) per sentence, from DistilBERT when trained, else the TF-IDF baseline."""
    global _gender_tokenizer, _gender_model
    if not use_gender_transformer():
        m = models()
        return m["gen_clf"].predict_proba(m["gen_vec"].transform(sentences))[:, 1]
    if _gender_tokenizer is None:
        print("Loading DistilBERT gender classifier...")
        _gender_tokenizer = AutoTokenizer.from_pretrained(GENDER_MODEL_DIR)
        _gender_model = AutoModelForSequenceClassification.from_pretrained(GENDER_MODEL_DIR)
        _gender_model.eval()
    inputs = _gender_tokenizer(list(sentences), return_tensors="pt",
                               padding=True, truncation=True, max_length=MAX_LEN)
    with torch.no_grad():
        return torch.softmax(_gender_model(**inputs).logits, dim=-1)[:, 1].cpu().numpy()


# Prediction functions

def predict_emotion(texts, split=True):
    """(n, 5) normalised emotion scores, one row per input text."""
    texts = list(texts)
    if not texts:
        return np.zeros((0, len(CLASSES)))
    return _aggregate(texts, _emotion_raw, split)


def predict_gender(texts, split=True):
    """(n,) array of P(female), one entry per input text."""
    texts = list(texts)
    if not texts:
        return np.zeros(0)
    return _aggregate(texts, _gender_raw, split)


# Decision functions

def decide_emotion(p):
    """Top emotion, or "cannot be determined" when the top two are too close."""
    order = np.argsort(p)[::-1]
    top, second = p[order[0]], p[order[1]]
    if top / (top + second) < CLOSE_RATIO:
        return "cannot be determined"
    return CLASSES[order[0]]


def decide_gender(pf):
    """Return a style label or abstain using the relevant classifier threshold."""
    if not use_gender_transformer():
        if max(pf, 1 - pf) < CLOSE_RATIO:
            return "cannot be determined"
        return "female" if pf >= 0.5 else "male"
    thr = gender_threshold()
    if abs(pf - thr) <= GENDER_BAND:
        return "cannot be determined"
    return "female" if pf >= thr else "male"
