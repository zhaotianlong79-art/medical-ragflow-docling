"""Import the two pinned models when the Docker VM cannot pull them directly."""
import concurrent.futures
import hashlib
import json
import re
import subprocess
import tarfile
import tempfile
from pathlib import Path

registry = "registry.ollama.ai"
models = [("nomic-embed-text", "v1.5"), ("qwen2.5", "0.5b")]

def fetch(url, path):
    subprocess.run(["curl", "--fail", "--silent", "--show-error", "--location",
                    "--retry", "2", "--max-time", "300", "--output", str(path), url], check=True)

def get_model(root, name, tag):
    namespace = f"library/{name}"
    base = f"https://{registry}/v2/{namespace}"
    manifest_path = root / "manifests" / registry / namespace / tag
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    fetch(f"{base}/manifests/{tag}", manifest_path)
    manifest = json.loads(manifest_path.read_text())
    def get_blob(blob):
        digest = blob["digest"]
        if not re.fullmatch(r"sha256:[a-f0-9]{64}", digest):
            raise ValueError(f"Invalid model blob digest: {digest}")
        target = root / "blobs" / digest.replace(":", "-")
        fetch(f"{base}/blobs/{digest}", target)
        checksum = hashlib.sha256()
        with target.open("rb") as layer:
            for block in iter(lambda: layer.read(1024 * 1024), b""):
                checksum.update(block)
        if checksum.hexdigest() != digest.split(":")[1]:
            raise ValueError(f"Checksum mismatch for {digest}")
    with concurrent.futures.ThreadPoolExecutor() as pool:
        list(pool.map(get_blob, [manifest["config"], *manifest["layers"]]))
    print(f"Verified {name}:{tag}", flush=True)

with tempfile.TemporaryDirectory() as temp:
    root = Path(temp) / "models"
    (root / "blobs").mkdir(parents=True)
    with concurrent.futures.ThreadPoolExecutor() as pool:
        futures = [pool.submit(get_model, root, *model) for model in models]
        for future in futures:
            future.result()
    archive = Path(temp) / "models.tar"
    with tarfile.open(archive, "w") as tar:
        tar.add(root, arcname="models")
    with archive.open("rb") as source:
        subprocess.run(["./compose-local", "exec", "-T", "ollama", "tar", "-xf", "-", "-C", "/root/.ollama"], stdin=source, check=True)
