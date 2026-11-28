import { useEffect, useRef, useState } from "react";
import { api } from "./model";
import type { Workflow } from "./model";

type SpeechResult = { results: ArrayLike<ArrayLike<{ transcript: string }>> };
type BrowserRecognition = {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onend: (() => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onresult: ((event: SpeechResult) => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
};

type SpeechWindow = Window & {
  SpeechRecognition?: new () => BrowserRecognition;
  webkitSpeechRecognition?: new () => BrowserRecognition;
};

const examples = [
  "Move PDFs with invoice in the name into Invoices",
  "Group files that start with IMG into Photos",
  "Move PDFs or CSVs with (invoice or receipt) and not draft into Billing",
  "Move PDFs with invoice into Invoices; move CSVs with budget into Reports",
];

export function Describe({ onClose, onDraft }: { onClose: () => void; onDraft: (draft: Workflow) => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const recording = useRef<BrowserRecognition | null>(null);
  const mounted = useRef(true);
  const [request, setRequest] = useState("");
  const [listening, setListening] = useState(false);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState("");
  const [voiceStatus, setVoiceStatus] = useState("");
  const browser = window as SpeechWindow;
  const Recognition = browser.SpeechRecognition ?? browser.webkitSpeechRecognition;

  useEffect(() => {
    mounted.current = true;
    dialog.current?.showModal();
    input.current?.focus();
    return () => {
      mounted.current = false;
      const session = recording.current;
      if (session) {
        session.onend = session.onerror = session.onresult = null;
        session.abort();
      }
    };
  }, []);

  function useVoice() {
    if (recording.current) {
      recording.current.stop();
      return;
    }
    if (!Recognition) return;
    setVoiceStatus("");
    setError("");
    const session = new Recognition();
    recording.current = session;
    session.lang = navigator.languages.find((language) => /^en(?:-|$)/i.test(language)) || "en-US";
    session.continuous = false;
    session.interimResults = false;
    session.onresult = (event) => {
      const transcript = Array.from(event.results).map((result) => result[0]?.transcript || "").join(" ").trim();
      if (transcript) {
        setRequest(transcript.slice(0, 500));
        setVoiceStatus("Review the transcription before building the draft.");
        input.current?.focus();
      }
    };
    session.onerror = (event) => {
      setVoiceStatus("");
      setError(event.error === "not-allowed" ? "Microphone access was declined. You can type the request instead." :
        "Voice input was unavailable. Try again or type the request.");
    };
    session.onend = () => {
      recording.current = null;
      setListening(false);
    };
    try {
      session.start();
      setListening(true);
    } catch {
      recording.current = null;
      setError("Voice input could not start. You can type the request instead.");
    }
  }

  async function buildDraft() {
    if (!request.trim() || creating || listening) return;
    setCreating(true);
    setError("");
    try {
      const draft = await api<Workflow>("describe", { request });
      if (mounted.current) onDraft(draft);
    } catch (failure) {
      if (mounted.current) setError(failure instanceof Error ? failure.message : String(failure));
    } finally {
      if (mounted.current) setCreating(false);
    }
  }

  return <dialog className="recovery-dialog describe-dialog" ref={dialog} aria-labelledby="describe-heading" onClose={onClose}>
    <form onSubmit={(event) => { event.preventDefault(); void buildDraft(); }}>
      <header>
        <h2 id="describe-heading">Describe a workflow</h2>
        <p>Describe a move, group, rename, or report. For multiple destinations, separate the move instructions with a semicolon. A quoted source path fills in the folder.</p>
      </header>
      <div className="describe-content">
        <label htmlFor="workflow-request">What do you want to do?</label>
        <textarea id="workflow-request" ref={input} value={request} maxLength={500} rows={3}
          placeholder={examples[0]} disabled={creating}
          onChange={(event) => { setRequest(event.target.value); setError(""); }} />
        <div className="describe-voice">
          <button type="button" onClick={useVoice} disabled={creating || !Recognition} aria-pressed={listening}>
            {listening ? "Stop listening" : "Use microphone"}
          </button>
          <p className="help">{Recognition ? "Your browser may send speech to its transcription service." :
            "Browser voice input is unavailable. You can type here or try Windows voice typing (Win + H)."}</p>
        </div>
        {listening && <p role="status">Listening…</p>}
        {voiceStatus && !listening && <p role="status">{voiceStatus}</p>}
        {error && <p className="run-error" role="alert">{error}</p>}
        <div className="describe-examples">
          <strong>Try an example</strong>
          {examples.map((example) => <button type="button" key={example} disabled={creating || listening}
            onClick={() => { setRequest(example); setError(""); input.current?.focus(); }}>{example}</button>)}
        </div>
      </div>
      <footer>
        <button type="button" onClick={() => dialog.current?.close()}>Cancel</button>
        <button type="submit" className="primary" disabled={creating || listening || !request.trim()}>
          {creating ? "Building…" : "Build draft"}
        </button>
      </footer>
    </form>
  </dialog>;
}
