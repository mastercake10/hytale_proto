"""Generated reference pages from the newest protocol snapshot (schema/build-<N>.json).

Every packet, struct, polymorphic type and enum of the protocol, as Markdown for build.py:
one page per protocol area ("ref-<area>") plus "ref-types" for the shared structures.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
AREA_NAMES = {"asseteditor": "Asset editor", "buildertools": "Builder tools", "interface_": "Interface",
              "serveraccess": "Server access", "worldmap": "World map"}
TOOLS = {"asseteditor", "buildertools", "machinima"}        # editor/creative tooling: own sidebar group
JAVA = {"int": "i32", "short": "i16", "byte": "i8", "boolean": "bool", "float": "f32", "double": "f64",
        "long": "i64", "String": "VarString", "UUID": "uuid"}


def latest():
    snaps = sorted(ROOT.glob("schema/build-*.json"), key=lambda p: int(re.search(r"(\d+)", p.stem).group(1)))
    return json.loads(snaps[-1].read_text(encoding="utf-8")) if snaps else None


def anchor(name):
    return name.lower()


def area_name(area):
    return AREA_NAMES.get(area, area.replace("_", " ").strip().capitalize())


def direction(to_server, to_client):
    return "both" if to_server and to_client else "to server" if to_server else "to client"


class Ref:
    def __init__(self, schema):
        self.schema = schema
        self.classes = schema["classes"]
        self.packets = {n: c for n, c in self.classes.items() if c["kind"] == "packet"}
        self.areas = sorted({c["area"] for c in self.packets.values()})
        self.page_of = {n: f"ref-{c['area']}" for n, c in self.packets.items()}
        for n, c in self.classes.items():
            self.page_of.setdefault(n, "ref-enums" if c["kind"] == "enum" else "ref-types")

    # ---- cells ---------------------------------------------------------

    def link(self, name):
        if name in self.classes:
            return f"[{name}]({self.page_of[name]}.md#{anchor(name)})"
        return f"`{name}`"

    def type_cell(self, f):
        t = f["type"]
        m = re.match(r"^Map<(\w+), (\w+(?:\[\])?)>$", t)
        if m:
            k, v = (self.type_name(x) for x in m.groups())
            return f"map: VarInt count, then ({k}, {v}) per entry"
        if t.endswith("[]") and "offset" not in f:
            inner = t[:-2]
            if inner == "byte":
                return "bytes: VarInt length, then the bytes"
            return f"array: VarInt count, then {self.type_name(inner)} per element"
        if f.get("wire", "").startswith("ascii["):
            return f"{f['wire']} (fixed, null-padded)"
        if t.endswith("[]"):
            return f"{JAVA.get(t[:-2], t[:-2])}[] (fixed)"
        if t not in self.classes and t not in JAVA and f.get("wire"):
            return f"{f['wire']} ({f['size']} bytes)" if f.get("size") else f["wire"]
        base = self.type_name(t)
        cls = self.classes.get(t)
        if cls and cls["kind"] == "enum":
            return f"{base} ({f.get('wire', 'i8')})"
        if t == "String":
            return "VarString (ASCII)" if f.get("ascii") else "VarString (UTF-8)"
        return base

    def type_name(self, t):
        if t.endswith("[]"):
            return self.type_name(t[:-2]) + "[]"
        return JAVA.get(t, self.link(t) if t in self.classes else f"`{t}`")

    def notes(self, f):
        out = []
        if "null_bit" in f:
            out.append(f"present if null bit 0x{f['null_bit']:02x} of byte {f.get('null_byte', '?')}")
        if "bit" in f:
            out.append(f"bit 0x{f['bit']:02x}")
        if f.get("max") and f["max"] < 4096000:
            out.append(f"max {f['max']}")
        if "size" in f and f.get("nested") and f["size"]:
            out.append(f"{f['size']} byte{'s' if f['size'] != 1 else ''}")
        return "; ".join(out)

    # ---- one class -----------------------------------------------------

    def rows(self, c):
        fields = c.get("fields", [])
        fixed = sorted((f for f in fields if "offset" in f), key=lambda f: (f["offset"], f.get("bit", 0)))
        slotted = sorted((f for f in fields if "slot" in f), key=lambda f: f["slot"])
        inline = sorted((f for f in fields if "inline" in f), key=lambda f: f["inline"])
        unknown = [f for f in fields if not any(k in f for k in ("offset", "slot", "inline"))]
        rows = []
        null_bytes = sorted({f["null_byte"] for f in fields if f.get("null_byte") is not None})
        for b in null_bytes:
            rows.append((b, f"| {b} | *null bits* | u8 | bit set = optional field present |"))
        for f in fixed:
            rows.append((f["offset"], f"| {f['offset']} | `{f['name']}` | {self.type_cell(f)} | {self.notes(f)} |"))
        rows.sort(key=lambda r: r[0])
        out = [r[1] for r in rows]
        vbs = c.get("variable_block_start")
        for f in slotted:
            out.append(f"| {f['slot']} | `{f['name']}` offset | i32 | -1 if absent, else offset of the value "
                       f"from byte {vbs} |")
        for f in slotted:
            out.append(f"| var | `{f['name']}` | {self.type_cell(f)} | {self.notes(f)} |")
        for f in inline:
            out.append(f"| {vbs if f['inline'] == 0 else 'var'} | `{f['name']}` | {self.type_cell(f)} | "
                       f"{'; '.join(x for x in ('follows the fixed block', self.notes(f)) if x)} |")
        for f in unknown:
            out.append(f"| ? | `{f['name']}` | {self.type_cell(f)} | layout not extracted |")
        return out

    def section(self, name, c, level=2):
        lines = [f"{'#' * level} {name}", ""]
        if c["kind"] == "packet":
            to = direction(c.get("to_server"), c.get("to_client"))
            meta = [f"ID **{c.get('packet_id')}**", to, "compressed (zstd)" if c.get("compressed") else "uncompressed"]
            if c.get("channel"):
                meta.append(f"channel {c['channel']}")
            lines.append(", ".join(meta) + ".")
            lines.append("")
        if c["kind"] == "enum":
            lines += ["| Value | Name |", "|---:|---|"] + [f"| {v} | `{n}` |" for n, v in c["values"]] + [""]
            return lines
        if c["kind"] == "abstract":
            lines.append("Polymorphic: a VarInt type id, then the body of that type.")
            lines.append("")
            lines += ["| Type id | Type |", "|---:|---|"] + [f"| {i} | {self.link(s)} |" for i, s in c["subtypes"]] + [""]
            return lines
        size = [f"fixed block {c.get('fixed_block_size', '?')} bytes"]
        if c.get("variable_field_count"):
            size.append(f"{c['variable_field_count']} variable field(s) after byte {c.get('variable_block_start')}")
        if c.get("max_size") is not None and c.get("max_size") == c.get("fixed_block_size"):
            size.append("no variable part")
        if c.get("extends"):
            size.append(f"subtype of {self.link(c['extends'])}")
        lines.append(", ".join(size).capitalize() + ".")
        lines.append("")
        rows = self.rows(c)
        if rows:
            lines += ["| Offset | Field | Type | Notes |", "|---:|---|---|---|"] + rows + [""]
        else:
            lines += ["No fields.", ""]
        return lines

    # ---- pages ---------------------------------------------------------

    def type_names(self):
        """[(name, kind)] of every documented type, for the index."""
        return sorted((n, c["kind"]) for n, c in self.classes.items()
                      if c["kind"] != "packet" and n != "ReadCursor")

    @staticmethod
    def letters(names):
        """A-Z jump line and {letter: [names]}."""
        groups = {}
        for n in names:
            groups.setdefault(n[0].upper(), []).append(n)
        jump = " · ".join(f"[{k}](#{k.lower()})" for k in sorted(groups))
        return jump, groups

    def pages(self, version_note):
        """{page name: (title, markdown)}."""
        out = {}
        for area in self.areas:
            names = sorted((n for n, c in self.packets.items() if c["area"] == area),
                           key=lambda n: self.packets[n].get("packet_id", 0))
            title = f"{area_name(area)} packets"
            md = [f"# {title}", "", f"Generated from the protocol definitions ({version_note}). "
                  "Offsets are relative to the packet body. Layout only; see the other pages for meaning.", "",
                  "| ID | Packet | Direction |", "|---:|---|---|"]
            md += [f"| {self.packets[n].get('packet_id')} | [{n}](#{anchor(n)}) | "
                   f"{direction(self.packets[n].get('to_server'), self.packets[n].get('to_client'))} |" for n in names]
            md.append("")
            for n in names:
                md += self.section(n, self.packets[n])
            out[f"ref-{area}"] = (title, "\n".join(md))
        for page, title, kinds, intro in (
                ("ref-types", "Types", ("struct", "abstract"),
                 "Structures and polymorphic types used by the packets"),
                ("ref-enums", "Enums", ("enum",), "Enums used by the packets")):
            names = sorted(n for n, c in self.classes.items() if c["kind"] in kinds and n != "ReadCursor")
            jump, groups = self.letters(names)
            md = [f"# {title}", "", f"{intro} ({version_note}). Generated; layout only. {len(names)} entries.", "",
                  jump, ""]
            for letter in sorted(groups):
                md += [f"## {letter}", ""]
                for n in groups[letter]:
                    md += self.section(n, self.classes[n], level=3)
            out[page] = (title, "\n".join(md))
        return out
