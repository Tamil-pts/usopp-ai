"""Pretraining loop: next-token prediction over the packed corpus.

Single-GPU / CPU:
    python pretrain.py --data-dir data/packed --tokenizer tokenizer --out runs/pretrain

Multi-GPU (one machine, N GPUs):
    torchrun --standalone --nproc_per_node=N pretrain.py --data-dir data/packed --tokenizer tokenizer --out runs/pretrain
"""
import argparse
import math
import os
import time

import numpy as np
import torch
import torch.distributed as dist
from torch.nn.parallel import DistributedDataParallel as DDP
from tokenizers import Tokenizer

from data import PackedTokenDataset
from model import GPT, GPTConfig


def get_lr(step: int, warmup_steps: int, max_steps: int, max_lr: float, min_lr: float) -> float:
    if step < warmup_steps:
        return max_lr * (step + 1) / warmup_steps
    if step >= max_steps:
        return min_lr
    decay_ratio = (step - warmup_steps) / max(1, max_steps - warmup_steps)
    coeff = 0.5 * (1.0 + math.cos(math.pi * decay_ratio))
    return min_lr + coeff * (max_lr - min_lr)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--tokenizer", required=True)
    ap.add_argument("--out", default="runs/pretrain")
    ap.add_argument("--n-layer", type=int, default=4)
    ap.add_argument("--n-head", type=int, default=4)
    ap.add_argument("--n-embd", type=int, default=256)
    ap.add_argument("--block-size", type=int, default=256)
    ap.add_argument("--batch-size", type=int, default=16)
    ap.add_argument("--grad-accum", type=int, default=4)
    ap.add_argument("--max-steps", type=int, default=5000)
    ap.add_argument("--warmup-steps", type=int, default=200)
    ap.add_argument("--max-lr", type=float, default=3e-4)
    ap.add_argument("--min-lr", type=float, default=3e-5)
    ap.add_argument("--weight-decay", type=float, default=0.1)
    ap.add_argument("--grad-clip", type=float, default=1.0)
    ap.add_argument("--eval-every", type=int, default=250)
    ap.add_argument("--eval-iters", type=int, default=50)
    ap.add_argument("--resume", action="store_true")
    args = ap.parse_args()

    ddp = int(os.environ.get("RANK", -1)) != -1
    if ddp:
        dist.init_process_group(backend="gloo" if not torch.cuda.is_available() else "nccl")
        rank, world_size = dist.get_rank(), dist.get_world_size()
        local_rank = int(os.environ["LOCAL_RANK"])
        device = f"cuda:{local_rank}" if torch.cuda.is_available() else "cpu"
        if torch.cuda.is_available():
            torch.cuda.set_device(device)
        master = rank == 0
    else:
        rank, world_size, master = 0, 1, True
        device = "cuda" if torch.cuda.is_available() else "cpu"

    torch.manual_seed(1337 + rank)
    os.makedirs(args.out, exist_ok=True)

    tok = Tokenizer.from_file(os.path.join(args.tokenizer, "tokenizer.json"))
    vocab_size = tok.get_vocab_size()
    dtype = np.uint16 if vocab_size < 65536 else np.uint32

    train_set = PackedTokenDataset(os.path.join(args.data_dir, "train.bin"), args.block_size, dtype)
    val_set = PackedTokenDataset(os.path.join(args.data_dir, "val.bin"), args.block_size, dtype)

    cfg = GPTConfig(vocab_size=vocab_size, block_size=args.block_size,
                    n_layer=args.n_layer, n_head=args.n_head, n_embd=args.n_embd)
    model = GPT(cfg).to(device)
    if master:
        print(f"Model params (excl. embedding): {model.num_params():,}")

    ckpt_path = os.path.join(args.out, "ckpt.pt")
    step = 0
    optimizer = model.configure_optimizer(args.weight_decay, args.max_lr, (0.9, 0.95))
    if args.resume and os.path.exists(ckpt_path):
        state = torch.load(ckpt_path, map_location=device)
        model.load_state_dict(state["model"])
        optimizer.load_state_dict(state["optimizer"])
        step = state["step"]
        if master:
            print(f"Resumed from step {step}")

    raw_model = model
    if ddp:
        model = DDP(model, device_ids=[local_rank] if torch.cuda.is_available() else None)

    use_amp = torch.cuda.is_available()
    autocast_dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
    scaler = torch.amp.GradScaler("cuda", enabled=use_amp and autocast_dtype == torch.float16)

    @torch.no_grad()
    def estimate_val_loss() -> float:
        model.eval()
        losses = []
        for _ in range(args.eval_iters):
            x, y = val_set.get_batch(args.batch_size, device)
            with torch.autocast(device_type="cuda" if use_amp else "cpu", dtype=autocast_dtype, enabled=use_amp):
                _, loss = model(x, y)
            losses.append(loss.item())
        model.train()
        return sum(losses) / len(losses)

    model.train()
    t0 = time.time()
    while step < args.max_steps:
        lr = get_lr(step, args.warmup_steps, args.max_steps, args.max_lr, args.min_lr)
        for group in optimizer.param_groups:
            group["lr"] = lr

        optimizer.zero_grad(set_to_none=True)
        for micro in range(args.grad_accum):
            x, y = train_set.get_batch(args.batch_size, device)
            if ddp:
                model.require_backward_grad_sync = micro == args.grad_accum - 1
            with torch.autocast(device_type="cuda" if use_amp else "cpu", dtype=autocast_dtype, enabled=use_amp):
                _, loss = model(x, y)
                loss = loss / args.grad_accum
            scaler.scale(loss).backward()

        scaler.unscale_(optimizer)
        torch.nn.utils.clip_grad_norm_(model.parameters(), args.grad_clip)
        scaler.step(optimizer)
        scaler.update()
        step += 1

        if master and step % 10 == 0:
            dt = time.time() - t0
            print(f"step {step}/{args.max_steps} | train loss {loss.item() * args.grad_accum:.4f} | lr {lr:.2e} | {dt:.1f}s")
            t0 = time.time()

        if master and step % args.eval_every == 0:
            val_loss = estimate_val_loss()
            print(f"step {step} | val loss {val_loss:.4f} | val ppl {math.exp(min(val_loss, 20)):.2f}")
            torch.save({"model": raw_model.state_dict(), "optimizer": optimizer.state_dict(),
                        "step": step, "config": cfg.__dict__}, ckpt_path)
            print(f"Saved checkpoint to {ckpt_path}")

    if master:
        torch.save({"model": raw_model.state_dict(), "optimizer": optimizer.state_dict(),
                    "step": step, "config": cfg.__dict__}, ckpt_path)
        print(f"Training complete. Final checkpoint: {ckpt_path}")

    if ddp:
        dist.destroy_process_group()


if __name__ == "__main__":
    main()
