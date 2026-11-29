"""Parse typed or dictated file selectors into editable condition groups."""

import re

from file_conditions import LIMIT_ERROR, MAX_GROUPS, MAX_RULES, legacy_group, validate_groups

TYPES = {
    "pdf": "pdf", "pdfs": "pdf", "csv": "csv", "csvs": "csv", "txt": "txt", "text": "txt",
    "png": "png", "pngs": "png", "jpg": "jpg", "jpgs": "jpg", "jpegs": "jpeg, jpg",
    "jpeg": "jpeg, jpg", "photos": "heic, jpeg, jpg, png, webp",
    "images": "gif, heic, jpeg, jpg, png, svg, webp", "videos": "avi, mkv, mov, mp4, webm",
    "audio": "aac, flac, m4a, mp3, ogg, wav", "documents": "doc, docx, odt, pdf, rtf, txt",
    "spreadsheets": "csv, ods, xls, xlsx", "excel": "xls, xlsx", "word": "doc, docx", "doc": "doc", "docx": "docx",
    "xlsx": "xlsx", "xls": "xls",
    "pptx": "pptx", "mp4": "mp4", "zip": "zip", "json": "json", "webp": "webp",
}
TYPE = r"(?:\.[a-z0-9]+|" + "|".join(sorted(TYPES, key=len, reverse=True)) + r")"
TYPE_SEPARATOR = r"\s*(?:,\s*(?:(?:and|or)\s+)?|\s+(?:and|or)\s+)"
TYPE_ITEM = TYPE + r"(?:\s+files?)?"
TYPE_LIST = TYPE_ITEM + "(?:(?:" + TYPE_SEPARATOR + r"|\s+)" + TYPE_ITEM + ")*"
SUBJECT = re.compile(
    r"(?:all\s+)?(?:(?P<types>" + TYPE_LIST + r")|files?)(?:\s+(?P<match>.+))?",
    re.IGNORECASE,
)
TOKENS = re.compile(r"""("[^"]*"|'[^']*'|\(|\)|\b(?:and|or|except)\b)""", re.IGNORECASE)
NAME_SUFFIX = r"\s+in\s+(?:(?:the|their|its)\s+)?(?:file\s*)?names?$"
NAME_PATTERN = re.compile(
    r"(?:(?:whose\s+)?(?:file\s*)?names?\s+|that\s+)?(?:(?P<negative>does\s+not|do\s+not|is\s+not)\s+)?"
    r"(?P<op>contain(?:s|ing)?|starts?\s+with|ends?\s+with|equals?|is|(?:are\s+)?named|(?:are\s+)?called)\s+(.+)",
    re.IGNORECASE,
)
EXT_PATTERN = re.compile(
    r"(?:(?:file\s+)?types?|(?:file\s*)?extensions?)\s+(?:is|are|in|equals?)\s+(?:(not)\s+)?(.+)",
    re.IGNORECASE,
)
SIZE_PATTERN = re.compile(
    r"(?:(?:file\s+)?size\s+(?:is\s+)?)?(at least|at most|larger than|greater than|smaller than|"
    r"less than|over|under|>=|<=|>|<)\s*(.+)", re.IGNORECASE,
)
CONTENT_PATTERN = re.compile(
    r"(?:document(?:\s+text)?|text)\s+(?:(does\s+not)\s+)?contains?\s+(.+)", re.IGNORECASE,
)


def label(value, kind):
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1].strip()
    if "\"" in value or "'" in value or re.search(r"\s(?:and|or|then)\s", value, re.I):
        raise ValueError(f"Put a literal multiword {kind} that contains 'and', 'or', or 'then' in quotes.")
    return value


def extension_value(text, explicit=False):
    text = text.strip()
    if text.startswith(("'", '"')):
        text = label(text, "file type")
    if re.fullmatch(TYPE_LIST, text, re.I):
        parts = re.findall(TYPE + r"\b", text, re.I)
        return ", ".join(TYPES.get(part.lower(), part) for part in parts)
    # An explicit extension clause can name file types beyond the common aliases.
    if explicit and re.fullmatch(r"\.?[a-z0-9]+(?:\s*,\s*\.?[a-z0-9]+)*", text, re.I):
        return text
    raise ValueError("Use file extensions such as pdf, csv, or .docx.")


def condition(field, op, value, exclude=False):
    return {"field": field, "op": op, "value": value, "exclude": exclude}


def name_operator(text):
    if text.startswith("contain"):
        return "contains"
    if text.startswith("start"):
        return "starts_with"
    if text.startswith("end"):
        return "ends_with"
    return "equals"


def tokenize(text):
    parts = TOKENS.split(text)
    atom, tokens = "", []
    for index, part in enumerate(parts):
        if index % 2 == 0 or part.startswith(("'", '"')):
            atom += part
            continue
        if atom.strip():
            tokens.append(atom.strip())
        operator = part.lower()
        tokens.append("and" if operator == "except" else operator)
        atom = "not " if operator == "except" else ""
    if atom.strip():
        tokens.append(atom.strip())
    return tokens


class Expression:
    def __init__(self, text, mode=None):
        self.tokens = tokenize(text)
        self.index = 0
        self.previous = condition("name", mode, "") if mode else None

    def take(self, token):
        if self.index < len(self.tokens) and self.tokens[self.index] == token:
            self.index += 1
            return True
        return False

    def parse(self):
        groups = self.alternatives(0)
        if self.index != len(self.tokens):
            raise ValueError("Connect conditions with AND or OR, and close each parenthesis.")
        return groups

    def alternatives(self, depth):
        groups = self.intersection(depth)
        while self.take("or"):
            groups += self.intersection(depth)
            if len(groups) > MAX_GROUPS:
                raise ValueError(LIMIT_ERROR)
        return groups

    def intersection(self, depth):
        groups = self.term(depth)
        while self.take("and"):
            right = self.term(depth)
            if (len(groups) * len(right) > MAX_GROUPS or
                    max(map(len, groups)) + max(map(len, right)) > MAX_RULES):
                raise ValueError(LIMIT_ERROR)
            groups = [left + alternative for left in groups for alternative in right]
        return groups

    def term(self, depth):
        if self.take("("):
            if depth >= MAX_GROUPS:
                raise ValueError("Use up to eight levels of parentheses.")
            groups = self.alternatives(depth + 1)
            if not self.take(")"):
                raise ValueError("Close each opening parenthesis in your conditions.")
            return groups
        if self.index == len(self.tokens) or self.tokens[self.index] in ("and", "or", ")"):
            raise ValueError("Add a condition after each AND or OR.")
        token = self.tokens[self.index]
        self.index += 1
        predicate = self.atom(token)
        self.previous = predicate
        return [[predicate]]

    def atom(self, token):
        prefix = re.match(r"not\s+", token, re.I)
        exclude = bool(prefix)
        if prefix:
            token = token[prefix.end():]
        if content := CONTENT_PATTERN.fullmatch(token):
            return condition("content", "contains", label(content[2], "document phrase"), exclude != bool(content[1]))
        token = re.sub(NAME_SUFFIX, "", token, flags=re.I)
        if named := NAME_PATTERN.fullmatch(token):
            operator = name_operator(named["op"].lower())
            value = re.sub(r"^(?:file\s*)?names?\s+", "", named[3], flags=re.I) if operator == "contains" else named[3]
            return condition("name", operator, label(value, "filename match"),
                             exclude != bool(named["negative"]))
        if named := re.fullmatch(r"(?:with|that\s+(?:have|has))\s+(.+)", token, re.I):
            return condition("name", "contains", label(named[1], "filename match"), exclude)
        if extension := EXT_PATTERN.fullmatch(token):
            return condition("extension", "is", extension_value(extension[2], explicit=True),
                             exclude != bool(extension[1]))
        if size := SIZE_PATTERN.fullmatch(token):
            op = {"at least": "at_least", ">=": "at_least", "at most": "at_most", "<=": "at_most",
                  "larger than": "larger", "greater than": "larger", "over": "larger", ">": "larger",
                  "smaller than": "smaller", "less than": "smaller", "under": "smaller", "<": "smaller"}
            return condition("size", op[size[1].lower()], size[2], exclude)
        if re.fullmatch(TYPE_LIST, token, re.I) and (not self.previous or self.previous["field"] != "name"):
            return condition("extension", "is", extension_value(token), exclude)
        if re.match(r"(?:(?:file\s+)?(?:size|type|extension)|(?:file\s*)?name)\b", token, re.I):
            raise ValueError("Complete the condition, for example “size under 5 MB” or “name contains invoice”.")
        if self.previous and self.previous["field"] in ("name", "extension"):
            value = (extension_value(token, explicit=True) if self.previous["field"] == "extension"
                     else label(token, "filename match"))
            return condition(self.previous["field"], self.previous["op"], value, exclude)
        raise ValueError("Use a condition such as “name contains invoice”, “extension is pdf”, or “size under 5 MB”.")


def file_selector(text):
    match = SUBJECT.fullmatch(text.strip())
    if not match:
        raise ValueError("Name the files to match, for example “PDFs or CSVs” or “files where name contains invoice”.")
    basic = {"extensions": extension_value(match["types"])} if match["types"] else {}
    qualifier = match["match"]
    if not qualifier:
        return basic

    qualifier = re.sub(r"^(?:where|that\s+match)\s+", "", qualifier, flags=re.I)
    # A leading 'with' applies to a list of names or a parenthesized name expression.
    with_name = re.match(r"(?:with|that\s+(?:have|has))\s+", qualifier, re.I)
    mode = None
    if with_name:
        qualifier = re.sub(NAME_SUFFIX, "", qualifier[with_name.end():], flags=re.I)
        mode = "contains"

    groups = validate_groups([legacy_group(basic)[0] + group for group in Expression(qualifier, mode).parse()])
    if len(groups) == 1 and all(not predicate["exclude"] and predicate["field"] in ("extension", "name")
                                for predicate in groups[0]):
        by_field = {predicate["field"]: predicate for predicate in groups[0]}
        if len(by_field) == len(groups[0]):
            rules = {}
            if "extension" in by_field:
                rules["extensions"] = by_field["extension"]["value"]
            if "name" in by_field:
                rules.update(filename=by_field["name"]["value"], name_match=by_field["name"]["op"])
            return rules
    return {"rules": groups}
