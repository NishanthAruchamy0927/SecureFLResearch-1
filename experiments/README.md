# Experiment protocol

Before interpreting results, record:
- dataset version/source and manifest
- random seed
- number of clients and clients sampled per round
- partition mode and Dirichlet alpha
- local epochs, batch size, optimizer and learning rate
- malicious fraction and attack type
- aggregation method and its required parameters
- hardware, software versions and runtime

Run at least 3 seeds for exploratory comparisons; use more for final statistical reporting.
Never compare methods on different partitions or independently sampled malicious-client sets.
