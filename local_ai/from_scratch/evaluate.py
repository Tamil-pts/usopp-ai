"""Evaluate a checkpoint: held-out loss/perplexity plus a few sample generations.

Usage:
    python evaluate.py --ckpt runs/pretrain/ckpt.pt --tokenizer tokenizer --val data/packed/val.bin
"""
import argparse
import math

import numpy as np
import torch
from tokenizers import Tokenizer

from data import PackedTokenDataset
from model import GPT, GPTConfig


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ckpt", required=True)
    ap.add_argument("--tokenizer", required=True)
    ap.add_argument("--val", required=True, help="Packed val.bin from prepare_data.py")
    ap.add_argument("--batches", type=int, default=100)
    ap.add_argument("--batch-size", type=int, default=16)
    ap.add_argument("--prompts", nargs="*", default=["The GC30 group code"])
    args = ap.parse_args()

    device = "cuda" if torch.cuda.is_available() else "cpu"
    tok = Tokenizer.from_file(f"{args.tokenizer}/tokenizer.json")
    state = torch.load(args.ckpt, map_location=device)
    cfg = GPTConfig(**state["config"])
    model = GPT(cfg).to(device)
    model.load_state_dict(state["model"])
    model.eval()
    print(f"Loaded checkpoint from step {state['step']} ({model.num_params():,} params)")

    dtype = np.uint16 if cfg.vocab_size < 65536 else np.uint32
    val_set = PackedTokenDataset(args.val, cfg.block_size, dtype)
    losses = []
    with torch.no_grad():
        for _ in range(args.batches):
            x, y = val_set.get_batch(args.batch_size, device)
            _, loss = model(x, y)
            losses.append(loss.item())
    mean_loss = sum(losses) / len(losses)
    print(f"val loss: {mean_loss:.4f} | perplexity: {math.exp(min(mean_loss, 20)):.2f}")

    print("\nSample generations:")
    for prompt in args.prompts:
        ids = tok.encode(prompt).ids
        x = torch.tensor([ids], dtype=torch.long, device=device)
        out = model.generate(x, max_new_tokens=80, temperature=0.8, top_k=50)
        print(f"--- {prompt!r} ---\n{tok.decode(out[0].tolist())}\n")


if __name__ == "__main__":
    main()
