/**
 * Phase 5 — useMicrophone
 *
 * Captures microphone audio and converts it to raw PCM16LE @ 16 kHz mono,
 * then calls onAudioChunk for every buffer so the caller can stream it to
 * the backend.
 *
 * New in Phase 5
 * ──────────────
 * • onListeningChange(active)   — called when mic starts/stops
 * • onVoiceActivity(speaking)   — simple energy-based VAD so the UI can
 *   show "User speaking" vs "Listening" without waiting for Gemini
 *
 * The VAD is intentionally lightweight: it just compares the RMS of each
 * PCM chunk against a threshold.  Gemini's server-side VAD is the real
 * turn detector; this only drives UI state.
 *
 * Architecture note
 * ─────────────────
 * Still uses ScriptProcessorNode (deprecated but zero-configuration).
 * Can be upgraded to AudioWorklet later without changing any callers.
 */

import { useCallback, useRef, useState } from "react";

export type MicState =
  | "idle"
  | "requesting-permission"
  | "listening"
  | "error";

// ─── audio constants ────────────────────────────────────────────────────
const TARGET_SAMPLE_RATE = 16_000;
// 4 096 samples @ 16 kHz ≈ 256 ms per chunk — good balance of latency vs
// socket overhead.
const BUFFER_SIZE = 4_096;

// ─── VAD constants ──────────────────────────────────────────────────────
// RMS energy threshold above which we declare "user is speaking".
const VAD_THRESHOLD = 0.01;
// Require N consecutive speaking/silent chunks before toggling the state,
// to avoid flicker on brief sounds / brief pauses.
const VAD_SPEECH_HOLD = 3;   // chunks before → speaking
const VAD_SILENCE_HOLD = 8;  // chunks before → silent

// ─── PCM helper ─────────────────────────────────────────────────────────

function floatTo16BitPCM(input: Float32Array): ArrayBuffer {
  const output = new ArrayBuffer(input.length * 2);
  const view = new DataView(output);
  for (let i = 0; i < input.length; i++) {
    const s = Math.max(-1, Math.min(1, input[i]));
    view.setInt16(i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }
  return output;
}

function rms(samples: Float32Array): number {
  let sum = 0;
  for (let i = 0; i < samples.length; i++) sum += samples[i] * samples[i];
  return Math.sqrt(sum / samples.length);
}

// ─── hook ────────────────────────────────────────────────────────────────

interface UseMicrophoneOptions {
  onAudioChunk: (chunk: ArrayBuffer) => void;
  onListeningChange?: (active: boolean) => void;
  onVoiceActivity?: (speaking: boolean) => void;
}

export function useMicrophone({
  onAudioChunk,
  onListeningChange,
  onVoiceActivity,
}: UseMicrophoneOptions) {
  const [state, setState] = useState<MicState>("idle");
  const [error, setError] = useState<string | null>(null);

  const streamRef    = useRef<MediaStream | null>(null);
  const audioCtxRef  = useRef<AudioContext | null>(null);
  const processorRef = useRef<ScriptProcessorNode | null>(null);
  const sourceRef    = useRef<MediaStreamAudioSourceNode | null>(null);

  // VAD state kept in refs (no re-render needed)
  const isSpeakingRef         = useRef(false);
  const speechConsecutiveRef  = useRef(0);
  const silenceConsecutiveRef = useRef(0);

  const start = useCallback(async () => {
    setError(null);
    setState("requesting-permission");

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
          sampleRate: TARGET_SAMPLE_RATE,
        },
      });
      streamRef.current = stream;

      const audioContext = new AudioContext({ sampleRate: TARGET_SAMPLE_RATE });
      audioCtxRef.current = audioContext;

      const source = audioContext.createMediaStreamSource(stream);
      sourceRef.current = source;

      const processor = audioContext.createScriptProcessor(BUFFER_SIZE, 1, 1);
      processorRef.current = processor;

      // Reset VAD state on each new session.
      isSpeakingRef.current = false;
      speechConsecutiveRef.current = 0;
      silenceConsecutiveRef.current = 0;

      processor.onaudioprocess = (event) => {
        const input = event.inputBuffer.getChannelData(0);

        // ── VAD ────────────────────────────────────────────────────
        const energy = rms(input);
        if (energy > VAD_THRESHOLD) {
          speechConsecutiveRef.current += 1;
          silenceConsecutiveRef.current = 0;
          if (
            !isSpeakingRef.current &&
            speechConsecutiveRef.current >= VAD_SPEECH_HOLD
          ) {
            isSpeakingRef.current = true;
            onVoiceActivity?.(true);
          }
        } else {
          silenceConsecutiveRef.current += 1;
          speechConsecutiveRef.current = 0;
          if (
            isSpeakingRef.current &&
            silenceConsecutiveRef.current >= VAD_SILENCE_HOLD
          ) {
            isSpeakingRef.current = false;
            onVoiceActivity?.(false);
          }
        }

        // ── PCM encode & forward ──────────────────────────────────
        const pcm16 = floatTo16BitPCM(input);
        onAudioChunk(pcm16);
      };

      source.connect(processor);
      processor.connect(audioContext.destination);

      setState("listening");
      onListeningChange?.(true);
    } catch (err) {
      console.error("[MIC] Error:", err);
      const message =
        err instanceof DOMException && err.name === "NotAllowedError"
          ? "Microphone permission denied."
          : "Microphone unavailable.";
      setError(message);
      setState("error");
      onListeningChange?.(false);
    }
  }, [onAudioChunk, onListeningChange, onVoiceActivity]);

  const stop = useCallback(() => {
    processorRef.current?.disconnect();
    sourceRef.current?.disconnect();
    audioCtxRef.current?.close();
    streamRef.current?.getTracks().forEach((t) => t.stop());

    processorRef.current = null;
    sourceRef.current    = null;
    audioCtxRef.current  = null;
    streamRef.current    = null;

    // Reset VAD
    if (isSpeakingRef.current) {
      isSpeakingRef.current = false;
      onVoiceActivity?.(false);
    }
    isSpeakingRef.current = false;
    speechConsecutiveRef.current = 0;
    silenceConsecutiveRef.current = 0;

    setState("idle");
    onListeningChange?.(false);
  }, [onListeningChange, onVoiceActivity]);

  return { state, error, start, stop };
}
