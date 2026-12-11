"""Train a byte-level BPE tokenizer from scratch on your own corpus.

No pretrained vocabulary or merges are used - this learns the merge rules
directly from the text files you point it at.

Usage:
    python train_tokenizer.py --corpus-dir data/raw --vocab-size 8192 --out tokenizer
"""
import argparse
import glob
import os

from tokenizers import ByteLevelBPETokenizer


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus-dir", required=True, help="Directory of .txt files to train on")
    ap.add_argument("--vocab-size", type=int, default=8192)
    ap.add_argument("--min-frequency", type=int, default=2)
    ap.add_argument("--out", default="tokenizer")
    args = ap.parse_args()

    files = sorted(glob.glob(os.path.join(args.corpus_dir, "**", "*.txt"), recursive=True))
    if not files:
        raise SystemExit(f"No .txt files found under {args.corpus_dir}")
    print(f"Training on {len(files)} file(s)")

    tokenizer = ByteLevelBPETokenizer()
    tokenizer.train(
        files=files,
        vocab_size=args.vocab_size,
        min_frequency=args.min_frequency,
        special_tokens=["<pad>", "<bos>", "<eos>", "<unk>", "<|user|>", "<|assistant|>", "<|system|>"],
    )
    os.makedirs(args.out, exist_ok=True)
    tokenizer.save_model(args.out)
    tokenizer.save(os.path.join(args.out, "tokenizer.json"))
    print(f"Saved tokenizer to {args.out}/ (vocab.json, merges.txt, tokenizer.json)")


if __name__ == "__main__":
    main()
