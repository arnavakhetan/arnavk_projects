"""Build the emotion and gender training, validation and test splits from the raw CSVs."""
import pandas as pd
from sklearn.model_selection import train_test_split
from common import ROOT, DATA, CLASSES, multi_hot, synthetic_texts


def prep_emotion():
    """Clean the three emotion CSVs, de-duplicate across splits, write multi-hot labels."""
    splits = {n: pd.read_csv(ROOT / f"{n}_clean_emotions.csv", dtype=str) for n in ["train", "val", "test"]}

    for n, df in splits.items():
        df["text"] = df["text"].astype(str).str.strip()
        df.drop_duplicates("text", inplace=True)                       # duplicates inside a split
        df.dropna(subset=["text", "emotion"], inplace=True)

    # Remove cross-split duplicates, prioritizing train, then validation, then test.
    train_texts = set(splits["train"]["text"])
    splits["val"] = splits["val"][~splits["val"]["text"].isin(train_texts)]
    val_texts = set(splits["val"]["text"])
    splits["test"] = splits["test"][~splits["test"]["text"].isin(train_texts | val_texts)]

    syn = synthetic_texts()
    for n, df in splits.items():
        hot = multi_hot(df["emotion"])
        out = pd.concat([df[["text", "emotion"]], hot], axis=1)
        out["is_synthetic"] = out["text"].isin(syn).astype(int)     # reporting only; training treats all rows the same
        out = out[hot.sum(axis=1) > 0]                                  # keep rows with >=1 core class
        out.to_csv(DATA / f"emotion_{n}.csv", index=False)
        print(f"emotion_{n}: {len(out):>6} rows ({int(out.is_synthetic.sum())} synthetic) | " + ", ".join(f"{c} {int(out[c].sum())}" for c in CLASSES))


def prep_gender():
    """Clean the gender corpus, split by author, cap per author, rebalance train to 60/40."""
    g = pd.read_csv(ROOT / "train_combined_gender.csv")
    g["body"] = g["body"].astype(str).str.strip()
    g["words"] = g["body"].str.split().str.len()

    # Keep comments between 5 and 40 words; remove deletion markers.
    g = g[(g["body"] != "") & ~g["body"].isin(["[deleted]", "[removed]"]) & g["words"].between(5, 40)]
    g = g.drop_duplicates(["author", "body"])

    # Split by author to prevent author leakage.
    authors = g.drop_duplicates("author")[["author", "gender"]]
    train_a, rest_a = train_test_split(authors, test_size=0.30, stratify=authors["gender"], random_state=42)
    val_a, test_a = train_test_split(rest_a, test_size=0.50, stratify=rest_a["gender"], random_state=42)

    def cap(df, n=50):
        """At most n comments per author, chosen at random rather than by recency."""
        return df.sample(frac=1, random_state=0).groupby("author").head(n)

    parts = {"train": cap(g[g.author.isin(train_a.author)]),
             "val": cap(g[g.author.isin(val_a.author)]),
             "test": cap(g[g.author.isin(test_a.author)])}

    # Undersample only the training split to 60/40.
    tr = parts["train"]
    female_n = int((tr.gender == 1).sum())
    male_keep = tr[tr.gender == 0].sample(n=int(female_n * 0.60 / 0.40), random_state=0)
    parts["train"] = pd.concat([male_keep, tr[tr.gender == 1]]).sample(frac=1, random_state=0)

    for n, df in parts.items():
        # Retain author for tracking, not as a model feature.
        df[["author", "body", "gender"]].to_csv(DATA / f"gender_{n}.csv", index=False)
        print(f"gender_{n}: {len(df):>6} rows | male {int((df.gender == 0).sum())}, female {int((df.gender == 1).sum())}, authors {df.author.nunique()}")


if __name__ == "__main__":
    DATA.mkdir(exist_ok=True)
    prep_emotion()
    prep_gender()
