import json
from pathlib import Path

import requests
import streamlit as st

API = "http://127.0.0.1:8000"
st.set_page_config(page_title="StudyMind AI")
st.title("StudyMind AI")


def get_json(path):
    try:
        response = requests.get(f"{API}{path}", timeout=10)
        response.raise_for_status()
        return response.json()
    except requests.RequestException as error:
        st.error(f"StudyMind API is unavailable: {error}")
        return None

with st.sidebar:
    files = st.file_uploader("Add PDFs", type="pdf", accept_multiple_files=True)
    if st.button("Upload") and files:
        try:
            r = requests.post(f"{API}/documents", timeout=60,
                              files=[("files", (f.name, f.getvalue(), "application/pdf")) for f in files])
            if r.ok:
                st.success("Queued. Refresh in a moment.")
            else:
                st.error(r.text)
        except requests.RequestException as error:
            st.error(f"Upload failed: {error}")
    st.button("Refresh")
    docs = get_json("/documents") or []
    for d in docs:
        st.caption(f"{d['id']}. {d['filename']} ({d['status']})")
    chosen = st.multiselect("Search only in (empty = all)",
                            [d["id"] for d in docs if d["status"] == "done"])

chat_tab, stats_tab, evaluation_tab = st.tabs(["Chat", "Stats", "Evaluation"])


def answer(question):
    body = {"question": question, "document_ids": chosen or None}
    with requests.post(f"{API}/ask", json=body, stream=True, timeout=90) as r:
        r.raise_for_status()
        for line in r.iter_lines():
            if line.startswith(b"data: "):
                yield json.loads(line[6:])["text"]


with chat_tab:
    history = st.session_state.setdefault("history", [])
    messages = st.container()
    for role, text in history:
        messages.chat_message(role).markdown(text)
    if question := st.chat_input("Ask anything about your PDFs"):
        messages.chat_message("user").markdown(question)
        with messages.chat_message("assistant"):
            reply = st.write_stream(answer(question))
        history += [("user", question), ("assistant", reply)]

with stats_tab:
    s = get_json("/stats")
    if s:
        a, b, c = st.columns(3)
        a.metric("Questions", s["requests"])
        b.metric("Failed attempts", s["errors"])
        c.metric("Median first text", f"{(s['median_first_ms'] or 0) / 1000:.1f}s")
        st.write(f"Tokens: {s['input_tokens']} in, {s['output_tokens']} out")
        st.caption("Latency is measured per logged attempt. Failed attempts and requests without usage data may be incomplete.")
        for model in s.get("models", []):
            with st.expander(f"{model['model']} — {model['attempts']} attempts"):
                st.write(f"{model['input_tokens']} input tokens; {model['output_tokens']} output tokens; {model['missing_usage']} attempts missing usage.")
                input_rate = st.number_input("Input USD per million tokens", min_value=0.0, value=None, key=f"in_{model['model']}")
                output_rate = st.number_input("Output USD per million tokens", min_value=0.0, value=None, key=f"out_{model['model']}")
                if input_rate is not None and output_rate is not None:
                    estimate = (model['input_tokens'] * input_rate + model['output_tokens'] * output_rate) / 1_000_000
                    st.write(f"Estimated generation cost: ${estimate:.6f}")
        st.caption("Estimates use your rates and recorded generation tokens only; embeddings, missing usage, pricing tiers and other charges are excluded.")
        st.dataframe(s["recent"])

with evaluation_tab:
    st.subheader("Retrieval evaluation")
    report_path = Path("retrieval_results.json")
    if report_path.exists():
        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
            st.metric("Expected page in top 5", f"{report['hits']} / {report['answerable']}")
            st.caption(f"Run: {report['created_at']}. Retrieval before similarity filtering; this does not measure answer or citation correctness.")
            st.dataframe(report["cases"])
        except (OSError, ValueError, KeyError) as error:
            st.error(f"Could not read evaluation results: {error}")
    else:
        st.info("Run `python evaluate.py` from the project directory to create a retrieval report.")

    st.subheader("Answer and citation checks")
    answer_path = Path("answer_results.json")
    if answer_path.exists():
        try:
            report = json.loads(answer_path.read_text(encoding="utf-8"))
            summary = report["summary"]
            a, b, c = st.columns(3)
            a.metric("False refusals", summary["false_refusals"])
            b.metric("Unsupported answers", summary["false_answers"])
            c.metric("Service errors", summary["errors"])
            st.write(f"Expected terms: {summary['term_matches']} / {summary['term_checks']} checked; "
                     f"expected source cited: {summary['expected_citations']} / {summary['citation_checks']} checked.")
            st.write(f"Cases with other citations to review: {summary.get('cases_with_other_citations', '—')}; "
                     f"cases with flagged terms: {summary.get('cases_with_review_terms', '—')}.")
            st.caption(f"Run: {report['created_at']}. Term and citation matches are screening checks, "
                       "not proof of correctness, completeness, or citation support. Other citations and flagged "
                       "terms require review; they are not necessarily errors.")
            st.dataframe(report["cases"])
        except (OSError, ValueError, KeyError) as error:
            st.error(f"Could not read answer evaluation results: {error}")
    else:
        st.info("Run `python evaluate_answers.py` to create an answer report.")
