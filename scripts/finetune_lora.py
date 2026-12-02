"""Fine-tune an open-weight base model (default: Qwen2.5-1.5B-Instruct) on the TravelOps-LM corpus with LoRA.

This is the "scale-up" path for TravelOps-LM: the same synthetic travel-operations
instruction data (``data/lm/train.jsonl``) and the same prompt format, applied to a larger
pretrained model so it can also handle free-form travel language. The resulting adapter can
be merged and served through Ollama, which the LLM router picks up automatically
(``OLLAMA_HOST`` / ``OLLAMA_MODEL``).

Requirements (GPU strongly recommended):
    pip install "torch>=2.3" "transformers>=4.44" "peft>=0.12" "datasets>=2.20" "accelerate>=0.33"

Usage:
    python scripts/finetune_lora.py --base Qwen/Qwen2.5-1.5B-Instruct --epochs 1 --out ml/models/travelops_lm_qwen_lora
    python scripts/finetune_lora.py --merge --out ml/models/travelops_lm_qwen_lora   # merge adapter for serving
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def format_record(r: dict) -> str:
    return f"<|task:{r['task']}|>\n{r['prompt']}\n<|assistant|>\n{r['target']}<|end|>"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="Qwen/Qwen2.5-1.5B-Instruct")
    ap.add_argument("--data", default="data/lm/train.jsonl")
    ap.add_argument("--out", default="ml/models/travelops_lm_qwen_lora")
    ap.add_argument("--epochs", type=float, default=1.0)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--rank", type=int, default=16)
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--max-len", type=int, default=256)
    ap.add_argument("--merge", action="store_true", help="merge an existing adapter into the base model")
    args = ap.parse_args()

    import torch
    from peft import LoraConfig, PeftModel, get_peft_model
    from transformers import AutoModelForCausalLM, AutoTokenizer, DataCollatorForLanguageModeling, Trainer, TrainingArguments

    out = Path(args.out)
    tok = AutoTokenizer.from_pretrained(args.base)
    tok.pad_token = tok.pad_token or tok.eos_token
    tok.add_special_tokens({"additional_special_tokens": ["<|assistant|>", "<|end|>", "<|task:understand|>", "<|task:triage|>", "<|task:policy|>", "<|task:tool_call|>"]})

    if args.merge:
        base = AutoModelForCausalLM.from_pretrained(args.base, torch_dtype=torch.bfloat16)
        base.resize_token_embeddings(len(tok))
        merged = PeftModel.from_pretrained(base, out).merge_and_unload()
        merged.save_pretrained(out / "merged")
        tok.save_pretrained(out / "merged")
        print(f"merged model saved to {out / 'merged'} — convert with llama.cpp and `ollama create travelops-lm -f Modelfile`")
        return

    from datasets import Dataset

    recs = [json.loads(line) for line in Path(args.data).read_text().splitlines()]
    ds = Dataset.from_list([{"text": format_record(r)} for r in recs])
    ds = ds.map(lambda b: tok(b["text"], truncation=True, max_length=args.max_len), batched=True, remove_columns=["text"])

    model = AutoModelForCausalLM.from_pretrained(args.base, torch_dtype=torch.bfloat16 if torch.cuda.is_available() else torch.float32)
    model.resize_token_embeddings(len(tok))
    model = get_peft_model(model, LoraConfig(r=args.rank, lora_alpha=args.rank * 2, lora_dropout=0.05, target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"], task_type="CAUSAL_LM"))
    model.print_trainable_parameters()

    trainer = Trainer(
        model=model,
        args=TrainingArguments(output_dir=str(out), num_train_epochs=args.epochs, per_device_train_batch_size=args.batch, gradient_accumulation_steps=2, learning_rate=args.lr, lr_scheduler_type="cosine", warmup_ratio=0.03, logging_steps=20, save_strategy="epoch", bf16=torch.cuda.is_available(), report_to=[]),
        train_dataset=ds,
        data_collator=DataCollatorForLanguageModeling(tok, mlm=False),
    )
    trainer.train()
    model.save_pretrained(out)
    tok.save_pretrained(out)
    print(f"LoRA adapter saved to {out}")


if __name__ == "__main__":
    main()
