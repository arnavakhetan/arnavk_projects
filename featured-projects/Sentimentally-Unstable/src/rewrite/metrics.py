"""Word and character edit distance, and MiniLM embedding similarity."""
from sentence_transformers import SentenceTransformer
from sentence_transformers.util import cos_sim

_embedding_model = None


def levenshtein(a, b):
    """Minimum insertions, deletions or substitutions between two sequences, using two DP rows."""
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def edit_distance(original, rewritten):
    """Surface distance, counted in both words and characters, absolute and as a percentage."""
    w = levenshtein(original.split(), rewritten.split())
    c = levenshtein(original, rewritten)
    return {"word_edits": w, "char_edits": c,
            "word_change_pct": round(100 * w / max(len(original.split()), 1), 1),
            "char_change_pct": round(100 * c / max(len(original), 1), 1)}

def _load_embedding_model():
    """Load MiniLM once, on first use, and cache it in a module-level global."""
    global _embedding_model

    if _embedding_model is None:
        _embedding_model = SentenceTransformer(
            "all-MiniLM-L6-v2"
        )

    return _embedding_model


def semantic_similarity(original, rewritten):
    """Return cosine similarity between the two MiniLM sentence embeddings."""
    model = _load_embedding_model()

    embeddings = model.encode(
        [original, rewritten],
        convert_to_tensor=True
    )

    similarity = cos_sim(
        embeddings[0],
        embeddings[1]
    ).item()

    return round(similarity, 4)
