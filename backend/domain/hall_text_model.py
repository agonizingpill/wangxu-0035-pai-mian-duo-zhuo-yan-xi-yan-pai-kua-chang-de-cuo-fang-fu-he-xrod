"""Estimate hall labels from historical announcement text using Complement Naive Bayes."""
from collections import Counter
from hashlib import sha256
import json

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.naive_bayes import ComplementNB

from core.errors import DomainError


def classify(rows, text):
    counts = Counter(row["hall"] for row in rows)
    if len(counts) < 2 or min(counts.values()) < 3:
        raise DomainError(409, "Hall screening requires at least three sample announcements per hall")
    model = TfidfVectorizer(analyzer="char", ngram_range=(2, 4), sublinear_tf=True)
    features = model.fit_transform([row["dispatch_text"] for row in rows])
    query = model.transform([text])
    estimator = ComplementNB(alpha=0.65).fit(features, [row["hall"] for row in rows])
    probabilities = estimator.predict_proba(query)[0]
    ranking = sorted(
        [{"hall": str(label), "score": round(float(p), 6)} for label, p in zip(estimator.classes_, probabilities, strict=True)],
        key=lambda item: (-item["score"], item["hall"]),
    )
    return {"method": "complement_naive_bayes", "candidate_halls": ranking,
            "top_suggestion": ranking[0]["hall"] if query.nnz and ranking[0]["score"] >= .58 else None,
            "training_sha256": sha256(json.dumps(rows, sort_keys=True, ensure_ascii=False).encode()).hexdigest()}
