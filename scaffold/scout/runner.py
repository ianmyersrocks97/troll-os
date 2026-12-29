"""Run one quarantined ONNX model on trial cases, offline, in its own process.

    python -m scaffold.scout.runner <folder>     reads job.json, writes result.json

Weights are data for ONNX Runtime on the processor. No repository code, no pickle
and no custom operator library is ever loaded. Before the model is opened, this
process gives up sockets, new processes and writing outside its own folder.
It only reports what the model said; checks.py decides whether that was right.

ponytail: ONNX only. A safetensors file needs PyTorch and Transformers, which are
not pinned here, so the scout refuses such a model before downloading it.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

import numpy as np

from .specialist_runner import Unfit, chart, handwriting, language, prop, sound

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
THREADS = 4
_BANNED = ("socket.", "subprocess.", "os.system", "os.exec", "os.spawn", "os.posix_spawn", "os.fork", "os.startfile",
           "urllib.", "http.client.", "ftplib.", "smtplib.", "winreg.", "webbrowser.", "pickle.find_class",
           "os.symlink", "os.link", "os.kill", "ctypes.dlopen")
_CHANGES = {"os.remove": 1, "os.rmdir": 1, "os.rename": 2, "os.mkdir": 1, "shutil.rmtree": 1, "os.truncate": 1, "os.chmod": 1}


def seal(folder):
    """No way back: an audit hook cannot be removed. Native code is not covered; the job limits hold that."""
    home = os.path.realpath(folder)

    def inside(path):
        return isinstance(path, (str, bytes, os.PathLike)) and os.path.realpath(os.fsdecode(path)).startswith(home + os.sep)

    def hook(event, args):
        if event.startswith(_BANNED):
            raise PermissionError("trial_sealed: " + event)
        if event in _CHANGES and not all(inside(p) for p in args[:_CHANGES[event]]):
            raise PermissionError("trial_sealed: " + event)
        if event == "open" and args[0] is not None and not isinstance(args[0], int):
            mode, flags = args[1], args[2] or 0
            writes = any(c in mode for c in "wax+") if isinstance(mode, str) else flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT)
            if writes and not inside(args[0]):
                raise PermissionError("trial_sealed: write")
    sys.addaudithook(hook)


def softmax(x):
    e = np.exp(x - x.max(-1, keepdims=True))
    return e / e.sum(-1, keepdims=True)


class Model:
    def __init__(self, folder, *, graph=None):
        import onnxruntime as ort

        self.folder = Path(folder)
        options = ort.SessionOptions()
        options.intra_op_num_threads = THREADS
        options.log_severity_level = 3
        weights = sorted(self.folder.rglob(graph or "*.onnx"))
        if len(weights) != 1:
            raise Unfit("The trial expects one ONNX file.")
        self.session = ort.InferenceSession(str(weights[0]), options, providers=["CPUExecutionProvider"])
        self.inputs = {i.name: i for i in self.session.get_inputs()}
        self.outputs = [o.name for o in self.session.get_outputs()]
        self.config = self.read("config.json")

    def read(self, name):
        path = next(iter(sorted(self.folder.rglob(name))), None)
        value = json.loads(path.read_text(encoding="utf-8")) if path else {}
        return value if isinstance(value, dict) else {}

    def labels(self):
        found = self.config.get("id2label")
        if not isinstance(found, dict) or not all(str(k).isdigit() for k in found):
            raise Unfit("The model does not say what its labels mean.")
        return {int(k): str(v) for k, v in found.items()}

    def tokenizer(self):
        from tokenizers import Tokenizer

        path = next(iter(sorted(self.folder.rglob("tokenizer.json"))), None)
        if path is None:
            raise Unfit("The model has no ready-made tokenizer file.")
        made = Tokenizer.from_file(str(path))
        made.no_padding()
        made.enable_truncation(512)
        return made

    def run(self, **feed):
        """Only inputs this model declares are sent, in the number type it declares."""
        kinds = {"tensor(int64)": np.int64, "tensor(int32)": np.int32, "tensor(float)": np.float32,
                 "tensor(float16)": np.float16, "tensor(bool)": np.bool_}
        if missing := set(self.inputs) - set(feed):
            raise Unfit("The model wants inputs this trial does not have: " + ", ".join(sorted(missing))[:80] + ".")
        ready = {n: np.asarray(feed[n]).astype(kinds[i.type]) for n, i in self.inputs.items() if i.type in kinds}
        if len(ready) != len(self.inputs):
            raise Unfit("The model wants a kind of number this trial does not support.")
        return dict(zip(self.outputs, self.session.run(None, ready)))

    def text(self, encoded):
        return self.run(input_ids=[encoded.ids], attention_mask=[encoded.attention_mask], token_type_ids=[encoded.type_ids])

    def picture(self, path, height=None, width=None, short=None, long=None):
        """The usual picture preparation, with the model's own published numbers. Returns pixels and the picture's size."""
        from PIL import Image

        made = self.read("preprocessor_config.json")
        with Image.open(path) as opened:
            image = opened.convert("RGB")
        w, h = image.size
        if short:
            scale = min(short / min(w, h), long / max(w, h))
            height, width = round(h * scale), round(w * scale)
        image = image.resize((width, height), Image.Resampling.BICUBIC)
        x = np.asarray(image, np.float32) * made.get("rescale_factor", 1 / 255)
        mean = made.get("image_mean") or [.485, .456, .406]
        std = made.get("image_std") or [.229, .224, .225]
        return ((x - np.float32(mean)) / np.float32(std)).transpose(2, 0, 1)[None], (w, h)


def _word_tokens(model, tokenizer, words):
    """Per-word label scores: the first token of a word speaks for names, the last for the mark after it."""
    encoded = tokenizer.encode(words, is_pretokenized=True)
    scores = softmax(model.text(encoded)[model.outputs[0]][0].astype(np.float64))
    first, last = {}, {}
    for position, word in enumerate(encoded.word_ids):
        if word is not None:
            first.setdefault(word, scores[position])
            last[word] = scores[position]
    if len(first) != len(words):
        raise Unfit("The model's tokenizer skipped a word.")
    return first, last


def _mark(label):
    low = label.casefold()
    for name, mark in (("question", "?"), ("exclam", "!"), ("comma", ","), ("period", "."), ("full_stop", "."),
                       ("fullstop", "."), ("colon", ":"), ("dash", "-"), ("hyphen", "-")):
        if name in low:
            return mark
    tail = label[-1:]
    if tail in ".,?!:;-":
        return tail
    if low in ("0", "o", "none", "no_punct", "label_0") or re.fullmatch(r"[ou0]{1,2}|lower|upper|cap", low):
        return ""
    raise Unfit("The model does not say which mark each label means.")


def punctuation(model, case):
    marks = {i: _mark(v) for i, v in model.labels().items()}
    if not {".", ",", "?"} <= set(marks.values()):
        raise Unfit("The model cannot place full stops, commas and question marks.")
    words = case["text"].split()
    _, last = _word_tokens(model, model.tokenizer(), words)
    return " ".join(w + marks.get(int(last[i].argmax()), "") for i, w in enumerate(words))


def names(model, case):
    labels, words = model.labels(), re.findall(r"\w+|[^\w\s]", case["text"])
    first, _ = _word_tokens(model, model.tokenizer(), words)
    found, open_kind = [], ""
    for i, word in enumerate(words):
        begin, _, kind = labels[int(first[i].argmax())].rpartition("-")
        kind = "" if not begin and kind.upper() == "O" else kind.upper()[:3]
        if kind and kind == open_kind and begin.upper() != "B":
            found[-1][1] += " " + word
        elif kind:
            found.append([kind, word])
        open_kind = kind
    return found


def sorting(model, case):
    entails = [i for i, v in model.labels().items() if re.match(r"entail", v, re.I)]
    if len(entails) != 1:
        raise Unfit("The model does not mark which score means “this fits”.")
    tokenizer = model.tokenizer()
    scores = [model.text(tokenizer.encode(case["text"], f"This message is about {x}."))[model.outputs[0]][0][entails[0]]
              for x in case["labels"]]
    return [float(v) for v in softmax(np.asarray(scores, np.float64))]


def passage(model, case):
    encoded = model.tokenizer().encode(case["question"], case["text"])
    said = model.text(encoded)
    start = next((v for k, v in said.items() if "start" in k), None)
    end = next((v for k, v in said.items() if "end" in k), None)
    if start is None or end is None:
        raise Unfit("The model does not point at a start and an end.")
    start, end = start[0].astype(np.float64), end[0].astype(np.float64)
    inside = [i for i, part in enumerate(encoded.sequence_ids) if part == 1]
    score, a, b = max((start[i] + end[j], i, j) for i in inside for j in inside if i <= j < i + 30)
    if start[0] + end[0] >= score:   # SQuAD 2 models put "no answer" on the first token
        return None
    return [encoded.offsets[a][0], encoded.offsets[b][1]]


def tables(model, case):
    size = model.read("preprocessor_config.json").get("size")
    size = size if isinstance(size, dict) else {}
    pixels, (w, h) = model.picture(case["image"], short=size.get("shortest_edge", 800), long=size.get("longest_edge", 1000))
    want = model.inputs.get("pixel_mask")
    mask = [d if isinstance(d, int) else pixels.shape[i + 1] for i, d in enumerate(want.shape)][1:] if want else [1, 1]
    said = model.run(pixel_values=pixels, pixel_mask=np.ones([1, *mask]))
    if "pred_logits" in said:   # the name in the original DETR code; Transformers calls it logits
        said.setdefault("logits", said["pred_logits"])
    if not {"logits", "pred_boxes"} <= set(said):
        gives = ", ".join(f"{re.sub(r'[^A-Za-z0-9_.-]', '?', k)[:30]} {list(v.shape)}" for k, v in said.items())
        raise Unfit(f"The model does not return boxes in the usual form. It returns: {gives[:200]}.")
    labels, found = model.labels(), []
    for row, (cx, cy, bw, bh) in zip(softmax(said["logits"][0].astype(np.float64))[:, :-1], said["pred_boxes"][0]):
        if row.max() >= .7:
            found.append({"label": labels.get(int(row.argmax()), "?"), "score": float(row.max()),
                          "box": [float((cx - bw / 2) * w), float((cy - bh / 2) * h), float((cx + bw / 2) * w), float((cy + bh / 2) * h)]})
    return found


def depth(model, case):
    want = model.inputs.get("pixel_values")
    side = [d if isinstance(d, int) else 518 for d in want.shape[2:]] if want else [518, 518]
    pixels, (w, h) = model.picture(case["image"], height=side[0], width=side[1])
    plane = np.squeeze(model.run(pixel_values=pixels)[model.outputs[0]]).astype(np.float64)
    if plane.ndim != 2:
        raise Unfit("The model does not return one depth picture.")
    near = -1 if _metric(model.config) else 1   # a metric model gives distance, so near is small
    return [float(near * plane[min(int(y / h * plane.shape[0]), plane.shape[0] - 1), min(int(x / w * plane.shape[1]), plane.shape[1] - 1)])
            for x, y in case["points"]]


def _metric(config):
    return config.get("depth_estimation_type") == "metric"


def style(model, case):
    tokenizer = model.tokenizer()
    pad = tokenizer.token_to_id("<|endoftext|>")
    if pad is None:
        raise Unfit("The model does not use the usual picture-and-text tokenizer.")
    tokenizer.enable_truncation(77)
    texts = [tokenizer.encode(f"a picture in {x} style") for x in case["labels"]]
    longest = max(len(t.ids) for t in texts)
    ids = [t.ids + [pad] * (longest - len(t.ids)) for t in texts]
    mask = [t.attention_mask + [0] * (longest - len(t.ids)) for t in texts]
    pixels, _ = model.picture(case["image"], height=224, width=224)
    said = model.run(input_ids=ids, attention_mask=mask, pixel_values=pixels)
    if "logits_per_image" not in said:
        raise Unfit("The model does not compare a picture with words.")
    return [float(v) for v in softmax(said["logits_per_image"][0].astype(np.float64))]


CHECKS = {"language": language, "sound": sound, "prop": prop, "chart": chart, "handwriting": handwriting,
          "punctuation": punctuation, "names": names, "sorting": sorting, "passage": passage,
          "tables": tables, "structure": tables, "depth": depth, "style": style}


def main(folder):
    folder = Path(folder)
    job = json.loads((folder / "job.json").read_text(encoding="utf-8"))
    import onnxruntime, PIL.Image, tokenizers  # noqa: E401,F401 - native libraries load before the seal
    onnxruntime.disable_telemetry_events()
    PIL.Image.init()
    seal(folder)
    try:
        started = time.perf_counter()
        if job["check"] in ("handwriting", "chart"):
            model = Model(job["model"], graph="encoder_model.onnx")
            model.decoder = Model(job["model"], graph="decoder_model.onnx")
        else:
            model = Model(job["model"])
        answers = []
        opened = time.perf_counter() - started
        for case in job["cases"]:
            started = time.perf_counter()
            answers.append({"case_id": case["id"], "said": CHECKS[job["check"]](model, case),
                            "latency_s": time.perf_counter() - started})
        result = {"ok": True, "answers": answers, "open_s": opened}
    except Unfit as exc:
        result = {"ok": False, "error": str(exc)}
    except Exception as exc:  # noqa: BLE001 - whatever a stranger's model does, it is a failed trial
        result = {"ok": False, "error": f"The model could not be run ({type(exc).__name__})."}
    (folder / "result.json").write_text(json.dumps(result), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1])
