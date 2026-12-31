# Inference on a Mac mini

The offline example uses the existing Node engine and Python packages. Optional models run on the host. Keep caches and model environments outside this checkout. Set variables in the shell that starts FastAPI.

## Tesseract and Ollama

Install Tesseract with `brew install tesseract`. Select Tesseract OCR and query all or a literal token. No Python OCR package is required.

Use a running local Ollama server on port 11434. Check `ollama list` and `ollama show MODEL` for vision support. The measured machine already had a quantized qwen4:35b-a3b-nvfp4 model. Set the following only for installed models.

~~~sh
export RAIL_LENS_OLLAMA_MODEL=qwen4:35b-a3b-nvfp4
export RAIL_LENS_CHAT_MODEL="$RAIL_LENS_OLLAMA_MODEL"
# Optional, after installing the embedding model
export RAIL_LENS_EMBED_MODEL=embeddinggemma
~~~

Ollama manages load and cache lifetime. Its vision calls use structured JSON and temperature zero. Text embeddings are stored per model. MLX is not a direct runtime dependency. A local server must implement the Ollama contracts to use these adapters. No native MLX port or quantized VLX conversion was evaluated.

## VLX-Seek 1.5 experimental

Read [upstream](https://github.com/om-ai-lab/VLX-Seek), [the checkpoint](https://huggingface.co/omlab/VLX-Seek-1.5-10B) and [OmAI Model License v1.0](https://github.com/om-ai-lab/VLX-Seek/blob/main/LICENSE) first. Section 5 limits commercial use at annual revenue of US$10 million or above without a separate license. Check redistribution terms and [WeDetect](https://huggingface.co/fushh7/WeDetect) separately. No weights or upstream implementation are bundled.

~~~sh
export RAIL_VLX_DIR="$HOME/Models/rail-vlx"
export RAIL_VLX_DEVICE=mps
git clone https://github.com/om-ai-lab/VLX-Seek "$RAIL_VLX_DIR"
(
  cd "$RAIL_VLX_DIR" || exit 1
  git checkout af68165b1d5226bb3091698b923d82f49abfec3b
  uv venv --python 3.12
  uv pip install -r requirements_mac.txt
  HF_HUB_DISABLE_XET=1 .venv/bin/hf download omlab/VLX-Seek-1.5-10B \
    --revision dd327bfb5866273e7c80e049ed7e14dff3e2a847 --local-dir resources/VLX-Seek-1.5-10B
  .venv/bin/hf download fushh7/WeDetect wedetect_base_uni.pth \
    --revision 3b9d0670cbf300d0b48f900ae87a6c4785d88939 --local-dir resources
)
uv run --locked python -m evaluation.v3.vision vlx-auto
~~~

The detector is optional for supplied boxes. Without them the official helper downloads it on first use if absent. Reserve space for roughly 20 GB of weights, the 414 MiB detector, packages and temporary downloads. The [upstream Mac path](https://github.com/om-ai-lab/VLX-Seek/blob/main/docs/inference.md) uses FP16, MPS SDPA and CPU ROIAlign. Run directly on macOS. Docker hosts PostgreSQL only. The tested 64 GiB machine ran both paths. A minimum RAM requirement was not established. The upstream environment pins PyTorch 2.10.0, torchvision 0.25.0 and Transformers 5.13.0. Rail Lens launches a lazy subprocess with a 180 s bound and releases memory on exit. This trades warm latency for isolation.

## Optional cross-encoder

Use the isolated Transformers environment above. Download only the listed model files.

~~~sh
export RAIL_RANK_PYTHON="$RAIL_VLX_DIR/.venv/bin/python"
export RAIL_RANK_MODEL="$RAIL_VLX_DIR/resources/reranker"
"$RAIL_VLX_DIR/.venv/bin/hf" download cross-encoder/ms-marco-MiniLM-L-6-v2 \
 config.json model.safetensors special_tokens_map.json tokenizer.json tokenizer_config.json vocab.txt \
 --revision 233902d25c440f23af6f7d6e94d2946bac0bee0a --local-dir "$RAIL_RANK_MODEL"
~~~

Restart FastAPI after changing environment variables. A two-passage smoke test ran locally. The paired results use no reranker. This generic relevance model has no authority to select engineering limits.
