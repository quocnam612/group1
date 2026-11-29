"""Align the two Long Thư editions by content within matched chapters."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from difflib import SequenceMatcher
import hashlib
from itertools import groupby
import json
import math
from pathlib import Path
import re

import numpy as np

from .align import Link, estimate_parameters
from .anchors import ngrams
from .longthu import folded
from .normalize import han_len, vi_len
from .segments import join_lines

SPELLINGS = {"sanh": "sinh", "nhut": "nhat", "nhon": "nhan", "phuoc": "phuc"}


def reading_text(unit):
    return " ".join(syllable for syllable in unit.readings if syllable != "〓")


def model_snapshot(options, model_cache, files):
    from huggingface_hub import snapshot_download
    from huggingface_hub.errors import LocalEntryNotFoundError

    arguments = {"revision": options["revision"], "cache_dir": model_cache, "allow_patterns": files}
    try:
        snapshot = snapshot_download(options["model"], local_files_only=True, **arguments)
        if all((Path(snapshot) / name).is_file() for name in files):
            return snapshot
    except LocalEntryNotFoundError:
        pass
    return snapshot_download(options["model"], **arguments)


def encode_editions(segments, options, model_cache, cache):
    texts = set()
    for segment in segments:
        if segment.han and segment.viet:
            texts.update(u.text for u in segment.han)
            texts.update(reading_text(u) for u in segment.han)
            texts.update(segment.viet)
    texts = sorted(texts - {""}, key=lambda value: (len(value), value))
    if not texts:
        return {}
    settings = {name: options[name] for name in ("model", "revision", "max_tokens", "device")}
    signature = hashlib.sha256(json.dumps([settings, texts], ensure_ascii=False).encode()).hexdigest()
    if cache.is_file():
        with np.load(cache, allow_pickle=False) as saved:
            if saved["signature"].item() == signature:
                vectors = saved["vectors"]
                return dict(zip(texts, vectors, strict=True))

    import torch
    from transformers import AutoModel, AutoTokenizer

    torch.set_num_threads(options["threads"])
    files = ("config.json", "model.safetensors", "tokenizer.json",
             "tokenizer_config.json", "special_tokens_map.json", "sentencepiece.bpe.model")
    snapshot = model_snapshot(options, model_cache, files)
    tokenizer = AutoTokenizer.from_pretrained(snapshot, local_files_only=True)
    model = AutoModel.from_pretrained(snapshot, use_safetensors=True, local_files_only=True)
    model = model.to(options["device"]).eval()
    batch_size = options["batch_size"]
    vectors = []
    with torch.inference_mode():
        for start in range(0, len(texts), batch_size):
            batch = tokenizer(["query: " + text for text in texts[start:start+batch_size]],
                              max_length=options["max_tokens"], truncation=True, padding=True,
                              return_tensors="pt").to(options["device"])
            hidden = model(**batch).last_hidden_state
            mask = batch["attention_mask"].unsqueeze(-1)
            pooled = (hidden * mask).sum(dim=1) / mask.sum(dim=1)
            vectors.append(torch.nn.functional.normalize(pooled, dim=1).cpu().numpy())
            if start // 2000 != (start+batch_size) // 2000 or start+batch_size >= len(texts):
                print(f"Long Thư embeddings {min(start+batch_size, len(texts))}/{len(texts)}", flush=True)
    vectors = np.concatenate(vectors)
    cache.parent.mkdir(parents=True, exist_ok=True)
    pending = cache.with_suffix(".tmp.npz")
    np.savez(pending, signature=signature, vectors=vectors)
    pending.replace(cache)
    return dict(zip(texts, vectors, strict=True))


TRANSLATION_CRITERION = ("Decide whether the Vietnamese passage translates the whole Classical Chinese "
                         "passage, with the same facts and boundaries. Allow paraphrases and minor OCR typos. "
                         "A related topic or a partially overlapping passage is insufficient.")


def score_signature(options):
    settings = {name: options[name] for name in ("model", "revision", "device", "max_tokens")}
    if "dtype" in options:
        settings["dtype"] = options["dtype"]
    return hashlib.sha256(json.dumps([settings, TRANSLATION_CRITERION], ensure_ascii=False).encode()).hexdigest()


def translation_key(pair):
    return hashlib.blake2b("\0".join(pair).encode(), digest_size=16).hexdigest()


def store_scores(cache, signature, results):
    cache.parent.mkdir(parents=True, exist_ok=True)
    keys = sorted(results)
    pending = cache.with_suffix(".tmp.npz")
    np.savez(pending, signature=signature, keys=np.asarray(keys, dtype="S32"),
             scores=np.asarray([results[key] for key in keys], dtype=np.float32))
    pending.replace(cache)


def score_translations(pairs, options, model_cache, cache=None):
    """Score whether candidate spans translate one another with their full scope."""
    pairs = sorted(set(pairs), key=lambda pair: (sum(map(len, pair)), pair))
    if not pairs:
        return {}
    signature = score_signature(options)
    keys = {pair: translation_key(pair) for pair in pairs}
    results = {}
    if cache and cache.is_file():
        with np.load(cache, allow_pickle=False) as saved:
            if saved["signature"].item() == signature and "keys" in saved:
                results.update(zip(saved["keys"].astype(str).tolist(), saved["scores"].tolist(), strict=True))
    pending = [pair for pair in pairs if keys[pair] not in results]
    print(f"Long Thư còn {len(pending)}/{len(pairs)} cặp cần chấm bằng mô hình", flush=True)
    if not pending:
        return {pair: results[key] for pair, key in keys.items()}

    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    files = ("config.json", "model.safetensors", "tokenizer.json", "tokenizer_config.json",
             "generation_config.json", "merges.txt", "vocab.json", "chat_template.jinja")
    device = options["device"]
    if device.startswith("cuda") and not torch.cuda.is_available():
        raise ValueError("Long Thư reranker requires CUDA. Set final.long_thu.edition_alignment.reranker.device to cpu to use the CPU.")
    precision = options.get("dtype", "bfloat16" if device.startswith("cuda") else "float32")
    dtype = {"bfloat16": torch.bfloat16, "float32": torch.float32}.get(precision)
    if dtype is None:
        raise ValueError(f"Unsupported Long Thư reranker dtype: {precision}")
    snapshot = model_snapshot(options, model_cache, files)
    torch.set_num_threads(options["threads"])
    tokenizer = AutoTokenizer.from_pretrained(snapshot, padding_side="left", local_files_only=True)
    model = AutoModelForCausalLM.from_pretrained(snapshot, dtype=dtype, use_safetensors=True,
                                                  local_files_only=True).to(device).eval()
    prefix = ("<|im_start|>system\nJudge the pair using the stated criterion. Reply only yes or no."
              "<|im_end|>\n<|im_start|>user\n")
    suffix = "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"
    prefix_tokens = tokenizer.encode(prefix, add_special_tokens=False)
    suffix_tokens = tokenizer.encode(suffix, add_special_tokens=False)
    yes, no = (tokenizer.convert_tokens_to_ids(word) for word in ("yes", "no"))
    batch_size = options["batch_size"]
    with torch.inference_mode():
        for start in range(0, len(pending), batch_size):
            chunk = pending[start:start+batch_size]
            texts = [f"<Instruct>: {TRANSLATION_CRITERION}\n<Query>: {han}\n<Document>: {viet}"
                     for han, viet in chunk]
            tokens = tokenizer(texts, add_special_tokens=False, truncation=True,
                               max_length=options["max_tokens"]-len(prefix_tokens)-len(suffix_tokens))["input_ids"]
            batch = tokenizer.pad({"input_ids": [prefix_tokens + ids + suffix_tokens for ids in tokens]},
                                  padding=True, return_tensors="pt").to(device)
            logits = model(**batch, use_cache=False, logits_to_keep=1).logits[:, -1]
            scores = (logits[:, yes].float() - logits[:, no].float()).cpu().tolist()
            results.update((keys[pair], score) for pair, score in zip(chunk, scores, strict=True))
            if start // 2000 != (start+batch_size) // 2000 or start+batch_size >= len(pending):
                if cache:
                    store_scores(cache, signature, results)
                print(f"Long Thư so nội dung {start+len(chunk)}/{len(pending)} cặp mới", flush=True)
    return {pair: results[key] for pair, key in keys.items()}


def lexical_terms(text):
    return [SPELLINGS.get(word, word) for word in folded(text).split()]


def span_values(lengths, size):
    counts = np.r_[0, np.cumsum(lengths)]
    return counts[size:] - counts[:-size]


def span_positions(lengths, size):
    counts = np.r_[0, np.cumsum(lengths)]
    return (counts[size:] + counts[:-size]) / (2 * max(counts[-1], 1))


def weighted_prefix(matrix, weights):
    return np.pad(np.cumsum(matrix * np.sqrt(weights)[:, None], axis=0), ((1, 0), (0, 0)))


def pooled_spans(matrix, weights, size):
    cumulative = weighted_prefix(matrix, weights)
    sums = cumulative[size:] - cumulative[:-size]
    return sums / np.maximum(np.linalg.norm(sums, axis=1, keepdims=True), 1e-8)


def span_terms(atoms, size):
    return [ngrams([word for atom in atoms[i:i+size] for word in atom])
            for i in range(len(atoms)-size+1)]


def rare_phrase_bonus(source, target, counts):
    postings = defaultdict(list)
    for j, terms in enumerate(target):
        for term in terms:
            postings[term].append(j)
    result = np.zeros((len(source), len(target)), dtype=np.float32)
    for i, terms in enumerate(source):
        for term in sorted(terms):
            columns = postings.get(term)
            if columns:
                result[i, columns] += .027 * (len(term)-1) / math.sqrt(max(counts[term], 1))
    return np.minimum(result, .12)


def neighbor_average(similarity, axis):
    n = similarity.shape[axis]
    start = n - min(n, 4)
    top = np.take(np.partition(similarity, start, axis=axis), range(start, n), axis=axis)
    return top.mean(axis=axis, keepdims=True)


def sentence_count(ends, start, end):
    return sum(ends[start:end-1]) + 1 if end > start else 0


def ordinal_anchors(han, viet):
    """Use unique numbered lists printed in both editions as hard anchors."""
    digits = "一二三四五六七八九"

    def list_runs(values):
        runs = defaultdict(list)
        for start, number in enumerate(values):
            if number != 1:
                continue
            end = start + 1
            while end < len(values) and values[end] == end-start+1:
                end += 1
            if end-start >= 3:
                runs[end-start].append(start)
        return runs

    h_nums = [digits.index(text[0])+1 if text[0] in digits else None for text in han]
    v_nums = [int(match[1]) if (match := re.match(r"^(\d{1,2})[.)-]\s+", text)) else None for text in viet]
    h_runs, v_runs = list_runs(h_nums), list_runs(v_nums)
    anchors = [(h_start+k, v_start+k) for length in sorted(h_runs.keys() & v_runs.keys())
               if len(h_runs[length]) == len(v_runs[length]) == 1
               for h_start in h_runs[length] for v_start in v_runs[length] for k in range(length)]
    anchors.sort()
    return anchors if all(a[1] < b[1] for a, b in zip(anchors, anchors[1:])) else []


def match_scores(segment, embeddings, ratio, options):
    han = [unit.text for unit in segment.han]
    readings = [reading_text(unit) for unit in segment.han]
    viet = segment.viet
    hlen, vlen = np.array([han_len(h) for h in han]), np.array([vi_len(v) for v in viet])
    hv = np.stack([embeddings[h] for h in han])
    rv = np.stack([embeddings[r] if r else np.zeros_like(hv[0]) for r in readings])
    vv = np.stack([embeddings[v] for v in viet])
    hterms, vterms = [lexical_terms(r) for r in readings], [lexical_terms(v) for v in viet]
    frequencies = Counter(term for terms in vterms for term in ngrams(terms))
    hends = [u.sentence_end for u in segment.han]
    vends = segment.viet_sentence_ends
    limit = options["max_clauses"]
    anchors = ordinal_anchors(han, viet)
    targets = {b: (pooled_spans(vv, vlen, b), span_values(vlen, b), span_terms(vterms, b))
               for b in range(1, min(len(viet), limit)+1)}
    matches = {}
    for a in range(1, min(len(han), limit)+1):
        hp = pooled_spans(hv, hlen, a)
        rp = pooled_spans(rv, hlen, a)
        source_terms = span_terms(hterms, a)
        source_len = span_values(hlen, a)
        reading_weight = options["reading_weight"] * (np.linalg.norm(rp, axis=1) > .1)
        for b, (vp, target_len, target_terms) in targets.items():
            raw = (hp @ vp.T) * (1-reading_weight[:, None]) + (rp @ vp.T) * reading_weight[:, None]
            margin = raw - (neighbor_average(raw, 0) + neighbor_average(raw, 1)) / 2
            lex = rare_phrase_bonus(source_terms, target_terms, frequencies)
            mismatch = np.abs(np.log(np.maximum(target_len[None, :], 1) / (source_len[:, None] * ratio)))
            displacement = np.abs(span_positions(hlen, a)[:, None] - span_positions(vlen, b)[None, :])
            evidence = (raw - options["min_similarity"] + options.get("margin_weight", 1.4)*margin
                        + lex - .05*mismatch - .12*displacement)
            # Joining clauses is cheap, while joining several complete sentences
            # or cutting at a comma needs stronger content evidence.
            hjoins = span_values(hends, a-1)[:-1] if a > 1 else 0
            vjoins = span_values(vends, b-1)[:-1] if b > 1 else 0
            hcuts = .018 * ~np.asarray(hends[a-1:])
            vcuts = .018 * ~np.asarray(vends[b-1:])
            reward = evidence * ((a+b)/2) - .032*(a+b-2)
            sentence_join = options.get("sentence_join_penalty", .04)
            reward = reward - sentence_join*np.asarray(hjoins).reshape(-1, 1) - sentence_join*vjoins
            reward = reward - hcuts[:, None] - vcuts[None, :]
            for i, j in anchors:
                h_idx = np.arange(len(hp))
                v_idx = np.arange(len(vp))
                h_has = (h_idx <= i) & (i < h_idx+a)
                v_has = (v_idx <= j) & (j < v_idx+b)
                reward[h_has[:, None] ^ v_has[None, :]] = -np.inf
                reward[h_has[:, None] & v_has[None, :]] += .25
            rank = reward / ((a+b)/2) + .032*(a+b-2) / ((a+b)/2)
            matches[a, b] = (reward, raw, rank)
    return matches


def best_path(n, m, rewards, *, allow_gaps):
    values = np.full((n+1, m+1), -np.inf)
    values[0, 0] = 0.
    moves = {}
    for i in range(n+1):
        for j in range(m+1):
            if not i and not j:
                continue
            best, move = -np.inf, None
            if allow_gaps:
                if i and (not j or values[i-1, j] >= values[i, j-1]):
                    best, move = values[i-1, j], (1, 0)
                else:
                    best, move = values[i, j-1], (0, 1)
            for (a, b), matrix in rewards.items():
                if i >= a and j >= b:
                    value = values[i-a, j-b] + matrix[i-a, j-b]
                    if value > best:
                        best, move = value, (a, b)
            values[i, j], moves[i, j] = best, move
    if moves.get((n, m)) is None:
        return []
    links = []
    i, j = n, m
    while i or j:
        a, b = moves[i, j]
        links.append((i-a, i, j-b, j))
        i, j = i-a, j-b
    return list(reversed(links))


def refine_span(span, matches, hends, vends, bonus):
    i, ni, j, nj = span
    if ni-i < 2 or nj-j < 2 or not bonus:
        return [span]
    local = {}
    for (a, b), (reward, _, _) in matches.items():
        if a > ni-i or b > nj-j:
            continue
        x, y = ni-a+1, nj-b+1
        values = reward[i:x, j:y].copy()
        hboundary = np.asarray(hends[i+a-1:ni-1], dtype=bool)
        vboundary = np.asarray(vends[j+b-1:nj-1], dtype=bool)
        values[:-1, :-1] += bonus * (hboundary[:, None] & vboundary[None, :])
        local[a, b] = np.where(values >= 0, values, -np.inf)
    path = best_path(ni-i, nj-j, local, allow_gaps=False)
    return [(i+a, i+b, j+c, j+d) for a, b, c, d in path] or [span]


def semantic_links(segment, ratio, embeddings, options):
    """Find a monotone alignment, permitting omissions in both editions."""
    n, m = len(segment.han), len(segment.viet)
    hends, vends = [u.sentence_end for u in segment.han], segment.viet_sentence_ends
    matches = match_scores(segment, embeddings, ratio, options) if n and m else {}
    path = best_path(n, m, {size: matrices[0] for size, matrices in matches.items()}, allow_gaps=True)
    links = []
    for block in path:
        for i, ni, j, nj in refine_span(block, matches, hends, vends, options.get("sentence_end_bonus", .10)):
            a, b = ni-i, nj-j
            score = float(matches[a, b][1][i, j]) if a and b else 0.
            counts = sentence_count(hends, i, ni), sentence_count(vends, j, nj)
            links.append(Link(i, ni, j, nj, 0., counts, score))
    return links


def anchor_spans(ends, size):
    return [i for i in range(len(ends)-size+1)
            if (i == 0 or ends[i-1] or ends[i+size-1])
            and sentence_count(ends, i, i+size) <= 2]


def retrieve_spans(matches, hends, vends, limit, source=False):
    """Retrieve alternatives to the initial path in both language directions."""
    ending = hends if source else vends
    by_size = defaultdict(list)
    for (a, b), (_, _, rank) in matches.items():
        p, q = (a, b) if source else (b, a)
        by_size[p].append((q, rank.T if source else rank))
    candidates = set()
    for p, matrices in by_size.items():
        other = [(j, j+q) for q, values in matrices for j in range(values.shape[0])]
        if not other:
            continue
        matrix = np.concatenate([values for _, values in matrices], axis=0)
        n = min(limit, len(other))
        best = np.argpartition(matrix, -n, axis=0)[-n:]
        for i in anchor_spans(ending, p):
            closed = (not i or ending[i-1]) and ending[i+p-1]
            indices = best[:, i] if closed else [max(best[:, i], key=lambda k: matrix[k, i])]
            for index in indices:
                if matrix[index, i] >= -.11:
                    j, nj = other[index]
                    candidates.add((i, i+p, j, nj) if source else (j, nj, i, i+p))
    return candidates


def sentence_alternatives(block, scores, vends, limit=3):
    """Find tighter whole Vietnamese sentences within a broad initial match."""
    i, ni, j, nj = block
    boundaries = [stop for stop in range(j, nj+1) if not stop or vends[stop-1]]
    for v, nv in zip(boundaries, boundaries[1:]):
        alternatives = []
        for (a, b), (_, _, rank) in scores.items():
            if b == nv-v and a <= ni-i:
                alternatives.extend((float(rank[h, v]), (h, h+a, v, nv)) for h in range(i, ni-a+1)
                                    if np.isfinite(rank[h, v]))
        for _, span in sorted(alternatives, reverse=True)[:limit]:
            yield span


def rerank_candidates(segment, ratio, embeddings, options):
    h, v = segment.han, segment.viet
    if not h or not v:
        return []
    scores = match_scores(segment, embeddings, ratio, options)
    hends, vends = [item.sentence_end for item in h], segment.viet_sentence_ends
    possible = retrieve_spans(scores, hends, vends, options["reranker"]["candidates"])
    possible |= retrieve_spans(scores, hends, vends, 1, source=True)
    coarse = best_path(len(h), len(v), {size: matrices[0] for size, matrices in scores.items()},
                       allow_gaps=True)
    for block in coarse:
        possible.update(sentence_alternatives(block, scores, vends))
        for i, ni, j, nj in [block, *refine_span(block, scores, hends, vends, .10)]:
            if i < ni and j < nj:
                possible.add((i, ni, j, nj))
    candidates = []
    for i, ni, j, nj in sorted(possible):
        han = "".join(u.text for u in h[i:ni])
        viet = join_lines(v[j:nj])
        reward = float(scores[ni-i, nj-j][0][i, j])
        if han_len(han) >= 3 and vi_len(viet) >= 3 and math.isfinite(reward):
            candidates.append(((i, ni, j, nj), (han, viet), reward))
    return candidates


def merge_gaps(path, max_size=12):
    runs = []
    for i, ni, j, nj in path:
        if runs:
            a, b, c, d = runs[-1]
            if (a == b == i == ni and nj-c <= max_size) or (c == d == j == nj and ni-a <= max_size):
                runs[-1] = a, ni, c, nj
                continue
        runs.append((i, ni, j, nj))
    return runs


def inline_reading_units(segment):
    """Identify a quoted reading immediately followed by its Vietnamese gloss."""
    readings = [word for unit in segment.han for word in lexical_terms(reading_text(unit))]
    viet = segment.viet
    ignored = set()
    for stop in range(1, len(viet)):
        if folded(viet[stop]) != "nghia la" or not re.search(r'[”"][.!?,;:]*$', viet[stop-1]):
            continue
        for start in range(stop-1, max(-1, stop-9), -1):
            if not viet[start].startswith(('“', '"')):
                continue
            quotation = lexical_terms(join_lines(viet[start:stop]))
            length = len(quotation)
            if length >= 8 and any(SequenceMatcher(None, quotation, readings[i:i+length], autojunk=False).ratio() >= .82
                                   for i in range(len(readings)-length+1)):
                ignored.update(range(start, stop))
            break
    return ignored


def reranked_links(segment, candidates, checked, settings):
    n, m = len(segment.han), len(segment.viet)
    hends, vends = [u.sentence_end for u in segment.han], segment.viet_sentence_ends
    rewards, confidence = {}, {}
    cut_cost = settings.get("soft_boundary_penalty", .026)
    quoted_readings = inline_reading_units(segment) if settings.get("skip_inline_readings") else set()
    for span, pair, initial in candidates:
        logit = checked[pair]
        if not math.isfinite(logit) or logit < settings["min_logit"]:
            continue
        i, ni, j, nj = span
        if quoted_readings.intersection(range(j, nj)):
            continue
        p, q = ni-i, nj-j
        prob = 1 / (1 + math.exp(-logit/2))
        cuts = sum((i > 0 and not hends[i-1], j > 0 and not vends[j-1],
                    ni < n and not hends[ni-1], nj < m and not vends[nj-1]))
        strength = prob - .43 - cut_cost*cuts + .12*np.clip(initial, -.4, .6)
        size = p, q
        if size not in rewards:
            rewards[size] = np.full((n-p+1, m-q+1), -np.inf)
        rewards[size][i, j], confidence[span] = strength, prob
    path = merge_gaps(best_path(n, m, rewards, allow_gaps=True))
    return [Link(i, ni, j, nj, 0., (sentence_count(hends, i, ni), sentence_count(vends, j, nj)),
                 confidence.get((i, ni, j, nj), 0.)) for i, ni, j, nj in path]


def paired(link):
    return link.han_start != link.han_end and link.viet_start != link.viet_end


def gap_proposals(segment, links, settings):
    """Check short two-sided gaps between accepted matches."""
    skipped = inline_reading_units(segment) if settings.get("skip_inline_readings") else set()
    proposals = []
    for is_pair, run in groupby(range(len(links)), key=lambda k: paired(links[k])):
        if is_pair:
            continue
        start, *rest = run
        stop = rest[-1] if rest else start
        i, ni = links[start].han_start, links[stop].han_end
        j, nj = links[start].viet_start, links[stop].viet_end
        if (start == 0 or stop+1 == len(links) or i == ni or j == nj
                or max(ni-i, nj-j) > 12 or skipped.intersection(range(j, nj))):
            continue
        han = "".join(u.text for u in segment.han[i:ni])
        viet = join_lines(segment.viet[j:nj])
        if .75*han_len(han) <= vi_len(viet) <= 3.5*han_len(han):
            proposals.append((start, stop+1, (i, ni, j, nj), (han, viet)))
    return proposals


def recover_gaps(segments, paths, checked, options, model_cache, cache):
    proposals = {s.id: gap_proposals(s, paths[s.id], options) for s in segments}
    pairs = {pair for entries in proposals.values() for _, _, _, pair in entries}
    print(f"Long Thư kiểm tra lại {len(pairs)} phương án cho vùng chưa ghép đủ", flush=True)
    scores = score_translations(pairs - checked.keys(), options, model_cache, cache) | checked
    result = {}
    for segment in segments:
        links = paths[segment.id]
        hends = [u.sentence_end for u in segment.han]
        vends = segment.viet_sentence_ends
        updated, cursor = [], 0
        for start, stop, (i, ni, j, nj), pair in proposals[segment.id]:
            logit = scores[pair]
            if not math.isfinite(logit) or logit < 4.:
                continue
            updated.extend(links[cursor:start])
            counts = sentence_count(hends, i, ni), sentence_count(vends, j, nj)
            updated.append(Link(i, ni, j, nj, 0., counts, 1 / (1 + math.exp(-logit/2))))
            cursor = stop
        result[segment.id] = updated + links[cursor:]
    return result


ENDING_QUOTE = re.compile(r'[”»"][.!?…]*$')
DEPENDENT_CLAUSE = re.compile(r"\b(?:sau khi|trước khi|tuy|mặc dù|hễ)\b|^(?:khi|nếu)\b", re.I)


@dataclass(frozen=True)
class BoundaryOption:
    start: int
    stop: int
    spans: tuple[tuple[int, int, int, int], ...]
    pairs: tuple[tuple[str, str], ...]
    margin: float
    min_logit: float


def boundary_marks(texts):
    return [text.rstrip(" \t“”'\"«»")[-1:] for text in texts]


def span_text(segment, span):
    i, ni, j, nj = span
    return "".join(unit.text for unit in segment.han[i:ni]), join_lines(segment.viet[j:nj])


def boundary_similarity(segment, embeddings, reading_weight):
    han = [u.text for u in segment.han]
    readings = [reading_text(u) for u in segment.han]
    hv = np.stack([embeddings[text] for text in han])
    hv_len = np.array([han_len(text) for text in han])
    source = weighted_prefix(hv, hv_len)
    reading = weighted_prefix(np.stack([embeddings[r] if r else np.zeros_like(hv[0]) for r in readings]), hv_len)
    target = weighted_prefix(np.stack([embeddings[text] for text in segment.viet]),
                             np.array([vi_len(text) for text in segment.viet]))

    def cosine(a, b):
        return float((a @ b) / max(float(np.linalg.norm(a) * np.linalg.norm(b)), 1e-8))

    def compare(i, ni, j, nj):
        viet = target[nj] - target[j]
        reading_vec = reading[ni] - reading[i]
        weight = reading_weight if np.linalg.norm(reading_vec) > .1 else 0.
        return (1-weight)*cosine(source[ni]-source[i], viet) + weight*cosine(reading_vec, viet)

    return compare


def split_options(segment, index, span, compare, checked, hmarks, vmarks):
    i, ni, j, nj = span
    hends, vends = [u.sentence_end for u in segment.han], segment.viet_sentence_ends
    closes = hends[ni-1] and vends[nj-1]
    quoted = i > 0 and j > 0 and hmarks[i-1] == vmarks[j-1] == ":"
    for a in range(i+1, ni):
        for b in range(j+1, nj):
            colon = closes and hmarks[a-1] == vmarks[b-1] == ":"
            if hends[a-1] and vends[b-1]:
                min_margin, shortlist_logit, final_logit = .025, 2., 2.8
            elif colon:
                min_margin, shortlist_logit, final_logit = .015, 2.5, 2.8
            elif (closes and quoted and hmarks[a-1] in (",", ";") and vmarks[b-1] in (",", ";")
                  and not DEPENDENT_CLAUSE.search(segment.viet[b-1])):
                # Cutting inside a quotation needs stronger evidence on both sides.
                min_margin, shortlist_logit, final_logit = .04, 4., 4.5
            else:
                continue
            parts = ((i, a, j, b), (a, ni, b, nj))
            pairs = tuple(span_text(segment, part) for part in parts)
            lengths = [(han_len(han), vi_len(viet)) for han, viet in pairs]
            if any(h < 3 or v < 3 or not .55*h <= v <= 3.5*h for h, v in lengths):
                continue
            if colon and lengths[0][0] < 6:
                continue
            if max(checked.get(pair, -math.inf) for pair in pairs) < shortlist_logit:
                continue
            margin = (compare(i, a, j, b) + compare(a, ni, b, nj)
                      - compare(i, a, b, nj) - compare(a, ni, j, b))
            if margin >= min_margin:
                yield BoundaryOption(index, index+1, parts, pairs, margin, final_logit)


def quote_option(segment, index, span, next_link, compare, ignored):
    """Complete a quotation with words from the following unpaired passage."""
    i, ni, j, nj = span
    viet = segment.viet
    if (j+1 >= nj or not viet[j].endswith(":") or not viet[j+1].startswith(("“", "«", '"'))
            or not ENDING_QUOTE.search(segment.han[ni-1].original_reading) or ENDING_QUOTE.search(viet[nj-1])
            or any(":" in u.original_reading for u in segment.han[i:ni])
            or next_link.han_start != ni or next_link.han_end != ni or next_link.viet_start != nj):
        return None
    for end in range(nj+1, min(nj+3, next_link.viet_end)+1):
        if not ENDING_QUOTE.search(viet[end-1]):
            continue
        body = (i, ni, j+1, end)
        margin = compare(*body) - compare(*span)
        if margin < -.005 or ignored.intersection(range(j+1, end)):
            return None
        spans = ((i, i, j, j+1), body)
        if end < next_link.viet_end:
            spans += ((ni, ni, end, next_link.viet_end),)
        return BoundaryOption(index, index+2, spans, (span_text(segment, body),), margin, 3.)
    return None


def boundary_options(segment, links, embeddings, options, checked):
    if not segment.han or not segment.viet:
        return []
    compare = boundary_similarity(segment, embeddings, options["reading_weight"])
    hmarks = boundary_marks(u.original_reading for u in segment.han)
    vmarks = boundary_marks(segment.viet)
    ignored = inline_reading_units(segment) if options["reranker"].get("skip_inline_readings") else set()
    candidates = []
    for index, link in enumerate(links):
        if not paired(link):
            continue
        span = i, ni, j, nj = link.han_start, link.han_end, link.viet_start, link.viet_end
        if max(ni-i, nj-j) > 8:
            continue
        candidates.extend(split_options(segment, index, span, compare, checked, hmarks, vmarks))
        if index+1 < len(links):
            option = quote_option(segment, index, span, links[index+1], compare, ignored)
            if option:
                candidates.append(option)
    return candidates


def apply_boundary_options(segment, links, candidates, scores):
    best = {}
    for option in candidates:
        minimum = min(scores[pair] for pair in option.pairs)
        if math.isfinite(minimum) and minimum >= option.min_logit:
            strength = minimum + 6*option.margin
            if option.start not in best or strength > best[option.start][0]:
                best[option.start] = strength, option
    result, index, applied = [], 0, 0
    hends, vends = [u.sentence_end for u in segment.han], segment.viet_sentence_ends
    while index < len(links):
        if index not in best:
            result.append(links[index])
            index += 1
            continue
        _, option = best[index]
        for i, ni, j, nj in option.spans:
            score = 0.
            if i < ni and j < nj:
                logit = scores[span_text(segment, (i, ni, j, nj))]
                score = 1 / (1 + math.exp(-logit/2))
            counts = sentence_count(hends, i, ni), sentence_count(vends, j, nj)
            result.append(Link(i, ni, j, nj, 0., counts, score))
        index = option.stop
        applied += 1
    return result, applied


def refine_boundaries(segments, paths, embeddings, options, checked, model_cache, cache):
    candidates = {s.id: boundary_options(s, paths[s.id], embeddings, options, checked) for s in segments}
    pairs = {pair for variants in candidates.values() for option in variants for pair in option.pairs}
    settings = options["reranker"]
    scores = score_translations(pairs, settings | settings["refine_boundaries"], model_cache,
                                cache.with_name("edition_boundaries.npz"))
    result = {}
    count = 0
    for segment in segments:
        sid = segment.id
        result[sid], applied = apply_boundary_options(segment, paths[sid], candidates[sid], scores)
        count += applied
    print(f"Long Thư chỉnh ranh giới {count} đoạn ghép", flush=True)
    return result


def rerank_editions(segments, embeddings, options, model_cache, cache):
    """Check shortlisted spans against the full bilingual content before linking."""
    ratio, _ = estimate_parameters([("".join(u.text for u in s.han), join_lines(s.viet)) for s in segments])
    choices = {s.id: rerank_candidates(s, ratio, embeddings, options) for s in segments}
    settings = options["reranker"]
    pairs = {pair for group in choices.values() for _, pair, _ in group}
    print(f"Long Thư kiểm tra {len(pairs)} cặp ứng viên trên {len(segments)} đoạn", flush=True)
    checked = score_translations(pairs, settings, model_cache, cache)
    paths = {s.id: reranked_links(s, choices[s.id], checked, settings) for s in segments}
    if settings.get("recover_gaps"):
        paths = recover_gaps(segments, paths, checked, settings, model_cache, cache)
    if settings.get("refine_boundaries"):
        paths = refine_boundaries(segments, paths, embeddings, options, checked, model_cache, cache)
    return paths
