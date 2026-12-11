"""Interactive sampling from a trained (or instruction-tuned) checkpoint.

Usage:
    python generate.py --ckpt runs/sft/ckpt.pt --tokenizer tokenizer --chat
    python generate.py --ckpt runs/pretrain/ckpt.pt --tokenizer tokenizer --prompt "Once upon a time"
"""
import argparse

import torch
from tokenizers import Tokenizer

from model import GPT, GPTConfig


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ckpt", required=True)
    ap.add_argument("--tokenizer", required=True)
    ap.add_argument("--prompt", default=None)
    ap.add_argument("--chat", action="store_true", help="Wrap prompt in <|user|>/<|assistant|> template")
    ap.add_argument("--max-new-tokens", type=int, default=150)
    ap.add_argument("--temperature", type=float, default=0.8)
    ap.add_argument("--top-k", type=int, default=50)
    args = ap.parse_args()

    device = "cuda" if torch.cuda.is_available() else "cpu"
    tok = Tokenizer.from_file(f"{args.tokenizer}/tokenizer.json")
    state = torch.load(args.ckpt, map_location=device)
    cfg = GPTConfig(**state["config"])
    model = GPT(cfg).to(device)
    model.load_state_dict(state["model"])
    model.eval()
    print(f"Loaded checkpoint from step {state['step']} ({model.num_params():,} params) on {device}")

    def respond(text: str) -> str:
        if args.chat:
            ids = [tok.token_to_id("<|user|>")] + tok.encode(text).ids + [tok.token_to_id("<|assistant|>")]
        else:
            ids = tok.encode(text).ids
        x = torch.tensor([ids], dtype=torch.long, device=device)
        out = model.generate(x, args.max_new_tokens, args.temperature, args.top_k)
        return tok.decode(out[0, len(ids):].tolist())

    if args.prompt:
        print(respond(args.prompt))
        return

    print("Interactive mode. Ctrl+C to exit.")
    while True:
        try:
            text = input("\n> ")
        except (EOFError, KeyboardInterrupt):
            break
        if text.strip():
            print(respond(text))


if __name__ == "__main__":
    main()
