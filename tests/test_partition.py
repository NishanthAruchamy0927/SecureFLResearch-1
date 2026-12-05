import numpy as np
from torch.utils.data import Dataset
from securefl.data.partition import iid_partition, dirichlet_partition

class ToyDataset(Dataset):
    def __init__(self):
        self.targets = np.repeat(np.arange(4), 100)
    def __len__(self): return len(self.targets)
    def __getitem__(self, idx): return idx, int(self.targets[idx])

def test_iid_partition_covers_each_sample_once():
    ds = ToyDataset()
    parts = iid_partition(ds, 7, seed=4)
    all_idx = [i for p in parts.values() for i in p.indices]
    assert sorted(all_idx) == list(range(len(ds)))

def test_dirichlet_partition_covers_each_sample_once():
    ds = ToyDataset()
    parts = dirichlet_partition(ds, 5, alpha=0.3, seed=4, min_samples_per_client=5)
    all_idx = [i for p in parts.values() for i in p.indices]
    assert sorted(all_idx) == list(range(len(ds)))
    assert len(parts) == 5
