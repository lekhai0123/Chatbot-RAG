import csv
import json
from io import BytesIO, StringIO
import time
from fastapi import UploadFile
from pypdf import PdfReader
from docx import Document
from app.config import settings

SUPPORTED_EXTENSIONS = {"txt", "pdf", "docx", "md", "json", "csv", "pptx"}


PDF_PARSERS = ("fast", "pdfplumber", "docling")


class DocumentService:
    def __init__(self):
        self._docling_converter = None

    def extract_from_bytes(
        self, content: bytes, filename: str, parser: str | None = None
    ) -> tuple[str, str, dict]:
        """Sync extraction — safe to run in asyncio.to_thread."""
        selected_parser = parser or settings.document_parser
        start_time = time.perf_counter()

        file_name = filename or "uploaded_file"
        extension = file_name.lower().rsplit(".", 1)[-1]

        pdf_extractors = {
            "pdfplumber": self.extract_pdf_plumber,
            "docling": self.extract_pdf_docling,
        }
        pdf_extractor = pdf_extractors.get(selected_parser, self.extract_pdf)
        extractors = {
            "txt":  self.extract_txt,
            "md":   self.extract_txt,
            "pdf":  pdf_extractor,
            "docx": self.extract_docx,
            "json": self.extract_json,
            "csv":  self.extract_csv,
            "pptx": self.extract_pptx,
        }

        if extension not in extractors:
            supported = ", ".join(sorted(SUPPORTED_EXTENSIONS)).upper()
            raise ValueError(f"Định dạng .{extension} chưa được hỗ trợ. Hỗ trợ: {supported}.")

        text = extractors[extension](content)
        parse_time = time.perf_counter() - start_time
        actual_parser = selected_parser if selected_parser in PDF_PARSERS else "fast"
        return file_name, text, {
            "parser": actual_parser,
            "parse_time_sec": round(parse_time, 2)
        }

    async def extract_text(self, file: UploadFile, parser: str | None = None) -> tuple[str, str, dict]:
        content = await file.read()
        return self.extract_from_bytes(content, file.filename or "uploaded_file", parser)

    def extract_txt(self, content: bytes) -> str:
        for enc in ("utf-8", "utf-8-sig", "utf-16", "cp1258"):
            try:
                return content.decode(enc)
            except (UnicodeDecodeError, LookupError):
                pass
        return content.decode("utf-8", errors="ignore")

    def extract_pdf(self, content: bytes) -> str:
        reader = PdfReader(BytesIO(content))
        pages = []
        for index, page in enumerate(reader.pages):
            text = page.extract_text() or ""
            if text.strip():
                pages.append(f"Trang {index + 1}\n{text}")
        return "\n\n".join(pages)

    def extract_pdf_plumber(self, content: bytes) -> str:
        import pdfplumber
        pages = []
        with pdfplumber.open(BytesIO(content)) as pdf:
            for i, page in enumerate(pdf.pages, 1):
                parts: list[str] = []
                # Extract tables first, replace with formatted text
                tables = page.extract_tables()
                for table in tables:
                    rows = []
                    for row in table:
                        cells = [str(c or "").strip() for c in row]
                        rows.append(" | ".join(cells))
                    if rows:
                        parts.append("\n".join(rows))
                # Extract remaining text outside table areas
                text = page.extract_text(x_tolerance=3, y_tolerance=3) or ""
                if text.strip():
                    parts.append(text)
                if parts:
                    pages.append(f"Trang {i}\n" + "\n\n".join(parts))
        return "\n\n".join(pages)

    def _get_docling_converter(self):
        """Lazily build and cache the Docling converter — OCR (EasyOCR, Vietnamese
        + English) for scanned PDFs with no embedded text layer. Heavier and much
        slower than the other parsers, so it's an opt-in choice for scan documents."""
        if self._docling_converter is not None:
            return self._docling_converter

        from docling.document_converter import DocumentConverter, PdfFormatOption
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import (
            PdfPipelineOptions, EasyOcrOptions, TableFormerMode, TableStructureOptions,
        )

        pipeline_options = PdfPipelineOptions()
        pipeline_options.do_ocr = True
        pipeline_options.do_table_structure = True
        pipeline_options.ocr_options = EasyOcrOptions(lang=["vi", "en"], force_full_page_ocr=True)
        # FAST mode trades some table accuracy for much lower memory use — ACCURATE mode
        # was seen to throw std::bad_alloc on complex scanned pages in dense multi-page docs.
        pipeline_options.table_structure_options = TableStructureOptions(mode=TableFormerMode.FAST)
        # Process one page at a time — the reranker already holds ~4.3GB of VRAM
        # resident on the same GPU, so batches of 4 pages can exhaust what's left.
        pipeline_options.ocr_batch_size = 1
        pipeline_options.layout_batch_size = 1
        pipeline_options.table_batch_size = 1

        self._docling_converter = DocumentConverter(
            format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options)}
        )
        return self._docling_converter

    def extract_pdf_docling(self, content: bytes) -> str:
        """OCR-based extraction for scanned PDFs (no text layer): runs layout
        analysis + table structure recognition + OCR, exported as Markdown so
        table rows and checkboxes survive chunking."""
        from docling_core.types.io import DocumentStream

        converter = self._get_docling_converter()
        stream = DocumentStream(name="document.pdf", stream=BytesIO(content))
        result = converter.convert(stream)
        return result.document.export_to_markdown()

    def extract_docx(self, content: bytes) -> str:
        document = Document(BytesIO(content))
        parts: list[str] = []
        for paragraph in document.paragraphs:
            text = paragraph.text.strip()
            if text:
                parts.append(text)
        for table in document.tables:
            rows = []
            for row in table.rows:
                cells = [cell.text.strip() for cell in row.cells]
                rows.append(" | ".join(cells))
            if rows:
                parts.append("\n".join(rows))
        return "\n".join(parts)

    def extract_json(self, content: bytes) -> str:
        text = self.extract_txt(content)
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return text
        data = self._unwrap_json(data)
        if isinstance(data, list):
            lines = [self._record_to_line(item) for item in data if item]
            return "\n".join(l for l in lines if l.strip())
        return self._json_to_text(data)

    @staticmethod
    def _record_to_line(record) -> str:
        """Format a flat dict record as a single compact line.

        Keeps all fields of a record on ONE line so LLMs can read every field
        without losing context between lines. Null / empty values are skipped.
        The line is ordered to put the most identifying fields first.
        """
        if not isinstance(record, dict):
            return str(record)

        # Priority order: name-like keys come first so LLM matches them quickly,
        # followed by time, then value, unit, reference ranges.
        PRIORITY = [
            "name", "ten", "title", "label",               # generic names
            "tenxetnghiem", "maxetnghiem",                  # lab test name/code
            "ngayketqua", "ngay", "date", "time", "thoigian",  # timestamps
            "ketqua", "result", "value", "giaTri",          # result values
            "donvi", "unit",                                # units
            "binhthuongnam", "binhthuongnu",                # reference range
        ]

        def sort_key(k):
            kl = k.lower()
            for i, p in enumerate(PRIORITY):
                if p in kl:
                    return i
            return len(PRIORITY)

        parts = []
        for k in sorted(record.keys(), key=sort_key):
            v = record[k]
            if v is None or str(v).strip() in ("", "null", "None"):
                continue
            parts.append(f"{k}: {v}")

        return " | ".join(parts)

    @staticmethod
    def _unwrap_json(data):
        """If the top level is a dict whose only meaningful key is very long
        (e.g. a SQL query used as a key), skip the key and return the value directly.
        Repeat until we reach an array or a normal dict."""
        while isinstance(data, dict):
            keys = [k for k in data if data[k] is not None]
            if len(keys) == 1 and len(str(keys[0])) > 80:
                data = data[keys[0]]
            else:
                break
        return data

    def _json_to_text(self, obj, prefix: str = "", _depth: int = 0) -> str:
        lines: list[str] = []
        if isinstance(obj, dict):
            for k, v in obj.items():
                key = f"{prefix}{k}" if prefix else str(k)
                if isinstance(v, (dict, list)) and _depth < 2:
                    lines.append(self._json_to_text(v, prefix=key + ".", _depth=_depth + 1))
                else:
                    # Beyond depth 2: inline as compact JSON instead of deep recursion
                    val = json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v
                    lines.append(f"{key}: {val}")
        elif isinstance(obj, list):
            for i, item in enumerate(obj):
                lines.append(self._json_to_text(item, prefix=f"{prefix}[{i}]." if prefix else "", _depth=_depth + 1))
        else:
            lines.append(f"{prefix}{obj}" if prefix else str(obj))
        return "\n".join(filter(None, lines))

    def extract_csv(self, content: bytes) -> str:
        text = self.extract_txt(content)
        reader = csv.reader(StringIO(text))
        rows = [row for row in reader if any(cell.strip() for cell in row)]
        if not rows:
            return text
        header = rows[0]
        lines: list[str] = [" | ".join(header)]
        lines.append("-" * len(lines[0]))
        for row in rows[1:]:
            # Also emit key:value form so embeddings capture field names
            pairs = [f"{h}: {v}" for h, v in zip(header, row) if v.strip()]
            lines.append(", ".join(pairs))
        return "\n".join(lines)

    def extract_csv_as_rows(self, content: bytes) -> list[str]:
        """LangChain CSVLoader behavior: one Document (chunk) per row.
        Format: 'col1: val1\\ncol2: val2\\n...'
        """
        import csv as _csv
        text = self.extract_txt(content)
        reader = _csv.DictReader(StringIO(text))
        rows = []
        for row in reader:
            parts = [f"{k}: {v}" for k, v in row.items() if v and str(v).strip()]
            if parts:
                rows.append("\n".join(parts))
        return rows

    def extract_pptx(self, content: bytes) -> str:
        from pptx import Presentation
        prs = Presentation(BytesIO(content))
        parts: list[str] = []
        for i, slide in enumerate(prs.slides, 1):
            texts: list[str] = []
            for shape in slide.shapes:
                if shape.has_text_frame:
                    for para in shape.text_frame.paragraphs:
                        line = " ".join(run.text for run in para.runs).strip()
                        if line:
                            texts.append(line)
            if texts:
                parts.append(f"--- Slide {i} ---")
                parts.extend(texts)
        return "\n".join(parts)


document_service = DocumentService()
