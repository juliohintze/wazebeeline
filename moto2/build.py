"""Build Moto II for the supported Waze release in a new private staging directory."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tests"))
import compatibility as checks

JAVA = Path(os.environ["JAVA_HOME"]) / "bin"
SDK = Path(os.environ["ANDROID_HOME"])
TOOLS = SDK / "build-tools/36.0.0"
ANDROID = max((SDK / "platforms").glob("android-*/android.jar"),
              key=lambda path: int(path.parent.name.split("-")[1].split(".")[0]))
KEY = ROOT / "moto2-test.p12"
LIB = checks.NATIVE["library"]
APKTOOL = os.getenv("APKTOOL_JAR", ROOT / "build/local-tools/apktool_3.0.3.jar")
REWRITE = runpy.run_path(str(ROOT / "tools/package-apks.py"))["rewrite_apk"]


def run(*args):
    subprocess.run(args, check=True)


def inputs(folder):
    paths = {}
    for name, digest in checks.HASHES.items():
        path = folder / name
        with path.open("rb") as source:
            checks.compare_hash(checks.sha(source), digest)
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
        "-d", classes, strings, *sorted(ROOT.glob("*.java")))
    run(JAVA / "java", "-cp", TOOLS / "lib/d8.jar", "com.android.tools.r8.D8", "--lib", ANDROID,
        "--min-api", "33", "--output", dex, *sorted(classes.rglob("*.class")))


def package(stage, original):
    base = original["base.apk"]
    arm = original[checks.NATIVE["split"]]
    library = stage / "libwaze-waypoint.so"
    with ZipFile(arm) as apk:
        native = apk.read(LIB)
        checks.validate_library(native)
        library.write_bytes(native)
    run("node", ROOT / "tools/patch-waypoint-native.js", library)
    checks.compare_hash(sha256(library.read_bytes()).hexdigest(), checks.NATIVE["outputSha256"])
    REWRITE(arm, stage / "arm64-unsigned.apk", {LIB: library})
    manifest = stage / "AndroidManifest.xml"
    with ZipFile(base) as apk:
        if checks.INTEGRATION_DEX in apk.namelist():
            raise ValueError(f"{checks.INTEGRATION_DEX} already present")
        manifest.write_bytes(checks.MANIFEST(apk.read("AndroidManifest.xml")))
    replacements = {f"classes{i}.dex": stage / f"classes{i}.dex" for i in checks.DEX}
    replacements.update({checks.INTEGRATION_DEX: stage / "d8/classes.dex", "AndroidManifest.xml": manifest})
    REWRITE(base, stage / "base-unsigned.apk", replacements)


def sign(stage, original):
    out = stage / "signed"
    out.mkdir()
    signer = [JAVA / "java", "-jar", TOOLS / "lib/apksigner.jar"]
    for name, apk in original.items():
        if name == "base.apk":
            apk = stage / "base-unsigned.apk"
        elif name == checks.NATIVE["split"]:
            apk = stage / "arm64-unsigned.apk"
        aligned = stage / ("aligned-" + name)
        run(TOOLS / "zipalign", "-P", "16", "-f", "4", apk, aligned)
        run(*signer, "sign", "--ks", KEY, "--ks-key-alias", "moto2-test", "--ks-pass", "pass:android",
            "--v4-signing-enabled", "false", "--out", out / name, aligned)
        result = subprocess.check_output([*signer, "verify", "--print-certs", out / name], text=True)
        checks.check_signers(result)
        run(TOOLS / "zipalign", "-c", "-P", "16", "4", out / name)
    print("Verified all five APK signatures and alignments")
    print(out)


def build(folder):
    original = inputs(folder)
    (ROOT / "build").mkdir(exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=f"waze-{checks.VERSION}-", dir=ROOT / "build"))
    print(stage, flush=True)
    decoded = checks.decode(original["base.apk"], APKTOOL, stage)
    failures = []
    checks.check_smali(decoded, lambda label, ids, errors:
                       failures.extend(f"{label}: {error}" for error in errors))
    if failures:
        raise ValueError("\n".join(failures))
    checks.assemble_subset(decoded, stage, APKTOOL)
    run(sys.executable, ROOT / "run-unit-tests.py")
    compile_java(stage)
    for index in checks.DEX:
        folder = f"smali_classes{index}"
        run(JAVA / "java", "-Xmx4g", "-cp", APKTOOL, ROOT / "tools/AssembleSmali.java",
            decoded / folder, stage / f"classes{index}.dex", stage / "subset" / folder)
    package(stage, original)
    sign(stage, original)
    return stage


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apks", type=Path, default=checks.APKS)
    args = parser.parse_args()
    try:
        build(args.apks)
    except ValueError as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
