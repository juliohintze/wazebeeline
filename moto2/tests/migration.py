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

import compatibility as c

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
        table, parents = self.classes[owner]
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
        if load and re.fullmatch(r"return[\w-]* " + load[1], ops[1]):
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


def compare(reference, candidate, targets, origins=None):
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
        if (new and new.owner == old.owner and new.flags == old.flags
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
        fingerprint = features(old)
        if not fingerprint[1] and not fingerprint[2] and sum(fingerprint[0].values()) < 4:
            row["review"] = "Pouca evidência para sugerir substituto"
            continue
        pending[old.owner.rpartition("/")[0]].append((old, fingerprint, row))

    for package, requests in pending.items():
        by_kind = defaultdict(list)
        for old, fingerprint, row in requests:
            by_kind[old.kind()].append((old, fingerprint, row))
        for method in candidate.candidates(package, by_kind):
            fp = features(method)
            for old, fingerprint, row in by_kind[method.kind()]:
                if (method.owner, method.signature) == (old.owner, old.signature):
                    continue
                score, evidence = similarity(fingerprint, fp)
                if score < 70 or len(evidence) < 2:
                    continue
                offer(row, method, score, evidence)
    search_other_packages(reference, candidate, [
        request for requests in pending.values() for request in requests
        if request[2]["change"] == "ausente" and not request[2]["candidates"]])
    for requests in pending.values():
        for _, _, row in requests:
            matches = row["candidates"]
            if not matches:
                row["review"] = "Sem candidato com evidência suficiente"
            elif ambiguous(matches):
                row["review"] = "Ambíguo, comparar os candidatos manualmente"
            else:
                row["review"] = "Confirmar chamadas, parâmetros e efeito antes de adaptar"
    return checked, changed


def analyze(reference, candidate, sites):
    edits = json.loads((c.PATCHES / "edits.json").read_text(encoding="utf8"))
    old = Tree(reference)
    origins = defaultdict(set)
    targets = collect(old, edits, (c.PATCHES / "added").rglob("*.smali"), c.REFLECTION, sites, origins)
    new = Tree(candidate)
    for site in sites:
        if site["original"]:
            owner, signature = site["original"]["method"][1:].split(";->", 1)
            match = new.lookup(owner, signature)
            site["current"] = match.location() if match else None
    return compare(old, new, targets, origins)


def run(args):
    rows = []

    def report(label, ids, errors):
        rows.append(dict(check=label, ids=ids.split(), errors=errors))

    data = dict(checks=rows, changes=[], sites=[], methods=0, packages=False)
    with ExitStack() as stack:
        def original(folder, role):
            if c.Smali(folder).roots:
                return folder
            if role == "candidate":
                base = c.check_packages(folder, report)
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

        decoded = {}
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
            data["methods"], data["changes"] = analyze(reference, candidate, data["sites"])

    failed = [r for r in rows if r["errors"]]
    data["review_ids"] = sorted({key for row in failed + data["changes"] for key in row["ids"]})
    return data


def display(data):
    print(f"Modo {data['mode']} | {data.get('reference', '')} -> {data['candidate']}")
    if not data["packages"]:
        print("Escopo smali. APK, manifesto, DEX e biblioteca ARM64 não verificados.")
    failures = [r for r in data["checks"] if r["errors"]]
    print(f"{len(data['checks'])} grupos estruturais, {len(failures)} com falha.")
    for row in failures:
        print(f"[REVISAR] {row['check']}  {' '.join(row['ids'])}")
        for error in row["errors"]:
            print("  " + error)
        for site in data["sites"]:
            if site["file"] == row["check"]:
                old = site["original"]
                if old is None:
                    print(f"  Edição {site['index']} fora de método")
                    continue
                current = site["current"]
                where = f"{current['file']}:{current['line']}" if current else "assinatura ausente"
                print(f"  Edição {site['index']} em {old['method']} | início atual: {where}")
    if data["mode"] == "compare":
        print(f"{data['methods']} métodos comparados, {len(data['changes'])} diferenças.")
    for row in data["changes"]:
        old = row["original"]
        print(f"[{row['change'].upper()}] {old['method']}  {' '.join(row['ids'])}")
        for key in row["dependencies"]:
            group = "smali" if key in c.CATALOG["smali"] else "reflection"
            print(f"  {key}: {c.CATALOG[group][key]['review']}")
        print(f"  Original {old['file']}:{old['line']}")
        if "current" in row:
            new = row["current"]
            print(f"  Atual {new['file']}:{new['line']}")
        for item in row["candidates"]:
            print(f"  {item['score']}/100  {item['method']}  {item['file']}:{item['line']} "
                  f"({', '.join(item['evidence'])})")
        print("  " + row["review"])
    print("Cenários para revisão: " + (", ".join(data["review_ids"]) or "nenhum sinalizado"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--candidate", type=Path, help="Original APK folder or original decoded tree")
    mode.add_argument("--post-patch", type=Path, help="Decoded tree after patch-waze.py")
    parser.add_argument("--reference", type=Path, default=c.APKS)
    parser.add_argument("--apktool", default=os.getenv("APKTOOL_JAR", c.ROOT / "build/local-tools/apktool_3.0.3.jar"))
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        data = run(args)
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        if args.json:
            print(json.dumps(dict(error=str(error))))
        else:
            print(f"Análise incompleta: {error}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(data, indent=2))
    else:
        display(data)
    return int(bool(data["review_ids"]))


if __name__ == "__main__":
    sys.exit(main())
