"""Compare short phrases shared by source readings and the Vietnamese translation."""
from __future__ import annotations

from collections import Counter
import math
import re
import unicodedata


def words(text):
    return re.findall(r"[^\W\d_]+", unicodedata.normalize("NFC", text.casefold()))


def ngrams(sequence):
    return {tuple(sequence[i:i+n]) for n in (2, 3)
            for i in range(len(sequence)+1-n) if "〓" not in sequence[i:i+n]}


def reading_bonus(han, viet):
    target = [words(v) for v in viet]
    source = [u.readings for u in han]
    frequency = Counter(g for v in target for g in ngrams(v))
    source_spans = {(i, j): ngrams([word for unit in source[i:j] for word in unit])
                    for i in range(len(source)) for j in range(i+1, min(i+3, len(source))+1)}
    target_spans = {(i, j): ngrams([word for unit in target[i:j] for word in unit])
                    for i in range(len(target)) for j in range(i+1, min(i+3, len(target))+1)}

    def compare(i, ni, j, nj):
        overlap = source_spans[i, ni] & target_spans[j, nj]
        return min(2.4, sum(.5 * (len(g) - 1) / math.sqrt(max(frequency[g], 1)) for g in overlap))

    return compare
