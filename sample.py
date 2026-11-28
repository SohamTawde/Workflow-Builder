"""Build the sample files and receipt workflow for the local editor."""


def receipt_pdf(merchant):
    page_content = f"BT /F1 21 Tf 55 720 Td ({merchant} - Sample receipt) Tj ET".encode("ascii")
    objects = (
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(page_content), page_content),
    )
    document = bytearray(b"%PDF-1.4\n")
    offsets = []
    for index, obj in enumerate(objects, 1):
        offsets.append(len(document))
        document.extend(b"%d 0 obj\n%s\nendobj\n" % (index, obj))
    xref = len(document)
    document.extend(b"xref\n0 6\n0000000000 65535 f \n")
    for offset in offsets:
        document.extend(b"%010d 00000 n \n" % offset)
    document.extend(b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % xref)
    return bytes(document)


def receipt_sample(folder):
    folder.mkdir(exist_ok=True)
    files = {
        "Coffee receipt.pdf": receipt_pdf("Cafe"),
        "Bookshop receipt.pdf": receipt_pdf("Bookshop"),
        "Shopping list.txt": b"Coffee\nBooks\n",
        "Budget.csv": b"category,amount\nbooks,20\n",
    }
    for name, content in files.items():
        try:
            with (folder / name).open("xb") as file:
                file.write(content)
        except FileExistsError:
            continue
    return {
        "name": "File PDF receipts",
        "folder": str(folder),
        "trigger": "manual",
        "graph": {
            "version": 1,
            "nodes": [
                {"id": "start", "type": "trigger", "x": 0, "y": 0},
                {"id": "pdf", "type": "condition", "extensions": "pdf", "x": 270, "y": 0},
                {"id": "move", "type": "move", "destination": "Receipts", "x": 564, "y": -108},
                {"id": "leave", "type": "leave", "x": 564, "y": 108},
            ],
            "edges": [
                {"source": "start", "port": "next", "target": "pdf"},
                {"source": "pdf", "port": "yes", "target": "move"},
                {"source": "pdf", "port": "no", "target": "leave"},
            ],
        },
    }
