# Safety, scope and research-integrity rules

These rules bind every stage of the extension.

## What this is
A research assistant for the SecureFLResearch federated-learning study. It is a **research
prototype**. It is **not** a medical device, a diagnostic system or a source of clinical
evidence, and it has **not** been clinically validated.

## What the underlying data is
- The original experiments train on **MNIST handwritten digits** (`data/raw/MNIST`, about 66 MB,
  byte identity in `data/mnist_dataset_identity.json`). There is **no patient or hospital data**
  in the original project.
- Healthcare content in this extension is **general background** and must be labelled as such.
  MNIST results must never be described as healthcare or clinical results.
- Any "hospital" in demonstrations is **simulated** and labelled as simulated. Demonstration
  cases are **synthetic** unless approved research data is supplied explicitly.

## Hard rules
1. No diagnosis, no treatment advice, no autonomous clinical decisions.
2. No raw dataset bytes or patient records are sent to an external LLM. Only aggregate results
   and document excerpts may leave the machine, and only when an external provider is enabled.
3. No invented results or citations. Every number comes from a project file and names it;
   every citation points to a retrieved document section.
4. No claim of novelty without a literature audit.
5. The original project is read-only: no file in `D:\SecureFLResearch-main` is created, changed,
   moved or deleted, and nothing is installed into its environment.
6. Actions that change state (for example running an experiment) need explicit approval.
   Running experiments is **not** enabled; it is a separate decision for a later stage.
7. Failures and limitations are reported as they are.

## Why the extension lives outside the original repo
The original project's provenance gate (`src/securefl/provenance.py`) hashes every source-type
file under the repo root and fails on any file not in `reports/SOURCE_REVISION_MANIFEST.json`.
A failed gate stops experiment runs, marks the dashboard's provenance page invalid and fails
CI. A sibling folder keeps the gate valid without changing any original file.
