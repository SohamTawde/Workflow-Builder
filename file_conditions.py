"""Validate and evaluate alternatives made up of file predicates."""

import re
from decimal import Decimal
from pathlib import Path

MAX_GROUPS = 8
MAX_RULES = 8
LIMIT_ERROR = "Use up to eight alternatives with up to eight conditions in each."
NAME_MATCHES = ("contains", "starts_with", "ends_with", "equals")
SIZE_MATCHES = ("larger", "smaller", "at_least", "at_most")
SIZE = re.compile(r"([0-9]{1,12}(?:\.[0-9]{1,6})?)\s*(B|KB|MB|GB|KiB|MiB|GiB|bytes?|kilobytes?|megabytes?|gigabytes?)?", re.I)
UNITS = {"b": 1, "kb": 1000, "mb": 1000**2, "gb": 1000**3,
         "kib": 1024, "mib": 1024**2, "gib": 1024**3}


def extensions_list(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Enter one or more file extensions.")
    extensions = {part.strip().casefold().lstrip(".") for part in value.split(",")}
    if not all(part and part.isalnum() for part in extensions):
        raise ValueError("Separate extensions with commas, for example pdf, jpg.")
    return sorted(extensions)


def filename_text(value):
    if (not isinstance(value, str) or not value.strip() or len(value.strip()) > 120
            or any(char in value for char in ("/", "\\", "\x00"))):
        raise ValueError("Enter a filename or part of a filename, without a folder path.")
    return value.strip()


def size_bytes(value):
    match = SIZE.fullmatch(value.strip()) if isinstance(value, str) else None
    if not match:
        raise ValueError("Enter a file size such as 10 MB, 500 KiB, or 200 bytes (200 B).")
    unit = (match[2] or "B").lower()
    unit = {"byte": "b", "bytes": "b", "kilobyte": "kb", "kilobytes": "kb",
            "megabyte": "mb", "megabytes": "mb", "gigabyte": "gb", "gigabytes": "gb"}.get(unit, unit)
    return Decimal(match[1]) * UNITS[unit]


def validate_groups(groups):
    if not isinstance(groups, list) or not 1 <= len(groups) <= MAX_GROUPS:
        raise ValueError(LIMIT_ERROR)
    normalized = []
    for group in groups:
        if not isinstance(group, list) or not 1 <= len(group) <= MAX_RULES:
            raise ValueError(LIMIT_ERROR)
        predicates = []
        for predicate in group:
            if not isinstance(predicate, dict):
                raise ValueError("Choose a file condition.")
            field, op, value = (predicate.get(key) for key in ("field", "op", "value"))
            if field == "extension" and op == "is":
                value = ", ".join(extensions_list(value))
            elif field == "name" and op in NAME_MATCHES:
                value = filename_text(value)
            elif field == "size" and op in SIZE_MATCHES:
                size_bytes(value)
                value = value.strip()
            elif field == "content" and op == "contains":
                if not isinstance(value, str) or not 1 <= len(value.strip()) <= 250:
                    raise ValueError("Enter up to 250 characters of document text to find.")
                value = value.strip()
            else:
                raise ValueError("Choose a supported file condition.")
            predicates.append({"field": field, "op": op, "value": value,
                               "exclude": predicate.get("exclude") is True})
        normalized.append(predicates)
    return normalized


def legacy_group(node):
    predicates = []
    if node.get("extensions"):
        predicates.append({"field": "extension", "op": "is", "value": node["extensions"], "exclude": False})
    if node.get("filename"):
        predicates.append({"field": "name", "op": node.get("name_match", "contains"),
                           "value": node["filename"], "exclude": False})
    return [predicates]


def file_evaluator(node, read_text=None):
    groups = []
    for group in node.get("rules", legacy_group(node)):
        compiled = []
        for predicate in group:
            field, op, value = (predicate[key] for key in ("field", "op", "value"))
            criterion = ({"." + ext for ext in extensions_list(value)} if field == "extension"
                         else size_bytes(value) if field == "size" else value.casefold())
            exclude = predicate["exclude"]
            compiled.append((field, op, criterion, exclude, rule_label(field, op, value, exclude)))
        groups.append(sorted(compiled, key=lambda rule: rule[0] == "content"))

    def decision(name, size, typo=False):
        path = Path(name)
        full, stem, extension = name.casefold(), path.stem.casefold(), path.suffix.casefold()
        failed, unresolved = [], []
        for group in groups:
            missed, unknown, passed = [], [], []
            # Check metadata first to avoid opening files already ruled out.
            for field, op, criterion, exclude, label in group:
                if field == "content":
                    if missed and (not typo or len(missed) > 1 or missed[0][0] != "name"):
                        continue
                    text, error = read_text(name) if read_text else (None, "Document text is unavailable.")
                    if text is None:
                        unknown.append(error)
                        continue
                    matched = " ".join(criterion.split()) in text
                else:
                    matched = evaluate(field, op, criterion, full, stem, extension, size)
                if matched == exclude:
                    missed.append((field, op, criterion, exclude, label))
                else:
                    passed.append(label)
            if not typo and not missed and not unknown:
                return True, passed
            if typo and len(missed) == 1 and not unknown:
                field, op, value, exclude, label = missed[0]
                if field == "name" and not exclude and near_filename(full, stem, extension, op, value):
                    return True, ["Possible filename typo: " + label]
            if missed:
                failed.append("Required: " + "; ".join(rule[-1] for rule in missed))
            else:
                unresolved.extend(unknown)
        if unresolved:
            return None, list(dict.fromkeys(unresolved))
        return False, failed

    return decision


def file_matcher(node, typo=False, read_text=None):
    decision = file_evaluator(node, read_text)
    return lambda name, size: decision(name, size, typo)[0] is True


def rule_label(field, op, value, exclude):
    names = {"extension": "File type", "name": "Filename", "size": "File size", "content": "Document"}
    comparisons = {"is": "is any of", "contains": "contains", "starts_with": "starts with",
                   "ends_with": "ends with", "equals": "matches exactly", "larger": "is larger than",
                   "smaller": "is smaller than", "at_least": "is at least", "at_most": "is at most"}
    label = f'{names[field]} {comparisons[op]} "{value}"'
    return f"Excludes files where {label}" if exclude else label


def evaluate(field, op, value, full, stem, extension, size):
    if field == "extension":
        return extension in value
    if field == "size":
        if op == "larger":
            return size > value
        if op == "smaller":
            return size < value
        if op == "at_least":
            return size >= value
        return size <= value
    if op == "starts_with":
        return full.startswith(value)
    if op == "ends_with":
        return full.endswith(value) or stem.endswith(value)
    if op == "equals":
        return value in (full, stem)
    return value in full



def one_edit(left, right):
    if left == right or abs(len(left) - len(right)) > 1:
        return False
    if len(left) > len(right):
        left, right = right, left
    index = next((i for i, (a, b) in enumerate(zip(left, right)) if a != b), len(left))
    if len(left) < len(right):
        return left[index:] == right[index + 1:]
    return (left[index + 1:] == right[index + 1:] or
            (left[index:index + 2] == right[index:index + 2][::-1] and
             left[index + 2:] == right[index + 2:]))


def near_filename(full, stem, extension, op, value):
    expected = Path(value)
    if len(expected.stem) < 4 or (expected.suffix and expected.suffix != extension):
        return False
    text = full if expected.suffix else stem
    if op == "equals":
        return one_edit(text, value)
    for length in range(len(value) - 1, len(value) + 2):
        if length > len(text):
            continue
        if op == "starts_with":
            candidates = [text[:length]]
        elif op == "ends_with":
            candidates = [text[-length:]]
        else:
            candidates = (text[i:i + length] for i in range(len(text) - length + 1))
        if any(one_edit(candidate, value) for candidate in candidates):
            return True
    return False
