"""Catch label/blob position drift and exclude legacy demo labels."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_original_dataset_positions_keep_names_counts_and_bytes_together(tmp_path, monkeypatch):
    downloader = load_script("download_demo_datasets")
    syncer = load_script("sync_demo_videos")
    rows = [
        dict(video_id=0, source_name="skip.mp4", action_type="running", count=0, split="train"),
        dict(video_id=1, source_name="squat.mp4", action_type="squat", count=3, split="train"),
        dict(video_id=2, source_name="skip2.mp4", action_type="running", count=0, split="train"),
        dict(video_id=3, source_name="pushup.mp4", action_type="pushup", count=4, split="train"),
    ]
    blobs = [b"run0", b"good", b"run2", b"push"]
    class Dataset:
        def to_table(self, columns, filter=None):
            selected = [r for r in rows if r["action_type"] != "running"] if filter else rows
            return SimpleNamespace(num_rows=len(selected), column=lambda key: [SimpleNamespace(as_py=lambda v=r[key]: v) for r in selected])

        def read_blobs(self, column, indices):
            return [(i, blobs[i]) for i in indices]

    monkeypatch.setitem(sys.modules, "lance", SimpleNamespace(dataset=lambda uri: Dataset()))
    monkeypatch.setattr(downloader, "ROOT", tmp_path)
    monkeypatch.setattr(downloader, "OUT", tmp_path / "data/datasets")
    monkeypatch.setattr(downloader, "LANCE_SPLITS", ["train"])
    # Same byte length as the correct media: size comparison alone must not preserve it.
    old = downloader.OUT / "RepCount-A/squat/squat.mp4"
    old.parent.mkdir(parents=True)
    old.write_bytes(b"WRNG")
    manifest = downloader.extract_repcount_from_lance()
    assert old.read_bytes() == b"good"
    assert [(r["count"], (tmp_path / r["path"]).read_bytes()) for r in manifest["videos"]] == [(3, b"good"), (4, b"push")]
    for row in manifest["videos"]:
        assert row["sha256"] == hashlib.sha256((tmp_path / row["path"]).read_bytes()).hexdigest()
    monkeypatch.setattr(syncer, "ROOT", tmp_path)
    monkeypatch.setattr(syncer, "DEMO", tmp_path / "data/demo_videos")
    monkeypatch.setattr(syncer, "REP", downloader.OUT / "RepCount-A")
    monkeypatch.setattr(syncer, "INF", tmp_path / "missing")
    assert len(syncer.sync()["videos"]) == 2
    old.write_bytes(b"BAD!")
    assert [r["exercise_id"] for r in syncer.sync()["videos"]] == ["pushup"]


def test_manifest_does_not_offer_unverified_or_wrong_exercise_samples(tmp_path, monkeypatch):
    from app.routers import demo_videos
    monkeypatch.setattr(demo_videos, "DEMO_ROOT", tmp_path)
    good = dict(folder="squat", exercise_id="squat", source="RepCount-A",
                media_alignment="original_dataset_position_v2", sha256="a" * 64)
    (tmp_path / "manifest.json").write_text(json.dumps({"videos": [
        good, {**good, "media_alignment": "legacy"},
        {**good, "folder": "situp"},
    ]}), encoding="utf-8")
    result = demo_videos.get_manifest()
    assert result["videos"] == [good]
    assert result["excluded_unverified_count"] == 2
