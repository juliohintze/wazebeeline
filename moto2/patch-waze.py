"""Apply the Moto II patches to a freshly decoded, supported Waze APK."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil


def digest(text):
    return sha256(text.encode("utf-8")).hexdigest()


def patched_text(original, patch):
    original_lines = original.splitlines(keepends=True)
    patched_lines = original_lines.copy()
    for edit in reversed(patch["edits"]):
        patched_lines[edit["start"]:edit["end"]] = [
            original_lines[line] if isinstance(line, int) else line
            for line in edit["replacement"]
        ]
    return "".join(patched_lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("decoded_apk", type=Path)
    decoded_apk = parser.parse_args().decoded_apk.resolve()
    root = Path(__file__).resolve().parent
    catalog = json.loads((root / "dependencies.json").read_text(encoding="utf8"))
    patches = root / catalog["patches"]
    edits_by_file = json.loads((patches / "edits.json").read_text(encoding="utf-8"))

    pending = {}
    for relative, patch in edits_by_file.items():
        path = decoded_apk / relative
        original = path.read_text(encoding="utf-8")
        if digest(original) != patch["inputSha256"]:
            raise ValueError(f"Unexpected original smali: {relative}")

        result = patched_text(original, patch)
        if digest(result) != patch["outputSha256"]:
            raise ValueError(f"Unexpected patched smali: {relative}")
        pending[path] = result

    additions = patches / "added"
    new_files = {
        decoded_apk / file.relative_to(additions): file
        for file in additions.rglob("*.smali")
    }
    for destination in new_files:
        if destination.exists():
            raise FileExistsError(destination)

    for destination, result in pending.items():
        destination.write_text(result, encoding="utf-8")
    for destination, file in new_files.items():
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(file, destination)


if __name__ == "__main__":
    main()
