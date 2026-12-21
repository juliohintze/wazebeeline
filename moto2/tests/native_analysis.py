"""Read-only comparison of original AArch64 ELF libraries. No disassembler required."""
from hashlib import sha256
import struct
from zipfile import ZipFile

import compatibility as c


def library(folder):
    with ZipFile(folder / c.NATIVE["split"]) as apk:
        return apk.read(c.NATIVE["library"])


class Elf:
    def __init__(self, data):
        self.data = data
        self.digest = sha256(data).hexdigest()
        if (len(data) < 64 or data[:7] != b"\x7fELF\x02\x01\x01"
                or struct.unpack_from("<HH", data, 16) != (3, 183)):
            raise ValueError("Expected an ELF64 little-endian AArch64 shared library")
        ph, sh = struct.unpack_from("<QQ", data, 32)
        ps, pc, ss, sc, names = struct.unpack_from("<5H", data, 54)
        if (struct.unpack_from("<I", data, 20)[0] != 1 or struct.unpack_from("<H", data, 52)[0] != 64
                or ph < 64 or sh < 64 or ps != 56 or ss != 64
                or ph + pc*ps > len(data) or sh + sc*ss > len(data)
                or not 0 < names < sc):
            raise ValueError("Invalid or missing ELF tables")
        loads = [struct.unpack_from("<II6Q", data, ph+i*ps) for i in range(pc)]
        loads = [p for p in loads if p[0] == 1]
        if any(p[2]+p[5] > len(data) or p[5] > p[6] or p[3]+p[6] > 2**64 for p in loads):
            raise ValueError("Invalid ELF load segment")
        rx = [p for p in loads if p[1] == 5]
        if len(rx) != 1:
            raise ValueError("Expected one read-only executable segment")
        segment = rx[0]
        end = segment[2] + segment[5]
        following = min((p[2] for p in loads if p[2] > segment[2]), default=end)
        self.layout = dict(rx_end=hex(end), next_load=hex(following),
                           zero_gap=following > end and following <= len(data) and not any(data[end:following]),
                           identity_mapping=segment[2] == segment[3], equal_sizes=segment[5] == segment[6])
        sections = [struct.unpack_from("<II4QII2Q", data, sh+i*ss) for i in range(sc)]

        def string(table, index):
            if table[1] != 3 or index >= table[5] or table[4]+table[5] > len(data):
                raise ValueError("Invalid ELF string table")
            start = table[4]+index
            stop = data.find(b"\0", start, table[4]+table[5])
            if stop < 0:
                raise ValueError("Unterminated ELF string")
            return data[start:stop]

        text = [s for s in sections if string(sections[names], s[0]) == b".text"]
        if len(text) != 1 or text[0][1] != 1 or text[0][2] & 6 != 6:
            raise ValueError("Missing executable .text section")
        section = text[0]
        self.start, self.end = section[4], section[4] + section[5]
        if (not segment[2] <= self.start < self.end <= end or self.start % 4 or self.end % 4
                or section[3]-self.start != segment[3]-segment[2]):
            raise ValueError("Invalid .text mapping")
        self.exports = {}
        text_index = sections.index(section)
        for s in sections:
            if s[1] != 11:
                continue
            if s[9] != 24 or s[5] % 24 or s[4]+s[5] > len(data) or s[6] >= sc:
                raise ValueError("Invalid dynamic symbol table")
            for pos in range(s[4], s[4]+s[5], 24):
                key, info, visibility, owner, addr, size = struct.unpack_from("<IBBHQQ", data, pos)
                if (owner != text_index or info & 15 != 2 or info >> 4 not in (1, 2)
                        or visibility & 3 not in (0, 3)):
                    continue
                name = string(sections[s[6]], key)
                offset = addr - section[3] + self.start
                if name.startswith(b"Java_") and self.start <= offset < self.end and offset+size <= self.end:
                    self.exports[name.decode("ascii")] = (offset, size)


WINDOW = struct.Struct("<16I")


def masks(words):
    """Ignore PC-relative displacements and page offsets, retaining opcodes and registers."""
    pages = {}
    for i, word in enumerate(words):
        if word & 0x7c000000 == 0x14000000:  # B / BL
            yield 0xfc000000
        elif word & 0x1f000000 == 0x10000000:  # ADR / ADRP
            if word >> 31:
                pages[word & 31] = i
            yield 0x9f00001f
        elif word & 0xff000010 == 0x54000000 or word & 0x7e000000 == 0x34000000:
            yield 0xff00001f
        elif word & 0x7e000000 == 0x36000000:
            yield 0xfff8001f
        elif (i - pages.get((word >> 5) & 31, -3) <= 2 and
              (word & 0xffc00000 == 0x91000000 or word & 0x3b000000 == 0x39000000)):
            yield 0xffc003ff
        else:
            yield 0xffffffff


def skips_return(words, end):
    """Check forward conditional branches to the rest of the sampled window."""
    for i, word in enumerate(words[:end]):
        if word & 0xff000010 == 0x54000000 or word & 0x7e000000 == 0x34000000:
            bits = 19  # B.cond, CBZ, CBNZ
        elif word & 0x7e000000 == 0x36000000:
            bits = 14  # TBZ, TBNZ
        else:
            continue
        delta = (word >> 5) & ((1 << bits) - 1)
        if end < i + delta < len(words):
            return True
    return False


def locate(reference, candidate, offset):
    if offset % 4 or offset < reference.start or offset+WINDOW.size > reference.end:
        raise ValueError(f"Reference offset outside .text: {offset:#x}")
    words = WINDOW.unpack_from(reference.data, offset)
    result = search(reference, candidate, offset, words)
    # Bytes after RET can belong to another function and break a genuine tie.
    if 0xd65f03c0 in words:
        end = words.index(0xd65f03c0)
        if not skips_return(words, end):
            short = search(reference, candidate, offset, words[:end+1])
            if end < 4:
                return dict(status="insufficient", candidates=[], window_words=end+1,
                            fixed_words=short["fixed_words"])
            if short["status"] != "unique" or result["status"] != "unique":
                return short
    return result


def search(reference, candidate, offset, words):
    window = struct.Struct(f"<{len(words)}I")
    mask = tuple(masks(words))
    # Search the longest consecutive run of unchanged words first.
    runs = []
    for i, value in enumerate(mask):
        if value == 0xffffffff:
            if not runs or runs[-1][1] != i:
                runs.append([i, i])
            runs[-1][1] += 1
    if mask.count(0xffffffff) < 3:
        return dict(status="insufficient", candidates=[], window_words=len(words),
                    fixed_words=mask.count(0xffffffff))
    lo, hi = max(runs, key=lambda pair: pair[1]-pair[0])
    seed = reference.data[offset+lo*4:offset+hi*4]
    found = []
    pos = candidate.start
    while True:
        hit = candidate.data.find(seed, pos, candidate.end)
        if hit < 0:
            break
        pos = hit+1
        start = hit-lo*4
        if start % 4 or start < candidate.start or start+window.size > candidate.end:
            continue
        other = window.unpack_from(candidate.data, start)
        if all((a ^ b) & m == 0 for a, b, m in zip(words, other, mask)):
            found.append(dict(offset=hex(start), exact_words=sum(a == b for a, b in zip(words, other))))
            if len(found) == 3:
                break
    status = "ambiguous" if len(found) > 1 else "unique" if found else "missing"
    return dict(status=status, candidates=found, window_words=len(words), fixed_words=mask.count(0xffffffff))


def related_calls(image, offset, count):
    result = []
    for pc in range(offset, min(image.end, offset + 4 * count), 4):
        word, = struct.unpack_from("<I", image.data, pc)
        if word == 0xd65f03c0:
            break
        if word & 0xfc000000 == 0x94000000:
            delta = ((word & 0x3ffffff) ^ 0x2000000) - 0x2000000
            result.append(dict(pc=hex(pc), target=hex(pc + delta * 4)))
        elif word & 0x9f000000 == 0x10000000:
            imm = ((word >> 5 & 0x7ffff) << 2) | (word >> 29 & 3)
            result.append(dict(pc=hex(pc), address=hex(pc + ((imm ^ 0x100000) - 0x100000))))
    return result


def interior_matches(reference, candidate, offset):
    # Interior anchors are evidence only. They may be inside an extracted helper.
    words = WINDOW.unpack_from(reference.data, offset)
    end = words.index(0xd65f03c0) if 0xd65f03c0 in words else len(words)
    for skip in (2, 4, 8):
        if end - skip < 5:
            continue
        anchor = offset + 4 * skip
        match = search(reference, candidate, anchor, words[skip:end])
        if match["status"] == "unique":
            hit = int(match["candidates"][0]["offset"], 16)
            return dict(reference_anchor=hex(anchor), candidate_anchor=hex(hit),
                        words=end-skip, reference_calls=related_calls(reference, anchor, end-skip),
                        candidate_calls=related_calls(candidate, hit, end-skip))


def branch(image, pc):
    if not image.start <= pc <= image.end - 4:
        return None
    word, = struct.unpack_from("<I", image.data, pc)
    if word & 0xff00001f not in (0x5400000a, 0x5400000b):
        return None
    delta = ((word >> 5 & 0x7ffff) ^ 0x40000) - 0x40000
    return dict(pc=hex(pc), condition="LT" if word & 1 else "GE",
                taken=hex(pc + 4 * delta), fallthrough=hex(pc + 4))


def compare(reference, candidate, offsets, exports):
    routines = {}
    for key, offset in offsets.items():
        row = locate(reference, candidate, offset)
        row["reference"] = hex(offset)
        if row["status"] == "missing":
            hint = interior_matches(reference, candidate, offset)
            if hint:
                row["review_only"] = hint
        elif row["status"] == "unique":
            hit = int(row["candidates"][0]["offset"], 16)
            row["calls"] = related_calls(candidate, hit, row["window_words"])
            before = related_calls(reference, offset, row["window_words"])
            if len(before) == len(row["calls"]):
                for old, new in zip(before, row["calls"]):
                    for field in ("target", "address"):
                        if field in old and field in new:
                            for name, address in offsets.items():
                                if hex(address) == old[field]:
                                    new["reference_routine"] = name
        routines[key] = row
    symbols = {}
    for key, name in exports.items():
        left, right = reference.exports.get(name), candidate.exports.get(name)
        if not left or (key in offsets and left[0] != offsets[key]):
            raise ValueError(f"Reference JNI contract mismatch: {name}")
        symbols[key] = dict(name=name, reference=hex(left[0]), candidate=hex(right[0]) if right else None,
                            reference_size=left[1], candidate_size=right[1] if right else None)
    return dict(reference_sha256=reference.digest, candidate_sha256=candidate.digest,
                reference_layout=reference.layout, candidate_layout=candidate.layout,
                cache_query_count=candidate.data.count(c.CACHE_QUERY), exports=symbols, routines=routines)


def arrival_matches(data, decision, stop, guidance):
    # B.LT continues guidance. Arrival falls through to the next instruction.
    word, = struct.unpack_from("<I", data, decision)
    displacement = ((word >> 5 & 0x7ffff) ^ 0x40000) - 0x40000
    return (word & 0xff00001f == 0x5400000b and decision + 4 * displacement == guidance
            and stop == decision + 4 and guidance > stop)


def analyze(folder, reference_folder=c.APKS):
    reference = Elf(library(reference_folder))
    c.compare_hash(reference.digest, c.NATIVE["inputSha256"])
    candidate = reference if folder.resolve() == reference_folder.resolve() else Elf(library(folder))
    offsets = {name: int(value, 16) for name, value in c.NATIVE["offsets"].items()}
    report = compare(reference, candidate, offsets, c.NATIVE["exports"])
    errors = []
    if reference.digest != candidate.digest:
        errors.append("ARM64 SHA-256 changed. Review all native contracts.")
    if not report["cache_query_count"]:
        errors.append("Missing map cache query")
    for check in ("identity_mapping", "equal_sizes", "zero_gap"):
        if not candidate.layout[check]:
            errors.append(f"Unexpected executable segment: {check}")
    for key, symbol in report["exports"].items():
        if not symbol["candidate"]:
            errors.append(f"Missing JNI export: {key}")
        elif symbol["candidate_size"] != symbol["reference_size"]:
            errors.append(f"JNI symbol size changed: {key}")
    for key, row in report["routines"].items():
        if row["status"] != "unique":
            errors.append(f"{key}: {row['status']}")
        elif key in report["exports"] and row["candidates"][0]["offset"] != report["exports"][key]["candidate"]:
            errors.append(f"JNI offset disagrees with instruction match: {key}")
    arrival = [report["routines"][k] for k in ("arrivalDecision", "arrivalStop", "continueGuidance")]
    baseline = branch(reference, offsets["arrivalDecision"])
    possible = {int(hit["offset"], 16) for hit in arrival[0]["candidates"]}
    if baseline and not possible:
        pc = offsets["arrivalDecision"]
        words = WINDOW.unpack_from(reference.data, pc)
        # Invert only the condition. Never promote these hits to verified offsets.
        inverse = search(reference, candidate, pc, (words[0] ^ 1, *words[1:]))
        possible.update(int(hit["offset"], 16) for hit in inverse["candidates"])
        # A reordered arrival block can leave only the setup before the decision intact.
        for distance in range(5, 25):
            start = pc - 4 * distance
            if possible or start < reference.start:
                break
            prefix = struct.unpack_from("<5I", reference.data, start)
            if 0xd65f03c0 in prefix:
                break
            anchor = search(reference, candidate, start, prefix)
            if anchor["status"] != "unique":
                continue
            origin = int(anchor["candidates"][0]["offset"], 16)
            for delta in range(max(5, distance-4), distance+5):
                address = origin + 4 * delta
                if branch(candidate, address):
                    possible.add(address)
    for successor in arrival[1:]:
        possible.update(int(hit["offset"], 16) - 4 for hit in successor["candidates"])
    branches = []
    for pc in sorted(possible):
        info = branch(candidate, pc)
        if info and baseline:
            branches.append(dict(**info, inverted=info["condition"] != baseline["condition"]))
    report["arrival_review"] = dict(reference=baseline, candidates=branches, review_only=True)
    if all(row["status"] == "unique" for row in arrival):
        sites = [int(row["candidates"][0]["offset"], 16) for row in arrival]
        if not arrival_matches(candidate.data, *sites):
            errors.append("NAV-09: final arrival branch changed")
    report["errors"] = errors
    return report
