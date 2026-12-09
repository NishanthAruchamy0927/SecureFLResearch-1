# Reference verification — 2026-12-06

Each reference cited in `FINAL_RESEARCH_PAPER.md` was checked against the publisher, proceedings, Crossref or arXiv page listed below. "Verified" means the title, authors, venue and year were read on that page. `research/REFERENCES.bib` (baseline) is left unchanged. Where it differs from these results, this file is the correction.

| Key | Citation as verified | Source checked | Status | Correction vs. REFERENCES.bib |
|---|---|---|---|---|
| mcmahan2017 | McMahan, Moore, Ramage, Hampson, Agüera y Arcas. Communication-Efficient Learning of Deep Networks from Decentralized Data. AISTATS 2017, PMLR 54:1273–1282 | proceedings.mlr.press/v54/mcmahan17a | Verified | adds PMLR pages |
| blanchard2017 | Blanchard, El Mhamdi, Guerraoui, Stainer. Machine Learning with Adversaries: Byzantine Tolerant Gradient Descent. NeurIPS (NIPS 30) 2017 | papers.nips.cc 2017 | Verified | — (arXiv 1703.02757 has a different title, "Byzantine-Tolerant Machine Learning") |
| yin2018 | Yin, Chen, Kannan, Bartlett. Byzantine-Robust Distributed Learning: Towards Optimal Statistical Rates. ICML 2018, PMLR 80:5650–5659 | proceedings.mlr.press/v80/yin18a | Verified | adds PMLR pages |
| elmhamdi2018 | El Mhamdi, Guerraoui, Rouault. The Hidden Vulnerability of Distributed Learning in Byzantium. ICML 2018, PMLR 80:3521–3530 | proceedings.mlr.press/v80/mhamdi18a | Verified | the .bib lists it as an arXiv preprint; it was published at ICML 2018 |
| baruch2019 | Baruch G., Baruch M., Goldberg. A Little Is Enough: Circumventing Defenses For Distributed Learning. NeurIPS 32, 2019 | papers.nips.cc 2019 | Verified | published at NeurIPS 2019; the first two authors are in the reverse order on arXiv |
| xie2020 | Xie, Koyejo, Gupta. Fall of Empires: Breaking Byzantine-tolerant SGD by Inner Product Manipulation. Proc. 35th Conference on Uncertainty in Artificial Intelligence (UAI), PMLR 115:261–270, 2020 | proceedings.mlr.press/v115/xie20a | Verified | published at UAI (PMLR 115); the .bib lists only arXiv 2019 |
| fang2020 | Fang, Cao, Jia, Gong. Local Model Poisoning Attacks to Byzantine-Robust Federated Learning. USENIX Security 2020, pp. 1605–1622 | usenix.org | Verified | adds pages |
| li2020 | Li, Sahu, Zaheer, Sanjabi, Talwalkar, Smith. Federated Optimization in Heterogeneous Networks. MLSys 2020 (Proc. MLSys 2) | proceedings.mlsys.org | Verified (venue); pages not shown on the page | — |
| kairouz2021 | Kairouz, McMahan, et al. Advances and Open Problems in Federated Learning. Foundations and Trends in Machine Learning 14(1–2):1–210, 2021. DOI 10.1561/2200000083 | Crossref | Volume, issue, pages and year verified; the journal name came from a summary of the Crossref record, not its verbatim text | adds volume and pages |
| tolpegin2020 | Tolpegin, Truex, Gursoy, Liu. Data Poisoning Attacks Against Federated Learning Systems. ESORICS 2020, LNCS, pp. 480–501. DOI 10.1007/978-3-030-58951-6_24 | Crossref; arXiv 2007.08432 | Verified | new |
| bagdasaryan2020 | Bagdasaryan, Veit, Hua, Estrin, Shmatikov. How To Backdoor Federated Learning. AISTATS 2020, PMLR 108:2938–2948 | proceedings.mlr.press/v108 | Verified | new |
| bhagoji2019 | Bhagoji, Chakraborty, Mittal, Calo. Analyzing Federated Learning through an Adversarial Lens. ICML 2019, PMLR 97:634–643 | proceedings.mlr.press/v97 | Verified | new |
| cao2021 | Cao, Fang, Liu, Gong. FLTrust: Byzantine-robust Federated Learning via Trust Bootstrapping. NDSS 2021 | arXiv 2012.13995 ("Appeared in NDSS 2021") | Verified | new |
| hsu2019 | Hsu, Qi, Brown. Measuring the Effects of Non-Identical Data Distribution for Federated Visual Classification. arXiv:1909.06335, 2019 | arXiv | Verified | new |
| lecun1998 | LeCun, Bottou, Bengio, Haffner. Gradient-based learning applied to document recognition. Proc. IEEE 86(11):2278–2324, 1998. DOI 10.1109/5.726791 | Crossref | Verified | new |
| holm1979 | Holm. A Simple Sequentially Rejective Multiple Test Procedure. Scandinavian Journal of Statistics 6(2):65–70, 1979 (JSTOR 4615733) | Wikipedia reference list only (JSTOR blocked automated access; Crossref has no record) | **Partly verified**: one secondary source | new |

Pages that were tried and did not load: ieeexplore.ieee.org/document/726791 (empty response), jstor.org/stable/4615733 (bot-check challenge page).

## Correction (2026-12-09)

`yin2018`: the author list above reads "Yin, Chen, Kannan, Bartlett". The third author is **Kannan Ramchandran**, so the correct list is D. Yin, Y. Chen, K. Ramchandran and P. Bartlett. `FINAL_RESEARCH_PAPER.md` uses the corrected form. The row above is left unchanged as the record of what was originally written (audit finding R-9).
