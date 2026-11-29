"""Extract bounded, searchable text from supported local documents."""

import re
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

MAX_DOCUMENT_BYTES = 24 * 1024 * 1024
MAX_XML_BYTES = 4 * 1024 * 1024
MAX_TEXT = 1_000_000
SUPPORTED_DOCUMENTS = {".pdf", ".docx", ".xlsx"}
SHEET = re.compile(r"xl/worksheets/[^/]+\.xml")
WORD_PART = re.compile(r"word/(document|header\d+|footer\d+|footnotes|endnotes)\.xml")


def local_name(element):
    return element.tag.rsplit("}", 1)[-1]


def xml_part(archive, name):
    with archive.open(name) as entry:
        data = entry.read(MAX_XML_BYTES + 1)
    if len(data) > MAX_XML_BYTES:
        raise ValueError("A document section exceeds the text search limit.")
    if b"<!DOCTYPE" in data.replace(b"\0", b"").upper():
        raise ValueError("The document contains an unsupported XML definition.")
    return ElementTree.fromstring(data)


def combined_text(element):
    return "".join(item.text or "" for item in element.iter() if local_name(item) == "t")


def word_text(archive):
    names = archive.namelist()
    if "word/document.xml" not in names:
        raise ValueError("The Word document is missing its main text.")
    for name in names:
        if WORD_PART.fullmatch(name):
            for paragraph in xml_part(archive, name).iter():
                if local_name(paragraph) == "p":
                    yield combined_text(paragraph)


def sheet_text(archive):
    names = archive.namelist()
    sheets = [name for name in names if SHEET.fullmatch(name)]
    if not sheets:
        raise ValueError("The workbook has no readable sheets.")
    strings = []
    if "xl/sharedStrings.xml" in names:
        strings = [combined_text(item) for item in xml_part(archive, "xl/sharedStrings.xml")
                   if local_name(item) == "si"]
    for name in sheets:
        for cell in xml_part(archive, name).iter():
            if local_name(cell) != "c":
                continue
            kind = cell.get("t")
            if kind == "inlineStr":
                yield combined_text(cell)
                continue
            value = next((item.text or "" for item in cell if local_name(item) == "v"), "")
            if kind == "s":
                index = int(value)
                if not 0 <= index < len(strings):
                    raise ValueError("The workbook contains an invalid shared cell value.")
                yield strings[index]
            elif kind != "e":
                yield value


def pdf_text(file):
    from pypdf import PdfReader

    if b"%PDF-" not in file.read(1024):
        raise ValueError("The file does not contain a valid PDF header.")
    file.seek(0)
    reader = PdfReader(file)
    if reader.is_encrypted:
        raise ValueError("Password-protected PDFs cannot be searched.")
    if len(reader.pages) > 200:
        raise ValueError("The PDF has more than 200 pages and was left in place.")
    for page in reader.pages:
        stream = page.get_contents()
        content = stream.get_data() if stream is not None else b""
        if len(content) > MAX_XML_BYTES:
            raise ValueError("A PDF page exceeds the text search limit.")
        if not content.strip():
            continue
        text = page.extract_text()
        if not text.strip():
            raise ValueError("A PDF page has no searchable text. Scanned pages require OCR.")
        yield text


def normalized(parts):
    text, length = [], 0
    for part in parts:
        item = " ".join(part.casefold().split())
        if item:
            length += len(item) + 1
            if length > MAX_TEXT:
                raise ValueError("The document exceeds the text search limit.")
            text.append(item)
    return "\n".join(text)


def extract_document(file, name):
    extension = Path(name).suffix.casefold()
    if extension == ".pdf":
        text = normalized(pdf_text(file))
        if not text:
            raise ValueError("The PDF contains no searchable text.")
        return text
    with ZipFile(file) as archive:
        if len(archive.infolist()) > 2048:
            raise ValueError("The document contains too many sections to search.")
        return normalized(word_text(archive) if extension == ".docx" else sheet_text(archive))
