import os
from pathlib import Path

import pytest

from securefl_agent.errors import AccessDenied, DataInvalid, DataUnavailable
from securefl_agent.sandbox import ProjectSandbox, record_sources


@pytest.fixture
def sandbox(real_root: Path) -> ProjectSandbox:
    return ProjectSandbox(real_root)


@pytest.mark.parametrize("path", [
    "../SecureFLResearch-healthcare/README.md",
    "results_v2/../FINAL_RESULTS.csv",
    "./FINAL_RESULTS.csv",
    "/etc/passwd",
    "C:/Windows/win.ini",
    "D:\\SecureFLResearch-main\\FINAL_RESULTS.csv",
    "FINAL_RESULTS.csv\x00.txt",
    "results_v2//summary.json",
    "~/secrets",
    "",
    "a" * 301,
])
def test_rejects_malformed_paths(sandbox: ProjectSandbox, path: str):
    with pytest.raises(AccessDenied):
        sandbox.read_bytes(path)


@pytest.mark.parametrize("path", [
    ".env.example",
    ".git/config",
    ".gitignore",
    "data/raw/MNIST/raw/train-images-idx3-ubyte",
    "data/mnist_dataset_identity.json",
    "src/securefl/api.py",
    "configs/protocol_v2/main_iid/v2_iid_krum_scale_s43.yaml",
    "pyproject.toml",
    "results/mnist_fedavg_clean_seed43/summary.json",
    "results_v2/v2_iid_krum_scale_s43/model.pt",
    "results_v2/v2_iid_krum_scale_s43/sub/summary.json",
    "reports/protocol_v2",
    "final_results.csv",
    "FINAL_RESULTS.CSV",
])
def test_rejects_paths_outside_allow_list(sandbox: ProjectSandbox, path: str):
    with pytest.raises(AccessDenied):
        sandbox.read_bytes(path)


def test_star_does_not_cross_directories(sandbox: ProjectSandbox):
    assert sandbox.is_approved("research/LITERATURE_REVIEW.md")
    assert not sandbox.is_approved("research/sub/LITERATURE_REVIEW.md")
    assert not sandbox.is_approved("results_v2/a/b/summary.json")


def test_reads_approved_file_and_records_hash(sandbox: ProjectSandbox, real_root: Path):
    import hashlib

    with record_sources() as recorder:
        data = sandbox.read_bytes("FINAL_RESULTS.csv")
    expected = hashlib.sha256((real_root / "FINAL_RESULTS.csv").read_bytes()).hexdigest()
    assert recorder.files == {"FINAL_RESULTS.csv": expected}
    assert data.startswith(b"run,result_root")


def test_missing_approved_file_is_data_unavailable(sandbox: ProjectSandbox):
    with pytest.raises(DataUnavailable):
        sandbox.read_bytes("results_v2/does_not_exist_s1/summary.json")


def test_size_limit(real_root: Path):
    small = ProjectSandbox(real_root, max_file_bytes=100)
    with pytest.raises(DataInvalid):
        small.read_bytes("FINAL_RESULTS.csv")


def test_sandbox_has_no_mutating_api(sandbox: ProjectSandbox):
    public = {n for n in dir(sandbox) if not n.startswith("_")}
    forbidden = {"write", "write_bytes", "write_text", "delete", "remove", "unlink", "rename",
                 "move", "mkdir", "execute", "run", "open"}
    assert not public & forbidden


def test_list_run_dirs_only_approved_roots(sandbox: ProjectSandbox):
    assert "v2_iid_krum_scale_s43" in sandbox.list_run_dirs("results_v2")
    for bad in ("results", "data", "..", "results_v2/../src"):
        with pytest.raises(AccessDenied):
            sandbox.list_run_dirs(bad)


def test_documents_listing_is_approved_only(sandbox: ProjectSandbox):
    docs = sandbox.list_documents()
    assert "LIMITATIONS.md" in docs and "research/LITERATURE_REVIEW.md" in docs
    assert all(sandbox.is_approved(d) for d in docs)
    assert not any(d.startswith(("data/", "src/", ".")) for d in docs)


def test_link_escape_is_refused(tmp_path: Path):
    root = tmp_path / "proj"
    (root / "results_v2").mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "summary.json").write_text("{}")
    try:
        os.symlink(outside, root / "results_v2" / "run_x", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("creating symlinks needs privileges on this machine")
    with pytest.raises(AccessDenied):
        ProjectSandbox(root).read_bytes("results_v2/run_x/summary.json")


def test_junction_escape_is_refused(tmp_path: Path):
    """Windows directory junctions need no admin rights, so test them explicitly."""
    winapi = pytest.importorskip("_winapi")
    if not hasattr(winapi, "CreateJunction"):
        pytest.skip("junctions not supported")
    root = tmp_path / "proj"
    (root / "results_v2").mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "summary.json").write_text("{}")
    winapi.CreateJunction(str(outside), str(root / "results_v2" / "run_x"))
    sandbox = ProjectSandbox(root)
    with pytest.raises(AccessDenied):
        sandbox.read_bytes("results_v2/run_x/summary.json")
    assert "run_x" not in sandbox.list_run_dirs("results_v2")
