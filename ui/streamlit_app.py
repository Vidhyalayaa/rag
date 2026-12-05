import os
import uuid

import httpx
import streamlit as st


try:
    _secret_api_url = st.secrets.get("PALMMIND_API_URL")
except Exception:
    _secret_api_url = None
DEFAULT_API_URL = _secret_api_url or os.environ.get("PALMMIND_API_URL", "http://localhost:8010")
try:
    _secret_api_key = st.secrets.get("PALMMIND_API_KEY")
except Exception:
    _secret_api_key = None
API_KEY = _secret_api_key or os.environ.get("PALMMIND_API_KEY", "")


def api_headers() -> dict[str, str]:
    """Return the X-API-Key header when a key is configured."""
    return {"X-API-Key": API_KEY} if API_KEY else {}


UPLOAD_TIMEOUT = 600.0
CHAT_TIMEOUT = 120.0
REQUEST_TIMEOUT = 30.0
BOOKING_FIELDS = ["name", "email", "date", "time"]
SUGGESTIONS = [
    "Summarize the uploaded document",
    "What are the key topics?",
    "I want to book an interview",
]
CUSTOM_CSS = """
<style>
.block-container { padding-top: 2.2rem; max-width: 1150px; }
.pm-pill {
display: inline-block; padding: 2px 10px; border-radius: 999px;
font-size: 0.75rem; font-weight: 600; letter-spacing: 0.02em;
}
.pm-green { background: rgba(34, 197, 94, 0.16); color: #16a34a; }
.pm-amber { background: rgba(245, 158, 11, 0.16); color: #d97706; }
.pm-red { background: rgba(239, 68, 68, 0.16); color: #dc2626; }
.pm-grey { background: rgba(148, 163, 184, 0.2); color: #64748b; }
.pm-source {
font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
font-size: 0.78rem; padding: 4px 8px; border-radius: 6px;
background: rgba(148, 163, 184, 0.12); margin-bottom: 4px;
}
.pm-hero { font-size: 2.1rem; font-weight: 700; margin-bottom: 0; }
.pm-sub { color: #64748b; margin-top: 0; }
</style>
"""


def error_message(response: httpx.Response) -> str:
    try:
        error = response.json().get("error", {})
    except ValueError:
        return f"Request failed with HTTP {response.status_code}"
    code = error.get("code", "error")
    message = error.get("message", "Request failed")
    return f"{code}: {message}"


def api_url() -> str:
    return str(st.session_state.get("api_url", DEFAULT_API_URL)).rstrip("/")


def pill(status: str) -> str:
    colors = {
        "completed": "pm-green",
        "confirmed": "pm-green",
        "awaiting_confirmation": "pm-amber",
        "collecting": "pm-amber",
        "processing": "pm-amber",
        "pending": "pm-grey",
        "cancelled": "pm-grey",
        "failed": "pm-red",
    }
    color = colors.get(status, "pm-grey")
    return f'<span class="pm-pill {color}">{status}</span>'


def backend_online() -> bool:
    try:
        response = httpx.get(f"{api_url()}/health", timeout=3.0)
    except httpx.HTTPError:
        return False
    return response.status_code == 200


def short_id(value: str, length: int = 8) -> str:
    return value[:length]


def upload_view() -> None:
    st.subheader("Upload a document")
    left, right = st.columns([2, 1])
    with left:
        uploaded = st.file_uploader("PDF or TXT, up to 10 MiB", type=["pdf", "txt"])
    with right:
        strategy = st.selectbox("Chunking strategy", ["recursive_structure", "fixed_window"])
    st.caption(
        "Large PDFs can take a minute or more on the free-tier embedding quota. "
        "The server logs each ingestion stage while it runs."
    )
    if st.button("Upload and ingest", type="primary", disabled=uploaded is None):
        with st.spinner("Ingesting document..."):
            response = httpx.post(
                f"{api_url()}/api/v1/documents",
                headers=api_headers(),
                files={
                    "file": (
                        uploaded.name,
                        uploaded.getvalue(),
                        uploaded.type or "application/octet-stream",
                    )
                },
                data={"chunking_strategy": strategy},
                timeout=UPLOAD_TIMEOUT,
            )
        if response.is_error:
            st.error(error_message(response))
            return
        payload = response.json()
        with st.container(border=True):
            st.markdown(
                f"**{uploaded.name}** &nbsp; {pill(payload['status'])}",
                unsafe_allow_html=True,
            )
        metrics = st.columns(3)
        metrics[0].metric("Chunks", payload["chunk_count"])
        metrics[1].metric("Processing time", f"{payload['processing_seconds']:.1f}s")
        metrics[2].metric("Document ID", short_id(payload["document_id"]))
        st.caption("Use the Document view or Chat with this document ID.")
        st.code(payload["document_id"])
        with st.expander("Raw response"):
            st.json(payload)


def document_view() -> None:
    st.subheader("Document details")
    document_id = st.text_input(
        "Document ID",
        placeholder="Paste the ID returned by an upload",
    )
    if st.button("Fetch", type="primary", disabled=not document_id.strip()):
        response = httpx.get(
            f"{api_url()}/api/v1/documents/{document_id.strip()}",
            headers=api_headers(),
            timeout=REQUEST_TIMEOUT,
        )
        if response.is_error:
            st.error(error_message(response))
            return
        payload = response.json()
        with st.container(border=True):
            st.markdown(
                f"**{payload['original_filename']}** &nbsp; {pill(payload['status'])}",
                unsafe_allow_html=True,
            )
        columns = st.columns(4)
        columns[0].metric("Chunks", payload["chunk_count"])
        columns[1].metric("Size", f"{payload['size_bytes'] / 1024:.1f} KB")
        columns[2].metric("Strategy", payload["chunking_strategy"])
        columns[3].metric("Type", payload["content_type"])
        st.caption(f"Created {payload['created_at']} - updated {payload['updated_at']}")
        with st.expander("Raw metadata"):
            st.json(payload)


def render_booking(booking: dict) -> None:
    status = booking.get("status")
    with st.container(border=True):
        if status == "confirmed":
            st.success("Interview booked")
            st.code(str(booking.get("booking_id")))
        elif status == "cancelled":
            st.info("Booking cancelled")
        elif status == "awaiting_confirmation":
            st.warning("Review the summary above and reply yes to confirm.")
        elif status == "collecting":
            missing = booking.get("missing_fields", [])
            collected = len(BOOKING_FIELDS) - len(missing)
            st.progress(
                collected / len(BOOKING_FIELDS),
                text=f"Booking details: {collected} of {len(BOOKING_FIELDS)} collected",
            )
            if missing:
                st.caption(f"Still needed: {', '.join(missing)}")


def render_sources(sources: list[dict]) -> None:
    if not sources:
        return
    with st.expander(f"Sources ({len(sources)})"):
        for source in sources:
            st.markdown(
                f'<div class="pm-source">document {short_id(source["document_id"])} '
                f"&middot; chunk {source['chunk_index']} &middot; "
                f"score {source['score']:.3f}</div>",
                unsafe_allow_html=True,
            )


def chat_view() -> None:
    st.subheader("Chat")
    toolbar = st.columns([3, 1])
    if "conversation_id" not in st.session_state:
        st.session_state["conversation_id"] = str(uuid.uuid4())
    conversation_id = toolbar[0].text_input(
        "Conversation ID", value=st.session_state["conversation_id"], key="conversation_id"
    )
    if toolbar[1].button("Clear chat", use_container_width=True):
        st.session_state["messages"] = []
        st.session_state["booking"] = None
        st.rerun()
    messages = st.session_state.setdefault("messages", [])
    if not messages:
        st.caption("Ask about your documents or book an interview. Try:")
    pending = None
    if not messages:
        suggestion_columns = st.columns(len(SUGGESTIONS))
        for column, suggestion in zip(suggestion_columns, SUGGESTIONS, strict=True):
            if column.button(suggestion, use_container_width=True):
                pending = suggestion
    for message in messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])
            render_sources(message.get("sources", []))
    if st.session_state.get("booking"):
        render_booking(st.session_state["booking"])
    chat_prompt = st.chat_input("Ask a question or book an interview")
    with st.form("ask_form", clear_on_submit=True):
        question = st.text_input("Ask a question about your documents")
        asked = st.form_submit_button("Ask")
    prompt = pending or chat_prompt or (question.strip() if asked and question.strip() else None)
    if not prompt:
        return
    messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)
    with st.chat_message("assistant"):
        with st.spinner("Thinking..."):
            response = httpx.post(
                f"{api_url()}/api/v1/chat",
                headers=api_headers(),
                json={"conversation_id": conversation_id, "message": prompt},
                timeout=CHAT_TIMEOUT,
            )
        if response.is_error:
            st.error(error_message(response))
            messages.append(
                {"role": "assistant", "content": error_message(response), "sources": []}
            )
            return
        payload = response.json()
        st.markdown(payload["answer"])
        render_sources(payload.get("sources", []))
        messages.append(
            {
                "role": "assistant",
                "content": payload["answer"],
                "sources": payload.get("sources", []),
            }
        )
        st.session_state["booking"] = payload.get("booking")
        if payload.get("booking"):
            render_booking(payload["booking"])


st.set_page_config(page_title="PalmMind", page_icon=None, layout="wide")
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)
st.markdown('<p class="pm-hero">PalmMind</p>', unsafe_allow_html=True)
st.markdown(
    '<p class="pm-sub">Document ingestion, RAG chat, and interview booking</p>',
    unsafe_allow_html=True,
)
with st.sidebar:
    st.text_input("Backend URL", value=DEFAULT_API_URL, key="api_url")
    online = backend_online()
    st.markdown(
        f'<span class="pm-pill {"pm-green" if online else "pm-red"}">'
        f'{"backend connected" if online else "backend unreachable"}</span>',
        unsafe_allow_html=True,
    )
    st.divider()
    view = st.radio("View", ["Upload", "Document", "Chat"])
    st.divider()
    st.caption("FastAPI - PostgreSQL - Qdrant - Redis")
if view == "Upload":
    upload_view()
elif view == "Document":
    document_view()
else:
    chat_view()
