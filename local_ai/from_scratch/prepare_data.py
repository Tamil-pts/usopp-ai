"""Tokenize a raw text corpus into packed .bin token streams for pretraining.

Reads every .txt file under --corpus-dir, encodes it with the tokenizer
trained by train_tokenizer.py, concatenates all token ids (separated by
<eos>) and writes two flat binary files (train.bin, val.bin) that
data.py memory-maps directly - this avoids ever loading the full
dataset into RAM.

Usage:
    python prepare_data.py --corpus-dir data/raw --tokenizer tokenizer --out data/packed
"""
import argparse
import glob
import os

import numpy as np
from tokenizers import Tokenizer


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus-dir", required=True)
    ap.add_argument("--tokenizer", required=True, help="Directory containing tokenizer.json")
    ap.add_argument("--out", default="data/packed")
    ap.add_argument("--val-fraction", type=float, default=0.01)
    args = ap.parse_args()

    tok = Tokenizer.from_file(os.path.join(args.tokenizer, "tokenizer.json"))
    eos_id = tok.token_to_id("<eos>")
    dtype = np.uint16 if tok.get_vocab_size() < 65536 else np.uint32

    files = sorted(glob.glob(os.path.join(args.corpus_dir, "**", "*.txt"), recursive=True))
    if not files:
        raise SystemExit(f"No .txt files found under {args.corpus_dir}")

    os.makedirs(args.out, exist_ok=True)
    all_ids: list[int] = []
    for path in files:
        with open(path, "r", encoding="utf-8", errors="ignore") as fh:
            text = fh.read()
        ids = tok.encode(text).ids
        all_ids.extend(ids)
        all_ids.append(eos_id)
    print(f"Tokenized {len(files)} file(s) into {len(all_ids):,} tokens")

    arr = np.array(all_ids, dtype=dtype)
    split = int(len(arr) * (1 - args.val_fraction))
    train_arr, val_arr = arr[:split], arr[split:]

    train_arr.tofile(os.path.join(args.out, "train.bin"))
    val_arr.tofile(os.path.join(args.out, "val.bin"))
    print(f"train.bin: {len(train_arr):,} tokens, val.bin: {len(val_arr):,} tokens, dtype={dtype.__name__}")


if __name__ == "__main__":
    main()
