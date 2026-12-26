"""Opt-in live integration checks. Run with the Redstone AI lab open, no experiments active."""
from pathlib import Path
import sys
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bridge.link import call, exclusive, DATA

AREA = {"min": [16, 57, 11], "max": [41, 73, 38]}
LINE = {"min": [20, 60, 16], "max": [23, 61, 16]}


def check(condition, message):
    if not condition:
        raise AssertionError(message)
    print("OK", message, flush=True)


def block(pos, state):
    return {"pos": pos, "state": state}


def reject(name, args, why):
    try:
        call(name, args)
    except RuntimeError:
        check(call("status", {})["active"], why)
    else:
        raise AssertionError("Unexpected success: " + why)


def run():
    status = call("status", {})
    check(status["world"] == "RedstoneAI-Lab" and status["active"], "dedicated world active")
    check(call("materials", AREA)["count"] == 0 and not call("decorations", AREA)["decorations"],
          "fixture area clear")
    call("freeze", {})
    key = "tmp_world_" + uuid.uuid4().hex
    button_key = key + "_pulse"
    exported = False
    saved = []
    call("checkpoint", {**AREA, "name": key})
    saved.append(key)
    try:
        reject("fill", {"min": [47, 59, 12], "max": [48, 59, 12], "state": "stone"}, "outside bound rejected")
        reject("build", {"blocks": [block([20, 60, 16], "stone"), block([20, 60, 17], "tnt")]},
               "unsafe block rejected")
        reject("checkpoint", {**LINE, "name": "../outside"}, "path rejected")
        check(call("compare", {"name": key})["changed"] == 0, "validation preceded mutations")
        mass = {"min": [20, 65, 14], "max": [35, 72, 29], "state": "stone"}
        check(call("fill", mass)["changed"] == 2048, "2048-block batch")
        call("undo", {})
        check(call("materials", AREA)["count"] == 0, "undo batch")
        call("redo", {})
        check(call("materials", AREA)["materials"] == {"minecraft:stone": 2048}, "redo and count")
        call("fill", {**mass, "state": "air"})
        call("fill", {"min": [20, 60, 16], "max": [29, 60, 16], "state": "stone"})
        lever, dust, repeater, lamp = ([x, 61, 16] for x in range(20, 24))
        button, barrel, piston = [25, 61, 16], [27, 61, 16], [29, 61, 16]
        parts = [block(lever, "lever[face=floor,facing=north]"), block(dust, "redstone_wire"),
                 block(repeater, "repeater[facing=west,delay=2]"), block(lamp, "redstone_lamp"),
                 block(button, "stone_button[face=floor,facing=north]"), block(barrel, "barrel"),
                 block(piston, "piston[facing=east]"), block([30, 61, 16], "obsidian")]
        call("build", {"blocks": parts})
        check(call("inspect", {"pos": piston})["inferredExtension"]["potentiallyBlocked"],
              "obsidian obstruction hypothesis")
        call("inventory", {"pos": barrel, "slot": 0, "item": "stone", "count": 32})
        check(call("inspect", {"pos": barrel})["inventory"][0]["count"] == 32, "inventory read/write")
        call("copy", {**LINE, "dest": [20, 60, 19], "rotation": 90})
        check("facing=north" in call("inspect", {"pos": [20, 61, 21]})["state"], "rotated repeater")
        call("export_structure", {**LINE, "name": key})
        exported = True
        call("import_structure", {"name": key, "dest": [24, 60, 19], "mirror": "x"})
        check("facing=east" in call("inspect", {"pos": [25, 61, 19]})["state"], "mirrored NBT repeater")
        call("input", {"pos": lever, "on": True})
        frame = call("sample", {"positions": [lever, dust, repeater]})
        check([x["power"] for x in frame["values"]] == [15, 15, 0], "instant signal and delayed repeater")
        paths = call("signal_paths", {"pos": lever})
        check(lamp in [node["pos"] for node in paths["observed"]], "path reaches lamp")
        scan = call("scan", {**LINE, "signals": True})
        check([5, 15] in scan["signals"] and sum(r[0] for r in scan["runs"]) == 8, "sparse signals and RLE")
        call("input", {"pos": button})
        pending = call("inspect", {"pos": button})["pending"]
        check(any(x["kind"] == "block" and x["delay"] > 0 for x in pending), "pending button tick")
        call("checkpoint", {**AREA, "name": button_key})
        saved.append(button_key)
        check(button_key in call("checkpoints", {})["names"], "persistent checkpoint listed")
        call("step", {"ticks": 5})
        check("lit=true" in call("inspect", {"pos": lamp})["state"], "lamp lights in actual engine")
        call("inventory", {"pos": barrel, "slot": 0, "count": 0})
        call("restore", {"name": button_key})
        diff = call("compare", {"name": button_key})
        check(diff["changed"] == 0 and not diff["pendingChanged"], "restore states, inventory and queue")
        call("step", {"ticks": 24})
        check(call("inspect", {"pos": button})["power"] == 0, "restored button naturally released")
    finally:
        call("restore", {"name": key})
        end = call("compare", {"name": key})
        check(end["changed"] == 0 and not end["decorationsChanged"], "fixture area restored")
        for name in saved:
            call("drop_checkpoint", {"name": name})
        if exported:
            file = DATA / "structures" / (key + ".nbt")
            if file.resolve(strict=True) == file and file.is_file() and not file.is_symlink():
                file.unlink()
        if not status["frozen"]:
            call("resume", {})


if __name__ == "__main__":
    with exclusive():
        run()
