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


def load_tasks(index_path):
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
        task_id = entry["task_id"]
        if (task_id in tasks or packet["response"]["task_id"] != task_id
                or packet["version"] != c.VERSION or packet["review_only"] is not True):
            raise ValueError(f"Inconsistent task: {name}")
        tasks[task_id] = (entry, choices(entry["kind"], packet))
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


def validate(index_path, responses, complete=False):
    tasks = load_tasks(index_path)
    accepted, errors, seen = {}, [], set()
    for path in responses:
        try:
            with path.open("rb") as stream:
                raw = stream.read(65537)
            if len(raw) > 65536:
                raise ValueError("Response exceeds 64 KiB")
            response = parse(raw)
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
