"""Persist and verify ordered, shared initial programs."""
import hashlib
import json
import shutil
from pathlib import Path


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def seal(directory, inputs):
    directory.mkdir()
    entries = []
    for index, source in enumerate(inputs):
        path = directory / f"seed-{index:04d}.hex"
        shutil.copyfile(source, path)
        entries.append({"name": path.name, "sha256": digest(path)})
    (directory / "seeds.json").write_text(json.dumps(entries, indent=2) + "\n")


def load(directory):
    manifest = json.loads((directory / "seeds.json").read_text())
    if not isinstance(manifest, list) or not manifest:
        raise ValueError("The seed manifest must contain at least one program")
    files = []
    for index, entry in enumerate(manifest):
        name = f"seed-{index:04d}.hex"
        if entry["name"] != name:
            raise ValueError(f"Unexpected seed order or name: {entry['name']}")
        path = Path(directory) / name
        if digest(path) != entry["sha256"]:
            raise ValueError(f"Seed hash mismatch: {path}")
        files.append(path)
    return files
