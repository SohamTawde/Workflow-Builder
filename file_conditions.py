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


def file_matcher(node, typo=False):
    groups = []
    for group in node.get("rules", legacy_group(node)):
        compiled = []
        for predicate in group:
            field, op, value = (predicate[key] for key in ("field", "op", "value"))
            criterion = ({"." + ext for ext in extensions_list(value)} if field == "extension"
                         else size_bytes(value) if field == "size" else value.casefold())
            compiled.append((field, op, criterion, predicate["exclude"]))
        groups.append(compiled)

    def matches(name, size):
        path = Path(name)
        full, stem, extension = name.casefold(), path.stem.casefold(), path.suffix.casefold()
        for group in groups:
            missed = [(field, op, value, exclude) for field, op, value, exclude in group
                      if evaluate(field, op, value, full, stem, extension, size) == exclude]
            if not typo and not missed:
                return True
            if typo and len(missed) == 1:
                field, op, value, exclude = missed[0]
                if field == "name" and not exclude and near_filename(full, stem, extension, op, value):
                    return True
        return False

    return matches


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
