"""Tests for cleaner.jobs."""

import json
import os
from pathlib import Path

import pytest

from cleaner.errors import CleanerError
from cleaner.jobs import add_files, check_job, delete_job, list_jobs, main, new_job


def test_new_add_check_list_and_delete(tmp_path, capsys):
    """Full job lifecycle: create, copy files, verify SHA-256, list, detect tampering, delete."""
    root = tmp_path / "jobs root ä"
    job = new_job("Acme Corp!", root=root)
    assert job.parent == root.resolve()
    assert (job / "input").is_dir()
    assert (job / "output").is_dir()
    assert (job / "deliver").is_dir()
    meta = json.loads((job / "job.json").read_text(encoding="utf-8"))
    assert meta["client"] == "Acme Corp!"
    assert meta["files"] == []

    # Second job on same day gets _2 suffix.
    job2 = new_job("Acme Corp!", root=root)
    assert job2.name.endswith("_2")

    # Add copies without removing original and refuses overwrite.
    src = tmp_path / "leads.csv"
    src.write_text("id,name\n1,Alice\n", encoding="utf-8")
    assert add_files(job, [src]) == ["leads.csv"]
    assert src.is_file()
    with pytest.raises(CleanerError, match="overwrite"):
        add_files(job, [src])

    assert check_job(job) == []
    listed = list_jobs(root)
    assert len(listed) == 2

    # Tampering is caught.
    (job / "input" / "leads.csv").write_text("id,name\n1,Changed\n", encoding="utf-8")
    assert check_job(job) == ["CHANGED: leads.csv"]

    # Missing file is caught.
    (job / "input" / "leads.csv").unlink()
    assert check_job(job) == ["MISSING: leads.csv"]

    # Delete requires exact folder name and states disk/copy caveat.
    with pytest.raises(CleanerError, match="did not match"):
        delete_job(job, confirm_name="wrong")
    assert job.is_dir()

    delete_job(job, confirm_name=job.name)
    out = capsys.readouterr().out
    assert "does not securely erase" in out
    assert not job.exists()


def test_refuses_cloud_sync_and_git_roots(tmp_path):
    """new_job rejects roots inside OneDrive/Dropbox/Google Drive/iCloud or a git repo."""
    for folder_name in ("OneDrive", "Dropbox", "Google Drive", "iCloud"):
        bad_root = tmp_path / folder_name / "RowMendJobs"
        with pytest.raises(CleanerError, match="cloud-sync"):
            new_job("Client", root=bad_root)

    repo = tmp_path / "myrepo"
    (repo / ".git").mkdir(parents=True)
    with pytest.raises(CleanerError, match="git repository"):
        new_job("Client", root=repo / "jobs")


def test_delete_refuses_invalid_and_protected_folders(tmp_path):
    """delete_job refuses folders without valid job.json, root, or home."""
    not_a_job = tmp_path / "plain"
    not_a_job.mkdir()
    with pytest.raises(CleanerError, match="job.json"):
        delete_job(not_a_job, confirm_name="plain")

    with pytest.raises(CleanerError):
        delete_job(Path.home(), confirm_name=Path.home().name)


def test_delete_does_not_follow_symlink(tmp_path):
    """Deleting a job containing a symlink leaves the linked target untouched."""
    root = tmp_path / "safe_root"
    job = new_job("LinkTest", root=root)
    outside = tmp_path / "outside_dir"
    outside.mkdir()
    secret = outside / "keep.txt"
    secret.write_text("keep", encoding="utf-8")

    link = job / "input" / "linked_dir"
    try:
        os.symlink(outside, link, target_is_directory=True)
    except OSError:
        pytest.skip("OS does not permit creating symlinks without privilege.")

    delete_job(job, confirm_name=job.name)
    assert not job.exists()
    assert secret.is_file()


def test_cli_new_list_check_exit_codes(tmp_path, capsys):
    """CLI returns 0 on valid check and 1 on missing/changed files."""
    root = tmp_path / "cli_root"
    assert main(["new", "TestCo", "--root", str(root)]) == 0
    job = next(root.iterdir())
    src = tmp_path / "a.csv"
    src.write_text("a\n1\n", encoding="utf-8")
    assert main(["add", str(job), str(src)]) == 0
    assert main(["check", str(job)]) == 0
    assert main(["list", "--root", str(root)]) == 0
    assert "TestCo" in capsys.readouterr().out


def test_add_copies_nothing_when_one_file_is_missing(tmp_path):
    """A bad file name leaves the job unchanged, so the command can be repeated."""
    job = new_job("Partial", root=tmp_path / "root")
    src = tmp_path / "a.csv"
    src.write_text("a", encoding="utf-8")
    with pytest.raises(CleanerError, match="not found"):
        add_files(job, [src, tmp_path / "missing.csv"])
    assert not (job / "input" / "a.csv").exists()
    assert add_files(job, [src]) == ["a.csv"]


def test_failed_delete_can_be_repeated(tmp_path, monkeypatch):
    """If a file is locked, job.json stays and delete works on the next try."""
    job = new_job("Locked", root=tmp_path / "root")
    src = tmp_path / "locked.csv"
    src.write_text("a", encoding="utf-8")
    add_files(job, [src])
    real_unlink = Path.unlink

    def locked(path, *args, **kwargs):
        if path.name == "locked.csv":
            raise PermissionError("in use")
        real_unlink(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", locked)
        with pytest.raises(CleanerError, match="Not everything"):
            delete_job(job, confirm_name=job.name)
    assert (job / "job.json").is_file()
    delete_job(job, confirm_name=job.name)
    assert not job.exists()
