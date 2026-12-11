"""Memory-mapped dataset for pretraining: random fixed-length token windows."""
import os

import numpy as np
import torch


class PackedTokenDataset:
    def __init__(self, bin_path: str, block_size: int, dtype=np.uint16):
        self.block_size = block_size
        self.dtype = dtype
        self.bin_path = bin_path
        self._len = os.path.getsize(bin_path) // np.dtype(dtype).itemsize

    def _mmap(self) -> np.memmap:
        # re-opened per call: memmap objects aren't picklable across DataLoader workers
        return np.memmap(self.bin_path, dtype=self.dtype, mode="r")

    def __len__(self) -> int:
        return max(0, self._len - self.block_size - 1)

    def get_batch(self, batch_size: int, device: str) -> tuple[torch.Tensor, torch.Tensor]:
        data = self._mmap()
        ix = torch.randint(len(self), (batch_size,))
        x = torch.stack([torch.from_numpy(data[i:i + self.block_size].astype(np.int64)) for i in ix])
        y = torch.stack([torch.from_numpy(data[i + 1:i + 1 + self.block_size].astype(np.int64)) for i in ix])
        if device.startswith("cuda"):
            x, y = x.pin_memory().to(device, non_blocking=True), y.pin_memory().to(device, non_blocking=True)
        else:
            x, y = x.to(device), y.to(device)
        return x, y
