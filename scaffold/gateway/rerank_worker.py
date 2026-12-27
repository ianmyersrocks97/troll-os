"""Qwen3-Reranker-0.6B on CPU, run by an installed venv that already has torch + transformers (media_lane calls it).

  python rerank_worker.py <model dir> <job.json {query, documents}> <out.json>
"""
import json
import sys
from pathlib import Path

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

PREFIX = ('<|im_start|>system\nJudge whether the Document meets the requirements based on the Query and the Instruct provided. '
          'Note that the answer can only be "yes" or "no".<|im_end|>\n<|im_start|>user\n')
SUFFIX = "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"
INSTRUCT = "Given a web search query, retrieve relevant passages that answer the query"

model_dir, job_path, out_path = sys.argv[1:]
torch.set_num_threads(min(4, torch.get_num_threads()))
job = json.loads(Path(job_path).read_text(encoding="utf-8"))
tokenizer = AutoTokenizer.from_pretrained(model_dir, local_files_only=True)
model = AutoModelForCausalLM.from_pretrained(model_dir, local_files_only=True, use_safetensors=True).eval()
yes, no = (tokenizer.convert_tokens_to_ids(t) for t in ("yes", "no"))
scores = []
with torch.inference_mode():
    for document in job["documents"]:
        text = f"{PREFIX}<Instruct>: {INSTRUCT}\n<Query>: {job['query']}\n<Document>: {document}{SUFFIX}"
        ids = tokenizer(text, return_tensors="pt", add_special_tokens=False, truncation=True, max_length=8192)
        # Only the final yes/no logits contribute to the score. A full sequence
        # of vocabulary logits plus the generation cache can exhaust host RAM.
        logits = model(**ids, logits_to_keep=1, use_cache=False).logits[0, -1]
        scores.append(float(torch.softmax(torch.stack([logits[no], logits[yes]]), dim=0)[1]))
ranking = sorted(range(len(scores)), key=scores.__getitem__, reverse=True)
Path(out_path).write_text(json.dumps({"scores": scores, "ranking": ranking}), encoding="utf-8")
