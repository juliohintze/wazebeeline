"""Build the isolated Moto II 5.29.5.0 candidate in a new private staging directory."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
from zipfile import ZipFile

import prepare as port

ROOT = port.ROOT
HERE = port.HERE
JAVA = Path(os.environ["JAVA_HOME"]) / "bin"
SDK = Path(os.environ["ANDROID_HOME"])
TOOLS = SDK / "build-tools/36.0.0"
ANDROID = max((SDK / "platforms").glob("android-*/android.jar"),
              key=lambda path: int(path.parent.name.split("-")[1].split(".")[0]))
KEY = ROOT / "moto2-test.p12"
LIB = "lib/arm64-v8a/libwaze.so"
APKTOOL = os.getenv("APKTOOL_JAR", ROOT / "build/local-tools/apktool_3.0.3.jar")
REWRITE = runpy.run_path(str(ROOT / "tools/package-apks.py"))["rewrite_apk"]


def run(*args):
    subprocess.run(args, check=True)


def inputs(folder):
    paths = {}
    for line in (HERE / "apks.sha256").read_text(encoding="ascii").splitlines():
        digest, name = line.split()
        path = folder / name
        with path.open("rb") as source:
            port.checks.compare_hash(port.checks.sha(source), digest)
        paths[name] = path
    if not KEY.is_file():
        raise FileNotFoundError(KEY)
    return paths


def compile_java(stage):
    classes = stage / "classes"
    dex = stage / "d8"
    dex.mkdir()
    generated = stage / "generated"
    generated.mkdir()
    strings = generated / "Moto2Strings.java"
    run("node", ROOT / "tools/compile-locales.js", ROOT / "locales", strings)
    run(JAVA / "javac", "-encoding", "UTF-8", "--release", "17", "-classpath", ANDROID,
        "-d", classes, strings, *sorted(stage.glob("*.java")))
    run(JAVA / "java", "-cp", TOOLS / "lib/d8.jar", "com.android.tools.r8.D8", "--lib", ANDROID,
        "--min-api", "33", "--output", dex, *sorted(classes.rglob("*.class")))


def package(stage, original):
    base = original["base.apk"]
    arm = original["split_config.arm64_v8a.apk"]
    library = stage / "libwaze-waypoint.so"
    with ZipFile(arm) as apk:
        native = apk.read(LIB)
        if b"SELECT data,timestamp FROM tiles_table WHERE id=?;" not in native:
            raise ValueError("Unexpected tile cache query")
        library.write_bytes(native)
    run("node", HERE / "patch-waypoint-native.js", library)
    port.checks.compare_hash(sha256(library.read_bytes()).hexdigest(),
                              "d3b142deef5001460b7c170343dee2d96caa109ea14df8820001aa6c8c7f6cc1")
    REWRITE(arm, stage / "arm64-unsigned.apk", {LIB: library})
    manifest = stage / "AndroidManifest.xml"
    with ZipFile(base) as apk:
        if "classes11.dex" in apk.namelist():
            raise ValueError("classes11.dex already present")
        manifest.write_bytes(port.checks.MANIFEST(apk.read("AndroidManifest.xml")))
    replacements = {f"classes{i}.dex": stage / f"classes{i}.dex" for i in (4, 5, 6, 7)}
    replacements.update({"classes11.dex": stage / "d8/classes.dex", "AndroidManifest.xml": manifest})
    REWRITE(base, stage / "base-unsigned.apk", replacements)


def sign(stage, original):
    out = stage / "signed"
    out.mkdir()
    signer = [JAVA / "java", "-jar", TOOLS / "lib/apksigner.jar"]
    certs = set()
    for name, apk in original.items():
        if name == "base.apk":
            apk = stage / "base-unsigned.apk"
        elif name == "split_config.arm64_v8a.apk":
            apk = stage / "arm64-unsigned.apk"
        aligned = stage / ("aligned-" + name)
        run(TOOLS / "zipalign", "-P", "16", "-f", "4", apk, aligned)
        run(*signer, "sign", "--ks", KEY, "--ks-key-alias", "moto2-test", "--ks-pass", "pass:android",
            "--v4-signing-enabled", "false", "--out", out / name, aligned)
        result = subprocess.check_output([*signer, "verify", "--print-certs", out / name], text=True)
        certs.add(next(line for line in result.splitlines() if line.startswith("Signer #1 certificate SHA-256")))
        run(TOOLS / "zipalign", "-c", "-P", "16", "4", out / name)
    if len(certs) != 1:
        raise ValueError("Mixed APK certificates")
    print(certs.pop())
    print(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apks", type=Path, default=ROOT.parent / "waze-apks/5.29.5.0")
    parser.add_argument("--reference", type=Path, default=ROOT / "build/compat-original")
    parser.add_argument("--candidate", type=Path, help="Reuse a clean, unmodified 5.29.5.0 decode")
    args = parser.parse_args()
    original = inputs(args.apks)
    (ROOT / "build").mkdir(exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix="port-5.29.5.0-", dir=ROOT / "build"))
    print(stage, flush=True)
    candidate = args.candidate or port.checks.decode(original["base.apk"], APKTOOL, stage)
    if port.review(args.reference, candidate, stage):
        sys.exit("Unresolved candidate contracts")
    port.verify(stage, candidate)
    compile_java(stage)
    for index in (4, 5, 6, 7):
        folder = f"smali_classes{index}"
        run(JAVA / "java", "-Xmx4g", "-cp", APKTOOL, ROOT / "tools/AssembleSmali.java",
            candidate / folder, stage / f"classes{index}.dex", stage / "subset" / folder)
    package(stage, original)
    sign(stage, original)


if __name__ == "__main__":
    main()
