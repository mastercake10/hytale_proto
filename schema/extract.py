#!/usr/bin/env python3
"""Protocol schema from the decompiled server sources -> JSON (standard library only).

    python3 schema/extract.py <sources>/com/hypixel/hytale/protocol > schema/build-<N>.json

Reads every class's layout facts from its serialize(): packet id, direction, compression,
fixed fields with offset and type, null bits, packed booleans, variable-field offset slots,
enums and polymorphic type ids. Layout facts only; no source code ends up in the output.
"""
import json
import os
import re
import sys

PROTO_SIZE = {"BYTE": 1, "BOOL": 1, "SHORT": 2, "INT": 4, "FLOAT": 4, "LONG": 8, "DOUBLE": 8}
PROTO_TYPE = {"BYTE": "i8", "BOOL": "bool", "SHORT": "i16", "INT": "i32", "FLOAT": "f32",
              "LONG": "i64", "DOUBLE": "f64"}
WRITER = {"writeUUID": ("uuid", 16), "writeVector3f": ("vec3 f32", 12), "writeVector2f": ("vec2 f32", 8),
          "writeVector3d": ("vec3 f64", 24), "writeVector4f": ("vec4 f32", 16)}
CONSTS = ("PACKET_ID", "FIXED_BLOCK_SIZE", "NULLABLE_BIT_FIELD_SIZE", "VARIABLE_FIELD_COUNT",
          "VARIABLE_BLOCK_START", "MAX_SIZE")


def clean(name):
    """Decompiler-mangled field names (f1073id, f927x) back to their real name."""
    m = re.match(r"^f\d+(\w+)$", name)
    return m.group(1) if m else name


def method(src, signature):
    """Body of the first method whose header matches `signature` (regex), by brace counting."""
    m = re.search(signature + r"[^{;]*\{", src)
    if not m:
        return None
    i, depth = m.end(), 1
    while depth and i < len(src):
        depth += {"{": 1, "}": -1}.get(src[i], 0)
        i += 1
    return src[m.end():i - 1]


def serialize_facts(body, consts):
    """Walk serialize() line by line, keeping the stack of enclosing if-conditions.
    consts: {"Class.NAME": value} for offsets the decompiler wrote as another class's constant."""
    body = re.sub(r"offset \+ (\w+)\.([A-Z_]+)\b",
                  lambda m: f"offset + {consts.get(m.group(1) + '.' + m.group(2), m.group(0))}", body)
    stack, facts = [], {}
    nullvars, boolvars = {}, {}            # var name -> {bit: field}
    byte_of = {}                           # bits var -> byte offset
    slots = {}                             # field -> slot offset
    pending = []                           # slots written before their (non-nullable) field
    inline = []                            # variable fields written without a slot, in order

    def fact(f):
        return facts.setdefault(f, {})

    def cond_field():
        for c in reversed(stack):
            if c and c[0] in ("nn", "true"):
                return c[1]
        return None

    for raw in body.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("} else"):
            if stack:
                top = stack.pop()
                stack.append(("else", top[1]) if top else None)
            continue
        closing = line.count("}") - line.count("{") if line.startswith("}") else 0
        for _ in range(max(0, closing)):
            if stack:
                stack.pop()
        m = re.match(r"if \(this\.(\w+) != null\) \{$", line) or re.match(r"if \(this\.(\w+)\.\w+\(\) > \d+\) \{$", line)
        if m and "!= null" in line:
            stack.append(("nn", m.group(1)))
            continue
        m = re.match(r"if \(this\.(\w+)\) \{$", line)
        if m:
            stack.append(("true", m.group(1)))
            continue
        if line.endswith("{"):
            stack.append(None)
            m = re.search(r"this\.(\w+)\.(length|size\(\)) > (\d+)", line)
            if m:
                fact(m.group(1))["max"] = int(m.group(3))
            continue

        # null bits / packed booleans: "x = (byte) (x | 4)", ternaries, initialisers
        m = re.match(r"(?:byte )?(nullBits\w*|boolBits\w*) = (.*);$", line)
        if m:
            var, expr = m.groups()
            t = re.match(r"this\.(\w+)( != null)? \? \(byte\) \(0 \| (\d+)\) : \(byte\) 0$", expr)
            if t:
                field, bit = t.group(1), int(t.group(3))
            else:
                b = re.search(r"\| (\d+)\)$", expr)
                field, bit = cond_field(), int(b.group(1)) if b else None
            if field and bit:
                (nullvars if var.startswith("null") else boolvars).setdefault(var, {})[bit] = field
            continue

        m = re.match(r"mem\.set\(PacketIO\.PROTO_(\w+), offset \+ (\d+)(?: \+ (\d+))?, (.*)\);$", line)
        if m:
            proto, off, extra, expr = m.group(1), int(m.group(2)), m.group(3), m.group(4)
            off += int(extra or 0)
            v = re.match(r"(nullBits\w*|boolBits\w*)$", expr)
            if v:
                byte_of[v.group(1)] = off
                continue
            if re.match(r"\(varOffset\w* - offset\) - \w+$", expr):
                f = cond_field()
                if f:
                    slots[f] = off
                else:
                    pending.append(off)
                continue
            if expr == "-1":
                continue
            t = re.search(r"this\.(\w+)", expr)
            if t:
                f = fact(t.group(1))
                f.update(offset=off, size=PROTO_SIZE.get(proto), wire=PROTO_TYPE.get(proto, proto.lower()))
                if ".getValue()" in expr:
                    f["enum"] = True
            continue
        m = re.match(r"this\.(\w+)\.serialize\(mem, offset \+ (\d+)\);$", line)
        if m:
            fact(m.group(1)).update(offset=int(m.group(2)), nested=True)
            continue
        m = re.match(r"mem\.asSlice\(offset \+ (\d+), (\d+)L\)\.fill", line)
        if m:
            f = next((k for k, v in facts.items() if v.get("offset") == int(m.group(1))), None)
            if f:
                facts[f]["size"] = int(m.group(2))
            continue
        m = re.match(r"PacketIO\.writeFixedAsciiString\(mem, offset \+ (\d+), this\.(\w+), (\d+)\);", line)
        if m:
            n = int(m.group(3))
            fact(m.group(2)).update(offset=int(m.group(1)), size=n, wire=f"ascii[{n}]")
            continue
        m = re.match(r"MemorySegment\.copy\(this\.(\w+), 0, mem, PacketIO\.PROTO_(\w+), offset \+ (\d+), ", line)
        if m:
            fact(m.group(1)).update(offset=int(m.group(3)), wire=f"{PROTO_TYPE.get(m.group(2))}[]")
            continue
        m = re.match(r"PacketIO\.(\w+)\(mem, offset \+ (\d+), this\.(\w+)", line)
        if m and m.group(1) in WRITER:
            wire, size = WRITER[m.group(1)]
            fact(m.group(3)).update(offset=int(m.group(2)), size=size, wire=wire)
            continue
        m = re.search(r"PacketIO\.writeVar(Ascii)?String\(mem, \w+, this\.(\w+), (\d+)\)", line)
        if m:
            fact(m.group(2)).update(max=int(m.group(3)), ascii=bool(m.group(1)))
        # a write into the variable block: the field the pending slot belongs to, or an inline one
        m = re.search(r"this\.(\w+)(?:\.serialize(?:WithTypeId)?\(mem, varOffset\w*\)|, \d+\)|\.(?:length|size\(\)))", line)
        if m and "varOffset" in line:
            f = m.group(1)
            if f not in slots and f not in inline:
                if pending:
                    slots[f] = pending.pop(0)
                elif "offset +" not in line.split("varOffset")[0]:
                    inline.append(f)
            continue

    for var, bits in nullvars.items():
        for bit, f in bits.items():
            fact(f).update(null_byte=byte_of.get(var), null_bit=bit)
    for var, bits in boolvars.items():
        for bit, f in bits.items():
            fact(f).update(offset=byte_of.get(var), bit=bit, wire="bool (bit)", size=None)
    for f, off in slots.items():
        fact(f)["slot"] = off
    for i, f in enumerate(inline):
        if "slot" not in facts.get(f, {}) and "offset" not in facts.get(f, {}):
            fact(f)["inline"] = i
    return facts


def class_consts(paths):
    """{"Class.NAME": value} of every int constant, to resolve inlined offsets."""
    out = {}
    for p in paths:
        name = os.path.basename(p)[:-5]
        for k, v in re.findall(r"public static final int (\w+) = (-?\d+);", open(p, encoding="utf-8", errors="replace").read()):
            out[f"{name}.{k}"] = int(v)
    return out


def parse_class(path, consts):
    src = open(path, encoding="utf-8", errors="replace").read()
    m = re.search(r"^public (?:final )?(abstract class|class|enum) (\w+)(?: extends (\w+))?(?: implements ([\w, ]+))?", src, re.M)
    if not m:
        return None
    kind, name, base, impl = m.groups()
    out = {"name": name, "area": os.path.basename(os.path.dirname(path))}
    if kind == "enum":
        out["kind"] = "enum"
        out["values"] = [[n, int(v)] for n, v in re.findall(r"^    (\w+)\((-?\d+)\)[,;]", src, re.M)]
        return out
    for c in CONSTS:
        v = re.search(rf"public static final int {c} = (-?\d+);", src)
        if v:
            out[c.lower()] = int(v.group(1))
    out["compressed"] = bool(re.search(r"IS_COMPRESSED = true", src))
    ch = re.search(r"return NetworkChannel\.(\w+);", src)
    if ch:
        out["channel"] = ch.group(1)
    impl = [s.strip() for s in (impl or "").split(",")]
    out["kind"] = "packet" if "Packet" in impl else ("abstract" if kind.startswith("abstract") else "struct")
    if out["kind"] == "packet":
        out["to_server"], out["to_client"] = "ToServerPacket" in impl, "ToClientPacket" in impl
    if base:
        out["extends"] = base
    if out["kind"] == "abstract":
        out["subtypes"] = [[int(i), s] for i, s in re.findall(r"case (\d+):\s*\n\s*object = (\w+)\.toObject", src)]
        if not out["subtypes"]:
            out["subtypes"] = [[int(i), s] for i, s in re.findall(r"case (\d+):\s*\n\s*return (\w+)\.deserialize", src)]
        return out
    decl = re.findall(r"^    public (?!static)([\w<>\[\], .?]+?) (\w+);", src, re.M)
    body = method(src, r"public int serialize\(@Nonnull MemorySegment mem, int offset\)") or ""
    facts = serialize_facts(body, consts)
    out["fields"] = [dict(name=clean(n), type=t.strip(), **facts.get(n, {})) for t, n in decl]
    return out


def main():
    root = sys.argv[1]
    paths = sorted(os.path.join(d, f) for d, _dirs, files in os.walk(root) for f in files if f.endswith(".java"))
    consts = class_consts(paths)
    classes = {}
    for p in paths:
        c = parse_class(p, consts)
        if c:
            classes[c.pop("name")] = c
    for c in classes.values():           # nested fixed structs: size from the struct itself
        for f in c.get("fields", []):
            if f.get("nested") and not f.get("size"):
                f["size"] = classes.get(f["type"], {}).get("fixed_block_size")
    settings = open(os.path.join(root, "ProtocolSettings.java")).read() if os.path.exists(os.path.join(root, "ProtocolSettings.java")) else ""
    meta = {k.lower(): int(v) for k, v in re.findall(r"public static final int (PROTOCOL_\w+) = (-?\d+);", settings)}
    json.dump({"protocol": meta, "classes": dict(sorted(classes.items()))}, sys.stdout, indent=1, sort_keys=False)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
