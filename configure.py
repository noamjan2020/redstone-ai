"""Register this folder with Codex without replacing another MCP install."""
import json,sys,tomllib,os
from pathlib import Path

BASE=Path(__file__).resolve().parent
def configure():
    folder=Path(os.environ.get("CODEX_HOME",Path.home()/".codex"))
    folder.mkdir(parents=True,exist_ok=True)
    path=folder/"config.toml"
    if path.is_symlink():
        raise RuntimeError("Configure the Codex symlink target manually using codex-mcp.toml")
    config=path.read_bytes() if path.exists() else b""
    current=tomllib.loads(config.decode("utf-8-sig")).get("mcp_servers",{}).get("redstone_ai")
    exe=Path(sys.executable).resolve()
    server=BASE/"redstone_mcp.py"
    if current is not None:
        if current.get("args")!=[str(server)] or Path(current.get("command","")).resolve()!=exe:
            raise RuntimeError("Another redstone_ai registration exists. It was left unchanged. See README.md.")
        print("Existing Codex registration points to this project.")
        return
    stanza=f'\n[mcp_servers.redstone_ai]\ncommand = {json.dumps(str(exe))}\nargs = [{json.dumps(str(server))}]\ntool_timeout_sec = 390\n'
    tomllib.loads(config.decode("utf-8-sig")+stanza)
    with path.open("a+b") as handle:
        handle.seek(0)
        if handle.read()!=config: raise RuntimeError("Configuration changed. Retry setup.")
        handle.write(stanza.encode("utf-8"))
    print("Registered redstone_ai in the current user's Codex configuration.")


def detect():
    """Read only version and mod filenames. No profile or account data is needed."""
    versions = Path(os.getenv("APPDATA", Path.home())) / ".minecraft" / "versions"
    for version in ("26.4.1", "fabric-loader-0.20.1-26.4.1"):
        found = (versions / version / (version + ".json")).is_file()
        print(version, "found" if found else "not found in the default launcher directory")
    mods = BASE / "lab" / "mods"
    print("Dedicated Game Directory:", mods.parent)
    for label, pattern in (("Fabric API", "fabric-api*.jar"), ("Redstone AI", "redstone-ai*.jar")):
        files = [file.name for file in mods.glob(pattern)]
        print(label, ", ".join(files) if files else "not detected in lab/mods")


def permission(name, enabled):
    data = BASE / "data"
    game = BASE / "lab"
    save = game / "saves" / "RedstoneAI-Lab"
    for directory in (data, game, game / "mods", game / "saves", save):
        if directory.resolve() != directory:
            raise ValueError("Use a private local folder without directory redirects.")
    marker = data / ("access-" + name)
    if marker.is_symlink():
        raise ValueError("Permission marker cannot be a link.")
    if enabled:
        if save.exists():
            tag = save / ".redstone-ai"
            if tag.is_symlink() or not tag.is_file() or tag.read_bytes() != b"RedstoneAI 26.4.1":
                raise ValueError("Unmarked save found. Extract the release to a new empty folder.")
        data.mkdir(exist_ok=True)
        (game / "mods").mkdir(parents=True, exist_ok=True)
        expected = f"Redstone AI 26.4.1 {name}".encode()
        if not marker.exists():
            with marker.open("xb") as file:
                file.write(expected)
        elif marker.read_bytes() != expected:
            raise ValueError("Unexpected permission marker. Inspect the data directory.")
    else:
        marker.unlink(missing_ok=True)


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Manage the dedicated Redstone AI lab.")
    parser.add_argument("action", choices=("detect","codex","enable","disable","images-on","images-off","stop","reset-stop"))
    action = parser.parse_args().action
    if action == "detect":
        detect()
    elif action == "codex":
        configure()
    elif action == "enable":
        permission("enabled", True)
        print("Lab control and data access enabled for trusted MCP clients. Use disable to revoke.")
        detect()
    elif action == "disable":
        permission("enabled", False)
        permission("images", False)
        print("Lab and image permissions revoked. Save and quit Minecraft.")
    elif action.startswith("images-"):
        permission("images", action == "images-on")
        print("Image sharing", "enabled" if action == "images-on" else "disabled")
    else:
        from bridge.link import call
        status = call(action.replace("-", "_"), {})
        print("Stopped:", status["stopped"], "Frozen:", status["frozen"])


if __name__ == "__main__":
    main()
