import json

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

chat_tab, stats_tab = st.tabs(["Chat", "Stats"])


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
        st.dataframe(s["recent"])
