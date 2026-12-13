"""Fine-tune DistilBERT for gender-style classification (0 = male, 1 = female)."""
import argparse
import json
import time
import numpy as np
import pandas as pd
import torch
from torch import nn
from transformers import AutoModelForSequenceClassification, AutoTokenizer, get_linear_schedule_with_warmup
from sklearn.metrics import balanced_accuracy_score, f1_score, confusion_matrix
from common import ROOT, DATA, RESULTS

LABELS = ["male", "female"]           # index == the gender column (0 / 1)


# Device and batching

def get_device():
    """Select MPS, CUDA or CPU in that order."""
    if torch.backends.mps.is_available():
        return torch.device("mps")
    if torch.cuda.is_available():
        return torch.device("cuda")
    return torch.device("cpu")


def encode(tokenizer, texts, max_len):
    return tokenizer(list(texts), truncation=True, max_length=max_len)["input_ids"]


def batches(ids, labels, pad_id, batch_size, shuffle, rng=None):
    """Yield (input_ids, attention_mask, labels) padded to the longest text in the batch."""
    order = rng.permutation(len(ids)) if shuffle else np.arange(len(ids))
    for s in range(0, len(ids), batch_size):
        idx = order[s:s + batch_size]
        longest = max(len(ids[i]) for i in idx)
        x = torch.full((len(idx), longest), pad_id, dtype=torch.long)
        mask = torch.zeros((len(idx), longest), dtype=torch.long)
        for r, i in enumerate(idx):
            x[r, :len(ids[i])] = torch.tensor(ids[i])
            mask[r, :len(ids[i])] = 1
        yield x, mask, torch.tensor(labels[idx], dtype=torch.long)


# Inference and evaluation

@torch.no_grad()
def predict_pfemale(model, ids, pad_id, device, batch_size=128):
    """P(female) for every row."""
    model.eval()
    out = []
    for x, mask, _ in batches(ids, np.zeros(len(ids), dtype=int), pad_id, batch_size, shuffle=False):
        logits = model(input_ids=x.to(device), attention_mask=mask.to(device)).logits
        out.append(torch.softmax(logits, dim=-1)[:, 1].cpu().numpy())
    return np.concatenate(out)


def tune_threshold(y_true, pf):
    """Threshold on P(female) that maximises balanced accuracy on this (validation) set."""
    # Tune the threshold on validation only.
    grid = np.arange(0.20, 0.80, 0.01)
    scores = [balanced_accuracy_score(y_true, (pf >= t).astype(int)) for t in grid]
    return float(grid[int(np.argmax(scores))])


def band_sweep(y_true, pf, thr):
    """Measure coverage and balanced accuracy at different abstention widths."""
    # Skip balanced accuracy if the retained subset does not contain both classes.
    out = {}
    for band in (0.0, 0.05, 0.10, 0.15, 0.20):
        sure = np.abs(pf - thr) > band
        out[f"band_{band:.2f}"] = {
            "share_determined": float(sure.mean()),
            "balanced_acc_on_determined": (
                float(balanced_accuracy_score(y_true[sure], (pf[sure] >= thr).astype(int)))
                if sure.sum() > 0 and len(set(y_true[sure])) > 1 else None),
        }
    return out


def score(y_true, pf, thr):
    """Balanced accuracy, macro-F1 and the raw confusion matrix at a given threshold."""
    pred = (pf >= thr).astype(int)
    return {
        "threshold": thr,
        "balanced_accuracy": float(balanced_accuracy_score(y_true, pred)),
        "macro_f1": float(f1_score(y_true, pred, average="macro")),
        "confusion_matrix [[M->M, M->F],[F->M, F->F]]": confusion_matrix(y_true, pred).tolist(),
    }


# Training

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="distilbert-base-uncased", help="Hugging Face name or a local folder")
    ap.add_argument("--epochs", type=int, default=2, help="2 is usually enough; raise if val is still improving")
    ap.add_argument("--batch-size", type=int, default=32)
    ap.add_argument("--lr", type=float, default=3e-5)
    ap.add_argument("--max-len", type=int, default=64)
    ap.add_argument("--class-weight-power", type=float, default=1.0, help="0 = no class weights, 1 = full")
    ap.add_argument("--limit", type=int, default=0, help="use only this many train rows (quick test)")
    ap.add_argument("--out-dir", default="models/gender_distilbert", help="where to save the best checkpoint")
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()

    out_dir = (ROOT / a.out_dir).resolve()
    torch.manual_seed(a.seed)
    rng = np.random.default_rng(a.seed)
    device = get_device()
    print(f"device: {device} | model: {a.model} | out-dir: {out_dir}")

    tr, va, te = (pd.read_csv(DATA / f"gender_{n}.csv") for n in ["train", "val", "test"])
    if a.limit:
        tr = tr.sample(n=min(a.limit, len(tr)), random_state=a.seed)
        va = va.sample(n=min(max(a.limit // 4, 200), len(va)), random_state=a.seed)
        te = te.sample(n=min(max(a.limit // 4, 200), len(te)), random_state=a.seed)
    print(f"rows: train {len(tr)}, val {len(va)}, test {len(te)}")
    ytr, yva, yte = tr.gender.values, va.gender.values, te.gender.values

    tok = AutoTokenizer.from_pretrained(a.model)
    model = AutoModelForSequenceClassification.from_pretrained(
        a.model, num_labels=2, ignore_mismatched_sizes=True).to(device)
    pad_id = tok.pad_token_id
    ids_tr, ids_va, ids_te = (encode(tok, d.body, a.max_len) for d in (tr, va, te))

    counts = np.bincount(ytr, minlength=2).clip(min=1)
    weights = torch.tensor((counts.sum() / (2 * counts)) ** a.class_weight_power,
                           dtype=torch.float, device=device)
    print("class weights:", {c: round(float(w), 3) for c, w in zip(LABELS, weights)})
    loss_fn = nn.CrossEntropyLoss(weight=weights)

    steps = a.epochs * ((len(ids_tr) + a.batch_size - 1) // a.batch_size)
    opt = torch.optim.AdamW(model.parameters(), lr=a.lr, weight_decay=0.01)
    sched = get_linear_schedule_with_warmup(opt, int(0.1 * steps), steps)

    history, best_acc, best_epoch, best_thr = [], -1.0, 0, 0.5
    for epoch in range(1, a.epochs + 1):
        model.train()
        t0, total, n = time.time(), 0.0, 0
        for step, (x, mask, y) in enumerate(batches(ids_tr, ytr, pad_id, a.batch_size, True, rng), 1):
            loss = loss_fn(model(input_ids=x.to(device), attention_mask=mask.to(device)).logits, y.to(device))
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step(); sched.step(); opt.zero_grad()
            total += loss.item(); n += 1
            if step % 200 == 0:
                print(f"  epoch {epoch} step {step}  loss {total / n:.4f}  ({time.time() - t0:.0f}s)")
        pf_va = predict_pfemale(model, ids_va, pad_id, device)
        thr = tune_threshold(yva, pf_va)
        val = score(yva, pf_va, thr)
        history.append({"epoch": epoch, "train_loss": total / max(n, 1), "threshold": thr,
                        "val_balanced_accuracy": val["balanced_accuracy"],
                        "val_macro_f1": val["macro_f1"], "seconds": round(time.time() - t0)})
        print(f"epoch {epoch}: train loss {total / max(n, 1):.4f} | val balanced acc "
              f"{val['balanced_accuracy']:.3f} | macro-F1 {val['macro_f1']:.3f} | thr {thr:.2f} "
              f"| {time.time() - t0:.0f}s")
        if val["balanced_accuracy"] > best_acc:
            best_acc, best_epoch, best_thr = val["balanced_accuracy"], epoch, thr
            out_dir.mkdir(parents=True, exist_ok=True)
            model.save_pretrained(out_dir); tok.save_pretrained(out_dir)
            json.dump({"labels": LABELS, "threshold": thr, "max_len": a.max_len},
                      open(out_dir / "threshold.json", "w"))
            print(f"  saved best checkpoint (epoch {epoch}) to {out_dir}")

    model = AutoModelForSequenceClassification.from_pretrained(out_dir).to(device)
    pf_va = predict_pfemale(model, ids_va, pad_id, device)
    # Evaluate the best checkpoint and report both abstention sweeps.
    pf_te = predict_pfemale(model, ids_te, pad_id, device)
    res = {"model": a.model, "best_epoch": best_epoch, "args": vars(a), "history": history,
           "test": score(yte, pf_te, best_thr),
           "val_band_sweep": band_sweep(yva, pf_va, best_thr),
           "test_band_sweep": band_sweep(yte, pf_te, best_thr)}
    RESULTS.mkdir(exist_ok=True)
    json.dump(res, open(RESULTS / "transformer_gender.json", "w"), indent=2)

    t = res["test"]
    print(f"\nTEST  balanced accuracy {t['balanced_accuracy']:.3f} | macro-F1 {t['macro_f1']:.3f} "
          f"| threshold {best_thr:.2f}")
    print("  confusion [[M->M, M->F],[F->M, F->F]]:", t["confusion_matrix [[M->M, M->F],[F->M, F->F]]"])
    print("  test band sweep (refuse when |P(female) - threshold| <= band):")
    for k, v in res["test_band_sweep"].items():
        acc = "n/a" if v["balanced_acc_on_determined"] is None else f"{v['balanced_acc_on_determined']:.3f}"
        print(f"    {k}: answers {v['share_determined'] * 100:5.1f}% of rows, balanced acc {acc}")
    try:
        base = json.load(open(RESULTS / "baseline_gender.json"))
        print(f"\nbaseline TF-IDF balanced accuracy: {base['balanced_accuracy']:.3f}")
    except FileNotFoundError:
        pass


if __name__ == "__main__":
    main()
