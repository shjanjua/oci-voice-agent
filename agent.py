import os

from dotenv import load_dotenv

from livekit.agents import (
    Agent,
    AgentSession,
    JobContext,
    TurnHandlingOptions,
    WorkerOptions,
    cli,
)
from livekit.plugins import openai, silero

from oci_grok_tts import OCIGrokTTS
from oci_stt import OCISpeechSTT

# Configuration comes entirely from environment variables (loaded from .env).
# Which variable feeds which OCI service:
#   OCI_GENAI_API_KEY    - bearer key for the LLM *and* the Grok TTS
#   OCI_GENAI_REGION     - region for the LLM *and* the Grok TTS endpoints
#   OCI_GENAI_LLM_MODEL  - LLM model id (OpenAI-compatible)
#   OCI_GROK_VOICE       - Grok TTS voice
#   OCI_SPEECH_*         - OCI Speech STT model / language / region
#   OCI_PROFILE          - ~/.oci/config profile used by the STT request signer
# See .env.example for the full list and defaults.
load_dotenv(".env")


class Assistant(Agent):
    def __init__(self) -> None:
        super().__init__(
            instructions=(
                "You are a friendly voice assistant. "
                "Keep replies short, conversational, and free of markdown or emojis."
            ),
        )


async def entrypoint(ctx: JobContext):
    # One key and one region serve both the LLM and the Grok TTS: both are
    # hosted on the same OCI Generative AI inference endpoint.
    genai_api_key = os.environ["OCI_GENAI_API_KEY"]
    genai_region = os.getenv("OCI_GENAI_REGION", "us-ashburn-1")

    session = AgentSession(
        stt=OCISpeechSTT(
            model_type=os.getenv("OCI_SPEECH_MODEL_TYPE", "ORACLE"),
            language=os.getenv("OCI_SPEECH_LANGUAGE", "en-US"),
            region=os.getenv("OCI_SPEECH_REGION"),  # None -> ~/.oci/config region
            oci_profile=os.getenv("OCI_PROFILE", "DEFAULT"),
        ),
        llm=openai.LLM(
            model=os.getenv("OCI_GENAI_LLM_MODEL", "openai.gpt-oss-20b"),
            base_url=f"https://inference.generativeai.{genai_region}.oci.oraclecloud.com/20231130/actions/v1",
            api_key=genai_api_key,
            reasoning_effort="low",
        ),
        tts=OCIGrokTTS(
            api_key=genai_api_key,
            voice=os.getenv("OCI_GROK_VOICE", "eve"),
            region=genai_region,
        ),
        vad=silero.VAD.load(),
        turn_handling=TurnHandlingOptions(interruption={"mode": "vad"}),
    )

    await session.start(room=ctx.room, agent=Assistant())
    await session.generate_reply(instructions="Greet the user and offer your help.")


if __name__ == "__main__":
    cli.run_app(WorkerOptions(entrypoint_fnc=entrypoint))
