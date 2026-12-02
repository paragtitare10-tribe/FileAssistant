import tempfile
import unittest
import zipfile
from pathlib import Path

from file_assistant.fs_tools import list_files, read_file, search_in_file, write_file


class FileSystemToolsTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.directory = Path(self.temp_dir.name)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_write_and_read_txt_creates_parent_directory(self):
        filepath = self.directory / "nested" / "resume.txt"

        written = write_file(str(filepath), "Ada Lovelace")
        read = read_file(str(filepath))

        self.assertTrue(written["success"])
        self.assertEqual(read["content"], "Ada Lovelace")
        self.assertEqual(read["metadata"]["size_bytes"], len("Ada Lovelace"))

    def test_read_docx_extracts_paragraph_text(self):
        filepath = self.directory / "resume.docx"
        document_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/'
            'wordprocessingml/2006/main"><w:body>'
            "<w:p><w:r><w:t>Grace Hopper</w:t></w:r></w:p>"
            "<w:p><w:r><w:t>Engineer</w:t></w:r></w:p>"
            "</w:body></w:document>"
        )
        with zipfile.ZipFile(filepath, "w") as document:
            document.writestr("word/document.xml", document_xml)

        result = read_file(str(filepath))

        self.assertTrue(result["success"])
        self.assertEqual(result["content"], "Grace Hopper\nEngineer")

    def test_read_pdf_extracts_text(self):
        from pypdf import PdfWriter
        from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

        filepath = self.directory / "resume.pdf"
        writer = PdfWriter()
        page = writer.add_blank_page(width=200, height=100)
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        font_ref = writer._add_object(font)
        page[NameObject("/Resources")] = DictionaryObject(
            {
                NameObject("/Font"): DictionaryObject(
                    {NameObject("/F1"): font_ref}
                )
            }
        )
        content = DecodedStreamObject()
        content.set_data(b"BT /F1 12 Tf 10 50 Td (Resume PDF) Tj ET")
        page[NameObject("/Contents")] = writer._add_object(content)
        with filepath.open("wb") as pdf_file:
            writer.write(pdf_file)

        result = read_file(str(filepath))

        self.assertTrue(result["success"])
        self.assertIn("Resume PDF", result["content"])

    def test_list_files_filters_extensions_case_insensitively(self):
        (self.directory / "resume.PDF").write_bytes(b"pdf")
        (self.directory / "notes.txt").write_text("notes", encoding="utf-8")

        files = list_files(str(self.directory), ".pdf")

        self.assertEqual([item["name"] for item in files], ["resume.PDF"])
        self.assertEqual(files[0]["size_bytes"], 3)
        self.assertIn("modified_at", files[0])

    def test_search_returns_case_insensitive_matches_with_context(self):
        filepath = self.directory / "resume.txt"
        filepath.write_text("Python developer; PYTHON mentor", encoding="utf-8")

        result = search_in_file(str(filepath), "python")

        self.assertTrue(result["success"])
        self.assertEqual(result["count"], 2)
        self.assertEqual([item["match"] for item in result["matches"]], [
            "Python",
            "PYTHON",
        ])
        self.assertIn("developer", result["matches"][0]["context"])

    def test_errors_are_returned_in_structured_results(self):
        result = read_file(str(self.directory / "missing.txt"))
        write_result = write_file(str(self.directory / "file.txt"), "ok")
        empty_keyword = search_in_file(str(self.directory / "file.txt"), "")

        self.assertFalse(result["success"])
        self.assertTrue(write_result["success"])
        self.assertFalse(empty_keyword["success"])


if __name__ == "__main__":
    unittest.main()
