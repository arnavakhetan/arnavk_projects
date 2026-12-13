"""Rank candidates by target score, similarity and edit penalty, using a 0.60 similarity floor."""

from rewrite.metrics import edit_distance, semantic_similarity


def rerank_candidates(
    original,
    candidates,
    target_scores,
    similarity_floor=0.60
):
    """Return the highest-ranked candidate and all scores; fall back to all candidates if none pass the floor."""
    ranked = []

    for candidate, target_score in zip(
        candidates,
        target_scores
    ):
        similarity = semantic_similarity(
            original,
            candidate
        )

        edits = edit_distance(
            original,
            candidate
        )

        word_change = edits["word_change_pct"] / 100

        # Prioritize target score while rewarding similarity and penalizing edits.
        combined_score = (
            0.75 * float(target_score)
            + 0.20 * similarity
            - 0.05 * word_change
        )

        ranked.append({
            "text": candidate,
            "target_score": float(target_score),
            "similarity": similarity,
            "word_edits": edits["word_edits"],
            "char_edits": edits["char_edits"],
            "word_change_pct": edits["word_change_pct"],
            "char_change_pct": edits["char_change_pct"],
            "combined_score": combined_score
        })

    # Filter by semantic similarity before ranking.
    valid = [
        item
        for item in ranked
        if item["similarity"] >= similarity_floor
    ]

    # If every candidate fails the floor, rank the full list instead.
    if not valid:
        valid = ranked

    valid.sort(
        key=lambda item: item["combined_score"],
        reverse=True
    )

    return valid[0], ranked
