"""Compare TF-IDF and DistilBERT on held-out data and save metrics and report tables."""
import json
import numpy as np
import pandas as pd
import torch
from transformers import AutoTokenizer, AutoModelForSequenceClassification
from sklearn.metrics import (precision_recall_fscore_support, f1_score,
                             balanced_accuracy_score, confusion_matrix)
from common import ROOT, DATA, RESULTS, CLASSES
import classifiers as C

EMO_DIR = ROOT / "models" / "emotion_distilbert"
GEN_DIR = ROOT / "models" / "gender_distilbert"



# Evaluation helpers

def device():
    """Use Apple MPS if available; otherwise use CPU."""
    return torch.device("mps") if torch.backends.mps.is_available() else torch.device("cpu")


@torch.no_grad()
def _logits(model_dir, texts, dev, batch=128, max_len=64):
    """Raw logits for every text, batched. Caller applies sigmoid or softmax."""
    tok = AutoTokenizer.from_pretrained(model_dir)
    model = AutoModelForSequenceClassification.from_pretrained(model_dir).to(dev).eval()
    out = []
    for s in range(0, len(texts), batch):
        b = tok(list(texts[s:s + batch]), return_tensors="pt", padding=True,
                truncation=True, max_length=max_len)
        out.append(model(**{k: v.to(dev) for k, v in b.items()}).logits.cpu())
    return torch.cat(out)


def tune_emotion_thresholds(y, p):
    """Per-class threshold maximising F1 on the set given. Always called with validation."""
    grid = np.arange(0.1, 0.9, 0.02)
    return [float(grid[np.argmax([f1_score(y[:, j], p[:, j] >= t, zero_division=0) for t in grid])])
            for j in range(len(CLASSES))]


def emotion_report(y, p, thr):
    """Per-class precision/recall/F1 plus macro-F1, rounded for direct use in tables."""
    pred = (p >= np.array(thr)).astype(int)
    pr, rc, f1, sup = precision_recall_fscore_support(y, pred, zero_division=0)
    return {"per_class": {c: {"threshold": round(thr[i], 2), "precision": round(float(pr[i]), 4),
                              "recall": round(float(rc[i]), 4), "f1": round(float(f1[i]), 4),
                              "support": int(sup[i])} for i, c in enumerate(CLASSES)},
            "macro_f1": round(float(f1.mean()), 4)}


def top1_confusion(y, p):
    """Confusion over rows with exactly one true label: true class vs highest-scoring class."""
    single = y.sum(axis=1) == 1
    t = y[single].argmax(axis=1)
    q = p[single].argmax(axis=1)
    return confusion_matrix(t, q, labels=range(len(CLASSES))).tolist(), int(single.sum())


def calibration(conf, correct, bins=10):
    """Reliability bins + expected calibration error, over flattened (confidence, correct) pairs."""
    # Weight each calibration bin by its share of predictions; include confidence zero.
    edges = np.linspace(0, 1, bins + 1)
    rows, ece = [], 0.0
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (conf > lo) & (conf <= hi) if lo > 0 else (conf >= lo) & (conf <= hi)
        if m.sum() == 0:
            continue
        acc, mean_conf = float(correct[m].mean()), float(conf[m].mean())
        rows.append({"bin": f"{lo:.1f}-{hi:.1f}", "n": int(m.sum()),
                     "mean_confidence": round(mean_conf, 4), "accuracy": round(acc, 4)})
        ece += (m.sum() / len(conf)) * abs(acc - mean_conf)
    return {"expected_calibration_error": round(float(ece), 4), "bins": rows}


def band_sweep(y, pf, thr):
    """Coverage and accuracy as the abstention band widens. See train_gender.py."""
    out = {}
    for band in (0.0, 0.05, 0.10, 0.15, 0.20):
        sure = np.abs(pf - thr) > band
        acc = (float(balanced_accuracy_score(y[sure], (pf[sure] >= thr).astype(int)))
               if sure.sum() and len(set(y[sure])) > 1 else None)
        out[f"band_{band:.2f}"] = {"share_determined": round(float(sure.mean()), 4),
                                   "balanced_acc_on_determined": None if acc is None else round(acc, 4)}
    return out



def main():
    dev = device()
    print(f"device: {dev}")
    res = {}

    # Emotion evaluation: tune on validation, score on test.
    va = pd.read_csv(DATA / "emotion_val.csv")
    te = pd.read_csv(DATA / "emotion_test.csv")
    yva, yte = va[CLASSES].values, te[CLASSES].values
    real = (te.is_synthetic == 0).values if "is_synthetic" in te else np.ones(len(te), bool)

    m = C.models()                                   # cached TF-IDF baselines
    base_va = m["emo_clf"].predict_proba(m["emo_vec"].transform(va.text))
    base_te = m["emo_clf"].predict_proba(m["emo_vec"].transform(te.text))

    print("scoring emotion: DistilBERT...")
    bert_va = torch.sigmoid(_logits(EMO_DIR, va.text.tolist(), dev)).numpy()
    bert_te = torch.sigmoid(_logits(EMO_DIR, te.text.tolist(), dev)).numpy()

    res["emotion"] = {}
    for name, pva, pte in [("baseline_tfidf", base_va, base_te), ("transformer_distilbert", bert_va, bert_te)]:
        thr = tune_emotion_thresholds(yva, pva)
        cm, n_single = top1_confusion(yte, pte)
        norm = pte / pte.sum(axis=1, keepdims=True).clip(min=1e-9)
        single = yte.sum(axis=1) == 1
        conf = norm[single].max(axis=1)
        correct = (norm[single].argmax(axis=1) == yte[single].argmax(axis=1)).astype(float)
        res["emotion"][name] = {
            "all_rows": emotion_report(yte, pte, thr),
            "real_rows_only": emotion_report(yte[real], pte[real], thr) | {"rows": int(real.sum())},
            "top1_confusion": {"labels": CLASSES, "rows_used": n_single, "matrix": cm},
            "calibration": calibration(conf, correct),
        }

    # Gender evaluation
    gva = pd.read_csv(DATA / "gender_val.csv")
    gte = pd.read_csv(DATA / "gender_test.csv")
    base_gva = m["gen_clf"].predict_proba(m["gen_vec"].transform(gva.body))[:, 1]
    base_gte = m["gen_clf"].predict_proba(m["gen_vec"].transform(gte.body))[:, 1]

    print("scoring gender: DistilBERT...")
    bert_gva = torch.softmax(_logits(GEN_DIR, gva.body.tolist(), dev), dim=-1)[:, 1].numpy()
    bert_gte = torch.softmax(_logits(GEN_DIR, gte.body.tolist(), dev), dim=-1)[:, 1].numpy()

    res["gender"] = {}
    for name, pva, pte in [("baseline_tfidf", base_gva, base_gte), ("transformer_distilbert", bert_gva, bert_gte)]:
        grid = np.arange(0.20, 0.80, 0.01)
        thr = float(grid[int(np.argmax([balanced_accuracy_score(gva.gender, (pva >= t).astype(int))
                                        for t in grid]))])
        pred = (pte >= thr).astype(int)
        conf = np.maximum(pte, 1 - pte)
        res["gender"][name] = {
            "threshold": round(thr, 3),
            "balanced_accuracy": round(float(balanced_accuracy_score(gte.gender, pred)), 4),
            "macro_f1": round(float(f1_score(gte.gender, pred, average="macro")), 4),
            "confusion_matrix [[M->M, M->F],[F->M, F->F]]": confusion_matrix(gte.gender, pred).tolist(),
            "band_sweep": band_sweep(gte.gender.values, pte, thr),
            "calibration": calibration(conf, (pred == gte.gender.values).astype(float)),
        }

    RESULTS.mkdir(exist_ok=True)
    json.dump(res, open(RESULTS / "evaluate_classifiers.json", "w"), indent=2)
    write_markdown(res)
    print(f"\nSaved: {RESULTS / 'evaluate_classifiers.json'}")
    print(f"Saved: {RESULTS / 'classifier_tables.md'}")


# Markdown results

def write_markdown(res):
    L = ["# Classifier results", "", "Thresholds tuned on validation, applied unchanged to test.",
         "Generated by `python src/evaluate_classifiers.py`.", "", "## Emotion", "",
         "### Per-class F1 (test, all rows)", "",
         "| class | baseline P | baseline R | baseline F1 | DistilBERT P | DistilBERT R | DistilBERT F1 | support |",
         "|---|---|---|---|---|---|---|---|"]
    b, t = res["emotion"]["baseline_tfidf"], res["emotion"]["transformer_distilbert"]
    for c in CLASSES:
        bb, tt = b["all_rows"]["per_class"][c], t["all_rows"]["per_class"][c]
        L.append(f"| {c} | {bb['precision']:.3f} | {bb['recall']:.3f} | {bb['f1']:.3f} "
                 f"| {tt['precision']:.3f} | {tt['recall']:.3f} | **{tt['f1']:.3f}** | {tt['support']} |")
    L += ["", "### Ablation: model and synthetic fear rows", "",
          "| | baseline | DistilBERT |", "|---|---|---|",
          f"| macro-F1, all rows | {b['all_rows']['macro_f1']:.3f} | **{t['all_rows']['macro_f1']:.3f}** |",
          f"| macro-F1, real rows only | {b['real_rows_only']['macro_f1']:.3f} | **{t['real_rows_only']['macro_f1']:.3f}** |",
          f"| fear F1, all rows | {b['all_rows']['per_class']['fear']['f1']:.3f} | {t['all_rows']['per_class']['fear']['f1']:.3f} |",
          f"| fear F1, real rows only | {b['real_rows_only']['per_class']['fear']['f1']:.3f} | {t['real_rows_only']['per_class']['fear']['f1']:.3f} |",
          "", "The gap between the two fear rows is the synthetic-data effect: the templated rows are easy.", ""]
    # Rows are true classes; columns are predicted classes.
    cm = t["top1_confusion"]
    L += [f"### Top-1 confusion, DistilBERT ({cm['rows_used']} single-label test rows)", "",
          "| true \\ predicted | " + " | ".join(CLASSES) + " |", "|---" * (len(CLASSES) + 1) + "|"]
    for c, row in zip(CLASSES, cm["matrix"]):
        L.append(f"| **{c}** | " + " | ".join(str(v) for v in row) + " |")
    L += ["", "## Gender", "", "| | baseline | DistilBERT |", "|---|---|---|"]
    gb, gt = res["gender"]["baseline_tfidf"], res["gender"]["transformer_distilbert"]
    L += [f"| balanced accuracy | {gb['balanced_accuracy']:.3f} | **{gt['balanced_accuracy']:.3f}** |",
          f"| macro-F1 | {gb['macro_f1']:.3f} | **{gt['macro_f1']:.3f}** |",
          f"| threshold (tuned on val) | {gb['threshold']:.2f} | {gt['threshold']:.2f} |", "",
          "### Abstention: accuracy bought by refusing to answer", "",
          "| band | baseline answers | baseline acc | DistilBERT answers | DistilBERT acc |", "|---|---|---|---|---|"]
    for k in gt["band_sweep"]:
        x, y = gb["band_sweep"].get(k), gt["band_sweep"][k]
        f = lambda v: "n/a" if v is None else f"{v:.3f}"
        if x:
            L.append(f"| {k.replace('band_', '')} | {x['share_determined']*100:.1f}% | {f(x['balanced_acc_on_determined'])} "
                     f"| {y['share_determined']*100:.1f}% | {f(y['balanced_acc_on_determined'])} |")
    L += ["", "## Calibration (no temperature scaling applied)", "",
          "| model | expected calibration error |", "|---|---|",
          f"| emotion baseline | {b['calibration']['expected_calibration_error']:.4f} |",
          f"| emotion DistilBERT | {t['calibration']['expected_calibration_error']:.4f} |",
          f"| gender baseline | {gb['calibration']['expected_calibration_error']:.4f} |",
          f"| gender DistilBERT | {gt['calibration']['expected_calibration_error']:.4f} |",
          "", "Lower is better: it is the average gap between confidence and accuracy.", ""]
    (RESULTS / "classifier_tables.md").write_text("\n".join(L), encoding="utf-8")


if __name__ == "__main__":
    main()
