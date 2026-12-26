"""MCP contracts for the integrated server's WorldTools."""

_POS = {"type": "array", "items": {"type": "integer"}, "minItems": 3, "maxItems": 3,
        "description": "Absolute [x,y,z] in the lab. x,z=-48..47 and y=16..79."}
_BOX = {"min": _POS, "max": _POS}
_STATE = {"type": "string", "minLength": 1, "maxLength": 512,
          "description": "Vanilla block state, e.g. minecraft:repeater[delay=2,facing=west]. No NBT."}
_BLOCK = {"type": "object", "additionalProperties": False, "properties": {"pos": _POS, "state": _STATE},
          "required": ["pos", "state"]}
_NAME = {"type": "string", "pattern": "^[A-Za-z0-9_-]{1,64}$"}
_SAVE = {**_BOX, "name": _NAME, "overwrite": {"type": "boolean", "default": False}}
_MODE = {"type": "string", "enum": ["vanilla", "architecture"]}
_TRANSFORM = {"dest": _POS, "mode": _MODE, "rotation": {"type": "integer", "enum": [0, 90, 180, 270]},
              "mirror": {"type": "string", "enum": ["none", "x", "z"]}}


_KEY = {"type":"string","minLength":1,"maxLength":90,"pattern":"^[a-z0-9_:-]+$"}
_ANGLE = {"type":"number","minimum":-360,"maximum":360}
_JOINT = {"type":"array","minItems":3,"maxItems":3,"items":_ANGLE}
_DECORATION = {
    "type":"object", "required":["pos","kind"], "additionalProperties":False,
    "properties":{
        "pos":_POS, "kind":{"type":"string","enum":["painting","item_frame","glow_item_frame","armor_stand"]},
        "facing":{"type":"string","enum":["east","west","north","south","up","down"]},
        "item":_KEY, "rotation":{"type":"integer","minimum":0,"maximum":7}, "variant":_KEY,
        "yaw":_ANGLE, "base":{"type":"boolean"}, "arms":{"type":"boolean"},
        "pose":{"type":"object","additionalProperties":False,
                "properties":{k:_JOINT for k in ["head","body","leftArm","rightArm","leftLeg","rightLeg"]}},
        "equipment":{"type":"object","additionalProperties":False,
                "properties":{k:_KEY for k in ["head","chest","legs","feet","mainhand","offhand"]}}
    }
}


def _tool(name, description, fields, *required):
    return {"name": name, "description": description,
            "inputSchema": {"type": "object", "properties": fields, "additionalProperties": False,
                            "required": list(required)}}


TOOLS = [
    _tool("scan", "Read an inclusive 3D box of up to 32768 cells, including air and hidden wiring. "
          "Decode runs [length,paletteIndex] with X fastest, then Z then Y. Optional signals "
          "are [zeroBasedFlatIndex,positiveOwnSignal] at the same tick.",
          {**_BOX, "signals": {"type": "boolean"}}, "min", "max"),
    _tool("signal_paths", "Trace candidate downstream paths from one position. observed lists "
          "live block states. inferredEdges reference node indices and never establish causal proof.",
          {"pos": _POS, "maxDepth": {"type":"integer","minimum":1,"maximum":64},
           "limit": {"type":"integer","minimum":1,"maximum":256}}, "pos"),
    _tool("inspect", "Inspect one block's full state, six faces and strengths, scheduled updates, "
          "inventory, comparator output, moving piston data and inferred piston obstruction or dependencies.",
          {"pos": _POS}, "pos"),
    _tool("sample", "Read 1..512 positions in order at one game tick. Each value has state, "
          "power (own signal) and bestNeighborSignal (incoming).",
          {"positions": {"type": "array", "items": _POS, "minItems": 1, "maxItems": 512}}, "positions"),
    _tool("materials", "Count non-air blocks and estimate placement items with dimensions for an "
          "inclusive box of up to 32768 cells.", _BOX, "min", "max"),
    _tool("build", "Set 1..8192 unique positions inside a 32768-cell bounding box. Supply full "
          "block states to configure orientation and settings or minecraft:air to remove. "
          "Use mode=architecture for shape reconciliation and automatic paired halves. "
          "Optional bounds constrain both explicit and synthesized positions. Inspect validation.",
          {"blocks": {"type": "array", "items": _BLOCK, "minItems": 1, "maxItems": 8192},
           "mode": _MODE, "bounds":{"type":"object","properties":_BOX,
                  "required":["min","max"],"additionalProperties": False}}, "blocks"),
    _tool("verify_blocks", "Compare up to 8192 positions with their final block and specified properties. "
          "Use exact=true to also compare all default properties. Recheck after stepping ticks.",
          {"blocks":{"type":"array","items":_BLOCK,"minItems":1,"maxItems":8192},
           "exact":{"type":"boolean"}}, "blocks"),
    _tool("transform_states", "Use vanilla geometry and handedness corrections to mirror, then rotate "
          "a list of states clockwise. Returns the transformed states in input order.",
          {"states":{"type":"array","items":_STATE,"minItems":1,"maxItems":8192},
           "rotation":_TRANSFORM["rotation"],"mirror":_TRANSFORM["mirror"]}, "states"),
    _tool("set_sign","Write up to four plain text lines on one side of a sign or hanging sign. "
          "Set a Minecraft dye color and optional glowing text. Inspect to read both sides.",
          {"pos":_POS, "lines":{"type":"array","items":{"type":"string","maxLength":80},"maxItems":4},
           "side":{"type":"string","enum":["front","back"]}, "color":_KEY, "glow":{"type":"boolean"}},
          "pos","lines"),
    _tool("set_banner","Replace the patterns on a banner. Layers are ordered from bottom to top.",
          {"pos":_POS,"patterns":{"type":"array","maxItems":6,"items":{"type":"object",
           "properties":{"pattern":_KEY,"color":_KEY},"required":["pattern","color"],"additionalProperties":False}}},
          "pos","patterns"),
    _tool("decorate","Place up to 64 managed paintings, item frames or posed armor stands. "
          "Use the air cell in front of the support and face away from it. Frame rotation uses eighth turns. "
          "Stand pose triples use degrees. Vanilla item IDs only.",
          {"decorations":{"type":"array","minItems":1,"maxItems":64,"items":_DECORATION}}, "decorations"),
    _tool("decorations","Read only Redstone AI decorations anchored within this region, including poses and item rotations.",
          _BOX, "min","max"),
    _tool("clear_decorations","Remove only Redstone AI decorations anchored within this region. Undo is available.",
          _BOX,"min","max"),
    _tool("fill", "Set an inclusive box of up to 8192 cells. Use minecraft:air to clear.",
          {**_BOX, "state": _STATE, "mode":_MODE}, "min", "max", "state"),
    _tool("copy", "Copy up to 8192 cells including air. Architecture mode also copies sign text, "
          "banner patterns and managed decorations. Inventories stay behind. Mirror "
          "the named axis then rotate clockwise. dest is the transformed minimum corner.",
          {**_BOX, **_TRANSFORM}, "min", "max", "dest"),
    _tool("input", "Pull a lever (toggle by default or set on) or press a button (on=true). "
          "Vanilla controls button release. During testing only declared external inputs are allowed.",
          {"pos": _POS, "on": {"type": "boolean"}}, "pos"),
    _tool("inventory", "Set one container slot for a comparator test. count=0 clears the slot. "
          "Positive counts require a listed item and a valid stack size.",
          {"pos": _POS, "slot": {"type": "integer", "minimum": 0},
           "item": {"type": "string", "enum": ["stone", "cobblestone", "paper", "redstone", "stick",
                    "iron_ingot", "dirt", "diamond", "gold_ingot", "snowball", "wooden_sword"]},
           "count": {"type": "integer", "minimum": 0, "maximum": 64}}, "pos", "slot", "count"),
    _tool("checkpoint", "Save up to 32768 cells at their current coordinates, with block entities, "
          "scheduled ticks and queued block events. Use a margin around the entire circuit. "
          "Choose a fresh name to preserve prior work.", _SAVE, "min", "max", "name"),
    _tool("checkpoints", "List persistent checkpoint names in this lab.", {}),
    _tool("restore", "Restore a named checkpoint to its original box. Does not rewind the world "
          "clock, unmanaged entities or mechanisms outside the box.", {"name": _NAME}, "name"),
    _tool("compare", "Compare a checkpoint with its live box, including block entity changes, "
          "pending update changes and the first 512 changed coordinates.", {"name": _NAME}, "name"),
    _tool("drop_checkpoint", "Discard one temporary checkpoint. Only tmp_ names are accepted.",
          {"name": {"type": "string", "pattern": "^tmp_[A-Za-z0-9_-]{0,60}$"}}, "name"),
    _tool("undo", "Restore the previous bounded edit area. Up to 12 entries in this session. "
          "Does not rewind distant effects, simulation time or player actions.", {}),
    _tool("redo", "Reapply an undone area if available. A new edit clears redo.", {}),
    _tool("export_structure", "Export up to 8192 cells to data/structures/<name>.nbt in vanilla "
          "structure format. States only. Use a checkpoint to preserve inventories and ticks.",
          _SAVE, "min", "max", "name"),
    _tool("import_structure", "Read a local vanilla .nbt structure from data/structures, one "
          "palette and up to 8192 cells. Discards block entity data. Mirror before clockwise "
          "rotation. dest is the transformed minimum corner.", {"name": _NAME, **_TRANSFORM}, "name", "dest"),
]
