import fitz

from src.domain.parser.pdf_parser import MATH_SYMBOL_RE, scientific_parser


def _make_pdf(path):
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Introduction")
    page.insert_text((72, 120), "We study reward shaping (a classic idea) in reinforcement learning.")
    page.insert_text((72, 200), "F = γ Φ(s') - Φ(s)")
    doc.save(path)
    doc.close()


def test_parse_document_layout_does_not_crash_and_finds_objects(tmp_path):
    """Regression: an invalid regex escape ('\\pi') used to crash parsing of every PDF."""
    pdf = tmp_path / "paper.pdf"
    _make_pdf(str(pdf))
    result = scientific_parser.parse_document_layout(str(pdf))
    assert result["success"] is True
    types = [o["type"] for o in result["objects"]]
    assert "paragraph" in types or "heading" in types
    equations = [o["text_content"] for o in result["objects"] if o["type"] == "equation"]
    assert any("γ" in e or "=" in e for e in equations)
    assert not any("reinforcement learning" in e for e in equations)


def test_math_detector_ignores_plain_prose_punctuation():
    assert MATH_SYMBOL_RE.search("L = -log p(y|x)")
    assert MATH_SYMBOL_RE.search("x_t updated with step size α")
    assert not MATH_SYMBOL_RE.search("multi-agent systems (see Section 3) and/or tools")
