"""Compile the app against Android first, then run JVM tests in a separate class directory."""
import os
from pathlib import Path
import re
import subprocess
import argparse
import tempfile

ROOT = Path(__file__).resolve().parent


def dependency(variable, group, name, version):
    jar = f"{name}-{version}.jar"
    gradle = Path(os.getenv("GRADLE_USER_HOME", Path.home() / ".gradle"))
    cache = gradle / "caches/modules-2/files-2.1" / group / name / version
    maven = Path.home() / ".m2/repository" / group.replace(".", "/") / name / version
    options = [maven / jar, *cache.glob("*/" + jar)]
    if os.getenv(variable):
        options = [Path(os.environ[variable])]
    for path in options:
        if path.is_file():
            return path
    raise SystemExit(f"Set {variable} to the path of {jar}")


def unit(sources=ROOT, extra_tests=(), events=False):
    java_bin = Path(os.environ["JAVA_HOME"]) / "bin" if os.getenv("JAVA_HOME") else None
    java = java_bin / "java" if java_bin else "java"
    javac = java_bin / "javac" if java_bin else "javac"
    platforms = Path(os.getenv("ANDROID_HOME", "")) / "platforms"
    jars = list(platforms.glob("android-*/android.jar"))
    if not jars:
        raise SystemExit("Set ANDROID_HOME to an SDK with an installed platform")
    android = max(jars, key=lambda p: tuple(map(int, re.findall(r"\d+", p.parent.name))))
    junit = dependency("JUNIT_JAR", "junit", "junit", "4.13.2")
    hamcrest = dependency("HAMCREST_JAR", "org.hamcrest", "hamcrest-core", "1.3")
    tests = sorted((ROOT / "tests/unit").glob("*Test.java"))
    tests.extend(extra_tests)
    if not tests:
        raise SystemExit("No JVM tests found")
    with tempfile.TemporaryDirectory(prefix="moto2-unit-") as tmp:
        folder = Path(tmp)
        generated = folder / "Moto2Strings.java"
        app, suite = folder / "app", folder / "suite"
        subprocess.run(["node", ROOT / "tools/compile-locales.js", ROOT / "locales", generated], check=True)
        compile_args = [javac, "--release", "17", "-encoding", "UTF-8", "-classpath"]
        subprocess.run([*compile_args, android, "-d", app, generated, *sorted(sources.glob("*.java"))], check=True)
        cp = os.pathsep.join(map(str, (app, junit, hamcrest, android)))
        subprocess.run([*compile_args, cp, "-d", suite, *(ROOT / "tests/stubs").rglob("*.java"),
                        ROOT / "tests/JvmReport.java", *tests], check=True)
        return subprocess.call([java, f"-Dmoto2.root={ROOT}", "-cp", str(suite) + os.pathsep + cp,
                                "JvmReport" if events else "org.junit.runner.JUnitCore",
                                *(p.stem for p in tests)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--events", action="store_true")
    parser.add_argument("--sources", type=Path, default=ROOT)
    parser.add_argument("--extra", type=Path, action="append", default=[])
    args = parser.parse_args()
    raise SystemExit(unit(args.sources, args.extra, args.events))
