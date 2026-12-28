"""The agent ends its last reply with a mark, which is never spoken or shown."""

import re
from collections.abc import AsyncIterator, Callable

MARK = "[END]"


async def without_mark(tokens: AsyncIterator[str], found: Callable[[], None]) -> AsyncIterator[str]:
    """Passes the text on without the mark, even if the mark arrives in pieces."""
    buf = ""
    async for tok in tokens:
        buf += tok
        if MARK in buf:
            buf = buf.replace(MARK, "")
            found()
        held = next((n for n in range(len(MARK) - 1, 0, -1) if buf.endswith(MARK[:n])), 0)
        ready, buf = buf[: len(buf) - held], buf[len(buf) - held :]
        if ready:
            yield ready
    if buf:
        yield buf


_THANKS = re.compile(
    r"\b(thank you|thanks|thank u|good ?bye|bye)\b"
    r"|थैंक यू|थैंक्स|थैंक्यू|धन्यवाद|शुक्रिया|बाय|நன்றி|ధన్యవాదాలు|థాంక్స్|ಧನ್ಯವಾದಗಳು|ಧನ್ಯವಾದ|നന്ദി"
    r"|ধন্যবাদ|આભાર|ਧੰਨਵਾਦ|ਸ਼ੁਕਰੀਆ|ଧନ୍ୟବାଦ|आभार"
)
_FILLER = re.compile(
    r"\b(ok|okay|yes|yeah|great|good|nice|perfect|alright|all right|so much|very much|a lot|sir"
    r"|madam|ji|then|cool)\b"
    r"|ओके|ठीक है|हाँ|हां|जी|अच्छा|बढ़िया|बहुत|चलो|चलिए"
)


def only_thanks(text: str) -> bool:
    """True for "Okay, thank you." and False as soon as the message says anything more."""
    text = text.casefold()
    rest = _FILLER.sub(" ", _THANKS.sub(" ", text))
    return _THANKS.search(text) is not None and not re.search(r"[^\W_]", rest)
