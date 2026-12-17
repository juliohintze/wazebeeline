"""Copy APK entries and replace selected files without modifying the original."""
from copy import copy
from shutil import copyfileobj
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
