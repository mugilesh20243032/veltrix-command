import os
import logging
from typing import Optional

logger = logging.getLogger(__name__)

class DocumentModule:
    """
    Handles dynamic document generation. The Planner Agent LLM decides
    the format and provides the content, and this module delegates to the right library.
    Supported out-of-the-box: .pdf, .docx, .pptx, .csv, .json, .txt, .md, .py
    """
    
    def __init__(self, output_dir: str = "/documents"):
        self.output_dir = output_dir
        if not os.path.exists(self.output_dir):
            os.makedirs(self.output_dir, exist_ok=True)

    def generate_document(self, file_name: str, content: str, doc_type: str) -> str:
        """
        Generates a document of the requested type.
        """
        file_path = os.path.join(self.output_dir, file_name)
        doc_type = doc_type.lower().strip()
        
        try:
            if doc_type == "pdf":
                return self._generate_pdf(file_path, content)
            elif doc_type in ["docx", "doc"]:
                return self._generate_docx(file_path, content)
            elif doc_type in ["pptx", "ppt"]:
                return self._generate_pptx(file_path, content)
            else:
                # Fallback for csv, json, txt, py, md, html...
                return self._generate_raw_text(file_path, content)
        except Exception as e:
            logger.error(f"Failed to generate {doc_type} document: {e}")
            return f"Error generating document: {str(e)}"

    def _generate_raw_text(self, file_path: str, content: str) -> str:
        """Handles any plain-text format (txt, md, csv, json, py, html)."""
        with open(file_path, 'w', encoding='utf-8') as f:
            f.write(content)
        return file_path

    def _generate_pdf(self, file_path: str, content: str) -> str:
        """Generates a PDF using fpdf2."""
        from fpdf import FPDF
        
        pdf = FPDF()
        pdf.add_page()
        pdf.set_font("Arial", size=12)
        
        # Simple text splitting - in reality, needs markdown to pdf parsing
        for line in content.split('\n'):
            pdf.multi_cell(0, 10, txt=line.encode('latin-1', 'replace').decode('latin-1'))
            
        pdf.output(file_path)
        return file_path

    def _generate_docx(self, file_path: str, content: str) -> str:
        """Generates a DOCX file using python-docx."""
        from docx import Document
        
        doc = Document()
        doc.add_heading('Generated Document', 0)
        doc.add_paragraph(content)
        doc.save(file_path)
        return file_path

    def _generate_pptx(self, file_path: str, content: str) -> str:
        """Generates a PPTX file using python-pptx."""
        from pptx import Presentation
        
        prs = Presentation()
        title_slide_layout = prs.slide_layouts[0]
        slide = prs.slides.add_slide(title_slide_layout)
        title = slide.shapes.title
        subtitle = slide.placeholders[1]
        
        title.text = "Generated Presentation"
        # Truncate content for subtitle if it's too long
        subtitle.text = content[:500] + "..." if len(content) > 500 else content
        
        prs.save(file_path)
        return file_path
