"""Fine-tune DistilBERT for five independent emotion labels."""
import argparse
import json
import time
import numpy as np
import pandas as pd
import torch
from torch import nn
from transformers import AutoModelForSequenceClassification, AutoTokenizer, get_linear_schedule_with_warmup
from sklearn.metrics import f1_score, precision_recall_fscore_support
from common import ROOT, DATA, RESULTS, CLASSES

OUT_DIR = ROOT / "models" / "emotion_distilbert"


# Device and batching

def get_device():
    """Select MPS, CUDA or CPU in that order."""
    if torch.backends.mps.is_available():
        return torch.device("mps")
    if torch.cuda.is_available():
        return torch.device("cuda")
    return torch.device("cpu")


def encode(tokenizer, texts, max_len):
    """Token ids only, unpadded. Padding happens per batch, in batches() below."""
    return tokenizer(list(texts), truncation=True, max_length=max_len)["input_ids"]


def batches(ids, labels, pad_id, batch_size, shuffle, rng=None):
    """Yield (input_ids, attention_mask, labels) tensors, padded to the longest text in the batch."""
    # Pad to the longest sequence in each batch; BCE expects float labels.
    order = rng.permutation(len(ids)) if shuffle else np.arange(len(ids))
    for s in range(0, len(ids), batch_size):
        idx = order[s:s + batch_size]
        longest = max(len(ids[i]) for i in idx)
        x = torch.full((len(idx), longest), pad_id, dtype=torch.long)
        mask = torch.zeros((len(idx), longest), dtype=torch.long)
        for r, i in enumerate(idx):
            x[r, :len(ids[i])] = torch.tensor(ids[i])
            mask[r, :len(ids[i])] = 1
        yield x, mask, torch.tensor(labels[idx], dtype=torch.float)


# Inference and evaluation

@torch.no_grad()
def predict_probs(model, ids, pad_id, device, batch_size=128):
    """Sigmoid probabilities for every row, in eval mode and without gradients."""
    model.eval()
    out = []
    for x, mask, _ in batches(ids, np.zeros((len(ids), len(CLASSES))), pad_id, batch_size, shuffle=False):
        logits = model(input_ids=x.to(device), attention_mask=mask.to(device)).logits
        out.append(torch.sigmoid(logits).cpu().numpy())
    return np.vstack(out)


def tune_thresholds(y_true, probs):
    """Per-class threshold that maximises F1 on this (validation) set."""
    grid = np.arange(0.1, 0.9, 0.02)
    return [float(grid[np.argmax([f1_score(y_true[:, j], probs[:, j] >= t, zero_division=0) for t in grid])])
            for j in range(len(CLASSES))]


def score(y_true, probs, thresholds):
    """Per-class precision/recall/F1 plus macro-F1, at the given thresholds."""
    pred = (probs >= np.array(thresholds)).astype(int)
    p, r, f, s = precision_recall_fscore_support(y_true, pred, zero_division=0)
    res = {c: dict(threshold=thresholds[i], precision=float(p[i]), recall=float(r[i]), f1=float(f[i]), support=int(s[i]))
           for i, c in enumerate(CLASSES)}
    res["macro_f1"] = float(f.mean())
    return res


# Training

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="distilbert-base-uncased", help="Hugging Face name or a local folder")
    ap.add_argument("--epochs", type=int, default=3)
    ap.add_argument("--batch-size", type=int, default=32)
    ap.add_argument("--lr", type=float, default=3e-5)
    ap.add_argument("--max-len", type=int, default=64)
    ap.add_argument("--pos-weight-power", type=float, default=0.5, help="0 = no class weights, 1 = full (neg/pos)")
    ap.add_argument("--limit", type=int, default=0, help="use only this many train rows (quick test)")
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()

    # Seed PyTorch and NumPy.
    torch.manual_seed(a.seed)
    rng = np.random.default_rng(a.seed)
    device = get_device()
    print(f"device: {device} | model: {a.model}")

    tr, va, te = (pd.read_csv(DATA / f"emotion_{n}.csv") for n in ["train", "val", "test"])
    if a.limit:
        tr = tr.sample(n=min(a.limit, len(tr)), random_state=a.seed)
        va = va.sample(n=min(max(a.limit // 4, 200), len(va)), random_state=a.seed)
        te = te.sample(n=min(max(a.limit // 4, 200), len(te)), random_state=a.seed)
    print(f"rows: train {len(tr)}, val {len(va)}, test {len(te)}")
    ytr, yva, yte = tr[CLASSES].values, va[CLASSES].values, te[CLASSES].values

    # Initialize a five-output classification head for multi-label prediction.
    tok = AutoTokenizer.from_pretrained(a.model)
    model = AutoModelForSequenceClassification.from_pretrained(
        a.model, num_labels=len(CLASSES), problem_type="multi_label_classification",
        ignore_mismatched_sizes=True).to(device)             # the classification head is new, so sizes may differ
    pad_id = tok.pad_token_id
    ids_tr, ids_va, ids_te = (encode(tok, d.text, a.max_len) for d in (tr, va, te))

    # Scale positive-class weights by (negative / positive) ** power.
    pos = ytr.sum(axis=0).clip(min=1)
    pos_weight = torch.tensor(((len(ytr) - pos) / pos) ** a.pos_weight_power, dtype=torch.float, device=device)
    print("pos_weight:", {c: round(float(w), 2) for c, w in zip(CLASSES, pos_weight)})
    loss_fn = nn.BCEWithLogitsLoss(pos_weight=pos_weight)

    # Linear warmup followed by linear decay.
    steps = a.epochs * ((len(ids_tr) + a.batch_size - 1) // a.batch_size)
    opt = torch.optim.AdamW(model.parameters(), lr=a.lr, weight_decay=0.01)
    sched = get_linear_schedule_with_warmup(opt, int(0.1 * steps), steps)

    # Training loop
    history, best_f1, best_epoch = [], -1.0, 0
    for epoch in range(1, a.epochs + 1):
        model.train()
        t0, total, n = time.time(), 0.0, 0
        for step, (x, mask, y) in enumerate(batches(ids_tr, ytr, pad_id, a.batch_size, True, rng), 1):
            logits = model(input_ids=x.to(device), attention_mask=mask.to(device)).logits
            loss = loss_fn(logits, y.to(device))
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step(); sched.step(); opt.zero_grad()
            total += loss.item(); n += 1
            if step % 100 == 0:
                print(f"  epoch {epoch} step {step}  loss {total / n:.4f}  ({time.time() - t0:.0f}s)")
        # Retune thresholds on validation after each epoch.
        probs_va = predict_probs(model, ids_va, pad_id, device)
        thr = tune_thresholds(yva, probs_va)
        val = score(yva, probs_va, thr)
        history.append({"epoch": epoch, "train_loss": total / max(n, 1), "val_macro_f1": val["macro_f1"],
                        "val_f1": {c: val[c]["f1"] for c in CLASSES}, "seconds": round(time.time() - t0)})
        print(f"epoch {epoch}: train loss {total / max(n, 1):.4f} | val macro-F1 {val['macro_f1']:.3f} | "
              + ", ".join(f"{c} {val[c]['f1']:.2f}" for c in CLASSES) + f" | {time.time() - t0:.0f}s")
        # Save the checkpoint with the best validation score.
        if val["macro_f1"] > best_f1:
            best_f1, best_epoch, best_thr = val["macro_f1"], epoch, thr
            OUT_DIR.mkdir(parents=True, exist_ok=True)
            model.save_pretrained(OUT_DIR); tok.save_pretrained(OUT_DIR)
            json.dump({"classes": CLASSES, "thresholds": thr, "max_len": a.max_len}, open(OUT_DIR / "thresholds.json", "w"))
            print(f"  saved best checkpoint (epoch {epoch}) to {OUT_DIR}")

    # Reload the best checkpoint and evaluate test with validation thresholds.
    model = AutoModelForSequenceClassification.from_pretrained(OUT_DIR).to(device)
    probs_te = predict_probs(model, ids_te, pad_id, device)
    res = {"model": a.model, "best_epoch": best_epoch, "args": vars(a), "history": history, "test": score(yte, probs_te, best_thr)}
    # Evaluate real rows separately from synthetic fear examples.
    if "is_synthetic" in te:
        real = (te.is_synthetic == 0).values
        res["test_real_only"] = score(yte[real], probs_te[real], best_thr)
        res["test_real_only"]["rows"] = int(real.sum())
    RESULTS.mkdir(exist_ok=True)
    json.dump(res, open(RESULTS / "transformer_emotion.json", "w"), indent=2)

    print("\nTEST (all rows)")
    print(pd.DataFrame({c: res["test"][c] for c in CLASSES}).T.round(3))
    print("macro-F1:", round(res["test"]["macro_f1"], 3))
    if "test_real_only" in res:
        ro = res["test_real_only"]
        print(f"real rows only ({ro['rows']}): " + ", ".join(f"{c} {ro[c]['f1']:.2f}" for c in CLASSES) + f" | macro-F1 {ro['macro_f1']:.3f}")
    try:
        base = json.load(open(RESULTS / "baseline_emotion.json"))
        print(f"baseline TF-IDF macro-F1: {base['macro_f1']:.3f}" + (f" (real only {base['real_only']['macro_f1']:.3f})" if "real_only" in base else ""))
    except FileNotFoundError:
        pass


if __name__ == "__main__":
    main()
