"""Validate review decisions against local evidence. Never execute response content."""
from hashlib import sha256
import json
import re
from uuid import uuid4

import compatibility as c

FORMAT = "moto2.review.v1"
FIELDS = ("format", "task_id", "decision", "choice", "reason")


def choices(kind, packet):
    if kind == "method":
        change = packet["change"]
        options = {f"candidate-{i}": item for i, item in enumerate(change.get("candidates", []), 1)}
        if change.get("current"):
            options["current"] = change["current"]
        return options
    if kind == "site":
        return {f"site-{i}": item for i, item in enumerate(packet["site"].get("suggestions", []), 1)}
    if kind == "native":
        return {f"{key}-{i}": dict(routine=key, **item)
                for key, row in packet["native"]["routines"].items()
                for i, item in enumerate(row["candidates"], 1)}
    return {}


def contract(kind, packet):
    options = list(choices(kind, packet))
    return dict(format=FORMAT, task_id=uuid4().hex, options=options,
                decisions=["propose", "manual"] if options else ["manual"], required=FIELDS,
                instructions="Number candidates from 1 in listed order. Use a listed choice for propose, "
                             "or null for manual. Explain the evidence in reason (1-2000 characters).")


def parse(raw):
    def reject(token):
        raise ValueError(f"Invalid JSON value: {token}")

    data = json.loads(raw, object_pairs_hook=c.unique_keys, parse_constant=reject)
    if not isinstance(data, dict):
        raise ValueError("Expected one JSON object")
    return data


def load_tasks(index_path, packets=None, *, index=None):
    if index is None:
        index = parse(index_path.read_bytes())
    if index.get("format") != FORMAT or index.get("version") != c.VERSION:
        raise ValueError("Unsupported review index or Waze version. Run analyze again.")
    tasks = {}
    for entry in index["tasks"]:
        name = entry["file"]
        if not re.fullmatch(r"(site|method|check|native)-\d+\.json", name) or not name.startswith(entry["kind"]+"-"):
            raise ValueError(f"Invalid task filename: {name}")
        path = index_path.parent / name
        if path.resolve().parent != index_path.parent.resolve():
            raise ValueError("Task outside review directory")
        raw = path.read_bytes()
        if sha256(raw).hexdigest() != entry["sha256"]:
            raise ValueError(f"Task changed: {name}")
        packet = parse(raw)
        if entry["kind"] == "method" and entry["label"] != packet["change"]["original"]["method"]:
            raise ValueError(f"Method label disagrees with task: {name}")
        task_id = entry["task_id"]
        if (task_id in tasks or packet["response"]["task_id"] != task_id
                or packet["version"] != c.VERSION or packet["review_only"] is not True):
            raise ValueError(f"Inconsistent task: {name}")
        tasks[task_id] = (entry, choices(entry["kind"], packet))
        if packets is not None:
            packets[task_id] = packet
    return tasks


def validate_one(response, tasks):
    fields = set(FIELDS)
    if set(response) != fields:
        raise ValueError("Missing or unexpected fields: " + ", ".join(sorted(fields ^ set(response))))
    if response["format"] != FORMAT:
        raise ValueError(f"Expected format {FORMAT}")
    key = response["task_id"]
    if not isinstance(key, str) or key not in tasks:
        raise ValueError("Unknown task_id for this analysis")
    entry, options = tasks[key]
    decision, choice, reason = response["decision"], response["choice"], response["reason"]
    if not isinstance(reason, str) or not reason.strip() or len(reason) > 2000:
        raise ValueError("reason must be a nonblank string of at most 2000 characters")
    if decision == "propose":
        if not isinstance(choice, str) or choice not in options:
            raise ValueError(f"Expected one of {list(options)} or use manual with null")
    elif decision != "manual" or choice is not None:
        raise ValueError("Use propose with a listed choice or manual with null")
    return dict(task_id=key, task=entry["file"], ids=entry["ids"], decision=decision,
                choice=choice, target=options.get(choice), reason=reason)


def read_response(path):
    with path.open("rb") as stream:
        raw = stream.read(65537)
    if len(raw) > 65536:
        raise ValueError("Response exceeds 64 KiB")
    return parse(raw)


def validate(index_path, responses, complete=False):
    return validate_tasks(load_tasks(index_path), responses, complete)


def validate_tasks(tasks, responses, complete=False):
    """Validate against the exact packet snapshot used for placement."""
    accepted, errors, seen = {}, [], set()
    for path in responses:
        try:
            response = read_response(path)
            key = response.get("task_id")
            if isinstance(key, str):
                if key in seen:
                    accepted.pop(key, None)
                    raise ValueError(f"Duplicate response for {key}")
                seen.add(key)
            accepted[key] = validate_one(response, tasks)
        except (ValueError, RecursionError) as error:
            errors.append(dict(file=str(path), error=str(error)))
    missing = [entry["file"] for key, (entry, _) in tasks.items() if key not in accepted]
    if complete and missing:
        errors.append(dict(error="Missing valid responses", count=len(missing)))
    return dict(review_only=True, valid=not errors, complete=not missing, missing=missing,
                decisions=list(accepted.values()), errors=errors)


def retry(index_path, rounds, limit=3):
    """Replay immutable answer batches. Only a submitted answer consumes an attempt."""
    if limit < 1:
        raise ValueError("max-attempts must be positive")
    packets = {}
    tasks = load_tasks(index_path, packets)
    names = {entry["file"]: key for key, (entry, _) in tasks.items()}
    attempts = {key: [] for key in tasks}
    decisions, seen = {}, set()
    for folder in rounds:
        folder = folder.resolve(strict=True)
        if folder in seen or folder == index_path.parent.resolve() or not folder.is_dir():
            raise ValueError(f"Expected a distinct response directory: {folder}")
        seen.add(folder)
        for path in sorted(folder.glob("*.json")):
            if path.name not in names or path.resolve().parent != folder or not path.is_file():
                raise ValueError(f"Unexpected answer file: {path}")
            key = names[path.name]
            history = attempts[key]
            if key in decisions or len(history) >= limit:
                raise ValueError(f"Task already closed: {path}")
            try:
                try:
                    response = read_response(path)
                except (ValueError, RecursionError):
                    raise ValueError("Return one JSON object with unique keys, at most 64 KiB")
                if response.get("task_id") != key:
                    raise ValueError("Use the task_id from the original response contract")
                if set(response) != set(FIELDS):
                    raise ValueError("Use exactly these fields: " + ", ".join(FIELDS))
                decisions[key] = validate_one(response, tasks)
                history.append(dict(file=str(path), status=response["decision"]))
            except ValueError as error:
                history.append(dict(file=str(path), status="invalid", error=str(error)[:512]))

    pending, manual, exhausted = [], [], []
    corrections = {}
    for name, key in names.items():
        history = attempts[key]
        if key in decisions:
            if decisions[key]["decision"] == "manual":
                manual.append(name)
        elif len(history) >= limit:
            exhausted.append(name)
        else:
            pending.append(name)
            feedback = dict(attempt=len(history)+1, limit=limit,
                            error=history[-1]["error"] if history else "No answer received")
            corrections[name] = {**packets[key], "feedback": feedback}
    report = dict(review_only=True, index=str(index_path.resolve()), max_attempts=limit,
                  complete=not pending and not exhausted, pending=pending, manual=manual,
                  exhausted=exhausted, decisions=list(decisions.values()),
                  attempts={name: attempts[key] for name, key in names.items()})
    return report, corrections
