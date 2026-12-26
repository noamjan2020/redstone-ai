"""Regenerate the complete bridge reference from the runtime declarations."""
from pathlib import Path
from bridge.server import TOOLS
import json

def run():
    root=Path(__file__).resolve().parents[1]/"docs"
    out=["# MCP tool reference","",f"The bridge declares {len(TOOLS)} tools. Required fields appear in bold. "
         "See [the JSON schemas](tools.json) for nested fields, types and ranges.",
         "","| Tool | Arguments | Purpose |","| --- | --- | --- |"]
    for t in TOOLS:
        schema=t["inputSchema"]
        fields=[("**"+name+"**" if name in schema.get("required",[]) else name) for name in schema.get("properties",{})]
        desc=t['description'].replace('|','\\|').replace('\n',' ')
        out.append(f"| `{t['name']}` | {', '.join(fields) or 'None'} | {desc} |")
    (root/"tools.md").write_text("\n".join(out)+"\n",encoding="utf8")
    (root/"tools.json").write_text(json.dumps(TOOLS,ensure_ascii=False,indent=2)+"\n",encoding="utf8")

if __name__=="__main__":run()
