import asyncio

import httpx
import pytest
from voice_gateway.adapters.sarvam.romanise import SarvamRomaniser
from voice_gateway.adapters.sarvam.voices import SPEAKERS
from voice_gateway.languages import NAMES, has_indic, normalise, of_text
from voice_gateway.ports.client import AgentText, Notice, UserTranscript
from voice_gateway.session.captions import Captions
from voice_gateway.session.language import LanguagePicker


def test_every_language_has_a_speaker() -> None:
    assert SPEAKERS.keys() == NAMES.keys()


def test_language_follows_the_caller_but_not_one_short_word() -> None:
    p = LanguagePicker("hi-IN")
    assert p.hear("Hello", "en-IN", 0.9) == "en-IN"  # the first clear words decide
    assert p.hear("haan ok", "hi-IN", 0.9) == "en-IN"
    assert p.hear("எனக்கு ஊட்டி plan வேண்டும்", "ta-IN", 0.9) == "ta-IN"
    assert p.hear("some long unclear sentence here", "en-IN", 0.3) == "ta-IN"
    assert p.hear("a language we cannot speak", "sat-IN", 0.9) == "ta-IN"
    assert p.hear("no language was detected here", None, None) == "ta-IN"
    assert normalise("or-IN") == "od-IN"


def test_script_shows_the_language() -> None:
    assert of_text("Sure, உங்கள் plan", "en-IN") == "ta-IN"
    assert of_text("Sure, the plan", "hi-IN") == "hi-IN"
    assert of_text("नमस्कार", "mr-IN") == "mr-IN"
    assert of_text("ঠিক আছে।", "hi-IN") == "bn-IN"
    assert not has_indic("Day 1: ₹4,000 ok")


async def show(romanise: object, *lines: UserTranscript | AgentText, cancel: int = 0) -> list[str]:
    shown: list[str] = []

    class Romaniser:
        async def romanise(self, text: str) -> str:
            return await romanise(text)  # type: ignore[operator, no-any-return]

    async def publish(n: Notice) -> None:
        assert isinstance(n, UserTranscript | AgentText)
        shown.append(n.text)

    captions = Captions(Romaniser(), publish)
    for line in lines:
        captions.add(line)
    captions.cancel(cancel)
    run = asyncio.create_task(captions.run())
    await asyncio.sleep(0.1)
    run.cancel()
    return shown


async def test_captions_stay_in_order_and_survive_errors() -> None:
    async def romanise(text: str) -> str:
        if text == "बुरा":
            raise RuntimeError("down")
        await asyncio.sleep(0.05 if text == "धीमा" else 0)
        return {"धीमा": "dheema", "तेज़": "tez"}[text]

    lines = [AgentText(1, t) for t in ("धीमा", "तेज़", "बुरा", "English")]
    assert await show(romanise, *lines) == ["dheema", "tez", "बुरा", "English"]


async def test_unspoken_lines_are_dropped_after_a_barge_in() -> None:
    async def romanise(text: str) -> str:
        return "x"

    lines = [UserTranscript(1, "Goa"), AgentText(1, "never said"), AgentText(2, "said")]
    assert await show(romanise, *lines, cancel=1) == ["Goa", "said"]


@pytest.mark.parametrize("bad", ["", "Sure! I can help you", "नया plan", "naya"])
async def test_romaniser_rejects_answers_that_are_not_conversions(bad: str) -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        chunk = httpx.Response(200, json={"choices": [{"delta": {"content": bad}}]}).text
        return httpx.Response(200, text=f"data: {chunk}\n\ndata: [DONE]\n\n")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(ValueError, match="not a clean conversion"):
            await SarvamRomaniser(http, "k").romanise("नया plan आ रहा है")
