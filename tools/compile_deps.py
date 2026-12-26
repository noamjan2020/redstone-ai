"""Resolve compile-only jars for the development build. Never run from Minecraft."""
import hashlib
import json
import urllib.request
import zipfile
from pathlib import Path

CACHE = Path(".gradle/redstone-compile")
MODULES = ("fabric-api-base-", "fabric-key-mapping-api-", "fabric-lifecycle-events-")


def resolve(url, digest):
    if not url.startswith(("https://piston-data.mojang.com/", "https://maven.fabricmc.net/", "https://libraries.minecraft.net/")):
        raise ValueError("Unknown compile repository")
    path = CACHE / url.rsplit("/", 1)[1]
    if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == digest:
        return path
    print("Resolving", path.name, flush=True)
    with urllib.request.urlopen(url, timeout=90) as stream:
        raw = stream.read()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("Bad SHA-256 for " + path.name)
    path.write_bytes(raw)
    return path


if __name__ == "__main__":
    CACHE.mkdir(parents=True, exist_ok=True)
    for url, digest in json.loads(Path("tools/compile.json").read_bytes()):
        path = resolve(url, digest)
        if path.name.startswith("fabric-api-"):
            with zipfile.ZipFile(path) as archive:
                for prefix in MODULES:
                    entry, = [n for n in archive.namelist() if n.startswith("META-INF/jars/" + prefix)]
                    module = CACHE / Path(entry).name
                    module.write_bytes(archive.read(entry))
