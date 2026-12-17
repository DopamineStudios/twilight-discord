from unittest.mock import patch

from src.twilight_discord.services.latex_service import LatexService


def test_latex_service_pylatexenc():
    service = LatexService()
    result = service.pylatexenc_to_text(r"\alpha + \beta")
    assert isinstance(result, str)

def test_latex_service_pylatexenc_edge_cases():
    service = LatexService()
    assert service.pylatexenc_to_text("") == ""
    assert service.pylatexenc_to_text(None) == ""
    assert service.pylatexenc_to_text(123) == "123"

def test_latex_service_convert_to_unicode():
    service = LatexService()
    res = service.convert_to_unicode(r"\alpha")
    assert isinstance(res, str)

def test_latex_service_exceptions():
    service = LatexService()
    with patch.object(service._latex_to_text, "latex_to_text", side_effect=Exception("pylatexenc error")):
        res = service.pylatexenc_to_text(r"\alpha")
        assert res == r"\alpha"
