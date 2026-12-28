from voice_gateway.languages import normalise

MIN_CONFIDENCE = 0.6
MIN_WORDS = 3


class LanguagePicker:
    """Follows the caller's language, but not on the strength of one short word."""

    def __init__(self, start: str = "hi-IN") -> None:
        self.current = start
        self._settled = False  # the first clear words decide, however short

    def hear(self, text: str, language: str | None, confidence: float | None) -> str:
        code = normalise(language)
        if code is None or (confidence is not None and confidence < MIN_CONFIDENCE):
            return self.current
        if code != self.current and self._settled and len(text.split()) < MIN_WORDS:
            return self.current
        self.current = code
        self._settled = True
        return code
