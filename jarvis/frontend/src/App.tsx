/**
 * Phase 5 — JARVIS App
 *
 * Layout
 * ──────
 *   ┌─────────────────────────────────────┐
 *   │  JARVIS header + connection dot     │
 *   │  ─────────────────────────────────  │
 *   │  Conversation scroll area           │
 *   │    user / assistant message bubbles │
 *   │  ─────────────────────────────────  │
 *   │  Orb   (reacts to jarvisState)      │
 *   │  Status label                       │
 *   │  ─────────────────────────────────  │
 *   │  [ 🎙 ]  [ text input ]  [ ➤ ]    │
 *   └─────────────────────────────────────┘
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { useBackendConnection } from "./hooks/useBackendConnection";
import type { JarvisState, ConversationMessage, ToolActivity } from "./hooks/useBackendConnection";
import { useMicrophone } from "./hooks/useMicrophone";

// ─── state → UI config ───────────────────────────────────────────────────

const STATE_LABEL: Record<JarvisState, string> = {
  idle:               "Ready",
  listening:          "Listening...",
  user_speaking:      "I'm listening...",
  processing:         "Thinking...",
  assistant_speaking: "Speaking...",
  browser_active:     "Using browser...",
  interrupted:        "...",
  error:              "Error",
};

/** Orb pulse / glow class per state */
function orbClass(state: JarvisState): string {
  switch (state) {
    case "listening":
      return "ring-2 ring-blue-400/60 shadow-[0_0_32px_rgba(96,165,250,0.4)] scale-105";
    case "user_speaking":
      return "ring-4 ring-blue-300/80 shadow-[0_0_48px_rgba(147,197,253,0.6)] scale-110";
    case "processing":
      return "ring-2 ring-yellow-400/60 shadow-[0_0_32px_rgba(250,204,21,0.35)] animate-pulse";
    case "assistant_speaking":
      return "ring-4 ring-cyan-400/70 shadow-[0_0_56px_rgba(34,211,238,0.5)] scale-105";
    case "browser_active":
      return "ring-4 ring-emerald-400/70 shadow-[0_0_48px_rgba(52,211,153,0.5)] scale-105";
      return "ring-2 ring-orange-400/60 shadow-[0_0_32px_rgba(251,146,60,0.4)]";
    case "interrupted":
      return "ring-2 ring-orange-400/60 shadow-[0_0_32px_rgba(251,146,60,0.4)]";
    case "error":
      return "ring-2 ring-red-500/60 shadow-[0_0_24px_rgba(239,68,68,0.4)]";
    default:
      return "ring-1 ring-gray-600/40 shadow-[0_0_16px_rgba(99,102,241,0.2)]";
  }
}

function orbInnerClass(state: JarvisState): string {
  switch (state) {
    case "assistant_speaking":
      return "bg-gradient-to-br from-cyan-700 via-blue-800 to-indigo-900";
    case "browser_active":
      return "bg-gradient-to-br from-emerald-800 via-teal-900 to-black";
    case "user_speaking":
      return "bg-gradient-to-br from-blue-600 via-blue-800 to-indigo-900";
    case "processing":
      return "bg-gradient-to-br from-yellow-800 via-indigo-900 to-black";
    case "error":
      return "bg-gradient-to-br from-red-900 via-gray-900 to-black";
    default:
      return "bg-gradient-to-br from-gray-800 via-indigo-950 to-black";
  }
}

// ─── connection badge ─────────────────────────────────────────────────────

import type { ConnectionState } from "./hooks/useBackendConnection";

const CONN_DOT: Record<ConnectionState, string> = {
  connected:    "bg-green-400",
  connecting:   "bg-yellow-400 animate-pulse",
  reconnecting: "bg-yellow-400 animate-pulse",
  disconnected: "bg-gray-500",
  error:        "bg-red-500",
};

// ─── message bubble ───────────────────────────────────────────────────────

function MessageBubble({ msg }: { msg: ConversationMessage }) {
  const isUser = msg.role === "user";

  return (
    <div className={`flex gap-2 ${isUser ? "justify-end" : "justify-start"}`}>
      {!isUser && (
        <div className="flex-shrink-0 w-7 h-7 rounded-full bg-indigo-900 border border-indigo-600 flex items-center justify-center text-xs font-bold text-indigo-300 mt-0.5">
          J
        </div>
      )}

      <div
        className={`max-w-[75%] rounded-2xl px-4 py-2.5 text-sm leading-relaxed ${
          isUser
            ? "bg-indigo-600/30 border border-indigo-500/40 text-indigo-100 rounded-tr-sm"
            : "bg-gray-800/80 border border-gray-700/50 text-gray-100 rounded-tl-sm"
        }`}
      >
        {/* role label */}
        <p className={`text-[10px] font-semibold mb-1 ${isUser ? "text-indigo-400" : "text-cyan-400"}`}>
          {isUser
            ? msg.inputType === "voice" ? "🎙 You" : "⌨ You"
            : "🤖 JARVIS"}
        </p>

        {/* message text */}
        <p className="whitespace-pre-wrap break-words">
          {msg.text || (msg.streaming ? "" : "…")}
          {msg.streaming && (
            <span className="inline-block w-1.5 h-3.5 ml-0.5 bg-cyan-400 rounded-sm align-middle animate-pulse" />
          )}
        </p>
      </div>

      {isUser && (
        <div className="flex-shrink-0 w-7 h-7 rounded-full bg-indigo-700 border border-indigo-500 flex items-center justify-center text-xs font-bold text-indigo-200 mt-0.5">
          U
        </div>
      )}
    </div>
  );
}

// ─── main component ───────────────────────────────────────────────────────

export default function App() {
  const {
    connState,
    jarvisState,
    toolActivity,
    messages,
    errorDetail,
    sendText,
    sendAudioChunk,
    sendInterrupt,
    notifyListening,
    notifyVoiceActivity,
  } = useBackendConnection();

  const [input, setInput] = useState("");
  const scrollRef = useRef<HTMLDivElement>(null);
  const inputRef  = useRef<HTMLInputElement>(null);

  // Auto-scroll conversation to bottom on new messages.
  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages]);

  // ── microphone ─────────────────────────────────────────────────────
  const mic = useMicrophone({
    onAudioChunk: useCallback(
      (chunk: ArrayBuffer) => sendAudioChunk(chunk),
      [sendAudioChunk]
    ),
    onListeningChange: useCallback(
      (active: boolean) => notifyListening(active),
      [notifyListening]
    ),
    onVoiceActivity: useCallback(
      (speaking: boolean) => notifyVoiceActivity(speaking),
      [notifyVoiceActivity]
    ),
  });

  function toggleMic() {
    if (mic.state === "listening") {
      mic.stop();
    } else {
      mic.start();
    }
  }

  // ── text submit ────────────────────────────────────────────────────
  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    const text = input.trim();
    if (!text || connState !== "connected") return;
    sendText(text);
    setInput("");
    inputRef.current?.focus();
  }

  function handleKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSubmit(e as unknown as React.FormEvent);
    }
  }

  // ── derived display values ─────────────────────────────────────────
  const isConnected   = connState === "connected";
  const micActive     = mic.state === "listening";
  const isSpeaking    = jarvisState === "assistant_speaking";
  const isProcessing  = jarvisState === "processing";
  const isBrowserActive = jarvisState === "browser_active";
  const inputDisabled = !isConnected;
  const sendDisabled  = inputDisabled || !input.trim();

  const statusLabel = mic.state === "error"
    ? (mic.error ?? "Microphone error")
    : STATE_LABEL[jarvisState];

  return (
    <div className="min-h-screen bg-black text-white flex flex-col items-center px-4 py-6">
      <div className="w-full max-w-xl flex flex-col gap-0 h-[calc(100vh-3rem)]">

        {/* ── Header ── */}
        <div className="flex items-center justify-between pb-3 border-b border-gray-800">
          <h1 className="text-xl font-light tracking-[0.3em] text-gray-100">
            JARVIS
          </h1>
          <div className="flex items-center gap-2 text-xs text-gray-500">
            <span className={`inline-block w-2 h-2 rounded-full ${CONN_DOT[connState]}`} />
            <span className="capitalize">{connState}</span>
          </div>
        </div>

        {/* ── Conversation scroll area ── */}
        <div
          ref={scrollRef}
          className="flex-1 overflow-y-auto py-4 flex flex-col gap-3 min-h-0 scrollbar-thin scrollbar-thumb-gray-700"
        >
          {messages.length === 0 && (
            <div className="flex-1 flex items-center justify-center text-gray-600 text-sm select-none">
              {isConnected ? "Speak or type to begin." : "Connecting to JARVIS..."}
            </div>
          )}
          {messages.map((msg) => (
            <MessageBubble key={msg.id} msg={msg} />
          ))}
        </div>

        {/* ── Orb + status ── */}
        <div className="flex flex-col items-center gap-3 py-5 border-t border-b border-gray-800/60">
          {/* Orb */}
          <div
            className={`relative w-20 h-20 rounded-full transition-all duration-500 ${orbClass(jarvisState)}`}
          >
            <div
              className={`absolute inset-0 rounded-full transition-all duration-500 ${orbInnerClass(jarvisState)}`}
            />
            {/* Rings for speaking animation */}
            {isSpeaking && (
              <>
                <span className="absolute inset-0 rounded-full border border-cyan-400/30 animate-ping" />
                <span className="absolute inset-[-8px] rounded-full border border-cyan-400/15 animate-ping [animation-delay:150ms]" />
              </>
            )}
            {isProcessing && (
              <span className="absolute inset-0 rounded-full border border-yellow-400/30 animate-ping" />
            )}
            {isBrowserActive && (
              <>
                <span className="absolute inset-0 rounded-full border border-emerald-400/40 animate-ping" />
                <span className="absolute inset-[-8px] rounded-full border border-emerald-400/20 animate-ping [animation-delay:200ms]" />
              </>
            )}
          </div>

          {/* Status */}
          <p className={`text-xs tracking-widest font-light transition-colors duration-300 ${
            jarvisState === "error"              ? "text-red-400"
            : jarvisState === "assistant_speaking" ? "text-cyan-400"
            : jarvisState === "user_speaking"    ? "text-blue-400"
            : jarvisState === "processing"       ? "text-yellow-400"
            : jarvisState === "browser_active"   ? "text-emerald-400"
            : "text-gray-500"
          }`}>
            {statusLabel.toUpperCase()}
          </p>

          {/* ── Tool activity banner ── */}
          {toolActivity && (
            <div className={`
              flex items-center gap-2 px-3 py-1.5 rounded-full text-xs
              border transition-all duration-300
              ${toolActivity.state === "error"
                ? "bg-red-900/30 border-red-700/50 text-red-300"
                : toolActivity.state === "done"
                ? "bg-emerald-900/20 border-emerald-700/30 text-emerald-400"
                : "bg-emerald-900/30 border-emerald-600/40 text-emerald-300"
              }
            `}>
              <span className={`w-1.5 h-1.5 rounded-full flex-shrink-0 ${
                toolActivity.state === "error"  ? "bg-red-400"
                : toolActivity.state === "done" ? "bg-emerald-400"
                : "bg-emerald-400 animate-pulse"
              }`} />
              <span className="font-mono">
                {toolActivity.state === "calling"
                  ? toolActivity.tool.replace("browser_", "").replace(/_/g, " ")
                  : toolActivity.state === "done"
                  ? "done"
                  : `error: ${toolActivity.detail.slice(0, 60)}`}
              </span>
            </div>
          )}
        </div>

        {/* ── Error banner ── */}
        {errorDetail && (
          <div className="bg-red-900/30 border border-red-700/50 rounded-lg px-4 py-2 text-xs text-red-300 mt-2">
            {errorDetail}
          </div>
        )}

        {/* ── Input bar ── */}
        <div className="pt-3 pb-1 flex items-center gap-2">
          {/* Mic button */}
          <button
            onClick={toggleMic}
            disabled={!isConnected || mic.state === "requesting-permission"}
            title={micActive ? "Stop listening" : "Start listening"}
            className={`
              flex-shrink-0 w-11 h-11 rounded-full border transition-all duration-200
              flex items-center justify-center text-lg
              disabled:opacity-40 disabled:cursor-not-allowed
              ${micActive
                ? "bg-blue-600/20 border-blue-500 text-blue-400 shadow-[0_0_16px_rgba(59,130,246,0.4)]"
                : "bg-gray-900 border-gray-700 text-gray-400 hover:border-gray-500 hover:text-gray-300"
              }
            `}
          >
            {mic.state === "requesting-permission" ? (
              <span className="w-4 h-4 border-2 border-gray-400 border-t-transparent rounded-full animate-spin" />
            ) : (
              "🎙"
            )}
          </button>

          {/* Text input */}
          <form onSubmit={handleSubmit} className="flex-1 flex gap-2">
            <input
              ref={inputRef}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={handleKeyDown}
              disabled={inputDisabled}
              placeholder={
                !isConnected     ? "Connecting..."
                : micActive      ? "Listening... (or type here)"
                : isSpeaking     ? "JARVIS is speaking..."
                : "Type a message..."
              }
              className="
                flex-1 bg-gray-900 border border-gray-700 rounded-full
                px-4 py-2.5 text-sm placeholder-gray-600
                focus:outline-none focus:border-indigo-500/70
                disabled:opacity-40 disabled:cursor-not-allowed
                transition-colors duration-200
              "
            />
            {/* Stop button — only while JARVIS is speaking */}
            {isSpeaking && (
              <button
                type="button"
                onClick={sendInterrupt}
                title="Stop JARVIS"
                className="
                  flex-shrink-0 w-10 h-10 rounded-full border border-orange-500/60
                  bg-orange-500/10 text-orange-400 hover:bg-orange-500/20
                  flex items-center justify-center text-base transition-colors duration-150
                "
              >
                ⏹
              </button>
            )}
            {/* Send button */}
            <button
              type="submit"
              disabled={sendDisabled}
              title="Send"
              className="
                flex-shrink-0 w-10 h-10 rounded-full border border-indigo-600/60
                bg-indigo-600/20 text-indigo-300 hover:bg-indigo-600/40
                flex items-center justify-center text-base transition-colors duration-150
                disabled:opacity-30 disabled:cursor-not-allowed
              "
            >
              ➤
            </button>
          </form>
        </div>

        <p className="text-center text-[10px] text-gray-700 mt-1 pb-1 select-none">
          Voice and text share the same conversation context
        </p>
      </div>
    </div>
  );
}
