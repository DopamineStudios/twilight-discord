import logging

from pylatexenc.latex2text import LatexNodes2Text

logger = logging.getLogger(__name__)

class LatexService:
    """Service for converting LaTeX syntax to Unicode using pylatexenc."""
    
    def __init__(self):
        self._latex_to_text = LatexNodes2Text()

    def pylatexenc_to_text(self, latex_str: str) -> str:
        """Convert LaTeX to plain text / unicode using pylatexenc."""
        if not latex_str or not isinstance(latex_str, str):
            return str(latex_str) if latex_str is not None else ""
        try:
            return self._latex_to_text.latex_to_text(latex_str)
        except Exception as e:
            logger.error(f"Error in pylatexenc conversion: {e}", exc_info=True)
            return latex_str

    def convert_to_unicode(self, latex_str: str) -> str:
        """Convert LaTeX syntax to unicode using pylatexenc."""
        return self.pylatexenc_to_text(latex_str)
