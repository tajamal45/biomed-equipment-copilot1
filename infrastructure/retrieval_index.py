"""Retrieval index: keyword (BM25-style) search over page chunks.

It only ever receives chunks already filtered to one exact device
(repository.chunks_for_exact_device). Weak/no match returns [] so the
use-case can say "not found in this manual" instead of guessing.
"""
import math
import re
from collections import Counter

from domain.models import SourceReference

STOPWORDS = {
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "is", "are",
    "what", "how", "when", "where", "why", "does", "do", "i", "it", "this",
    "that", "with", "at", "by", "be", "can", "should", "me", "my", "please",
}


def tokenize(text):
    return [t for t in re.findall(r"[a-z0-9][a-z0-9\-]*", (text or "").lower())
            if t not in STOPWORDS and len(t) > 1]


def find_evidence(question, chunks, top_k=5, min_score=0.5):
    """Return list[SourceReference] best-first, or [] = insufficient evidence."""
    query_terms = set(tokenize(question))
    if not query_terms or not chunks:
        return []
    doc_tokens = [tokenize(c["text"]) for c in chunks]
    n_docs = len(chunks)
    avg_len = (sum(len(d) for d in doc_tokens) / n_docs) if n_docs else 1
    df = Counter()
    for tokens in doc_tokens:
        df.update(set(tokens))

    k1, b = 1.5, 0.75
    scored = []
    for chunk, tokens in zip(chunks, doc_tokens):
        if not tokens:
            continue
        tf = Counter(tokens)
        score, matched = 0.0, 0
        for term in query_terms:
            if term not in tf:
                continue
            matched += 1
            idf = math.log(1 + (n_docs - df[term] + 0.5) / (df[term] + 0.5))
            denom = tf[term] + k1 * (1 - b + b * len(tokens) / max(avg_len, 1))
            score += idf * (tf[term] * (k1 + 1)) / denom
        if matched == 0 or (len(query_terms) >= 3 and matched < 2):
            continue  # a lone common word is not evidence
        if score >= min_score:
            scored.append(SourceReference(
                manual_name=chunk["manual_name"], page=int(chunk["page"]),
                excerpt=chunk["text"].strip(),
                manufacturer=chunk.get("manufacturer", ""),
                model=chunk.get("model", ""), score=round(score, 3)))
    scored.sort(key=lambda s: s.score, reverse=True)
    return scored[:top_k]


def format_evidence(sources):
    """Verbatim excerpts with citations — for the user, and Groq's only input."""
    return "\n\n".join(f"{s.citation}\n{s.excerpt}" for s in sources)
