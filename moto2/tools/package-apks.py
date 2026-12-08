"""Insert patched DEX files and the ARM64 library into unsigned APKs."""

import argparse
from copy import copy
from pathlib import Path
import runpy
from shutil import copyfileobj
import subprocess
from zipfile import ZIP_STORED, ZipFile


def rewrite_apk(original, output, replacements):
    with ZipFile(original) as source, ZipFile(output, "w") as target:
        target.comment = source.comment
        for entry in source.infolist():
            if entry.filename not in replacements:
                with source.open(entry) as reader, target.open(copy(entry), "w") as writer:
                    copyfileobj(reader, writer)
        for name, path in replacements.items():
            target.write(path, name, compress_type=ZIP_STORED)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("arm64", type=Path)
    parser.add_argument("stage", type=Path)
    args = parser.parse_args()
    stage = args.stage
    library_entry = "lib/arm64-v8a/libwaze.so"
    library = stage / "libwaze-waypoint.so"
    with ZipFile(args.arm64) as source, source.open(library_entry) as reader, library.open("wb") as writer:
        copyfileobj(reader, writer)
    native_patch = Path(__file__).with_name("patch-waypoint-native.js")
    subprocess.run(["node", str(native_patch), str(library)], check=True)
    rewrite_apk(args.arm64, stage / "arm64-unsigned.apk", {library_entry: library})
    manifest = stage / "AndroidManifest.xml"
    add_service = runpy.run_path(str(Path(__file__).with_name("patch-manifest.py")))["add_connection_service"]
    with ZipFile(args.base) as source:
        manifest.write_bytes(add_service(source.read("AndroidManifest.xml")))
    rewrite_apk(args.base, stage / "base-unsigned.apk", {
        "AndroidManifest.xml": manifest,
        "classes5.dex": stage / "classes5.dex",
        "classes6.dex": stage / "classes6.dex",
        "classes7.dex": stage / "classes7.dex",
        "classes11.dex": stage / "d8/classes.dex",
    })


if __name__ == "__main__":
    main()
