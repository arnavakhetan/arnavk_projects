"""TF-IDF and one-vs-rest logistic regression baseline for emotion classification."""
import json
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.multiclass import OneVsRestClassifier
from sklearn.metrics import f1_score, precision_recall_fscore_support
from common import DATA, RESULTS, CLASSES

# Fit TF-IDF on training data only to avoid leakage.
tr, va, te = (pd.read_csv(DATA / f"emotion_{n}.csv") for n in ["train", "val", "test"])
vec = TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True)
Xtr, Xva, Xte = vec.fit_transform(tr.text), vec.transform(va.text), vec.transform(te.text)
clf = OneVsRestClassifier(LogisticRegression(max_iter=1000, class_weight="balanced", C=2.0)).fit(Xtr, tr[CLASSES].values)

# Tune thresholds on validation and apply them to test.
pva, pte = clf.predict_proba(Xva), clf.predict_proba(Xte)
thr = []
for j, c in enumerate(CLASSES):
    grid = np.arange(0.1, 0.9, 0.02)
    thr.append(float(grid[np.argmax([f1_score(va[c], pva[:, j] >= t) for t in grid])]))
pred = (pte >= np.array(thr)).astype(int)

# Evaluate per-class and macro-F1.
p, r, f, s = precision_recall_fscore_support(te[CLASSES].values, pred, zero_division=0)
res = {c: dict(threshold=thr[i], precision=p[i], recall=r[i], f1=f[i], support=int(s[i])) for i, c in enumerate(CLASSES)}
res["macro_f1"] = float(f.mean())

# Report real-only scores separately from synthetic fear examples.
if "is_synthetic" in te:                                  # same predictions, scored on real rows only
    real = (te.is_synthetic == 0).values
    pr, rr, fr, sr = precision_recall_fscore_support(te[CLASSES].values[real], pred[real], zero_division=0)
    res["real_only"] = {**{c: float(fr[i]) for i, c in enumerate(CLASSES)}, "macro_f1": float(fr.mean()), "rows": int(real.sum())}
print(pd.DataFrame({c: res[c] for c in CLASSES}).T.round(3))
print("macro-F1 (test):", round(res["macro_f1"], 3))
if "real_only" in res:
    ro = res["real_only"]
    print(f"real rows only ({ro['rows']}): " + ", ".join(f"{c} {ro[c]:.2f}" for c in CLASSES) + f" | macro-F1 {ro['macro_f1']:.3f}")
RESULTS.mkdir(exist_ok=True)
json.dump(res, open(RESULTS / "baseline_emotion.json", "w"), indent=2)
