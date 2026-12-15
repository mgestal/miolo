"""Texto de los documentos de Word (.docx) y LibreOffice (.odt) que se adjuntan."""
import io
import unittest
import zipfile

import _env  # noqa: F401  (aísla las claves y pone el código de Miolo en la ruta)
import pdftext

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
DOCX_BODY = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document {W}><w:body>
<w:p><w:r><w:t>Informe de </w:t></w:r><w:r><w:rPr><w:b/></w:rPr><w:t>ñandú</w:t></w:r></w:p>
<w:p><w:r><w:t>Uno</w:t><w:tab/><w:t>dos</w:t><w:br/><w:t>tres</w:t></w:r></w:p>
<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Nombre</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Edad</w:t></w:r></w:p></w:tc></w:tr>
<w:tr><w:tc><w:p><w:r><w:t>Ana</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>40</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
<w:p><w:r><w:t>Fin.</w:t></w:r></w:p>
</w:body></w:document>"""

ODT_CONTENT = """<?xml version="1.0" encoding="UTF-8"?>
<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
 xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0">
<office:body><office:text>
<text:h>Título</text:h>
<text:p>Hola <text:span>mundo</text:span><text:s text:c="3"/>con espacios<text:line-break/>y salto</text:p>
<text:list><text:list-item><text:p>punto uno</text:p></text:list-item></text:list>
<table:table><table:table-row><table:table-cell><text:p>A1</text:p></table:table-cell><table:table-cell><text:p>B1</text:p></table:table-cell></table:table-row></table:table>
</office:text></office:body></office:document-content>"""


def zipped(files):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return b.getvalue()


class OfficeTextTest(unittest.TestCase):
    def test_docx(self):
        raw = zipped({"[Content_Types].xml": "<Types/>", "word/document.xml": DOCX_BODY})
        self.assertEqual(pdftext.office_kind(raw), "docx")
        self.assertEqual(pdftext.office_to_text(raw), "Informe de ñandú\nUno\tdos\ntres\nNombre | Edad\nAna | 40\n\nFin.")

    def test_odt(self):
        raw = zipped({"mimetype": "application/vnd.oasis.opendocument.text", "content.xml": ODT_CONTENT})
        self.assertEqual(pdftext.office_kind(raw), "odt")
        self.assertEqual(pdftext.office_to_text(raw),
                         "Título\nHola mundo   con espacios\ny salto\npunto uno\nA1 | B1")

    def test_other_files_are_rejected(self):
        for raw in (b"%PDF-1.4", b"texto", zipped({"a.txt": "x"}),
                    zipped({"mimetype": "application/vnd.oasis.opendocument.spreadsheet", "content.xml": "<x/>"})):
            self.assertIsNone(pdftext.office_kind(raw))
        with self.assertRaises(ValueError):
            pdftext.office_to_text(zipped({"a.txt": "x"}))

    def test_broken_xml(self):
        raw = zipped({"word/document.xml": "<w:document"})
        with self.assertRaises(ValueError):
            pdftext.office_to_text(raw)


if __name__ == "__main__":
    unittest.main()
