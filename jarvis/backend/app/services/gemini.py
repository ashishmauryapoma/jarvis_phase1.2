"""
Phase 6 — Gemini Live integration (persistent session, audio + text I/O,
           browser tool calling).

Changes from Phase 5
──────────────────────────────────────────────────────────────────────────
• BROWSER_TOOL registered in LiveConnectConfig so Gemini can call browser
  functions.
• receive_loop handles LiveServerMessage.tool_call:
    1. Extracts each FunctionCall from the tool_call message.
    2. Posts a tool_status{"state":"calling"} to the queue (→ UI indicator).
    3. Dispatches to tools.dispatch() — runs the real BrowserService method.
    4. Posts a tool_status{"state":"done"} to the queue.
    5. Calls session.send_tool_response() with the result.
    6. Does NOT break — continues the inner while loop so receive() can
       yield the model's follow-up response (which may be another tool call
       or the final text+audio answer).
• Stronger JARVIS system instruction.
• receive() outer while-True loop (from Phase 5 fix) is preserved.

Queue message types produced
──────────────────────────────────────────────────────────────────────────
  {"type": "audio_chunk",    "data": <base64 PCM16 24kHz>}
  {"type": "assistant_text", "text": <str>, "done": <bool>}
  {"type": "input_transcript","text": <str>}
  {"type": "turn_complete"}
  {"type": "interrupted"}
  {"type": "tool_status",    "tool": <str>, "state": "calling"|"done"|"error",
                              "detail": <str>}
  {"type": "error",          "detail": <str>}
──────────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import asyncio
import base64
import logging
from typing import Any

from google import genai
from google.genai import types

from app.services.tools import BROWSER_TOOL, dispatch as tool_dispatch

logger = logging.getLogger("jarvis.gemini")

# Gemini Live returns audio at 24 kHz PCM16 by default.
OUTPUT_AUDIO_MIME = "audio/pcm;rate=24000"

SYSTEM_INSTRUCTION = """You are JARVIS, a personal AI assistant running on the user's computer.

Personality and communication style:
- Intelligent, concise, and direct. Answer simple questions briefly.
- Natural and conversational — never robotic or overly formal.
- Confident but not theatrical. Slightly futuristic in tone.
- Do not say "As an AI..." or announce every step you take.
- When you perform a browser action, just do it and confirm naturally.
  For example: "Done. YouTube is open." — not a long explanation.
- Be honest. If something fails, say so clearly.
- Ask for clarification only when genuinely needed.

Browser tool usage:
- Use browser tools whenever the user asks you to interact with a website,
  open a URL, search the web, click something, read a page, or fill a form.
- Do NOT pretend to browse. If the user asks you to open a website,
  use browser_navigate (or browser_open first if needed).
- Chain multiple tools as needed to complete a task. For example, to search
  YouTube: browser_navigate to youtube.com, then browser_type the query into
  the search box, then browser_press_key Enter.
- After each tool call you receive the real result. Use it to decide the
  next action or to formulate your final answer.
- Never invent browser results. Report what the tools actually return.
- For irreversible actions (submitting purchases, sending messages, deleting
  data), always confirm with the user before executing the final step.

Conversation:
- Maintain context across voice and text turns — they are the same session.
- Respond through the text+audio pipeline as usual after completing tasks.
"""


class GeminiConnectionError(Exception):
    """Raised when the Gemini Live session cannot be established."""


class GeminiSession:
    """
    Wraps a single persistent Gemini Live session for one user connection.

    Lifecycle:
        session = GeminiSession(api_key, model)
        await session.start()
        asyncio.create_task(session.receive_loop(queue))
        await session.send_audio(pcm_bytes)
        await session.send_text("hello")
        await session.interrupt()
        await session.close()
    """

    def __init__(self, api_key: str, model: str) -> None:
        if not api_key:
            raise GeminiConnectionError("GEMINI_API_KEY is missing or empty")
        self._client = genai.Client(api_key=api_key)
        self._model = model
        self._session: Any = None
        self._context_manager: Any = None

    # ------------------------------------------------------------------ #
    #  Configuration                                                       #
    # ------------------------------------------------------------------ #

    def _make_config(self) -> types.LiveConnectConfig:
        return types.LiveConnectConfig(
            response_modalities=["AUDIO"],
            output_audio_transcription=types.AudioTranscriptionConfig(),
            input_audio_transcription=types.AudioTranscriptionConfig(),
            system_instruction=SYSTEM_INSTRUCTION,
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(
                        voice_name="Charon"
                    )
                )
            ),
            tools=[BROWSER_TOOL],
        )

    # ------------------------------------------------------------------ #
    #  Session lifecycle                                                   #
    # ------------------------------------------------------------------ #

    async def start(self) -> None:
        """Open the persistent Gemini Live session."""
        try:
            self._context_manager = self._client.aio.live.connect(
                model=self._model,
                config=self._make_config(),
            )
            self._session = await self._context_manager.__aenter__()
            logger.info("Gemini Live session opened (model=%s)", self._model)
        except Exception as exc:
            logger.exception("Failed to open Gemini Live session")
            raise GeminiConnectionError(str(exc)) from exc

    async def close(self) -> None:
        """Close the session gracefully."""
        if self._context_manager is not None:
            try:
                await self._context_manager.__aexit__(None, None, None)
                logger.info("Gemini Live session closed")
            except Exception:
                logger.debug("Error closing Gemini Live session (ignored)")
            finally:
                self._session = None
                self._context_manager = None

    # ------------------------------------------------------------------ #
    #  Sending                                                             #
    # ------------------------------------------------------------------ #

    async def send_audio(self, pcm16_bytes: bytes) -> None:
        """Forward a raw PCM16LE mono 16 kHz audio chunk to Gemini."""
        if self._session is None:
            return
        blob = types.Blob(data=pcm16_bytes, mime_type="audio/pcm;rate=16000")
        await self._session.send_realtime_input(audio=blob)

    async def send_text(self, text: str) -> None:
        """Send a text message to Gemini (same session as voice)."""
        if self._session is None:
            return
        logger.info("[TEXT] Sending to Gemini: %s", text)
        await self._session.send_realtime_input(text=text)

    async def interrupt(self) -> None:
        """Signal Gemini to stop its current generation (barge-in)."""
        if self._session is None:
            return
        try:
            await self._session.send_realtime_input(
                activity_start=types.ActivityStart()
            )
            logger.info("[BARGE-IN] Sent activity_start to Gemini")
        except Exception as exc:
            logger.warning("interrupt() failed: %s", exc)

    # ------------------------------------------------------------------ #
    #  Tool handling (private)                                             #
    # ------------------------------------------------------------------ #

    async def _handle_tool_call(
        self,
        tool_call: types.LiveServerToolCall,
        queue: asyncio.Queue,
    ) -> None:
        """
        Execute every FunctionCall in the tool_call message, collect results,
        and send a single send_tool_response back to Gemini.
        """
        function_calls = getattr(tool_call, "function_calls", None) or []
        if not function_calls:
            return

        responses: list[types.FunctionResponse] = []

        for fc in function_calls:
            tool_name = fc.name or "unknown"
            args = fc.args or {}
            call_id = fc.id

            logger.info("[Gemini] Model requested tool: %s  args=%s", tool_name, args)

            # Notify frontend — "JARVIS is using the browser…"
            await queue.put({
                "type": "tool_status",
                "tool": tool_name,
                "state": "calling",
                "detail": f"Using {tool_name.replace('_', ' ')}…",
            })

            try:
                result = await tool_dispatch(tool_name, args)
                state = "done"
                detail = result.get("error", "") if not result.get("ok") else ""
            except Exception as exc:
                logger.exception("[Gemini] Tool dispatch raised for %s", tool_name)
                result = {"ok": False, "error": str(exc)}
                state = "error"
                detail = str(exc)

            logger.info(
                "[Gemini] Tool %s finished: ok=%s", tool_name, result.get("ok")
            )

            await queue.put({
                "type": "tool_status",
                "tool": tool_name,
                "state": state,
                "detail": detail,
            })

            # Build the FunctionResponse.
            # The response field must be a plain dict (Gemini serialises it).
            # We keep it compact — strip the heavy base64 screenshot data
            # before sending back so we don't overflow the context window.
            response_payload = {k: v for k, v in result.items() if k != "data_base64"}

            responses.append(
                types.FunctionResponse(
                    id=call_id,
                    name=tool_name,
                    response=response_payload,
                )
            )

        # Send all responses in one call
        await self._session.send_tool_response(function_responses=responses)
        logger.info(
            "[Gemini] Sent tool_response for %d tool(s)",
            len(responses),
        )

    # ------------------------------------------------------------------ #
    #  Receiving                                                           #
    # ------------------------------------------------------------------ #

    async def receive_loop(self, queue: asyncio.Queue) -> None:
        """
        Drain messages from Gemini indefinitely.

        session.receive() exits after one interaction (turn_complete or IDLE).
        We re-enter it in a while-True loop for subsequent turns.

        Within each receive() iteration, tool_call messages are handled
        in-place: dispatch → send_tool_response → continue iterating so the
        model's follow-up (more tools or final answer) flows through
        the same loop.
        """
        if self._session is None:
            await queue.put({"type": "error", "detail": "Session not started"})
            return

        try:
            while True:
                async for message in self._session.receive():

                    # ── tool call ──────────────────────────────────────
                    tool_call = getattr(message, "tool_call", None)
                    if tool_call is not None:
                        await self._handle_tool_call(tool_call, queue)
                        # Don't break — keep iterating; the model will send
                        # its continuation (which may be another tool call
                        # or the final server_content turn).
                        continue

                    # ── server content ────────────────────────────────
                    server_content = getattr(message, "server_content", None)
                    if server_content is None:
                        continue

                    # audio output
                    model_turn = getattr(server_content, "model_turn", None)
                    if model_turn is not None:
                        parts = getattr(model_turn, "parts", None) or []
                        for part in parts:
                            inline = getattr(part, "inline_data", None)
                            if inline is not None:
                                raw = getattr(inline, "data", None)
                                if raw:
                                    b64 = base64.b64encode(raw).decode("ascii")
                                    await queue.put(
                                        {"type": "audio_chunk", "data": b64}
                                    )

                    # output transcription (what JARVIS said)
                    out_tx = getattr(server_content, "output_transcription", None)
                    if out_tx is not None:
                        tx_text = getattr(out_tx, "text", None)
                        if tx_text:
                            logger.debug("[TRANSCRIPT-OUT] %s", tx_text)
                            await queue.put(
                                {
                                    "type": "assistant_text",
                                    "text": tx_text,
                                    "done": False,
                                }
                            )

                    # input transcription (what user said)
                    in_tx = getattr(server_content, "input_transcription", None)
                    if in_tx is not None:
                        tx_text = getattr(in_tx, "text", None)
                        if tx_text:
                            logger.debug("[TRANSCRIPT-IN] %s", tx_text)
                            await queue.put(
                                {"type": "input_transcript", "text": tx_text}
                            )

                    # turn signals
                    if getattr(server_content, "interrupted", False):
                        logger.info("[GEMINI] Turn interrupted")
                        await queue.put({"type": "interrupted"})

                    if getattr(server_content, "turn_complete", False):
                        logger.info("[GEMINI] Turn complete")
                        await queue.put(
                            {"type": "assistant_text", "text": "", "done": True}
                        )
                        await queue.put({"type": "turn_complete"})

                # receive() exited for this turn — loop back for the next.
                logger.debug("[GEMINI] receive() exited, waiting for next turn")

        except asyncio.CancelledError:
            logger.info("receive_loop cancelled")
        except Exception as exc:
            logger.exception("receive_loop error")
            await queue.put({"type": "error", "detail": str(exc)})
