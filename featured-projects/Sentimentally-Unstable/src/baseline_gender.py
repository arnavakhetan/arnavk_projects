"""TF-IDF and logistic regression baseline for gender style (0 = male, 1 = female)."""
import json
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score, f1_score, confusion_matrix
from common import DATA, RESULTS

# Fit on the rebalanced training split; test on the original distribution.
tr, te = (pd.read_csv(DATA / f"gender_{n}.csv") for n in ["train", "test"])
vec = TfidfVectorizer(ngram_range=(1, 2), min_df=3, sublinear_tf=True)
Xtr, Xte = vec.fit_transform(tr.body), vec.transform(te.body)
clf = LogisticRegression(max_iter=1000, class_weight="balanced", C=1.0).fit(Xtr, tr.gender)

pte = clf.predict_proba(Xte)[:, 1]                       # P(female)
pred = (pte >= 0.5).astype(int)
res = {"balanced_accuracy": balanced_accuracy_score(te.gender, pred),
       "macro_f1": f1_score(te.gender, pred, average="macro"),
       "confusion_matrix [[M->M, M->F],[F->M, F->F]]": confusion_matrix(te.gender, pred).tolist()}

# Measure coverage and balanced accuracy at different abstention widths.
for band in (0.0, 0.05, 0.10, 0.15):
    sure = np.abs(pte - 0.5) > band
    res[f"band_{band:.2f}"] = {"share_determined": float(sure.mean()),
                               "balanced_acc_on_determined": float(balanced_accuracy_score(te.gender[sure], pred[sure]))}
print(json.dumps(res, indent=2))
RESULTS.mkdir(exist_ok=True)
json.dump(res, open(RESULTS / "baseline_gender.json", "w"), indent=2)
