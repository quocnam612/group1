"""Insert source-preserving Han boundaries with a pinned pretrained tagger."""
from __future__ import annotations

from dataclasses import replace
import json

from ocr import ROOT
from pages import save_json
from .normalize import is_han, han_len
from .segments import split_han_units


def predict_boundaries(texts, options):
    import torch
    from transformers import AutoModelForTokenClassification, AutoTokenizer

    model_id, revision = options["model"], options["revision"]
    hub = ROOT / ".cache/ocr/huggingface/hub"
    tokenizer = AutoTokenizer.from_pretrained(model_id, revision=revision, use_fast=True, cache_dir=hub)
    model = AutoModelForTokenClassification.from_pretrained(
        model_id, revision=revision, use_safetensors=True, cache_dir=hub
    ).eval()
    torch.set_num_threads(2)
    device = options.get("device", "cpu")
    model = model.to(device)
    results = []
    for start in range(0, len(texts), 12):
        batch = texts[start:start+12]
        encoded = tokenizer(batch, padding=True, return_tensors="pt", return_offsets_mapping=True)
        offsets = encoded.pop("offset_mapping").tolist()
        if encoded["input_ids"].shape[1] > model.config.max_position_embeddings:
            raise ValueError("Punctuation segment exceeds the tagger context window")
        with torch.inference_mode():
            probabilities = model(**encoded.to(device)).logits.softmax(-1)
            confidences, labels = (tensor.cpu().tolist() for tensor in probabilities.max(-1))
        for text, spans, scores, predictions in zip(batch, offsets, confidences, labels, strict=True):
            proposals = []
            for (left, right), score, label_id in zip(spans, scores, predictions, strict=True):
                label = model.config.id2label[label_id]
                if right == left + 1 and is_han(text[left]) and label in "。！？；" and label:
                    proposals.append((right, label, round(score, 6)))
            results.append(proposals)
    return results


def add_boundaries(text, predictions, min_confidence, min_han=4):
    legal = []
    last = 0
    for index, label, confidence in predictions:
        if confidence < min_confidence or len(text) - index < min_han or index - last < min_han:
            continue
        if not 0 < index < len(text) or not is_han(text[index-1]) or not is_han(text[index]):
            continue
        legal.append((index, label))
        last = index
    parts = []
    start = 0
    for index, label in legal:
        parts.extend((text[start:index], label))
        start = index
    parts.append(text[start:])
    result = "".join(parts)
    if "".join(c for c in text if is_han(c)) != "".join(c for c in result if is_han(c)):
        raise ValueError("Punctuation changed the Han character stream")
    return result


def refine_segments(segments, options, cache):
    targets = [(i, j, unit.text) for i, segment in enumerate(segments)
               for j, unit in enumerate(segment.han)
               if not segment.verse and han_len(unit.text) >= options["min_han"]]
    texts = [text for _, _, text in targets]
    if cache.is_file():
        saved = json.loads(cache.read_text(encoding="utf-8"))
    else:
        saved = {}
    key = {k: options[k] for k in ("model", "revision")}
    if saved.get("model") == key and saved.get("texts") == texts:
        predictions = saved["predictions"]
    else:
        predictions = predict_boundaries(texts, options) if texts else []
        save_json(cache, {"model": key, "texts": texts, "predictions": predictions})

    new_units = {}
    inserted = 0
    split_segments = set()
    for (i, j, text), boundaries in zip(targets, predictions, strict=True):
        revised = add_boundaries(text, boundaries, options["confidence"])
        if revised == text:
            continue
        unit = segments[i].han[j]
        units = split_han_units([replace(unit, text=revised)], False)
        if len(units) > 1:
            new_units[i, j] = units
            inserted += len(units)-1
            split_segments.add(i)
    result = []
    for i, segment in enumerate(segments):
        han = [part for j, unit in enumerate(segment.han) for part in new_units.get((i, j), [unit])]
        result.append(replace(segment, han=han))
    return result, {"segments_split": len(split_segments), "added_boundaries": inserted, "model": key,
                    "confidence": options["confidence"],
                    "boundaries_by_segment": {segments[i].id: sum(len(parts)-1
                        for (index, _), parts in new_units.items() if index == i) for i in sorted(split_segments)}}
