Downloaded data is intentionally excluded from version control.

Use the configured environment to acquire the selected dataset, for example:

```powershell
python -m securefl.cli download --config configs/mnist_iid.yaml
```

For an already-present local dataset, create or verify its byte identity without
calling the loader or attempting a download:

```powershell
python scripts/create_dataset_identity.py --dataset mnist --root data/raw
```

The download command writes a dataset-specific `*_dataset_identity.json` beside
the raw-data directory. It records the locally observed artifact paths, byte
sizes, SHA-256 digests, loader/transform metadata, and known official source
URLs. The URL actually used for a pre-existing local copy is not inferred.
The legacy `manifest.json` is retained unchanged; if a dataset-identity file
already exists with different contents, generation fails rather than replacing
it. Verify local bytes against the identity using
`securefl.data.datasets.verify_dataset_identity`.

FEMNIST is not auto-downloaded in this starter because source formats and
writer-level partition conventions need to be pinned before claiming a
reproducible benchmark.
