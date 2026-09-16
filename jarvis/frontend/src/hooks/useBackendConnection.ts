/**
 * Phase 5 — useBackendConnection
 *
 * Responsibilities
 * ─────────────────────────────────────────────────────────────────────────
 * 1. WebSocket lifecycle  (connect / auto-reconnect / clean-up)
 * 2. Outbound helpers     (sendText, sendAudioChunk, sendInterrupt)
 * 3. Conversation state   (unified message list, jarvisState machine)
 * 4. Audio playback       (Web Audio API — streams PCM16 chunks from Gemini)
 * 5. Barge-in             (stopPlayback() called before new user input)
 *
 * Message types received from backend
 * ─────────────────────────────────────────────────────────────────────────
 *  status            → connection state + detail
 *  assistant_text    → JARVIS text (streamed; done=true marks end of turn)
 *  audio_chunk       → base64 PCM16LE 24 kHz — queued for playback
 *  input_transcript  → transcription of what the user said (voice)
 *  turn_complete     → model finished this turn
 *  interrupted       → model was barge-in interrupted
 *  error             → backend/Gemini error detail
 *
 * Audio engine design
 * ─────────────────────────────────────────────────────────────────────────
 * Gemini returns audio as raw PCM16LE @ 24 kHz.  Each `audio_chunk` is
 * decoded, converted to Float32, and scheduled onto AudioContext as an
 * AudioBufferSourceNode that plays immediately after the previous chunk
 * ends — giving gapless streaming without buffering the full response.
 *
 * Interrupt: all scheduled-but-not-yet-started source nodes are stopped
 * and discarded; any currently-playing node is stopped immediately.
 */

import { useCallback, useEffect, useRef, useState } from "react";

// ─────────────────────────────────────────────────────────────────────────
//  Types
// ─────────────────────────────────────────────────────────────────────────

export type ConnectionState =
  | "connecting"
  | "connected"
  | "disconnected"
  | "reconnecting"
  | "error";

/**
 * The high-level JARVIS interaction state shown in the UI.
 * Separate from ConnectionState (which tracks the WebSocket).
 */
export type JarvisState =
  | "idle"
  | "listening"          // mic active, no speech detected yet
  | "user_speaking"      // voice activity detected
  | "processing"         // waiting for Gemini to start responding
  | "assistant_speaking" // audio is playing
  | "interrupted"        // barge-in occurred
  | "browser_active"     // Gemini is executing a browser tool
  | "error";

/**
 * Live status of the most-recently-called browser tool.
 * Cleared to null when Gemini's turn is complete.
 */
export interface ToolActivity {
  tool: string;
  state: "calling" | "done" | "error";
  detail: string;
}

export interface ConversationMessage {
  id: string;
  role: "user" | "assistant";
  /** "voice" | "text" — how the user sent this message */
  inputType: "voice" | "text";
  text: string;
  /** true while assistant is still streaming text for this message */
  streaming?: boolean;
  timestamp: number;
}

// ─────────────────────────────────────────────────────────────────────────
//  Constants
// ─────────────────────────────────────────────────────────────────────────

const WS_URL = "ws://localhost:8000/ws/session";
const INITIAL_BACKOFF_MS = 500;
const MAX_BACKOFF_MS = 10_000;
// Gemini Live returns PCM16LE at 24 kHz
const AUDIO_SAMPLE_RATE = 24_000;

// ─────────────────────────────────────────────────────────────────────────
//  PCM helpers
// ─────────────────────────────────────────────────────────────────────────

function base64ToArrayBuffer(b64: string): ArrayBuffer {
  const binary = atob(b64);
  const buf = new ArrayBuffer(binary.length);
  const view = new Uint8Array(buf);
  for (let i = 0; i < binary.length; i++) {
    view[i] = binary.charCodeAt(i);
  }
  return buf;
}

/** Convert raw PCM16LE bytes to a normalised Float32Array [-1, 1]. */
function pcm16ToFloat32(buf: ArrayBuffer): Float32Array<ArrayBuffer> {
  const int16 = new Int16Array(buf);
  const float32 = new Float32Array(int16.length) as Float32Array<ArrayBuffer>;
  for (let i = 0; i < int16.length; i++) {
    float32[i] = int16[i] / 32768;
  }
  return float32;
}

// ─────────────────────────────────────────────────────────────────────────
//  Hook
// ─────────────────────────────────────────────────────────────────────────

export function useBackendConnection() {
  // ── connection ──────────────────────────────────────────────────────
  const [connState, setConnState] = useState<ConnectionState>("connecting");
  const [errorDetail, setErrorDetail] = useState<string | null>(null);

  // ── interaction state ────────────────────────────────────────────────
  const [jarvisState, setJarvisState] = useState<JarvisState>("idle");

  // ── browser tool activity ─────────────────────────────────────────────
  const [toolActivity, setToolActivity] = useState<ToolActivity | null>(null);

  // ── conversation history ─────────────────────────────────────────────
  const [messages, setMessages] = useState<ConversationMessage[]>([]);

  // ── refs that must survive renders without causing re-renders ────────
  const wsRef = useRef<WebSocket | null>(null);
  const backoffRef = useRef(INITIAL_BACKOFF_MS);
  const reconnectTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const attemptedOnceRef = useRef(false);

  // Audio engine
  const audioCtxRef = useRef<AudioContext | null>(null);
  /** Absolute AudioContext time after which the next chunk should start. */
  const nextAudioStartRef = useRef<number>(0);
  /** All source nodes that are still scheduled or playing. */
  const scheduledNodesRef = useRef<AudioBufferSourceNode[]>([]);
  /** ID of the assistant message currently being streamed. */
  const currentAssistantIdRef = useRef<string | null>(null);
  /** Pending user voice transcript — accumulated until we decide to commit. */
  const pendingVoiceTranscriptRef = useRef<string>("");

  // ── audio context ────────────────────────────────────────────────────
  // Created lazily but MUST be resumed inside a user-gesture handler
  // (click / submit) before audio chunks arrive, or the browser will
  // keep it suspended and nothing will play.
  function ensureAudioContext(): AudioContext {
    if (!audioCtxRef.current || audioCtxRef.current.state === "closed") {
      audioCtxRef.current = new AudioContext({ sampleRate: AUDIO_SAMPLE_RATE });
      nextAudioStartRef.current = 0;
      console.debug("[AUDIO] AudioContext created, state:", audioCtxRef.current.state);
    }
    return audioCtxRef.current;
  }

  /**
   * Call this inside a user-gesture handler (click / submit) to ensure
   * the AudioContext is running before audio chunks arrive from the server.
   */
  function primeAudioContext() {
    const ctx = ensureAudioContext();
    if (ctx.state === "suspended") {
      ctx.resume().then(() => {
        console.debug("[AUDIO] AudioContext resumed in user gesture");
      }).catch((err) => {
        console.warn("[AUDIO] AudioContext resume failed:", err);
      });
    }
  }

  // ── stop all queued/playing audio ─────────────────────────────────────
  const stopPlayback = useCallback(() => {
    const nodes = scheduledNodesRef.current;
    for (const node of nodes) {
      try { node.stop(); } catch { /* already stopped */ }
    }
    scheduledNodesRef.current = [];
    nextAudioStartRef.current = 0;
    setJarvisState((s) =>
      s === "assistant_speaking" ? "idle" : s
    );
  }, []);

  // ── queue one PCM chunk for gapless streaming playback ───────────────
  const enqueueAudioChunk = useCallback((b64: string) => {
    try {
      const ctx = ensureAudioContext();

      // If still suspended (browser blocked autoplay), try to resume.
      // We can't await here (callback context), so we schedule the chunk
      // to play after resume completes.
      if (ctx.state === "suspended") {
        console.warn("[AUDIO] AudioContext suspended — attempting resume before chunk");
        ctx.resume().then(() => {
          console.debug("[AUDIO] AudioContext resumed during chunk, re-enqueuing");
          enqueueAudioChunk(b64);
        }).catch((err) => {
          console.error("[AUDIO] AudioContext resume failed:", err);
        });
        return;
      }

      const rawBuf = base64ToArrayBuffer(b64);
      const float32 = pcm16ToFloat32(rawBuf);

      const audioBuffer = ctx.createBuffer(1, float32.length, AUDIO_SAMPLE_RATE);
      audioBuffer.copyToChannel(float32, 0);

      const source = ctx.createBufferSource();
      source.buffer = audioBuffer;
      source.connect(ctx.destination);

      // Schedule contiguously after all pending chunks.
      const now = ctx.currentTime;
      const startAt = Math.max(now, nextAudioStartRef.current);
      source.start(startAt);
      nextAudioStartRef.current = startAt + audioBuffer.duration;

      scheduledNodesRef.current.push(source);
      console.debug(
        `[AUDIO] Chunk scheduled: ${float32.length} samples, startAt=${startAt.toFixed(3)}s, total queued=${scheduledNodesRef.current.length}`
      );

      // Remove from tracking list once finished.
      source.onended = () => {
        scheduledNodesRef.current = scheduledNodesRef.current.filter(
          (n) => n !== source
        );
        if (scheduledNodesRef.current.length === 0) {
          console.debug("[AUDIO] Playback complete");
          setJarvisState((s) =>
            s === "assistant_speaking" ? "idle" : s
          );
        }
      };

      setJarvisState("assistant_speaking");
    } catch (err) {
      console.error("[AUDIO] Failed to enqueue chunk:", err);
    }
  }, []);

  // ── unique id helper ─────────────────────────────────────────────────
  function makeId() {
    return `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
  }

  // ── append / update messages ─────────────────────────────────────────
  function addUserMessage(text: string, inputType: "voice" | "text"): string {
    const id = makeId();
    setMessages((prev) => [
      ...prev,
      { id, role: "user", inputType, text, timestamp: Date.now() },
    ]);
    return id;
  }

  function startAssistantMessage(): string {
    const id = makeId();
    currentAssistantIdRef.current = id;
    setMessages((prev) => [
      ...prev,
      {
        id,
        role: "assistant",
        inputType: "text",
        text: "",
        streaming: true,
        timestamp: Date.now(),
      },
    ]);
    setJarvisState("processing");
    return id;
  }

  function appendAssistantText(chunk: string) {
    const id = currentAssistantIdRef.current;
    if (!id) return;
    setMessages((prev) =>
      prev.map((m) =>
        m.id === id ? { ...m, text: m.text + chunk } : m
      )
    );
  }

  function finalizeAssistantMessage() {
    const id = currentAssistantIdRef.current;
    if (!id) return;
    setMessages((prev) =>
      prev.map((m) => (m.id === id ? { ...m, streaming: false } : m))
    );
    currentAssistantIdRef.current = null;
  }

  // ── WebSocket message handler ────────────────────────────────────────
  const handleMessage = useCallback(
    (event: MessageEvent) => {
      let data: Record<string, unknown>;
      try {
        data = JSON.parse(event.data as string);
      } catch {
        return;
      }

      switch (data.type) {
        case "status":
          if (data.state === "connected") {
            setConnState("connected");
            setErrorDetail(null);
            setJarvisState("idle");
          }
          break;

        case "input_transcript": {
          // Voice input transcript — create a user message from voice.
          const text = (data.text as string) || "";
          if (text.trim()) {
            addUserMessage(text, "voice");
            pendingVoiceTranscriptRef.current = "";
          }
          break;
        }

        case "assistant_text": {
          const chunk = (data.text as string) || "";
          const done = data.done as boolean;

          if (chunk) {
            // Start a new assistant message bubble if none in progress.
            if (!currentAssistantIdRef.current) {
              startAssistantMessage();
            }
            appendAssistantText(chunk);
          }

          if (done) {
            finalizeAssistantMessage();
          }
          break;
        }

        case "audio_chunk":
          enqueueAudioChunk(data.data as string);
          break;

        case "tool_status": {
          const tool   = (data.tool   as string) ?? "";
          const state  = (data.state  as ToolActivity["state"]) ?? "calling";
          const detail = (data.detail as string) ?? "";
          setToolActivity({ tool, state, detail });
          if (state === "calling") {
            // Override to browser_active so the orb reacts
            setJarvisState("browser_active");
          }
          break;
        }

        case "turn_complete":
          // Turn is done — if still in processing/browser_active, return to idle.
          setToolActivity(null);
          setJarvisState((s) =>
            s === "processing" || s === "browser_active" ? "idle" : s
          );
          break;

        case "interrupted":
          stopPlayback();
          setToolActivity(null);
          setJarvisState("interrupted");
          // Reset back to idle quickly so UI doesn't stay stuck.
          setTimeout(() => setJarvisState("idle"), 600);
          break;

        case "error":
          setErrorDetail((data.detail as string) ?? "Unknown error");
          setToolActivity(null);
          setJarvisState("error");
          break;
      }
    },
    [enqueueAudioChunk, stopPlayback]
  );

  // ── WebSocket connect / reconnect ────────────────────────────────────
  useEffect(() => {
    let cancelled = false;

    function connect() {
      setConnState(attemptedOnceRef.current ? "reconnecting" : "connecting");
      attemptedOnceRef.current = true;

      const ws = new WebSocket(WS_URL);
      wsRef.current = ws;

      ws.onopen = () => {
        if (cancelled) return;
        backoffRef.current = INITIAL_BACKOFF_MS;
      };

      ws.onmessage = (e) => {
        if (cancelled) return;
        handleMessage(e);
      };

      ws.onclose = () => {
        if (cancelled) return;
        setConnState("disconnected");
        setJarvisState("idle");
        scheduleReconnect();
      };

      ws.onerror = () => {
        if (cancelled) return;
        setConnState("error");
      };
    }

    function scheduleReconnect() {
      if (cancelled) return;
      reconnectTimerRef.current = setTimeout(() => {
        backoffRef.current = Math.min(backoffRef.current * 2, MAX_BACKOFF_MS);
        connect();
      }, backoffRef.current);
    }

    connect();

    return () => {
      cancelled = true;
      if (reconnectTimerRef.current) clearTimeout(reconnectTimerRef.current);
      wsRef.current?.close();
      stopPlayback();
    };
  }, [handleMessage, stopPlayback]);

  // ── public API ────────────────────────────────────────────────────────

  /**
   * Send a typed text message. Stops any current playback first (barge-in).
   */
  const sendText = useCallback(
    (text: string) => {
      if (wsRef.current?.readyState !== WebSocket.OPEN) return;

      // Prime the AudioContext NOW — we're inside a user gesture (form submit /
      // button click), so the browser will allow resume. Audio chunks from
      // Gemini arrive asynchronously in onmessage which is NOT a user gesture.
      primeAudioContext();

      // Barge-in: stop audio before sending new input.
      if (scheduledNodesRef.current.length > 0) {
        stopPlayback();
        wsRef.current.send(JSON.stringify({ type: "interrupt" }));
      }

      addUserMessage(text, "text");
      setJarvisState("processing");
      setErrorDetail(null);

      console.debug("[TEXT] Sending to backend:", text);
      wsRef.current.send(JSON.stringify({ type: "user_text", text }));
    },
    [stopPlayback]
  );

  /**
   * Forward raw PCM16 mic audio. Called continuously while mic is active.
   * Also signals barge-in if JARVIS is currently speaking.
   */
  const sendAudioChunk = useCallback(
    (chunk: ArrayBuffer) => {
      if (wsRef.current?.readyState !== WebSocket.OPEN) return;

      // Barge-in: if audio is playing, interrupt first (once per new speech burst).
      if (scheduledNodesRef.current.length > 0) {
        stopPlayback();
        wsRef.current.send(JSON.stringify({ type: "interrupt" }));
      }

      wsRef.current.send(chunk);
    },
    [stopPlayback]
  );

  /**
   * Explicitly stop playback and signal the backend to interrupt Gemini.
   */
  const sendInterrupt = useCallback(() => {
    stopPlayback();
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "interrupt" }));
    }
  }, [stopPlayback]);

  /** Call when mic becomes active so the UI can update state. */
  const notifyListening = useCallback((active: boolean) => {
    setJarvisState((s) => {
      if (active) return "listening";
      // Only fall back to idle if we were listening (don't overwrite processing etc.)
      if (s === "listening" || s === "user_speaking") return "idle";
      return s;
    });
  }, []);

  /** Call when voice activity is detected / ends. */
  const notifyVoiceActivity = useCallback((speaking: boolean) => {
    setJarvisState((s) => {
      if (speaking) return "user_speaking";
      if (s === "user_speaking") return "listening";
      return s;
    });
  }, []);

  return {
    connState,
    jarvisState,
    toolActivity,
    messages,
    errorDetail,
    sendText,
    sendAudioChunk,
    sendInterrupt,
    stopPlayback,
    primeAudioContext,
    notifyListening,
    notifyVoiceActivity,
  };
}
