"""Instruction fine-tuning (SFT) on top of a pretrained checkpoint.

Continues training the SAME model produced by pretrain.py, on
(prompt, response) pairs, with the loss computed only on the response
tokens (the prompt is masked out so the model isn't penalized for not
"predicting" the question).

Input format - a JSONL file, one example per line:
    {"prompt": "Explain GC30 group code 56.", "response": "Group code 56 is ..."}

Usage:
    python sft_train.py --init-ckpt runs/pretrain/ckpt.pt --tokenizer tokenizer \
        --data data/sft/train.jsonl --out runs/sft --max-steps 1000 --max-lr 5e-5
"""
import argparse
import json
import os
import random

import torch
from tokenizers import Tokenizer

from model import GPT, GPTConfig


def load_examples(path: str, tok: Tokenizer, block_size: int) -> list[dict]:
    user_id = tok.token_to_id("<|user|>")
    assistant_id = tok.token_to_id("<|assistant|>")
    eos_id = tok.token_to_id("<eos>")
    examples = []
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            prompt_ids = [user_id] + tok.encode(row["prompt"]).ids
            response_ids = [assistant_id] + tok.encode(row["response"]).ids + [eos_id]
            ids = (prompt_ids + response_ids)[:block_size]
            mask = ([0] * len(prompt_ids) + [1] * len(response_ids))[:block_size]
            if len(ids) < 2:
                continue
            examples.append({"ids": ids, "mask": mask})
    return examples


def make_batch(examples: list[dict], batch_size: int, block_size: int, pad_id: int, device: str):
    chosen = random.sample(examples, min(batch_size, len(examples)))
    x = torch.full((len(chosen), block_size), pad_id, dtype=torch.long)
    y = torch.full((len(chosen), block_size), pad_id, dtype=torch.long)
    mask = torch.zeros((len(chosen), block_size), dtype=torch.float)
    for row, ex in enumerate(chosen):
        ids, m = ex["ids"], ex["mask"]
        n = len(ids) - 1
        x[row, :n] = torch.tensor(ids[:-1])
        y[row, :n] = torch.tensor(ids[1:])
        mask[row, :n] = torch.tensor(m[1:], dtype=torch.float)
    return x.to(device), y.to(device), mask.to(device)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--init-ckpt", required=True, help="Pretrained checkpoint from pretrain.py")
    ap.add_argument("--tokenizer", required=True)
    ap.add_argument("--data", required=True, help="JSONL file of {prompt, response}")
    ap.add_argument("--out", default="runs/sft/ckpt.pt")
    ap.add_argument("--batch-size", type=int, default=8)
    ap.add_argument("--max-steps", type=int, default=1000)
    ap.add_argument("--max-lr", type=float, default=5e-5)
    ap.add_argument("--warmup-steps", type=int, default=50)
    ap.add_argument("--weight-decay", type=float, default=0.0)
    ap.add_argument("--grad-clip", type=float, default=1.0)
    args = ap.parse_args()

    device = "cuda" if torch.cuda.is_available() else "cpu"
    tok = Tokenizer.from_file(f"{args.tokenizer}/tokenizer.json")
    pad_id = tok.token_to_id("<pad>")

    state = torch.load(args.init_ckpt, map_location=device)
    cfg = GPTConfig(**state["config"])
    model = GPT(cfg).to(device)
    model.load_state_dict(state["model"])
    print(f"Loaded pretrained checkpoint from {args.init_ckpt} (step {state['step']})")

    examples = load_examples(args.data, tok, cfg.block_size)
    print(f"Loaded {len(examples)} instruction examples")
    if not examples:
        raise SystemExit("No training examples found.")

    optimizer = model.configure_optimizer(args.weight_decay, args.max_lr, (0.9, 0.95))
    model.train()
    for step in range(1, args.max_steps + 1):
        lr = args.max_lr * min(1.0, step / args.warmup_steps) if step <= args.warmup_steps else args.max_lr
        for group in optimizer.param_groups:
            group["lr"] = lr

        x, y, mask = make_batch(examples, args.batch_size, cfg.block_size, pad_id, device)
        optimizer.zero_grad(set_to_none=True)
        _, loss = model(x, y, loss_mask=mask)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), args.grad_clip)
        optimizer.step()

        if step % 10 == 0:
            print(f"sft step {step}/{args.max_steps} | loss {loss.item():.4f} | lr {lr:.2e}")

    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    torch.save({"model": model.state_dict(), "step": step, "config": cfg.__dict__}, args.out)
    print(f"Saved instruction-tuned checkpoint to {args.out}")


if __name__ == "__main__":
    main()
