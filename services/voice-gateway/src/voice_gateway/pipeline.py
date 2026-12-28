from collections.abc import Callable
from dataclasses import dataclass

import httpx
from sahayak_core.config import Settings

from voice_gateway.adapters.fakes.asr import ScriptedASR
from voice_gateway.adapters.fakes.llm import FakeLLM
from voice_gateway.adapters.fakes.planner import FakePlanner
from voice_gateway.adapters.fakes.romanise import FakeRomaniser
from voice_gateway.adapters.fakes.search import FakeSearch
from voice_gateway.adapters.fakes.tts import ToneTTS
from voice_gateway.adapters.sarvam.asr import SaarasASR
from voice_gateway.adapters.sarvam.llm import SarvamLLM
from voice_gateway.adapters.sarvam.planner import SarvamPlanner
from voice_gateway.adapters.sarvam.romanise import SarvamRomaniser
from voice_gateway.adapters.sarvam.tts import BulbulTTS
from voice_gateway.adapters.tavily.search import TavilySearch
from voice_gateway.adapters.vad.segmenter import SegmentingVAD
from voice_gateway.adapters.vad.silero import silero_vad
from voice_gateway.ports.asr import ASRPort
from voice_gateway.ports.llm import LLMPort
from voice_gateway.ports.planner import PlannerPort
from voice_gateway.ports.romanise import RomaniserPort
from voice_gateway.ports.search import SearchPort
from voice_gateway.ports.tts import TTSPort
from voice_gateway.prompts.render import KEYTERMS


@dataclass(frozen=True, slots=True)
class Pipeline:
    """Factories, called once per call: anything holding per-call state must be fresh."""

    vad: Callable[[], SegmentingVAD]
    asr: Callable[[], ASRPort]
    llm: Callable[[], LLMPort]
    tts: Callable[[], TTSPort]
    planner: Callable[[], PlannerPort]  # new last field of Pipeline
    search: Callable[[], SearchPort]
    romaniser: Callable[[], RomaniserPort]


def build_pipeline(settings: Settings, http: httpx.AsyncClient) -> Pipeline:
    if settings.pipeline == "sarvam":
        if settings.sarvam_api_key is None:
            raise RuntimeError("SAHAYAK_SARVAM_API_KEY is required when SAHAYAK_PIPELINE=sarvam")
        key = settings.sarvam_api_key.get_secret_value()
        tavily_key = settings.tavily_api_key
        asr = SaarasASR(key, language=settings.asr_language, keyterms=KEYTERMS)
        llm = SarvamLLM(http, key)
        tts = BulbulTTS(
            key,
            speaker=settings.tts_speaker,
            pace=settings.tts_pace,
            temperature=settings.tts_temperature,
        )
        romaniser = SarvamRomaniser(http, key)
        search = TavilySearch(http, tavily_key.get_secret_value() if tavily_key else None)
        planner = SarvamPlanner(http, key)
        return Pipeline(
            vad=silero_vad,
            asr=lambda: asr,
            llm=lambda: llm,
            tts=lambda: tts,
            planner=lambda: planner,
            search=lambda: search,
            romaniser=lambda: romaniser,
        )

    # default
    return Pipeline(
        vad=silero_vad,
        asr=ScriptedASR,
        llm=FakeLLM,
        tts=ToneTTS,
        planner=FakePlanner,
        search=FakeSearch,
        romaniser=FakeRomaniser,
    )
