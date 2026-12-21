"""Compare original Waze builds or verify a tree after applying the smali patches."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from dataclasses import dataclass
from itertools import islice
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from zipfile import BadZipFile

import compatibility as c
import native_analysis
import patch_sites

METHOD = re.compile(r"^\.method ([^\n]+)\n(.*?)^\.end method", re.M | re.S)
TYPE = re.compile(r"L[\w$/]+;")
SHORT = re.compile(r"(?<=/)[a-z]{1,3}(?=;)|(?<=->)[a-z]{1,3}(?=[:(])")


def shape(signature):
    return TYPE.sub("L;", signature[signature.index("("):])


@dataclass
class Method:
    owner: str
    signature: str
    flags: set
    path: str
    line: int
    end: int
    body: str

    def location(self):
        return dict(file=self.path, line=self.line, method=f"L{self.owner};->{self.signature}")

    def kind(self):
        name = self.signature.split("(")[0]
        return ("static" in self.flags, name if name.startswith("<") else "", shape(self.signature))


def methods(path, text):
    owner = c.CLASS.search(text)
    if not owner:
        return
    offset, line = 0, 1
    for match in METHOD.finditer(text):
        *flags, signature = match[1].split()
        line += text.count("\n", offset, match.start())
        offset = match.start()
        yield Method(owner[1], signature, set(flags), path, line,
                     line + text.count("\n", match.start(), match.end()), match[2])


def instructions(method):
    """Ignore debug metadata, retain operands and branch targets for exact comparison."""
    return tuple(line.strip() for line in method.body.splitlines()
                 if line.strip() and not line.lstrip().startswith(("#", ".line ", ".local ",
                    ".end local", ".restart local", ".prologue", ".source ")))


def features(method):
    ops, refs, constants = [], Counter(), Counter()
    for line in instructions(method):
        if line.startswith((".", ":")):
            continue
        op = line.split()[0].split("/")[0]
        ops.append(op)
        if op.startswith("const"):
            constants[line.partition(",")[2].strip()] += 1
        for owner, member in c.REFERENCE.findall(line):
            # Include both exact and obfuscation-tolerant references.
            ref = f"L{owner};->{member}"
            refs[ref] += 1
            refs[SHORT.sub("*", ref)] += 1
    return Counter(zip(ops, ops[1:])), refs, constants


def similarity(left, right):
    total = weight = 0
    evidence = []
    for a, b, points, label in zip(left, right, (40, 40, 20), ("sequências", "referências", "constantes")):
        size = sum(a.values()) + sum(b.values())
        if size:
            overlap = sum((a & b).values())
            weight += points
            total += points * 2 * overlap / size
            if overlap:
                evidence.append(label)
    return (round(100 * total / weight) if weight else 0), evidence


class Tree:
    def __init__(self, root):
        self.root = root
        self.roots = c.Smali(root).roots
        self.classes = {}

    def lookup(self, owner, signature, seen=None):
        if seen is None:
            seen = set()
        if owner in seen or owner.startswith(c.EXTERNAL):
            return None
        seen.add(owner)
        table, parents = self.load(owner)
        if signature in table or signature.startswith("<"):
            return table.get(signature)
        for parent in parents:
            found = self.lookup(parent, signature, seen)
            if found:
                return found
        return None

    def candidates(self, package, kinds):
        # Scan a package only when at least one dependency changed, across all DEX files.
        for dex in self.roots:
            for file in sorted((dex / package).glob("*.smali")):
                text = file.read_text(encoding="utf8")
                for method in methods(file.relative_to(self.root).as_posix(), text):
                    if method.owner.rpartition("/")[0] == package and method.kind() in kinds:
                        yield method

    def load(self, owner):
        if owner not in self.classes:
            self.classes[owner] = ({}, [])
            for dex in self.roots:
                file = dex / (owner + ".smali")
                if not file.is_file():
                    continue
                text = file.read_text(encoding="utf8")
                declared = c.CLASS.search(text)
                if declared and declared[1] == owner:
                    table = {m.signature: m for m in methods(file.relative_to(self.root).as_posix(), text)}
                    self.classes[owner] = table, c.PARENT.findall(text)
                    break
        return self.classes[owner]


def collect(reference, edits, additions, reflection, sites_out=None, origins=None, *, impact=None, keys=None):
    """Identify the original methods enclosing edits and methods called by our bridges."""
    targets = defaultdict(set)
    if impact is None:
        impact = c.IMPACT
    if keys is None:
        keys = c.BY_STEM

    def track(owner, signature, ids, key):
        targets[owner, signature].update(ids)
        if origins is not None:
            origins[owner, signature].add(key)

    def bridge(source, ids, key):
        for owner, signature in c.REFERENCE.findall(source):
            if "(" in signature and not owner.startswith(c.EXTERNAL):
                track(owner, signature, ids, key)

    inserted_methods = set()
    for relative, patch in edits.items():
        path = reference.root / relative
        source = path.read_text(encoding="utf8")
        if c.PATCH["digest"](source) != patch["inputSha256"]:
            raise ValueError(f"Referência incompatível com edits.json em {relative}. Use o original sem patches.")
        key = keys[path.stem]
        ids = impact[path.stem].split()
        sites = list(methods(relative, source))
        lines = source.splitlines()
        for edit in patch["edits"]:
            # Patch indices are zero-based. Edits outside methods are covered by file hashes.
            inserted = "".join(x for x in edit["replacement"] if isinstance(x, str))
            for signature in re.findall(r"^\.method .*? (\S+\(\S+)", inserted, re.M):
                inserted_methods.add((c.CLASS.search(source)[1], signature))
            enclosing = None
            for method in sites:
                if method.line <= edit["start"] < method.end:
                    track(method.owner, method.signature, ids, key)
                    enclosing = method
                    break
            if sites_out is not None:
                sites_out.append(dict(file=relative, dependency=key, index=edit["start"], ids=ids,
                                      edit_sha256=edit_digest(edit),
                                      static=bool(enclosing and "static" in enclosing.flags),
                                      forwarded=forwarded_parameters(enclosing) if enclosing else [],
                                      **patch_sites.describe(lines, enclosing, edit),
                                      original=enclosing.location() if enclosing else None))
            bridge(inserted, ids, key)
    added_classes = set()
    for path in additions:
        source = path.read_text(encoding="utf8")
        added_classes.add(c.CLASS.search(source)[1])
        stem = Path(path.name).stem
        bridge(source, impact[stem].split(), keys[stem])
    for key, (ids, contracts) in reflection.items():
        for line in contracts.strip().splitlines():
            owner, *members = line.split()
            for member in members:
                if "(" in member:
                    track(owner, member.lstrip("+"), ids.split(), key)
    return {key: ids for key, ids in targets.items()
            if key[0] not in added_classes and key not in inserted_methods}


def ambiguous(matches):
    return len(matches) > 1 and matches[0]["score"] - matches[1]["score"] <= 10


def offer(row, method, score, evidence):
    matches = row["candidates"]
    for hit in matches:
        if hit["method"] == method.location()["method"]:
            if hit["score"] >= score:
                return
            matches.remove(hit)
            break
    matches.append(dict(**method.location(), score=score, evidence=evidence))
    matches.sort(key=lambda x: (-x["score"], x["method"]))
    del matches[3:]


# Only retain occurrences of anchors requested by unresolved methods.
ANCHOR = re.compile(rb', ("[^"\r\n]{4,}"|L[\w$/]+;->[^\s,]+)')
MAX_ANCHOR_FILES = 12


def rare_files(tree, wanted):
    def fail(error):
        raise error

    def scan(path):
        return path, wanted.intersection(ANCHOR.findall(path.read_bytes()))

    # Bound outstanding reads even on Python versions where map eagerly submits all jobs.
    files = defaultdict(list)
    paths = (Path(folder) / name for dex in tree.roots
             for folder, _, names in os.walk(dex, onerror=fail)
             for name in names if name.endswith(".smali"))
    with ThreadPoolExecutor(max_workers=8) as pool:
        while batch := list(islice(paths, 512)):
            for path, tokens in pool.map(scan, batch):
                for token in tokens:
                    if len(files[token]) <= MAX_ANCHOR_FILES:
                        files[token].append(path)
    return {token: hits for token, hits in files.items() if len(hits) <= MAX_ANCHOR_FILES}


def returned_field(method):
    """Recognize a direct instance getter only when the loaded register is returned."""
    ops = [line for line in instructions(method) if not line.startswith(".")]
    if len(ops) == 2:
        load = re.fullmatch(r"iget[\w-]* (\w+), p0, L" + re.escape(method.owner) + r";->(\S+)", ops[0])
        if load:
            kind = load[2].partition(":")[2][:1]
            suffix = {"L": "-object", "[": "-object", "J": "-wide", "D": "-wide",
                      "I": "", "F": "", "B": "-byte", "C": "-char", "S": "-short", "Z": "-boolean"}
            if kind in suffix and ops[0].startswith("iget" + suffix[kind] + " "):
                ret = suffix[kind] if kind in "L[JD" else ""
                if ops[1] == f"return{ret} {load[1]}":
                    return load[2]
    return None


def class_strings(source):
    return {s for s in ANCHOR.findall(source) if s.startswith(b'"')}


def search_other_packages(reference, candidate, unresolved):
    requests, wanted = [], set()
    for old, fp, row in unresolved:
        strings = class_strings((reference.root / old.path).read_bytes())
        refs = {s for s in ANCHOR.findall(old.body.encode()) if s.startswith(b"L")}
        wanted.update(strings | refs)
        requests.append((old, fp, row, strings, refs))
    if not wanted:
        return
    index = rare_files(candidate, wanted)
    for old, fp, row, strings, refs in requests:
        hits = defaultdict(set)
        for token in strings | refs:
            for path in index.get(token, ()):
                hits[path].add(token)
        field = returned_field(old)
        for path, tokens in hits.items():
            literals = tokens & strings
            if len(literals) < 2 and (field or not tokens & refs):
                continue
            source = path.read_text(encoding="utf8")
            if field:
                other = class_strings(source.encode())
                overlap = 2 * len(strings & other) / (len(strings) + len(other))
            for method in methods(path.relative_to(candidate.root).as_posix(), source):
                if (method.kind() != old.kind() or
                        method.owner.rpartition("/")[0] == old.owner.rpartition("/")[0]):
                    continue
                direct = tokens & refs & set(ANCHOR.findall(method.body.encode()))
                if not direct and len(literals) < 2:
                    continue
                if field:
                    if returned_field(method) != field:
                        continue
                    score = 70 + round(30 * overlap)
                    evidence = ["retorno direto de " + field, f"strings da classe: {overlap:.0%}"]
                else:
                    score, evidence = similarity(fp, features(method))
                    if score < 70 or len(evidence) < 2:
                        continue
                evidence.append("outro pacote")
                if literals:
                    evidence.append(f"{len(literals)} strings raras na classe")
                if direct:
                    evidence.append("referência rara " + min(direct).decode())
                offer(row, method, score, evidence)


def descriptor(signature):
    return signature[signature.index("("):]


def forwarded(method, desc):
    return any(line.startswith("invoke-") and line.endswith(desc) for line in instructions(method))


def local_slots(ops, parameters):
    if ops and (layout := re.fullmatch(r"\.(locals|registers) (\d+)", ops[0])):
        return int(layout[2]) - (parameters if layout[1] == "registers" else 0)
    return None


def wide_destination(op):
    return "wide" in op or op.partition("/")[0].endswith(("-long", "-double"))


def register_write(line):
    write = re.match(r"([\w/-]+) ([pv]\d+)(?:,|$)", line)
    if write and not write[1].startswith(("if-", "iput", "sput", "aput", "check-cast")):
        return write
    return None


def forwarded_parameters(method):
    """Identify a unique interface call forwarding all single-word parameters in order."""
    desc = descriptor(method.signature)
    if "static" in method.flags or not re.fullmatch(r"\((?:[ZBCSIF]|L[\w$/]+;){2,}\)V", desc):
        return []
    types = re.findall(r"L[\w$/]+;|[ZBCSIF]", desc[1:-2])
    ordered = [f"p{i+1}" for i in range(len(types))]
    ops = instructions(method)
    count = local_slots(ops, len(types)+1)
    calls = [line for line in ops
             if line.startswith("invoke-interface {") and line.endswith(desc)]
    if len(calls) != 1 or calls[0].split("}")[0].split(", ")[1:] != ordered:
        return []
    aliases = set(ordered)
    if count is not None:
        aliases.update(f"v{count+i+1}" for i in range(len(types)))
    if any(line.startswith(".catch") for line in ops) or not stable_loop_arguments(ops, ops.index(calls[0]), aliases):
        return []
    for line in ops:
        if line == calls[0]:
            break
        write = register_write(line)
        if write:
            reg = write[2]
            high = int(reg[1:]) + int(wide_destination(write[1]))
            if (reg.startswith("p") and high > 0) or (reg.startswith("v") and count is not None and high > count):
                return []
    return types


def stable_loop_arguments(ops, call, registers):
    """Reject a path from a callback back to itself that writes an argument."""
    labels = {line: i for i, line in enumerate(ops) if line.startswith(":")}
    pending = [(call+1, False)]
    seen = set()
    while pending:
        index, changed = pending.pop()
        if index == call:
            if changed:
                return False
            continue
        if index >= len(ops) or (index, changed) in seen:
            continue
        seen.add((index, changed))
        line = ops[index]
        if line.startswith(("return", "throw")):
            continue
        if line.startswith(("packed-switch", "sparse-switch")):
            return False
        if line.startswith(("goto", "if-")):
            target = labels.get(line.split()[-1])
            if target is None:
                return False
            pending.append((target, changed))
            if line.startswith("goto"):
                continue
        write = register_write(line)
        if write:
            reg = write[2]
            changed |= reg in registers or (wide_destination(write[1])
                                           and reg[0] + str(int(reg[1:])+1) in registers)
        pending.append((index+1, changed))
    return True


def unpacked_arguments(method, desc, bindings=None):
    """Track getter results defined before branching, rejecting visible overwrites."""
    if not re.fullmatch(r"\(L[\w$/]+;\)V", descriptor(method.signature)):
        return []
    owner = descriptor(method.signature)[1:-2]
    ops = instructions(method)
    if "static" in method.flags or any(line.startswith(".catch") for line in ops):
        return []
    # One receiver and one object parameter occupy the final two slots.
    locals_count = local_slots(ops, 2)
    values = {}
    prefix = "invoke-virtual {p1}, " + owner + "->"
    collecting = True
    for i, line in enumerate(ops):
        if line.startswith(("goto", "return", "throw", "packed-switch", "sparse-switch")):
            break
        if line.startswith(("if-", ":")):
            collecting = False
        if line.startswith("invoke-interface {") and line.endswith(desc):
            regs = line.split("{")[1].split("}")[0].split(", ")[1:]
            if len(regs) >= 2 and len(set(regs)) == len(regs) and all(reg in values for reg in regs):
                types = "".join(values[reg].split("()")[1] for reg in regs)
                if desc == f"({types})V":
                    if not stable_loop_arguments(ops, i, regs):
                        return []
                    if bindings is not None:
                        bindings.update({f"p{i}": (reg, values[reg]) for i, reg in enumerate(regs, 1)})
                    return [f"{reg} ← {values[reg]}" for reg in regs]
        write = register_write(line)
        if not write:
            continue
        reg = write[2]
        values.pop(reg, None)
        wide = wide_destination(write[1])
        high = int(reg[1:]) + int(wide)
        if wide:
            values.pop(reg[0] + str(high), None)
            if reg == "p0":
                collecting = False
        if reg.startswith("v") and locals_count is not None and high >= locals_count:
            return []
        if reg == "p1":
            collecting = False
        if collecting and write[1].startswith("move-result") and i:
            if ops[i-1].startswith(prefix) and "()" in ops[i-1]:
                getter = ops[i-1][len(prefix):]
                result = getter.partition("()")[2]
                expected = "move-result-object" if result.startswith(("L", "[")) else "move-result"
                if write[1] == expected and result not in ("J", "D", "V"):
                    values[reg] = getter
    return []


def abstract_match(reference, candidate, old, new):
    if old.flags != new.flags or old.kind() != new.kind():
        return

    def contract(method):
        return TYPE.sub(lambda t: t[0] if t[0].startswith(("Ljava/", "Landroid/")) else "L;",
                        descriptor(method.signature))

    if contract(old) != contract(new):
        return
    left = Counter(m.kind() for m in reference.load(old.owner)[0].values())
    right = Counter(m.kind() for m in candidate.load(new.owner)[0].values())
    common = sum((left & right).values())
    total = sum(left.values()) + sum(right.values())
    if common >= 4 and 2 * common / total >= 0.85:
        return 88, ["contrato abstrato " + contract(old), f"{common} assinaturas de classe compatíveis"]


def structural_match(old, new):
    """Additional local evidence for rewritten callbacks with little opcode overlap."""
    before, after = descriptor(old.signature), descriptor(new.signature)
    if old.owner == new.owner and old.flags == new.flags and old.kind() == new.kind():
        name = old.signature.split("(")[0]
        if (len(name) > 3 and new.signature.startswith(name + "(")
                and "abstract" in old.flags and before.split(")")[0] == after.split(")")[0]):
            return 86, ["mesma classe e método abstrato", "mesmos argumentos"]
        if before == after and before.endswith(")L" + old.owner + ";") and "static" in old.flags:
            def local_ops(method):
                pattern = re.compile(r"(L" + re.escape(method.owner) + r";->)[\w$]+(?=[:(])")
                return tuple(pattern.sub(r"\1*", line) for line in instructions(method))

            ops = local_ops(old)
            if len(ops) >= 5 and ops == local_ops(new):
                return 94, ["mesma classe e assinatura de tipos", "mesmo fluxo com membros renomeados"]
        if (name == new.signature.split("(")[0] and not name.startswith("<")
                and before != after and len(instructions(old)) >= 4
                and similarity(features(old), features(new))[0] >= 85):
            return 98, ["mesma classe e nome", "instruções semelhantes com tipos alterados"]
    if not before.endswith(")V") or old.signature.startswith("<"):
        return
    if "static" in old.flags and "static" not in new.flags:
        receiver = "(L" + old.owner + ";"
        if (before.startswith(receiver) and "(" + before[len(receiver):] == after
                and TYPE.search(after) and forwarded(old, after) and forwarded(new, after)):
            return 85, ["receptor estático convertido em instância", "repasse de " + after]
        return
    if "static" in old.flags or "static" in new.flags:
        return
    if before != after:
        if any(line.startswith("invoke-interface ") and line.endswith(before) for line in instructions(old)):
            args = unpacked_arguments(new, before)
            if args:
                return 87, ["argumentos extraídos de um objeto", "callback " + before, *args]
        return
    if old.signature == new.signature and "JNI(" in old.signature and old.flags == new.flags:
        return 92, ["assinatura JNI preservada", "mesmos modificadores"]
    types = {t[1:-1] for t in TYPE.findall(before) if not t.startswith(("Ljava/", "Landroid/"))}
    if not types:
        return
    def reads(method):
        return [(owner, member) for owner, member in c.REFERENCE.findall(method.body)
                if owner in types and "(" in member]

    calls = reads(old)
    if len(set(calls)) >= 2 and calls == reads(new):
        return 95, ["mesmo parâmetro " + before, f"mesma sequência de {len(calls)} chamadas no tipo"]
    def transfers(method):
        return {descriptor(member) for _, member in c.REFERENCE.findall(method.body)
                if "(" in member and any("L" + t + ";" in member.split(")")[0] for t in types)}

    shared = transfers(old) & transfers(new)
    if shared and any(len(t.rsplit("/", 1)[-1]) > 3 for t in types):
        return 85, ["mesmo parâmetro " + before, "repasse de " + min(shared)]

    def call_sites(method):
        return [(line.split("}")[0], descriptor(line)) for line in instructions(method)
                if line.startswith("invoke-") and "(" in line]

    sites = call_sites(old)
    if len(sites) >= 3 and sites == call_sites(new):
        constants = {line for line in instructions(old) if line.startswith("const/")}
        same = constants.intersection(instructions(new))
        if same:
            return 82, ["mesmos registradores e descritores nas chamadas", min(same)]


def type_links(changes):
    """Only align object positions when the entire descriptor shape agrees."""
    links = defaultdict(set)
    for row in changes:
        hits = row["candidates"]
        if row["change"] != "ausente" or not hits or ambiguous(hits):
            continue
        owner, old = row["original"]["method"].split(";->")
        target, new = hits[0]["method"].split(";->")
        links[owner[1:]].add(target[1:])
        if shape(old) == shape(new):
            for left, right in zip(TYPE.findall(descriptor(old)), TYPE.findall(descriptor(new))):
                links[left[1:-1]].add(right[1:-1])
    return {key: next(iter(values)) for key, values in links.items() if len(values) == 1}


def refine_types(candidate, requests, changes):
    # One further hop allows a getter's return type to identify another getter's owner.
    for _ in range(2):
        links = type_links(changes)
        for old, _, row in requests:
            if row["change"] != "ausente" or (row["candidates"] and not ambiguous(row["candidates"])):
                continue
            field = returned_field(old)
            if not field and "abstract" not in old.flags:
                continue
            owner = links.get(old.owner)
            result = descriptor(old.signature).split(")")[1]
            mapped = links.get(result[1:-1]) if result.startswith("L") else None
            if owner:
                options = candidate.load(owner)[0].values()
            elif field and mapped and "L" + mapped + ";" != result:
                options = candidate.candidates(old.owner.rpartition("/")[0], {old.kind()})
            else:
                continue
            for new in options:
                if new.kind() != old.kind() or old.flags != new.flags:
                    continue
                if mapped and not new.signature.endswith(")L" + mapped + ";"):
                    continue
                if field:
                    other = returned_field(new)
                    if not other or field.split(":")[0] != other.split(":")[0]:
                        continue
                    evidence = ["campo retornado " + other]
                elif descriptor(old.signature) == descriptor(new.signature):
                    evidence = ["mesmo contrato abstrato " + descriptor(old.signature)]
                else:
                    continue
                evidence.append("classe inferida " + owner if owner else "retorno inferido " + mapped)
                offer(row, new, 95, evidence)


def trace_classes(changes):
    """Report tentative owner splits and merges only for distinct, clear method pairs."""
    outgoing, incoming = defaultdict(set), defaultdict(set)
    links = []
    for row in changes:
        hits = row["candidates"]
        if row["change"] != "ausente" or not hits or ambiguous(hits):
            continue
        source = row["original"]["method"].split(";->")[0][1:]
        target = hits[0]["method"].split(";->")[0][1:]
        outgoing[source].add(target)
        incoming[target].add(source)
        links.append((row, source, target))
    for row, source, target in links:
        if len(outgoing[source]) > 1:
            row["possible_split"] = sorted(outgoing[source])
        if len(incoming[target]) > 1:
            row["possible_merge"] = sorted(incoming[target])


def related_contracts(tree, changes):
    """Cross-check moved classes against related contracts without assuming their new package."""
    favorites = [row for row in changes if "favorites.load" in row["dependencies"]]
    nearby = [row for row in changes if "search.nearby" in row["dependencies"]]
    for row in favorites:
        for hit in list(row["candidates"]):
            owner, signature = hit["method"][1:].split(";->")
            if not signature.startswith("<init>(Lcom/waze/jni/protos/favorites/Favorite;)"):
                continue
            table, _ = tree.load(owner)
            addresses = [m for m in table.values()
                         if descriptor(m.signature) == "()Lcom/waze/place/data/AddressItem;"]
            names = [m for m in table.values() if descriptor(m.signature) == "()Ljava/lang/String;"
                     and "Lcom/waze/jni/protos/favorites/Favorite;->getName()" in m.body]
            if not addresses or not names:
                continue
            hit["favorite_pair"] = dict(address=[m.signature for m in addresses], name=[m.signature for m in names])
            for other in favorites:
                if other["original"]["file"] != row["original"]["file"]:
                    continue
                for method in addresses + names:
                    if descriptor(other["original"]["method"]) == descriptor(method.signature):
                        offer(other, method, 98, [hit["method"], "AddressItem + Favorite.getName"])
    consumers = [hit["method"] for row in nearby for hit in row["candidates"]
                 if ";Ljava/util/Set;" in hit["method"]]
    packages = {hit["method"][1:].split(";->")[0].rpartition("/")[0]
                for row in nearby for hit in row["candidates"]}
    for row in nearby:
        if not row["original"]["method"].endswith("-><init>(Ljava/lang/String;)V"):
            continue
        for package in sorted(packages):
            for method in tree.candidates(package, {(False, "<init>", "(L;)V")}):
                if method.signature != "<init>(Ljava/lang/String;)V" or '"categoryId"' not in method.body:
                    continue
                for parent in tree.load(method.owner)[1]:
                    for consumer in consumers:
                        if descriptor(consumer).startswith("(L" + parent + ";"):
                            offer(row, method, 98, ["categoryId", "extends " + parent, consumer])


def waypoint_reads(tree, getter):
    """Track the state getter through the flow read and null check in navigation callers."""
    uses = defaultdict(list)
    desc = descriptor(getter.signature)
    package = "L" + getter.owner.rpartition("/")[0] + "/"
    flow_package = desc[2:].rpartition("/")[0] + "/"
    pattern = re.compile(r"invoke-(?:interface|virtual) \{\w+\}, (" + re.escape(package)
                         + r"[\w$]+;->\w+\(\)(" + re.escape(flow_package) + r"[\w$]+;))")
    for dex in tree.roots:
        for path in sorted((dex / "com/waze/modules/navigation").glob("*.smali")):
            source = path.read_text(encoding="utf8")
            if package not in source:
                continue
            for caller in methods(path.relative_to(tree.root).as_posix(), source):
                ops = instructions(caller)
                for i in range(len(ops)-4):
                    call = pattern.fullmatch(ops[i])
                    if not call:
                        continue
                    first = re.fullmatch(r"move-result-object (\w+)", ops[i+1])
                    second = re.fullmatch(r"move-result-object (\w+)", ops[i+3])
                    if (first and second and re.fullmatch(
                            r"invoke-interface \{" + first[1] + r"\}, " + re.escape(call[2])
                            + r"->\w+\(\)Ljava/lang/Object;", ops[i+2])
                            and re.match(r"if-(?:eqz|nez) " + second[1] + ", ", ops[i+4])):
                        uses[call[1]].append(dict(**caller.location(), read=ops[i+2], branch=ops[i+4]))
    return uses


def compare(reference, candidate, targets, origins=None, popup_ids=None):
    changed = []
    pending = defaultdict(list)
    checked = 0
    for (owner, signature), ids in sorted(targets.items()):
        old = reference.lookup(owner, signature)
        if not old:
            raise ValueError(f"Contrato ausente na referência L{owner};->{signature}")
        dependencies = sorted(origins[owner, signature]) if origins is not None else []
        checked += 1
        new = candidate.lookup(owner, signature)
        reads = None
        if "navigation.waypoint_state" in dependencies and descriptor(signature).startswith("()L"):
            if old.location()["method"] in waypoint_reads(reference, old):
                reads = waypoint_reads(candidate, old)
        same_usage = reads is None or set(reads) == {old.location()["method"]}
        if (same_usage and new and new.owner == old.owner and new.flags == old.flags
                and instructions(new) == instructions(old)):
            if new.path != old.path:
                changed.append(dict(ids=sorted(ids), dependencies=dependencies, original=old.location(), current=new.location(),
                                    candidates=[], change="movido", review="Conferir DEX de destino e empacotamento"))
            continue
        row = dict(ids=sorted(ids), dependencies=dependencies, original=old.location(), candidates=[],
                   change="alterado" if new else "ausente")
        if new:
            row["current"] = new.location()
        changed.append(row)
        if reads is not None:
            row["caller_evidence"] = reads
            for name, callers in reads.items():
                target = candidate.lookup(*name[1:].split(";->", 1))
                if target and target.flags == old.flags:
                    offer(row, target, 100, [callers[0]["method"], callers[0]["read"], callers[0]["branch"]])
        fingerprint = features(old)
        if ("abstract" not in old.flags and not fingerprint[1] and not fingerprint[2]
                and sum(fingerprint[0].values()) < 4):
            row["review"] = "Confirmar chamadores" if reads else "Pouca evidência para sugerir substituto"
            continue
        pending[old.owner.rpartition("/")[0]].append((old, fingerprint, row))

    for package, requests in pending.items():
        by_kind = defaultdict(list)
        for old, fingerprint, row in requests:
            by_kind[old.kind()].append((old, fingerprint, row))
            if row["change"] != "ausente":
                continue
            desc = descriptor(old.signature)
            receiver = "(L" + old.owner + ";"
            if "static" in old.flags and desc.startswith(receiver):
                by_kind[False, "", shape("(" + desc[len(receiver):])].append((old, fingerprint, row))
            elif ("static" not in old.flags and desc.endswith(")V") and shape(desc) != "(L;)V"
                  and forwarded(old, desc) and not old.signature.startswith("<")):
                by_kind[False, "", "(L;)V"].append((old, fingerprint, row))
        for method in candidate.candidates(package, by_kind):
            fp = features(method)
            for old, fingerprint, row in by_kind[method.kind()]:
                if (method.owner, method.signature) == (old.owner, old.signature):
                    continue
                score, evidence = similarity(fingerprint, fp) if old.kind() == method.kind() else (0, [])
                extra = structural_match(old, method) if row["change"] == "ausente" else None
                if not extra and "abstract" in old.flags and row["change"] == "ausente":
                    extra = abstract_match(reference, candidate, old, method)
                if "map.coordinates_compose" in row["dependencies"] and popup_ids:
                    names = ["string/MAP_POPUP_MENU_" + key for key in ("PREVIEW", "SET_PARKED")]
                    constants = set(re.findall(r"0x[0-9a-f]+", method.body))
                    if ("DetailsOverflowSheet" in method.body and all(
                            len(popup_ids.get(name, [])) == 1 and popup_ids[name][0] in constants for name in names)):
                        offer(row, method, 100, names + ["DetailsOverflowSheet"])
                if extra and (extra[0] > score or len(evidence) < 2):
                    offer(row, method, *extra)
                elif score >= 70 and len(evidence) >= 2:
                    offer(row, method, score, evidence)
    search_other_packages(reference, candidate, [
        request for requests in pending.values() for request in requests
        if request[2]["change"] == "ausente" and not request[2]["candidates"]])
    refine_types(candidate, [item for group in pending.values() for item in group], changed)
    related_contracts(candidate, changed)
    for requests in pending.values():
        for _, _, row in requests:
            matches = row["candidates"]
            for hit in matches:
                if "caller_evidence" in row and hit["method"] not in row["caller_evidence"]:
                    hit["score"] = min(85, hit["score"])
                if ("map.coordinates_compose" in row["dependencies"] and
                        any("DetailsOverflowSheet" in h["evidence"] for h in matches)
                        and "DetailsOverflowSheet" not in hit["evidence"]):
                    hit["score"] = min(85, hit["score"])
            matches.sort(key=lambda hit: (-hit["score"], hit["method"]))
            if row.get("caller_evidence") == {}:
                row["review"] = "Uso do valor não confirmado no chamador de navegação"
            elif not matches:
                row["review"] = "Sem candidato com evidência suficiente"
            elif ambiguous(matches):
                row["review"] = "Ambíguo, comparar os candidatos manualmente"
            else:
                row["review"] = "Confirmar chamadas, parâmetros e efeito antes de adaptar"
    trace_classes(changed)
    return checked, changed


def edit_digest(edit):
    return c.PATCH["digest"](json.dumps(edit, sort_keys=True))


def locate_sites(old, new, sites, changes):
    by_method = {row["original"]["method"]: row for row in changes}
    for site in sites:
        site.update(status="unresolved", suggestions=[])
        if not site["original"]:
            if site["anchor"] == "append":
                path = new.root / site["file"]
                if path.is_file():
                    text = path.read_text(encoding="utf8")
                    original = (old.root / site["file"]).read_text(encoding="utf8")
                    if c.CLASS.search(text) and c.CLASS.search(text)[1] == c.CLASS.search(original)[1]:
                        end = len(text.splitlines())
                        site["suggestions"].append(dict(file=site["file"], index=end, end=end, reason="append",
                                                        source_sha256=c.PATCH["digest"](text)))
                        site["status"] = "review"
            continue
        name = site["original"]["method"]
        owner, signature = name[1:].split(";->", 1)
        match = new.lookup(owner, signature)
        site["current"] = match.location() if match else None
        row = by_method.get(name, {})
        hits = row.get("candidates", [])
        options = [match.location()] if match else hits[:3] if ambiguous(hits) else hits[:1]
        if site.get("dependency") == "navigation.street":
            site["method_evidence"] = [dict(hit, parameters=descriptor(hit["method"]).split(")")[0][1:],
                                            same_descriptor=descriptor(hit["method"]) == descriptor(signature))
                                       for hit in hits]
        popup = patch_sites.popup_source(site)
        if popup:
            options = [option for option in options
                       if patch_sites.popup_bridge(new.lookup(*option["method"][1:].split(";->", 1)))]
        if site.get("route_role") in ("route", "geometry"):
            # These hooks pass p1 directly to a concrete protobuf API. Shape alone is insufficient.
            options = [option for option in options
                       if descriptor(option["method"]) == descriptor(signature)]
        for option in options:
            target = new.lookup(*option["method"][1:].split(";->", 1))
            bindings = {}
            if not popup and shape(signature) != shape(target.signature):
                original = old.lookup(owner, signature)
                if "static" in original.flags:
                    continue
                params = descriptor(signature)
                unpacked_arguments(target, params, bindings)
                ordered = ", ".join(bindings)
                if not ordered or not any(line.startswith("invoke-interface {") and line.endswith(params)
                                          and line.split("}")[0].endswith(", " + ordered)
                                          for line in instructions(original)):
                    continue
            placement = dict(site, anchor="entry") if popup else site
            for point in patch_sites.positions(placement, target, bindings):
                source = (new.root / target.path).read_text(encoding="utf8")
                site["suggestions"].append(dict(**target.location(), **point, static="static" in target.flags,
                                                source_sha256=c.PATCH["digest"](source)))
        count = len(site["suggestions"])
        if count:
            site["status"] = "ambiguous" if count > 1 or len(options) > 1 else "review"
            site["suggestions"] = site["suggestions"][:3]
    patch_sites.locate_route_helpers(new.root, sites)


def analyze(reference, candidate, sites, popup_ids=None):
    edits = json.loads((c.PATCHES / "edits.json").read_text(encoding="utf8"))
    old = Tree(reference)
    origins = defaultdict(set)
    targets = collect(old, edits, (c.PATCHES / "added").rglob("*.smali"), c.REFLECTION, sites, origins)
    new = Tree(candidate)
    count, changes = compare(old, new, targets, origins, popup_ids)
    locate_sites(old, new, sites, changes)
    return count, changes


def run(args):
    rows = []

    def report(label, ids, errors):
        rows.append(dict(check=label, ids=ids.split(), errors=errors))

    data = dict(checks=rows, changes=[], sites=[], methods=0, packages=False)
    if not args.post_patch and (getattr(args, "native_only", False) or not c.Smali(args.candidate).roots):
        ref = c.APKS if c.Smali(args.reference).roots else args.reference
        ids = c.PACKAGES["native.arm64"]["ids"]
        try:
            data["native"] = native_analysis.analyze(args.candidate, ref)
            report("ARM64 / ELF", ids, data["native"]["errors"])
        except (BadZipFile, OSError, ValueError, KeyError) as error:
            report("ARM64 / ELF", ids, [str(error)])
            if getattr(args, "native_only", False):
                raise ValueError(f"Incomplete ARM64 analysis: {error}") from error
        if getattr(args, "native_only", False):
            data.update(mode="native", candidate=str(args.candidate), reference=str(ref),
                        review_ids=ids.split() if data["native"]["errors"] else [])
            return data
    with ExitStack() as stack:
        def original(folder, role):
            if c.Smali(folder).roots:
                return folder
            if role == "candidate":
                base = c.check_packages(folder, report, popup_ids)
                data["popup_resources"] = [dict(name=name, original=value, candidate=popup_ids.get(name, []))
                                           for value, name in c.PACKAGES["map.popup_resources"]["resources"].items()]
                data["packages"] = True
            else:
                base = folder / "waze.apk"
                if not base.is_file():
                    base = folder / "base.apk"
            if not base.is_file():
                raise ValueError(f"Sem APK base ou smali em {folder}")
            # Reuse the decode when comparing a build to itself.
            key = base.resolve()
            if key not in decoded:
                tmp = stack.enter_context(tempfile.TemporaryDirectory(prefix="moto2-migration-"))
                decoded[key] = c.decode(base, args.apktool, tmp)
            return decoded[key]

        decoded, popup_ids = {}, {}
        if args.post_patch:
            data.update(mode="post-patch", candidate=str(args.post_patch))
            if not c.Smali(args.post_patch).roots:
                raise ValueError("Informe a pasta smali após aplicar patch-waze.py")
            c.check_smali(args.post_patch, report, patched=True)
        else:
            data.update(mode="compare", reference=str(args.reference), candidate=str(args.candidate))
            reference = original(args.reference, "reference")
            candidate = original(args.candidate, "candidate")
            c.check_smali(candidate, report)
            data["methods"], data["changes"] = analyze(reference, candidate, data["sites"], popup_ids)

    failed = [r for r in rows if r["errors"]]
    data["review_ids"] = sorted({key for row in failed + data["changes"] for key in row["ids"]})
    return data


def display(data):
    print(f"Modo {data['mode']} | {data.get('reference', '')} -> {data['candidate']}")
    if "native" in data:
        native = data["native"]
        print(f"ARM64 | SHA-256 {native['candidate_sha256']} | SQL: {native['cache_query_count']}")
        print(f"ELF: {native['candidate_layout']}")
        for key, symbol in native["exports"].items():
            print(f"JNI {key}: {symbol['reference']} -> {symbol['candidate'] or 'ausente'}")
        for key, row in native["routines"].items():
            hits = ", ".join(item["offset"] for item in row["candidates"])
            print(f"  {key}: {row['reference']} -> {hits or '-'} "
                  f"({row['status']}, janela de {row.get('window_words', 0)} instruções)")
    elif not data["packages"]:
        print("Escopo smali. APK, manifesto, DEX e biblioteca ARM64 não verificados.")
    failures = [r for r in data["checks"] if r["errors"]]
    print(f"{len(data['checks'])} grupos estruturais, {len(failures)} com falha.")
    for row in failures:
        print(f"[REVISAR] {row['check']}  {' '.join(row['ids'])}")
        for error in row["errors"]:
            print("  " + error)
        for site in data["sites"]:
            if site["file"] == row["check"]:
                print(f"  Edição {site['index']} ({site['dependency']}): {site['status']}")
                for point in site["suggestions"]:
                    print(f"    {point['file']} [{point['index']}:{point['end']}] {point['reason']}")
    if data["mode"] == "compare":
        print(f"{data['methods']} métodos comparados, {len(data['changes'])} diferenças.")
    for row in data["changes"]:
        old = row["original"]
        print(f"[{row['change'].upper()}] {old['method']}  {' '.join(row['ids'])}")
        for key in row["dependencies"]:
            group = "smali" if key in c.CATALOG["smali"] else "reflection"
            print(f"  {key}: {c.CATALOG[group][key]['review']}")
        print(f"  Original {old['file']}:{old['line']}")
        if "possible_split" in row:
            print("  Possível divisão: " + ", ".join(row["possible_split"]))
        if "possible_merge" in row:
            print("  Possível unificação: " + ", ".join(row["possible_merge"]))
        if "current" in row:
            new = row["current"]
            print(f"  Atual {new['file']}:{new['line']}")
        for item in row["candidates"]:
            print(f"  {item['score']}/100  {item['method']}  {item['file']}:{item['line']} "
                  f"({', '.join(item['evidence'])})")
        print("  " + row["review"])
    print("Cenários para revisão: " + (", ".join(data["review_ids"]) or "nenhum sinalizado"))


def site_context(data, selector):
    selected = [s for s in data["sites"] if f"{s['dependency']}:{s['index']}" == selector]
    if len(selected) != 1:
        raise ValueError(f"Expected a unique dependency:index, got {selector}")
    site = selected[0]
    method = site["original"] and site["original"]["method"]
    change = next((r for r in data["changes"] if r["original"]["method"] == method), None)
    return dict(reference=data["reference"], candidate=data["candidate"], site=site,
                review=c.CATALOG["smali"][site["dependency"]]["review"], change=change,
                checks=[row for row in data["checks"] if row["check"] == site["file"]],
                review_only=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--candidate", type=Path, help="Original APK folder or original decoded tree")
    mode.add_argument("--post-patch", type=Path, help="Decoded tree after patch-waze.py")
    parser.add_argument("--reference", type=Path, default=c.APKS)
    parser.add_argument("--apktool", default=os.getenv("APKTOOL_JAR", c.ROOT / "build/local-tools/apktool_3.0.3.jar"))
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--site", help="Print one JSON review context by dependency:index")
    parser.add_argument("--native-only", action="store_true", help="Compare only the original ARM64 splits")
    args = parser.parse_args()
    if args.site and args.post_patch:
        parser.error("--site requires --candidate")
    if args.native_only and (args.post_patch or args.site):
        parser.error("--native-only requires --candidate without --site")
    try:
        data = run(args)
        output = site_context(data, args.site) if args.site else data
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        if args.json or args.site:
            print(json.dumps(dict(error=str(error))))
        else:
            print(f"Análise incompleta: {error}", file=sys.stderr)
        return 2
    if args.json or args.site:
        print(json.dumps(output, indent=2))
    else:
        display(data)
    return int(bool(data["review_ids"]))


if __name__ == "__main__":
    sys.exit(main())
