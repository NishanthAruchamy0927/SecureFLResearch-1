# Staged Experiment Plan

## Resource benchmark

- CPU: Intel 13th Gen i7-1355U
- RAM: 15.69 GB
- Disk free: 48.58 GB
- Device used for autonomous smoke: CPU
- Torch: 2.15.0+cpu
- Python: 3.11.9

## Executed smoke

Configuration: `configs/mnist_smoke_counterfactual.yaml`

- 2 clients
- 1 round
- 1 local epoch
- 128 batch size
- FedAvg
- 0 malicious clients
- Output: `results_smoke/mnist_smoke_counterfactual/`
- Runtime: 144.235 seconds
- Accuracy: 0.8570
- Macro-F1: 0.8569134652

This smoke result is not a revised confirmatory result and must not be merged with historical outputs.

## Proposed staged plan

### Stage 1: Short pilot — approval required

- 10 clients
- 3 rounds
- 1 local epoch
- Seeds 43 and 44
- Aggregators: FedAvg, FedProx, Krum, Multi-Krum
- Clean, identity, sign-flip, scaled sign-flip
- Two malicious clients
- Estimated runs: 32
- Storage: < 1 GB
- CPU-only estimated runtime: likely 4–8 hours based on smoke overhead and 10-client scaling. This estimate is provisional and must be measured with a first timed pilot.

### Stage 2: Primary confirmatory — approval required

- 10 clients
- 3–5 rounds
- Seeds 43–52
- IID primary partition and predeclared Dirichlet sensitivity
- FedAvg, FedProx, Krum, Multi-Krum
- Clean, targeted label flip, scaled sign-flip, ALIE, IPM
- C0-C3 counterfactual design
- Estimated runs: 200–400 depending on attack and sensitivity matrix
- CPU/GPU: GPU strongly recommended for repeated training; CPU is usable but slow
- Memory: 6–10 GB estimated
- Storage: 5–15 GB for raw outputs and logs
- Runtime: 24–72+ CPU hours; GPU benchmark required before exact estimate

### Stage 3: Sensitivity — approval required

- Multi-Krum `m=n-f_assumed` versus `m=n-f_assumed-2`
- Partial participation
- Actual versus assumed Byzantine count mismatch
- C3 eight-client federation
- Additional seeds only after primary data review and protocol freeze

## Approval boundary

Do not launch the 32-run pilot or full study until the user approves:

1. The estimated 4–8 hour pilot.
2. CPU versus GPU execution.
3. Whether C0-C3 includes ALIE/IPM in the first pilot.
