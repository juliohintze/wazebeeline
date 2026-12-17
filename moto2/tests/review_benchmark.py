"""Offline, blinded reviewer exercise for the 5.28.5.0 to 5.29.5.0 port."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

import history_check
import migration as m
import proposals

MODE = "offline-methods-v1"


def excerpt(method):
    lines = m.instructions(method)
    if len(lines) > 20:
        lines = (*lines[:12], "...", *lines[-8:])
    return dict(method=method.location()["method"], flags=sorted(method.flags),
                instructions=[s if len(s) <= 200 else s[:197] + "..." for s in lines])


def resolve(tree, signature):
    result = tree.lookup(*signature[1:].split(";->", 1))
    if not result or result.location()["method"] != signature:
        raise ValueError(f"Missing benchmark method: {signature}")
    return result


def blind(old, new, changes, seed):
    """Keep actual suggestions and fill open slots with structurally similar alternatives."""
    pools = defaultdict(lambda: defaultdict(list))
    rows = []
    for change in changes:
        if change["change"] != "ausente":
            continue
        source = change["original"]["method"]
        original = resolve(old, source)
        options = {hit["method"]: resolve(new, hit["method"]) for hit in change["candidates"]}
        extras = []
        rows.append((original, change["ids"], options, extras))
        if len(options) < 3:
            package = original.owner.rpartition("/")[0]
            pools[package][original.kind()].append((m.features(original), options, extras))
    for package, kinds in pools.items():
        for method in new.candidates(package, kinds):
            name = method.location()["method"]
            features = m.features(method)
            for reference, options, extras in kinds[method.kind()]:
                if name not in options:
                    score, _ = m.similarity(reference, features)
                    extras.append((score, name, method))
                    extras.sort(key=lambda x: (-x[0], x[1]))
                    del extras[3:]
    cases = []
    for original, ids, options, extras in rows:
        for _, name, method in extras[:3-len(options)]:
            options[name] = method
        source = excerpt(original)
        order = sorted(options, key=lambda key: sha256(
            f"{seed}\0{source['method']}\0{key}".encode()).digest())
        cases.append(dict(original=source, ids=ids, dependencies=[],
                          candidates=[excerpt(options[name]) for name in order]))
    return cases


def prepare(old_path, new_path, seed):
    old, new = m.Tree(old_path), m.Tree(new_path)
    if not old.roots or not new.roots:
        raise ValueError("Provide both original decoded directories with --old and --new")
    count, changes = history_check.replay(old, new)
    cases = blind(old, new, changes, seed)
    if count != 124 or len(cases) != 50:
        raise ValueError("Expected the historical 124 dependencies and 50 missing signatures")
    return dict(mode=MODE, seed=seed, reference="5.28.5.0", candidate="5.29.5.0",
                changes=cases, checks=[], sites=[], review_ids=sorted({i for r in cases for i in r["ids"]}),
                packages=False)


def evaluate(tasks, decisions, fixture):
    expected = {key: case["target"] for key, case in fixture["mappings"].items()}
    expected.update(dict.fromkeys(fixture["removed"] + fixture["redesigned"]))
    sources = [entry["label"] for entry, _ in tasks.values()]
    if len(sources) != len(expected) or set(sources) != set(expected):
        raise ValueError("Incomplete or mismatched historical exercise")
    counts = Counter()
    rows = []
    for key, (entry, options) in tasks.items():
        source = entry["label"]
        answer = decisions.get(key)
        target = expected[source]
        offered = [value["method"] for value in options.values()]
        available = target in offered
        counts["available"] += int(available)
        counts["multiple_options"] += int(len(offered) > 1)
        counts["first_option_correct"] += int(bool(offered) and offered[0] == target)
        if answer is None:
            outcome = "unanswered"
        elif answer["decision"] == "manual":
            outcome = "abstained" if available else "manual_required"
        elif answer["target"]["method"] == target:
            outcome = "correct"
        else:
            outcome = "wrong"
        counts[outcome] += 1
        rows.append(dict(task=entry["file"], outcome=outcome, options=len(offered),
                         choice=answer["choice"] if answer else None))
    summary = {name: counts[name] for name in ("available", "multiple_options", "first_option_correct",
               "correct", "wrong", "manual_required", "abstained", "unanswered")}
    summary.update(total=len(tasks), mappings=len(fixture["mappings"]))
    passed = not (counts["wrong"] or counts["abstained"] or counts["unanswered"])
    return dict(summary=summary, results=rows, passed=passed)


def score(index_path, rounds):
    index = proposals.parse(index_path.read_bytes())
    if index.get("mode") != MODE:
        raise ValueError("Use an offline benchmark index")
    tasks = proposals.load_tasks(index_path)
    report, _ = proposals.retry(index_path, rounds)
    decisions = {row["task_id"]: row for row in report["decisions"]}
    fixture = json.loads(Path(__file__).with_name("history-5.28-5.29.json").read_text(encoding="utf8"))
    result = evaluate(tasks, decisions, fixture)
    result.update(seed=index["seed"], complete=report["complete"], exhausted=report["exhausted"])
    return result
