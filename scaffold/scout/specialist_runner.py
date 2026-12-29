"""CPU-only adapters run inside Scout's sealed child. No model code, plugins or downloads."""
from __future__ import annotations

import math
import re

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .specialist_cases import table, wav

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"


class Unfit(ValueError):
    """The model does not have the shape this trial needs. Safe to show."""


def _probabilities(values):
    v = np.asarray(values, dtype=np.float64)
    if v.ndim != 1 or len(v) < 2 or not np.isfinite(v).all():
        raise Unfit("The model did not produce usable scores.")
    v = np.exp(v - v.max())
    return v / v.sum()


def _fbank(x, config):
    """AST. 25 ms frames, 10 ms hop, pre-emphasis and log mel banks, then padding."""
    bins, length = config.get("num_mel_bins", 128), config.get("max_length", 1024)
    if not (16 <= bins <= 256 and 100 <= length <= 2048):
        raise Unfit("The sound model expects a different time or frequency range.")
    rows = np.lib.stride_tricks.sliding_window_view(x, 400)[::160][:length]
    rows = rows - rows.mean(axis=1, keepdims=True)
    rows = (rows - .97 * np.pad(rows[:, :-1], ((0, 0), (1, 0)), mode="edge")) * np.hanning(400)
    power = np.abs(np.fft.rfft(rows, n=512)) ** 2
    hz = np.fft.rfftfreq(512, 1 / 16000)
    bands = np.linspace(math.log1p(20 / 700), math.log1p(8000 / 700), bins + 2)
    position = (np.log1p(hz / 700) - bands[0]) / (bands[1] - bands[0])
    filters = np.maximum(0, 1 - np.abs(position[:, None] - np.arange(1, bins + 1)))
    features = np.log(np.maximum(power @ filters, np.finfo(np.float32).eps))
    features = np.pad(features, ((0, length - len(features)), (0, 0)))
    if config.get("do_normalize", True):
        features = (features - config.get("mean", -4.2677393)) / (2 * config.get("std", 4.5689974))
    return features


def _classify(model, signal):
    if np.max(np.abs(signal)) < .002:
        return None
    settings = model.read("preprocessor_config.json")
    if settings.get("sampling_rate", 16000) != 16000 or "input_values" not in model.inputs:
        raise Unfit("Use a 16 kHz audio classifier with input_values.")
    if model.config.get("model_type") == "audio-spectrogram-transformer":
        values = _fbank(signal, settings)
    else:
        values = signal
        if settings.get("do_normalize", True):
            values = (signal - signal.mean()) / math.sqrt(signal.var() + 1e-7)
    logits = model.run(input_values=values[None], attention_mask=np.ones((1, len(signal))))["logits"][0]
    scores = _probabilities(logits)
    if model.config.get("problem_type") == "multi_label_classification" or model.config.get("model_type") == "audio-spectrogram-transformer":
        scores = 1 / (1 + np.exp(-np.clip(logits, -60, 60)))
    labels = model.labels()
    if set(labels) != set(range(len(scores))) or any(re.fullmatch("LABEL_[0-9]+", label, re.I) for label in labels.values()):
        raise Unfit("Choose a model with named labels.")
    top, second = np.argsort(-scores)[:2]
    return labels[top] if scores[top] >= .65 and scores[top] - scores[second] >= .15 else None


def _signal(case):
    return np.frombuffer(wav(case["audio"]), dtype="<i2").astype(np.float32) / 32768


def language(model, case):
    x = _signal(case)
    # Each roughly two-second segment needs to agree. Silence and uncertain/mixed clips defer.
    labels = {_classify(model, part) for part in np.array_split(x, max(1, round(len(x) / 32000)))}
    return labels.pop() if len(labels) == 1 else None


def sound(model, case):
    x = _signal(case)
    labels = []
    for start in range(0, len(x), 16000):
        part = x[start:start + 16000]
        label = _classify(model, part) if len(part) >= 400 else None
        labels.append(None if label and label.casefold() in ("silence", "speech", "talking") else label)
    return labels


def prop(model, case):
    """One OWL-ViT query. Drop nearby duplicate detections and restrict boxes to the image."""
    from .checks import _overlap

    conf = model.config
    side = conf.get("vision_config", {}).get("image_size", 768)
    length = conf.get("text_config", {}).get("max_position_embeddings", 16)
    if not 32 <= side <= 1280 or not 3 <= length <= 128:
        raise Unfit("This detector expects an unsupported image or text size.")
    tokens = model.tokenizer().encode("a photo of " + case["query"])
    if len(tokens.ids) > length:
        raise Unfit("Use fewer words to name the object.")
    padding = [0] * (length - len(tokens.ids))
    pixels, (w, h) = model.picture(case["image"], height=side, width=side)
    out = model.run(pixel_values=pixels, input_ids=[tokens.ids + padding], attention_mask=[tokens.attention_mask + padding])
    logits, boxes = out["logits"][0], out["pred_boxes"][0]
    if logits.shape != (len(boxes), 1) or boxes.shape != (len(boxes), 4) or not np.isfinite(logits).all() or not np.isfinite(boxes).all():
        raise Unfit("This detector did not return one score per box.")
    scores = 1 / (1 + np.exp(-np.clip(logits[:, 0], -60, 60)))
    found = []
    for i in np.argsort(-scores):
        if scores[i] < .3 or len(found) == 20:
            break
        cx, cy, bw, bh = map(float, boxes[i])
        bounds = [max(0, (cx - bw/2)*w), max(0, (cy - bh/2)*h), min(w, (cx + bw/2)*w), min(h, (cy + bh/2)*h)]
        if bounds[0] < bounds[2] and bounds[1] < bounds[3] and all(_overlap(bounds, item["box"]) < .5 for item in found):
            found.append({"box": bounds, "score": float(scores[i])})
    return found


def _decode(model, limit, mask=None, **inputs):
    """Greedy decoding for a plain encoder and full-prefix decoder, without a KV cache."""
    config = model.config
    start = config.get("decoder_start_token_id")
    eos = config.get("eos_token_id", config.get("decoder", {}).get("eos_token_id"))
    if type(start) is not int or type(eos) is not int:
        raise Unfit("The reader does not say how a line starts and ends.")
    tokens = [start]
    tokenizer = model.tokenizer()
    hidden = model.run(**inputs)["last_hidden_state"]
    mask = mask if mask is not None else np.ones(hidden.shape[:2])
    decoder = model.decoder
    for _ in range(limit):
        out = decoder.run(input_ids=[tokens], decoder_input_ids=[tokens], decoder_attention_mask=np.ones((1, len(tokens))),
                          encoder_hidden_states=hidden, encoder_attention_mask=mask)
        probs = _probabilities(out["logits"][0, -1])
        token = int(probs.argmax())
        if probs[token] < .5:
            return None
        if token == eos:
            return tokenizer.decode(tokens[1:], skip_special_tokens=True).strip() or None
        tokens.append(token)
    return None


def handwriting(model, case):
    size = model.read("preprocessor_config.json").get("size", 384)
    height, width = (size["height"], size["width"]) if isinstance(size, dict) else (size, size)
    if not (16 <= height <= 1024 and 16 <= width <= 2048):
        raise Unfit("This reader expects a different crop size.")
    pixels, _ = model.picture(case["image"], height=height, width=width)
    return _decode(model, 96, pixel_values=pixels)


def _patches(path, limit):
    """DePlot/Pix2Struct. Include its fixed reading instruction, then numbered 16 by 16 RGB patches."""
    if not 64 <= limit <= 2048:
        raise Unfit("This chart reader expects too many or too few patches.")
    with Image.open(path) as image:
        photo = image.convert("RGB")
    prompt = "Generate underlying data table of the figure below:"
    font = ImageFont.load_default(24)
    banner = Image.new("RGB", (round(font.getlength(prompt)) + 16, 48), "white")
    ImageDraw.Draw(banner).text((8, 8), prompt, fill="black", font=font)
    width = 960
    height = min(4096, max(16, round(photo.height * width / photo.width)))
    combined = Image.new("RGB", (width, height + 48), "white")
    combined.paste(banner.resize((width, 48)))
    combined.paste(photo.resize((width, height)), (0, 48))
    scale = math.sqrt(limit / (width * combined.height))
    rows, cols = max(1, int(combined.height * scale)), max(1, int(width * scale))
    image = combined.resize((16 * cols, 16 * rows), Image.Resampling.BILINEAR)
    x = np.asarray(image, dtype=np.float32)
    x = (x - x.mean()) / max(x.std(), 1 / math.sqrt(x.size))
    flat = x.reshape(rows, 16, cols, 16, 3).transpose(0, 2, 1, 3, 4).reshape(rows * cols, -1)
    patches = np.zeros((1, limit, 770), dtype=np.float32)
    patches[0, :len(flat), :2] = np.indices((rows, cols)).reshape(2, -1).T + 1
    patches[0, :len(flat), 2:] = flat
    return patches, (patches[:, :, 0] > 0).astype(np.int64)


def chart(model, case):
    limit = model.read("preprocessor_config.json").get("max_patches", 2048)
    patches, mask = _patches(case["image"], limit)
    raw = _decode(model, 256, mask=mask, flattened_patches=patches, attention_mask=mask)
    if not raw:
        return None
    rows = [[item.strip() for item in line.split("|")] for line in re.split(r"<0x0A>|\n", raw)]
    if rows[0][0].casefold() == "title":
        rows.pop(0)
    try:
        return table(rows)
    except ValueError:
        return None
