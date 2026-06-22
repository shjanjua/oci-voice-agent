# oci-voice-agent

A real-time voice assistant built on [LiveKit Agents](https://docs.livekit.io/agents/),
running its entire speech pipeline on Oracle Cloud Infrastructure (OCI) AI
services:

- **STT** — OCI Speech (Realtime ASR)
- **LLM** — OCI Generative AI (`gpt-oss-20b`, OpenAI-compatible endpoint)
- **TTS** — OCI Generative AI's xAI **Grok** TTS

It ships two small, self-contained LiveKit plugins (`oci_stt.py`,
`oci_grok_tts.py`) so you can drop OCI Speech and Grok TTS into any
LiveKit Agents project.

## Architecture

```
                          ┌──────────────────────────────────────┐
        mic audio  ──────▶│  OCI Speech (Realtime ASR)           │
   (LiveKit / console)    │  oci_stt.py  ·  ~/.oci/config signer  │
                          └───────────────┬──────────────────────┘
                                          │ transcript
                                          ▼
                          ┌──────────────────────────────────────┐
                          │  OCI Generative AI  (LLM)            │
                          │  openai.gpt-oss-20b                   │
                          │  livekit openai.LLM  ·  bearer key    │
                          └───────────────┬──────────────────────┘
                                          │ reply text
                                          ▼
                          ┌──────────────────────────────────────┐
                          │  OCI Generative AI  ·  xAI Grok TTS  │
                          │  oci_grok_tts.py  ·  WS + bearer key  │
                          └───────────────┬──────────────────────┘
                                          │ 24 kHz PCM audio
                                          ▼
                              speaker  (LiveKit / console)

   Silero VAD drives voice-activity detection and VAD-based barge-in
   (you can interrupt the agent mid-sentence) across the whole pipeline.
```

## Features

- End-to-end voice loop entirely on OCI: **Speech STT → GenAI LLM → Grok TTS**.
- Two reusable custom LiveKit plugins (`OCISpeechSTT`, `OCIGrokTTS`).
- Streaming TTS over WebSocket for low-latency, incremental audio.
- VAD-based interruption — talk over the agent and it yields.
- Run locally with no server (`console`) or against a real room (`dev`).
- Pick the OCI Speech model (`ORACLE` or `WHISPER`) and the Grok voice.

## Prerequisites

- **Python 3.10+**
- An **OCI tenancy with Generative AI access** in a supported region.
- A **minted OCI Generative AI API key** (OCI Console → *Analytics & AI →
  Generative AI → API Keys*), plus this IAM policy in the key's compartment:
  ```
  allow any-user to use generative-ai-family in compartment <name>
    where ALL {request.principal.type='generativeaiapikey'}
  ```
  This single key (`OCI_GENAI_API_KEY`) authenticates **both** the LLM and the
  Grok TTS.
- A working **`~/.oci/config`** with an API signing key — required by the STT
  plugin, which uses the OCI request signer (not the GenAI bearer key). See the
  [OCI SDK config docs](https://docs.oracle.com/en-us/iaas/Content/API/Concepts/sdkconfig.htm).
- A **microphone and speaker** for `console` mode.
- *Optional:* a **LiveKit server** — only for `dev` mode. `console` mode needs none.

> **Region note:** `OCI_GENAI_REGION` must be the region your GenAI API key was
> minted in. The key is region-scoped, so pointing it at another region's
> endpoint fails authentication. This one variable drives both the LLM and the
> TTS endpoints.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate           # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env
# Edit .env: set at least OCI_GENAI_API_KEY and OCI_GENAI_REGION.
```

Make sure `~/.oci/config` exists and points at a valid signing key for the STT.

## Environment variables

| Name | Required | Purpose | Default |
|---|---|---|---|
| `OCI_GENAI_API_KEY` | **Yes** | Bearer key for OCI Generative AI — authenticates **both** the LLM and the Grok TTS. | — (startup fails if unset) |
| `OCI_GENAI_REGION` | Recommended | OCI region for the LLM and TTS endpoints. **Must match the API key's region.** | `us-ashburn-1` |
| `OCI_GENAI_LLM_MODEL` | No | LLM model id on the GenAI endpoint. | `openai.gpt-oss-20b` |
| `OCI_GROK_VOICE` | No | Grok TTS voice: `ara`, `eve`, `leo`, `rex`, `sal`. | `eve` |
| `OCI_SPEECH_MODEL_TYPE` | No | OCI Speech model: `ORACLE` (interim results) or `WHISPER` (final only). | `ORACLE` |
| `OCI_SPEECH_LANGUAGE` | No | STT language code, e.g. `en-US`. | `en-US` |
| `OCI_SPEECH_REGION` | No | STT region override. | `~/.oci/config` region |
| `OCI_PROFILE` | No | `~/.oci/config` profile used by the STT signer. | `DEFAULT` |
| `OCI_COMPARTMENT_ID` | No | Compartment OCID for OCI Speech. | tenancy OCID (root) from config |
| `LIVEKIT_URL` | dev only | LiveKit server URL. Unused in `console`, but the worker requires it non-empty. | `ws://localhost:7880` |
| `LIVEKIT_API_KEY` | dev only | LiveKit API key. Same caveat. | `devkey` |
| `LIVEKIT_API_SECRET` | dev only | LiveKit API secret. Same caveat. | `devsecret` |

The STT plugin's auth (signing key) always comes from `~/.oci/config`; only its
region, profile, and compartment can be nudged via the env vars above.

## Running

**Console mode** — local mic/speaker test, no LiveKit server needed:

```bash
python agent.py console
```

You still need `OCI_GENAI_API_KEY`, `OCI_GENAI_REGION`, and a working
`~/.oci/config`. The `LIVEKIT_*` placeholders from `.env.example` are enough.

**Dev mode** — join a real LiveKit room:

```bash
python agent.py dev
```

Requires real `LIVEKIT_URL`, `LIVEKIT_API_KEY`, and `LIVEKIT_API_SECRET` in
addition to the OCI credentials.

## How the custom plugins work

- **`oci_stt.py` — `OCISpeechSTT`**: a streaming LiveKit `stt.STT` over OCI
  Speech Realtime. It builds an OCI request `Signer` from `~/.oci/config`
  (tenancy, user, fingerprint, key file), connects to
  `wss://realtime.aiservice.<region>.oci.oraclecloud.com`, streams 16 kHz mono
  PCM in ~96 ms chunks, and emits interim/final transcripts. `ORACLE` yields
  interim results; `WHISPER` is final-only.
- **`oci_grok_tts.py` — `OCIGrokTTS`**: a streaming LiveKit `tts.TTS` over OCI
  GenAI's xAI Grok TTS. It opens
  `wss://inference.generativeai.<region>.oci.oraclecloud.com/xai/v1/tts` with
  `Authorization: Bearer <OCI_GENAI_API_KEY>`, sends `text.delta`/`text.done`
  frames, and decodes base64 `audio.delta` frames to 24 kHz mono PCM. Audio
  segments are strictly sequential on the socket.
- The **LLM** uses the stock `livekit.plugins.openai.LLM` pointed at OCI's
  OpenAI-compatible inference endpoint with the same bearer key.

## Troubleshooting

- **`KeyError: 'OCI_GENAI_API_KEY'`** — the key isn't loaded. Confirm `.env`
  exists and contains it (`agent.py` calls `load_dotenv(".env")`).
- **LLM/TTS 401 / auth rejected** — the key's region doesn't match
  `OCI_GENAI_REGION`, or the `generativeaiapikey` IAM policy is missing. Check
  both.
- **STT fails to connect** — `~/.oci/config` is missing/incomplete, or the
  `key_file` path is wrong. Verify with `oci iam region list` if you have the
  OCI CLI.
- **No audio in console mode** — check your terminal's OS mic/speaker
  permissions.
- **`WHISPER` ignores partial-result settings** — expected; it's final-only and
  the plugin nulls those params out.
- **Worker complains about empty `LIVEKIT_*`** — keep the placeholder values
  from `.env.example`, even in console mode.

## License

[MIT](LICENSE).
