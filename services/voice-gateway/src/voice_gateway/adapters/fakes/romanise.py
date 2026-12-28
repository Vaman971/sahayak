class FakeRomaniser:
    """Offline mode has no script converter, so the text stays as it is."""

    async def romanise(self, text: str) -> str:
        return text
