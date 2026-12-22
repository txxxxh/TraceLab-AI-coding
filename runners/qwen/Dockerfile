FROM pytorch/pytorch:2.6.0-cuda12.6-cudnn9-runtime
COPY *.whl /wheels/
RUN pip install --no-index --no-deps /wheels/*.whl && python -c "from peft import LoraConfig; from transformers import Qwen2ForCausalLM; from evalplus.eval import untrusted_check; from evalplus.gen.util import trusted_exec"
ENV HF_HUB_OFFLINE=1 TOKENIZERS_PARALLELISM=false OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 PYTHONUNBUFFERED=1
