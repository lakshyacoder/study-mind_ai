import json
import hashlib
from pathlib import Path
from uuid import uuid4

import requests
import streamlit as st
from citation_verification import verify_citations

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
    language = st.selectbox("Answer language", ["English", "Hindi"])

chat_tab, study_tab, stats_tab, evaluation_tab = st.tabs(["Chat", "Study tools", "Stats", "Evaluation"])


def answer(question, evidence):
    body = {"question": question, "document_ids": chosen or None, "include_sources": True,
            "language": language}
    with requests.post(f"{API}/ask", json=body, stream=True, timeout=90) as r:
        r.raise_for_status()
        for line in r.iter_lines():
            if line.startswith(b"data: "):
                event = json.loads(line[6:])
                if "sources" in event:
                    evidence["sources"] = event["sources"]
                if event.get("text"):
                    yield event["text"]


def show_evidence(text, sources):
    check = verify_citations(text, sources)
    labels = {"retrieved": "All parsed citations match retrieved sources",
              "review": "Some citations do not uniquely match retrieved sources",
              "no_citations": "No citations were recognized", "unavailable": "Source data unavailable",
              "incomplete": "Answer incomplete", "not_applicable": "No citation expected for refusal"}
    st.caption(f"Citation provenance: {labels[check['status']]}. Matching a source does not verify the claim.")
    if sources:
        with st.expander("Retrieved excerpts"):
            for source in sources:
                st.markdown(f"**{source['filename']} · p. {source['page']} · document {source['document_id']}**")
                st.text(source["content"])


with chat_tab:
    history = st.session_state.setdefault("history", [])
    messages = st.container()
    for item in history:
        role, text = item[:2]
        messages.chat_message(role).markdown(text)
        if role == "assistant" and len(item) > 2:
            with messages:
                show_evidence(text, item[2])
    if question := st.chat_input("Ask anything about your PDFs"):
        messages.chat_message("user").markdown(question)
        with messages.chat_message("assistant"):
            evidence = {"sources": None}
            reply = st.write_stream(answer(question, evidence))
            show_evidence(reply, evidence["sources"])
        history += [("user", question), ("assistant", reply, evidence["sources"])]

with study_tab:
    st.subheader("Study from your documents")
    mode_label = st.selectbox("Activity", ["Flashcards", "Mock exam", "Past-paper analysis"])
    modes = {"Flashcards": "flashcards", "Mock exam": "mock_exam", "Past-paper analysis": "paper_analysis"}
    topic = st.text_input("Topic or paper to study", placeholder="e.g. graph algorithms")
    if mode_label == "Past-paper analysis":
        st.caption("Select your indexed past-paper PDF in the sidebar. Analysis covers only the retrieved excerpts, not necessarily the whole paper.")
    if st.button("Generate study material"):
        if not topic.strip():
            st.error("Enter a topic first.")
        else:
            try:
                response = requests.post(f"{API}/study/generate", timeout=120, json={
                    "mode": modes[mode_label], "topic": topic.strip(),
                    "document_ids": chosen or None, "language": language})
                response.raise_for_status()
                st.session_state["study_material"] = {"data": response.json(), "id": str(uuid4())}
            except (requests.RequestException, ValueError) as error:
                st.error(f"Could not generate study material: {error}")
    material = st.session_state.get("study_material")
    if material:
        data, material_id = material["data"], material["id"]
        st.caption(f"{data['mode'].replace('_', ' ').title()} · {data['topic']} · {data['model']}. Review generated content and citations for accuracy.")
        if data["mode"] == "mock_exam":
            selected = []
            for i, item in enumerate(data["items"]):
                st.markdown(f"**{i + 1}. {item['question']}**")
                selected.append(st.radio("Choose an answer", item["options"], index=None,
                                         key=f"quiz_{material_id}_{i}"))
            if st.button("Submit exam", key=f"submit_{material_id}"):
                if any(choice is None for choice in selected):
                    st.error("Answer every question before submitting.")
                else:
                    try:
                        response = requests.post(f"{API}/study/attempts", timeout=15, json={
                            "quiz_id": data["quiz_id"], "responses": selected})
                        response.raise_for_status()
                        material["result"] = response.json()
                    except (requests.RequestException, ValueError) as error:
                        st.error(f"Could not save the exam attempt: {error}")
            if "result" in material:
                st.success(f"Score: {material['result']['correct']} / {material['result']['total']}")
                for item in material["result"]["items"]:
                    with st.expander(item["question"]):
                        st.write(f"Answer: {item['answer']}")
                        st.write(item["explanation"])
                        st.write(" ".join(item["citations"]))
                        st.caption(f"Citation provenance: {item['citation_provenance']['status']}")
        else:
            for item in data["items"]:
                with st.expander(item["question"]):
                    st.write(item["answer"])
                    st.write(item["explanation"])
                    st.write(" ".join(item["citations"]))
                    st.caption(f"Citation provenance: {item['citation_provenance']['status']}")
        with st.expander("Retrieved source excerpts"):
            for source in data["sources"]:
                st.markdown(f"**{source['filename']} · p. {source['page']} · doc {source['document_id']}**")
                st.text(source["content"])
    st.subheader("Progress and revision")
    progress = get_json("/study/progress")
    if progress:
        st.caption("Topics below 70% are marked weak and scheduled one day after the last attempt; others are scheduled after seven days. This is a simple heuristic.")
        st.dataframe(progress)
    elif progress == []:
        st.info("Complete a mock exam to see weak topics and suggested review dates.")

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
            st.write(f"Citation provenance: {summary.get('provenance_retrieved', '—')} matched retrieved sources; "
                     f"{summary.get('provenance_review', '—')} need review; "
                     f"{summary.get('provenance_unavailable', '—')} unavailable.")
            st.caption(f"Run: {report['created_at']}. Term and citation matches are screening checks, "
                       "not proof of correctness, completeness, or citation support. Other citations and flagged "
                       "terms require review; they are not necessarily errors.")
            st.dataframe(report["cases"])
            st.subheader("Review claims against retrieved excerpts")
            st.caption("Enter a claim and assess it against the cited excerpt. Reviews stay in this session until downloaded; they are not automatic verification.")
            reviews = []
            review_run = hashlib.sha256(report["created_at"].encode()).hexdigest()[:12]
            for i, case in enumerate(report["cases"]):
                with st.expander(f"{i + 1}. {case['question']}"):
                    st.write(case["answer"])
                    provenance = case.get("citation_provenance", {"status": "unavailable"})
                    st.write(f"Citation provenance: {provenance['status']}")
                    sources = case.get("sources") or []
                    for source in sources:
                        st.markdown(f"**{source['filename']} · p. {source['page']} · document {source['document_id']} · chunk {source['chunk_id']}**")
                        st.text(source["content"])
                    if not sources:
                        st.caption("No retrieved excerpts are available in this report.")
                    count = st.number_input("Claims to review", min_value=1, max_value=10, value=1, key=f"count_{review_run}_{i}")
                    source_options = ["No source selected"] + [
                        f"{s['filename']} · p. {s['page']} · document {s['document_id']} · chunk {s['chunk_id']}"
                        for s in sources]
                    for j in range(count):
                        st.markdown(f"**Claim {j + 1}**")
                        claim = st.text_area("Claim to review", key=f"claim_{review_run}_{i}_{j}")
                        source_index = st.selectbox("Excerpt assessed", range(len(source_options)),
                                                    format_func=lambda n: source_options[n], key=f"source_{review_run}_{i}_{j}")
                        verdict = st.selectbox("Assessment", ["Not reviewed", "Supported", "Unsupported", "Needs review"], key=f"verdict_{review_run}_{i}_{j}")
                        notes = st.text_area("Evidence or notes", key=f"notes_{review_run}_{i}_{j}")
                        if claim.strip():
                            reviews.append({"question": case["question"], "claim": claim,
                                            "assessment": verdict, "notes": notes,
                                            "citations": provenance.get("citations", []),
                                            "assessed_excerpt": sources[source_index - 1] if source_index else None})
            st.download_button("Download claim reviews", json.dumps(reviews, indent=2, ensure_ascii=False),
                               file_name="citation_reviews.json", mime="application/json")
        except (OSError, ValueError, KeyError) as error:
            st.error(f"Could not read answer evaluation results: {error}")
    else:
        st.info("Run `python evaluate_answers.py` to create an answer report.")
