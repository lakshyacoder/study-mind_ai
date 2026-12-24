import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";

const API = import.meta.env.VITE_API_URL || (import.meta.env.DEV ? "http://127.0.0.1:8000" : window.location.origin);
async function api(path, options = {}) {
  const response = await fetch(`${API}${path}`, options);
  if (!response.ok) throw new Error(`${response.status}: ${await response.text()}`);
  return response.json();
}
const jsonPost = (data) => ({ method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });
function provenance(text, sources) {
  if (sources == null) return "unavailable";
  if (/service is busy/i.test(text)) return "incomplete";
  const entry = /^\s*(.+?),\s*p\.\s*(\d+)(?:,\s*doc\s+(\d+))?\s*$/i;
  const citations = [...text.matchAll(/\[([^\[\]]+)\]/g)].flatMap(match => {
    const pieces = match[1].split(";"), grouped = pieces.map(piece => piece.match(entry));
    return grouped.every(Boolean) ? grouped : [match[1].match(entry)].filter(Boolean);
  });
  if (!citations.length) return /not found in your documents|couldn['’]t find/i.test(text) ? "not applicable" : "no citations recognized";
  return citations.every(c => {
    const matches = sources.filter(s => s.filename === c[1].trim() && s.page === Number(c[2]) && (!c[3] || s.document_id === Number(c[3])));
    return new Set(matches.map(s => s.document_id)).size === 1;
  }) ? "all parsed citations match retrieved sources" : "some citations need review";
}

const cite = (text) => text.split(/(\[[^\[\]]*p\.\s*\d+[^\[\]]*\])/g).map((part, i) =>
  i % 2 ? <mark key={i}>{part.slice(1, -1).replace(/\.pdf/gi, "").replace(/,\s*doc\s+\d+/gi, "")}</mark> : part);

function App() {
  const [docs, setDocs] = useState([]), [selected, setSelected] = useState([]), [language, setLanguage] = useState("English");
  const [tab, setTab] = useState("Chat"), [error, setError] = useState(""), [busy, setBusy] = useState(false);
  const [question, setQuestion] = useState(""), [messages, setMessages] = useState([]), [files, setFiles] = useState([]);
  const [mode, setMode] = useState("flashcards"), [topic, setTopic] = useState(""), [material, setMaterial] = useState(null);
  const [answers, setAnswers] = useState({}), [result, setResult] = useState(null), [progress, setProgress] = useState([]);
  const [stats, setStats] = useState(null), [report, setReport] = useState(null);
  const [reviews, setReviews] = useState({});
  const [prices, setPrices] = useState({});
  const [configuration, setConfiguration] = useState(null);
  const selection = selected.length ? selected : null;
  async function refreshDocs() { try { setDocs(await api("/documents")); } catch (e) { setError(e.message); } }
  async function refreshProgress() { if (configuration?.demo) return; try { setProgress(await api("/study/progress")); } catch (e) { setError(e.message); } }
  useEffect(() => { refreshDocs(); api("/configuration").then(setConfiguration).catch(e => setError(`Could not load app configuration: ${e.message}`)); }, []);
  useEffect(() => { if (tab === "Study") refreshProgress(); if (tab === "Evaluation") { api("/stats").then(s => setStats(s.demo ? null : s)).catch(e => setError(e.message)); api("/evaluation/answers").then(setReport).catch(() => setReport(null)); } }, [tab]);
  async function upload() {
    if (!files.length || !configuration || configuration.demo) return;
    setBusy(true); setError("");
    try { const body = new FormData(); files.forEach(file => body.append("files", file)); await api("/documents", { method: "POST", body }); setFiles([]); await refreshDocs(); }
    catch (e) { setError(e.message); } finally { setBusy(false); }
  }
  async function ask(event) {
    event.preventDefault(); if (!question.trim() || busy) return;
    const text = question.trim(); setQuestion(""); setMessages(old => [...old, { role: "user", text }, { role: "assistant", text: "", sources: null }]); setBusy(true); setError("");
    try {
      const response = await fetch(`${API}/ask`, jsonPost({ question: text, document_ids: selection, include_sources: true, language }));
      if (!response.ok) throw new Error(`${response.status}: ${await response.text()}`);
      const reader = response.body.getReader(), decoder = new TextDecoder(); let buffer = "";
      while (true) {
        const { value, done } = await reader.read(); buffer += decoder.decode(value || new Uint8Array(), { stream: !done });
        const frames = buffer.split(/\r?\n\r?\n/); buffer = frames.pop();
        for (const frame of frames) for (const line of frame.split(/\r?\n/)) if (line.startsWith("data: ")) {
          const event = JSON.parse(line.slice(6)); setMessages(old => { const next = [...old], last = { ...next[next.length - 1] }; last.text += event.text || ""; if (event.sources) last.sources = event.sources; next[next.length - 1] = last; return next; });
        }
        if (done) break;
      }
    } catch (e) { setError(e.message); } finally { setBusy(false); }
  }
  async function generate() {
    if (!topic.trim()) { setError("Enter a topic first."); return; }
    setBusy(true); setError("");
    try { const data = await api("/study/generate", jsonPost({ mode, topic: topic.trim(), document_ids: selection, language })); setMaterial({ ...data, submission_id: crypto.randomUUID() }); setAnswers({}); setResult(null); }
    catch (e) { setError(e.message); } finally { setBusy(false); }
  }
  async function submit() {
    if (material.items.some((_, i) => answers[i] === undefined)) { setError("Answer every question before submitting."); return; }
    setBusy(true); setError("");
    try { const r = await api("/study/attempts", jsonPost({ quiz_id: material.quiz_id, responses: material.items.map((_, i) => answers[i]) })); setResult(r); if (configuration?.demo) { setProgress(old => { const previous = old.find(x => x.topic === r.topic); const correct = (previous?.correct || 0) + r.correct, total = (previous?.total || 0) + r.total, accuracy = correct / total, weak = accuracy < .7; return [...old.filter(x => x.topic !== r.topic), { topic: r.topic, correct, total, accuracy, weak, review_due: new Date(Date.now() + (weak ? 1 : 7) * 86400000).toISOString() }]; }); } else await refreshProgress(); }
    catch (e) { setError(e.message); } finally { setBusy(false); }
  }
  return <div className="layout"><aside><h1 className="brand">StudyMind</h1><p className="muted">Ask your PDFs. Check the page.</p>
    <h2 className="side">Documents</h2>{!configuration?.demo && <><label className="file">{files.length ? `${files.length} file${files.length > 1 ? "s" : ""} chosen` : "Choose PDFs"}<input type="file" accept="application/pdf" multiple disabled={!configuration || configuration.demo} onChange={e => setFiles([...e.target.files])} /></label><button onClick={upload} disabled={!configuration || configuration.demo || busy || !files.length}>Upload PDFs</button><button className="secondary" onClick={refreshDocs}>Refresh status</button></>}
    <div className="documents">{docs.map(doc => <label key={doc.id}><input type="checkbox" checked={selected.includes(doc.id)} disabled={doc.status !== "done"} onChange={e => setSelected(old => e.target.checked ? [...old, doc.id] : old.filter(id => id !== doc.id))} /><span title={doc.filename}><b>{doc.filename.replace(/\.pdf$/i, "").replace(/_/g, " ")}</b><small>{doc.status === "done" ? "Ready" : doc.status}, document {doc.id}</small></span></label>)}</div><p className="muted small">No selection searches all documents.</p>
    <label className="label" htmlFor="language">Answer language</label><select id="language" value={language} onChange={e => setLanguage(e.target.value)}><option>English</option><option>Hindi</option></select>
  </aside><main>
      <nav>{["Chat", "Study", "Evaluation"].map(name => <button key={name} className={tab === name ? "active" : ""} onClick={() => { setTab(name); setError(""); }}>{name}</button>)}</nav>{configuration?.demo && <div className="notice">Public sample demo: uploads are disabled. Questions and topics are sent to Gemini; please don’t enter private information. The shared demo has a daily request limit. Quiz content is held temporarily for 30 minutes; progress stays in this browser session.</div>}{error && <div className="error" role="alert">{error}</div>}
    {tab === "Chat" && <section className="panel chat"><div className="messages">{messages.length === 0 && <div className="empty"><h2>What do you need to find?</h2><p>Every answer points to the <mark>page it came from</mark>.</p>{(configuration?.demo ? ["When does Dijkstra’s algorithm apply?", "Which algorithms find minimum spanning trees?", "How many marks is the Kruskal and Prim question?"] : ["Summarise the main ideas", "What is the evaluation scheme?"]).map(q => <button type="button" className="suggestion" key={q} onClick={() => setQuestion(q)}>{q}</button>)}</div>}{messages.map((m, i) => <div className={`message ${m.role}`} key={i}><b>{m.role === "user" ? "You" : "StudyMind"}</b><p>{m.text ? cite(m.text) : busy ? "Reading your pages…" : ""}</p>{m.role === "assistant" && m.text && !busy && <p className="muted small">Source check: {provenance(m.text, m.sources)}</p>}{m.sources?.length > 0 && <details><summary>Retrieved excerpts ({m.sources.length})</summary>{m.sources.map(s => <div className="source" key={s.chunk_id}><strong>{s.filename}, p. {s.page}, doc {s.document_id}</strong><p>{s.content}</p></div>)}<small>Review each claim against its excerpt; a citation alone does not establish support.</small></details>}</div>)}</div><form className="ask" onSubmit={ask}><input value={question} onChange={e => setQuestion(e.target.value)} placeholder="Ask a question about your PDFs…" /><button disabled={busy}>Ask</button></form></section>}
    {tab === "Study" && <section className="panel"><div className="section-head"><div><h2>Practise</h2><p className="muted">Generate practice from the documents you select.</p></div></div><div className="controls"><select value={mode} onChange={e => setMode(e.target.value)}><option value="flashcards">Flashcards</option><option value="mock_exam">Mock exam</option><option value="paper_analysis">Past-paper analysis</option></select><input value={topic} onChange={e => setTopic(e.target.value)} placeholder="Topic or paper to study" /><button disabled={busy} onClick={generate}>Generate</button></div>{mode === "paper_analysis" && <p className="muted small">Select a past-paper PDF in the sidebar. Analysis covers retrieved excerpts, not necessarily the entire paper.</p>}
      {material && <div className="study-items"><p className="muted small">{material.topic}, {material.model}. Check generated material and citations for accuracy.</p>{material.items.map((item, i) => { const reviewed = result?.items[i] || item; return <article className="study-card" key={i}><h3>{i + 1}. {item.question}</h3>{material.mode === "mock_exam" ? <>{item.options.map(option => <label className="choice" key={option}><input type="radio" name={`q-${material.submission_id}-${i}`} checked={answers[i] === option} disabled={!!result} onChange={() => setAnswers(old => ({ ...old, [i]: option }))} /> {option}</label>)}{result && <p><strong>Answer:</strong> {reviewed.answer}, {reviewed.explanation}</p>}</> : <details><summary>Reveal answer</summary><p>{item.answer}</p><p>{item.explanation}</p></details>}{(material.mode !== "mock_exam" || result) && <p className="muted small">{reviewed.citations.join(" ")}, Provenance: {reviewed.citation_provenance.status}</p>}</article>; })}{material.mode === "mock_exam" && !result && <button disabled={busy} onClick={submit}>Submit exam</button>}{result && <div className="score">Score: {result.correct} / {result.total}</div>}<details><summary>Retrieved source excerpts</summary>{material.sources.map(s => <div className="source" key={s.chunk_id}><strong>{s.filename}, p. {s.page}, doc {s.document_id}</strong><p>{s.content}</p></div>)}</details></div>}
      <h2>Progress & revision</h2><p className="muted small">Below 70% is marked weak; suggested review is one day after a weak attempt or seven days otherwise.</p>{progress.length ? <div className="progress">{progress.map(item => <div key={item.topic}><strong>{item.topic}</strong><span>{Math.round(item.accuracy * 100)}%, {item.weak ? "Needs practice" : "On track"}</span><small>Review after {new Date(item.review_due).toLocaleDateString()}</small></div>)}</div> : <p className="muted">Complete a mock exam to see your progress.</p>}</section>}
    {tab === "Evaluation" && <section className="panel"><h2>Evaluation overview</h2><p className="muted">Checks help identify issues; they cannot prove a claim is supported.</p>{stats && <><div className="metrics"><div><b>{stats.requests}</b><span>Questions</span></div><div><b>{stats.errors}</b><span>Failed attempts</span></div><div><b>{stats.median_first_ms == null ? "—" : `${(stats.median_first_ms / 1000).toFixed(1)}s`}</b><span>Median first text</span></div></div><h3>Generation usage & estimated cost</h3><p className="muted small">Enter your USD rates per million tokens. Estimates exclude embeddings, missing usage, pricing tiers and other charges.</p>{(stats.models || []).map(m => <details key={m.model}><summary>{m.model}, {m.attempts} attempts</summary><p>{m.input_tokens} input, {m.output_tokens} output tokens, {m.missing_usage} attempts missing usage</p><div className="controls"><input type="number" min="0" placeholder="Input USD / million" value={prices[m.model]?.input ?? ""} onChange={e => setPrices(old => ({ ...old, [m.model]: { ...old[m.model], input: e.target.value } }))} /><input type="number" min="0" placeholder="Output USD / million" value={prices[m.model]?.output ?? ""} onChange={e => setPrices(old => ({ ...old, [m.model]: { ...old[m.model], output: e.target.value } }))} /></div>{prices[m.model]?.input !== undefined && prices[m.model]?.input !== "" && prices[m.model]?.output !== undefined && prices[m.model]?.output !== "" && Number(prices[m.model].input) >= 0 && Number(prices[m.model].output) >= 0 && <p>Estimated generation cost: ${((m.input_tokens * Number(prices[m.model].input) + m.output_tokens * Number(prices[m.model].output)) / 1000000).toFixed(6)}</p>}</details>)}</>}{report ? <><h3>Answer checks</h3><p>{report.summary.term_matches} / {report.summary.term_checks} expected-term matches, {report.summary.provenance_retrieved ?? "—"} provenance matches, {report.summary.provenance_review ?? "—"} need review</p><p className="muted small">Review claims against the excerpts. Reviews are kept in this browser session until downloaded.</p>{report.cases.map((c, i) => <details key={`${report.created_at}-${i}`}><summary>{c.question}</summary><p>{c.answer}</p><p>Provenance: {c.citation_provenance?.status || "unavailable"}</p>{(c.sources || []).map(s => <div className="source" key={s.chunk_id}><strong>{s.filename}, p. {s.page}, doc {s.document_id}</strong><p>{s.content}</p></div>)}<label className="label">Claim to review</label><input value={reviews[`${report.created_at}-${i}`]?.claim || ""} onChange={e => setReviews(old => ({ ...old, [`${report.created_at}-${i}`]: { ...old[`${report.created_at}-${i}`], question: c.question, claim: e.target.value, sources: c.sources || [] } }))} placeholder="Enter a claim from the answer" /><select value={reviews[`${report.created_at}-${i}`]?.assessment || "Not reviewed"} onChange={e => setReviews(old => ({ ...old, [`${report.created_at}-${i}`]: { ...old[`${report.created_at}-${i}`], question: c.question, sources: c.sources || [], assessment: e.target.value } }))}><option>Not reviewed</option><option>Supported</option><option>Unsupported</option><option>Needs review</option></select></details>)}<button className="secondary" onClick={() => { const data = Object.entries(reviews).filter(([key, value]) => key.startsWith(`${report.created_at}-`) && value.claim?.trim()).map(([, value]) => value); const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" })); const link = document.createElement("a"); link.href = url; link.download = "citation_reviews.json"; link.click(); URL.revokeObjectURL(url); }}>Download claim reviews</button></> : <p className="muted">Run the answer evaluation locally to see a report.</p>}</section>}
    <footer>Always check important answers against the source.</footer></main></div>;
}

createRoot(document.getElementById("root")).render(<App />);
