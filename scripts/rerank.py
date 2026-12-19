"""Local files only. Input is a JSON query and bounded passages, output one logit per passage."""

import json
import sys
import torch
from transformers import AutoModelForSequenceClassification, AutoTokenizer

root = sys.argv[1]
query, passages = json.load(sys.stdin)
tokenizer = AutoTokenizer.from_pretrained(root, local_files_only=True)
model = AutoModelForSequenceClassification.from_pretrained(
    root, local_files_only=True, use_safetensors=True
).eval()
inputs = tokenizer(
    [query] * len(passages), passages, truncation=True, max_length=512, padding=True, return_tensors="pt"
)
with torch.inference_mode():
    print(json.dumps(model(**inputs).logits.flatten().tolist(), allow_nan=False))
