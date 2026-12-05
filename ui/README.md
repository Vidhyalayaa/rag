# PalmMind Streamlit Demo UI

A small Streamlit client for the PalmMind backend. It is an optional demo frontend; the backend API works without it.

## Views

- Upload: send a PDF/TXT with a chunking strategy and show the document ID, status, and chunk count.
- Document: fetch document metadata by ID.
- Chat: multi-turn RAG chat with answers, source references, and booking state (status, missing fields, confirmation prompt, booking ID).

## Run

1. Start the backend first:

   ```bash
   .venv/bin/uvicorn app.main:app --port 8010
   ```

2. Install the UI dependencies in an isolated environment:

   ```bash
   python3 -m venv ui/.venv
   ui/.venv/bin/pip install -r requirements-ui.txt
   ```

3. Start the UI:

   ```bash
   ui/.venv/bin/streamlit run ui/streamlit_app.py
   ```

The backend URL defaults to `http://localhost:8010` and can be changed in the sidebar or with `PALMMIND_API_URL`.
