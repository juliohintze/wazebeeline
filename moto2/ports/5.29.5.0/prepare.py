"""Prepare an isolated 5.29.5.0 port for review. Never package or install an APK."""
import argparse
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "tests"))
import compatibility as checks

# Old class and edit ordinal, new destination, zero-based insertion indices.
# None skips an edit here, for example when the manager has split in two.
SITES = [
    ("LocationSensorListener", "6/location/bp", [2774]),
    ("LocationSensorListenerBase", "6/location/LocationSensorNativeManagerBase", [341]),
    ("MainActivity", "5/MainActivity", [3986, 4267]),
    ("co", "6/navigate/ch", [64]),
    ("NavigationInfoNativeManager", "4/navigate/NavigationSessionEtaNativeManager",
     [576, 395, None, None, 1018, None]),
    ("NavigationInfoNativeManager", "6/navigate/ActiveNavigationRouteNativeManager",
     [None, None, 681, 1023, None, 1611]),
    ("NavigationInfoNativeManagerBase", "4/navigate/NavigationSessionEtaNativeManagerBase", [346]),
    ("RtAlertsNativeManagerBase", "5/rtalerts/RtAlertsPopupNativeManager", [50]),
    ("cv", "7/settings/ct", [1083, 1266, None]),  # No need to remove the old blank line.
    ("gh", "7/settings/gf", [11627]),
    ("NativeManagerBase", "5/NativeManagerBase", [5905]),
    ("WazeAppService", "5/WazeAppService", [647]),
]

SMALI = {
    "/navigate/cn;": "/navigate/cg;",
    "/navigate/dd;": "/navigate/cv;",
    "/navigate/du;": "/navigate/df;",
    "/navigate/NavigationInfoNativeManager;": "/navigate/ActiveNavigationRouteNativeManager;",
    "/settings/cx;->g()": "/settings/cv;->i()",
    "/settings/cx;": "/settings/cv;",
    "/settings/bj;": "/settings/bi;",
    "Lcom/waze/ls;": "Lcom/waze/lo;",
    "Lg/a/r;->l(": "Lg/a/i;->l(",
    "Lkotlinx/coroutines/db;->x(": "Ld/c/a/d;->h(",
    "Lkotlinx/coroutines/db;->u(": "Ld/c/a/d;->e(",
    "/map/r;": "/map/s;",
    "/map/x;->g(": "/map/z;->i(",
    "/map/x;": "/map/z;",
    "/NativeManager;->getInstance(": "/NativeManager;->g(",
    "/NativeManager;->PostRunnable(": "/NativeManager;->br(",
    "/NativeManagerBase;->StopFollow(": "/NativeManagerBase;->cG(",
    "/NativeManagerBase;->stopNavigation(": "/NativeManagerBase;->cv(",
}

JAVA = {
    '"kotlinx.coroutines.db"': '"d.c.a.d"',
    'getMethod("u", Class.class)': 'getMethod("e", Class.class)',
    '"g.d.k"': '"g.d.l"',
    '"d.a.h.ad").getMethod("d"': '"d.b.c").getMethod("b"',
    '"search.bd"': '"search.bc"',
    '"search.be"': '"search.bd"',
    '"ab.a.f.e"': '"ba.d.x"',
    '"az.c.d"': '"ba.c.e"',
    '"cn.d"': '"co.d"',
    'service.getMethod("g", query': 'service.getMethod("h", query',
    '"search.bc").getMethod("a")': '"search.bc").getMethod("n")',
    '"az.c.l"': '"ba.c.l"',
    '"az.d.n"': '"ba.d.n"',
    'venue.getMethod("C")': 'venue.getMethod("D")',
    '"favorites.j"': '"favorites.k"',
    '"z.b"': '"favorites.d"',
    'favorite.getMethod("h")': 'favorite.getMethod("d")',
    'favorite.getMethod("i")': 'favorite.getMethod("e")',
    '"az.d.s").getMethod("i"': '"ba.d.x").getMethod("p"',
    'waze("az.d.s")': 'waze("modules.a.a.b")',
    '"place.data.r"': '"place.data.q"',
    '"kotlinx.coroutines.am"': '"kotlinx.coroutines.an"',
    '"navigate.ej"': '"navigate.dw"',
    'navigation.getMethod("E")': 'navigation.getMethod("y")',
}

CONTRACTS = {
    "kotlinx/coroutines/db +u(": "d/c/a/d +e(",
    "getContext()Lg/d/j;": "getContext()Lg/d/k;",
    "g/d/k +a:Lg/d/k;": "g/d/l +a:Lg/d/l;",
    "d/a/h/ad +d(": "d/b/c +b(",
    "search/bd a(": "search/bc n(",
    "search/be g(": "search/bd h(",
    "ab/a/f/e": "ba/d/x",
    "az/c/d": "ba/c/e",
    "cn/d": "co/d",
    "az/c/l": "ba/c/l",
    "az/d/n C(": "ba/d/n D(",
    "az/d/n": "ba/d/n",
    "az/d/s +i(": "ba/d/x +p(",
    "az/d/s": "modules/a/a/b",
    "favorites/j": "favorites/k",
    "z/b <init>(": "favorites/d <init>(",
    "Favorite;)V h()": "Favorite;)V d()",
    "AddressItem; i()": "AddressItem; e()",
    "place/data/r": "place/data/q",
    "kotlinx/coroutines/am": "kotlinx/coroutines/an",
    "navigate/ej E()": "navigate/dw y()",
    "com/waze/navigate/DriveToNativeManager isNavigatingToWaypoint(Lg/h/a/l;)V":
        "com/waze/navigate/dw P()Lkotlinx/coroutines/b/cd;\nkotlinx/coroutines/b/cd d()Ljava/lang/Object;",
}


def replace(text, rules):
    for old, new in rules.items():
        text = text.replace(old, new)
    return text


def adapt_search(text):
    # Read the same waypoint-position flow used by modules/navigation/y.
    start = text.index('            Class<?> drive = waze("navigate.DriveToNativeManager");',
                       text.index("static void checkWaypoint("))
    end = text.index("        } catch (ReflectiveOperationException", start)
    return text[:start] + '''            Class<?> navigation = waze("navigate.dw");
            Object positions = navigation.getMethod("P").invoke(resolve(navigation));
            Object position = Class.forName("kotlinx.coroutines.b.cd").getMethod("d").invoke(positions);
            complete.accept(position != null);
''' + text[end:]


def generate(reference, candidate, stage):
    catalog = json.loads((ROOT / "smali-patches/edits.json").read_text(encoding="utf8"))
    hashes = json.loads((HERE / "inputs.json").read_text(encoding="utf8"))
    outputs = json.loads((HERE / "outputs.json").read_text(encoding="utf8"))
    patches = stage / "smali-patches"
    patches.mkdir()
    edits = {}
    impacts = checks.IMPACT.copy()
    for stem, dest, indexes in SITES:
        dex, name = dest.split("/", 1)
        target = f"smali_classes{dex}/com/waze/{name}.smali"
        old = next(k for k in catalog if Path(k).stem == stem)
        previous = (reference / old).read_text(encoding="utf8")
        source = (candidate / target).read_text(encoding="utf8")
        checks.compare_hash(checks.PATCH["digest"](previous), catalog[old]["inputSha256"])
        checks.compare_hash(checks.PATCH["digest"](source), hashes[target])
        original_lines = previous.splitlines(keepends=True)
        lines = source.splitlines(keepends=True)
        line_numbers = {line: idx for idx, line in enumerate(lines)}
        changes = []
        if len(indexes) != len(catalog[old]["edits"]):
            raise ValueError(f"Reference patch layout changed for {stem}")
        for idx, edit in zip(indexes, catalog[old]["edits"]):
            if idx is None:
                continue
            replacement = []
            for item in edit["replacement"]:
                if isinstance(item, int):
                    # Retain indices into the local decode when an instruction already exists.
                    line = original_lines[item]
                    item = line_numbers.get(line, line)
                elif stem == "cv":
                    item = item.replace("/settings/cv;", "/settings/ct;")
                elif stem == "NavigationInfoNativeManager" and edit["start"] == 1373:
                    # EtaUpdate.getCurrentDurationMinutes() now returns the minutes in v2.
                    item = item.replace("{p3}", "{v2}")
                else:
                    item = replace(item, SMALI)
                replacement.append(item)
            if stem == "NativeManagerBase":
                replacement.append((HERE / "waypoint-method.txt").read_text(encoding="utf8"))
            changes.append(dict(start=idx, end=idx + edit["end"] - edit["start"], replacement=replacement))
        changes.sort(key=lambda change: change["start"])
        result = checks.PATCH["patched_text"](source, {"edits": changes})
        checks.compare_hash(checks.PATCH["digest"](result), outputs[target])
        edits[target] = dict(inputSha256=hashes[target], outputSha256=outputs[target], edits=changes)
        impacts[Path(target).stem] = checks.IMPACT[stem]
    (patches / "edits.json").write_text(json.dumps(edits, indent=2), encoding="utf8")
    old_added = ROOT / "smali-patches/added"
    for path in old_added.rglob("*.smali"):
        output = patches / "added" / path.relative_to(old_added)
        output.parent.mkdir(exist_ok=True, parents=True)
        if path.stem == "Moto2RemoveWaypoint":
            shutil.copyfile(HERE / path.name, output)
        else:
            output.write_text(replace(path.read_text(encoding="utf8"), SMALI), encoding="utf8")
    shutil.copyfile(HERE / "Moto2WaypointRequest.java", stage / "Moto2WaypointRequest.java")
    for path in ROOT.glob("*.java"):
        text = path.read_text(encoding="utf8")
        if path.stem in ("Moto2StopSearch", "Moto2Language"):
            text = replace(text, JAVA)
        if path.stem == "Moto2StopSearch":
            text = adapt_search(text)
        (stage / path.name).write_text(text, encoding="utf8")
    shutil.copyfile(ROOT / "patch-waze.py", stage / "patch-waze.py")
    reflection = {key: (ids, replace(spec, CONTRACTS)) for key, (ids, spec) in checks.REFLECTION.items()}
    return patches, impacts, reflection


def verify(stage, candidate, *, run_tests=True):
    """Assemble only the affected classes, never writing to the original tree."""
    work = stage / "subset"
    edits = json.loads((stage / "smali-patches/edits.json").read_text(encoding="utf8"))
    for relative in edits:
        destination = work / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(candidate / relative, destination)
    subprocess.run([sys.executable, stage / "patch-waze.py", work], check=True)
    for relative, patch in edits.items():
        text = (work / relative).read_text(encoding="utf8")
        checks.compare_hash(checks.PATCH["digest"](text), patch["outputSha256"])
    jar = os.getenv("APKTOOL_JAR", ROOT / "build/local-tools/apktool_3.0.3.jar")
    java = Path(os.environ["JAVA_HOME"]) / "bin/java" if os.getenv("JAVA_HOME") else "java"
    for dex in sorted(work.glob("smali_classes*")):
        subprocess.run([java, "-cp", jar, ROOT / "tools/AssembleSmali.java", dex,
                        stage / (dex.name + ".dex")], check=True)
    if run_tests and runpy.run_path(str(ROOT / "run-unit-tests.py"))["unit"](stage, [HERE / "WaypointRequestTest.java"]):
        raise SystemExit("Candidate JVM tests failed")


def review(reference, candidate, stage):
    original = checks.PATCHES, checks.IMPACT, checks.REFLECTION
    rows = []
    try:
        checks.PATCHES, checks.IMPACT, checks.REFLECTION = generate(reference, candidate, stage)
        checks.check_smali(candidate, lambda label, ids, errors:
                           rows.append(dict(check=label, ids=ids.split(), errors=errors)))
    finally:
        checks.PATCHES, checks.IMPACT, checks.REFLECTION = original
    (stage / "review.json").write_text(json.dumps(rows, indent=2), encoding="utf8")
    for row in rows:
        if row["errors"]:
            print(row["check"], *row["errors"], sep="\n  ")
    print(f'{sum(not r["errors"] for r in rows)}/{len(rows)} smali checks passed.')
    return int(any(row["errors"] for row in rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, default=ROOT / "build/compat-original")
    parser.add_argument("--candidate", type=Path, default=ROOT / "build/original-5.29.5.0")
    parser.add_argument("--verify", action="store_true", help="Assemble edited classes and run JVM tests")
    args = parser.parse_args()
    (ROOT / "build").mkdir(exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix="port-5.29.5.0-", dir=ROOT / "build"))
    print(stage)
    result = review(args.reference, args.candidate, stage)
    if args.verify:
        verify(stage, args.candidate)
    return result


if __name__ == "__main__":
    sys.exit(main())
