import os
import json
import httpx
from datetime import datetime
from flask import Flask, request, Response
from twilio.twiml.messaging_response import MessagingResponse
from twilio.rest import Client
import psycopg2
from psycopg2.extras import RealDictCursor
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)

# --- DB ---

def get_db():
    return psycopg2.connect(os.environ["DATABASE_URL"])

def init_db():
    with get_db() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS entries (
                    id SERIAL PRIMARY KEY,
                    sender TEXT,
                    type TEXT,
                    title TEXT,
                    date TEXT,
                    tags TEXT[],
                    raw_content TEXT,
                    image_url TEXT,
                    created_at TIMESTAMPTZ DEFAULT NOW()
                )
            """)
        conn.commit()

# --- Claude ---

def call_claude(system, user_message, image_url=None):
    headers = {
        "x-api-key": os.environ["ANTHROPIC_API_KEY"],
        "anthropic-version": "2023-06-01",
        "content-type": "application/json"
    }

    content = []

    if image_url:
        # Fetch image and base64 encode it
        img_response = httpx.get(
            image_url,
            auth=(os.environ["TWILIO_ACCOUNT_SID"], os.environ["TWILIO_AUTH_TOKEN"])
        )
        import base64
        img_b64 = base64.b64encode(img_response.content).decode()
        media_type = img_response.headers.get("content-type", "image/jpeg")
        content.append({
            "type": "image",
            "source": {"type": "base64", "media_type": media_type, "data": img_b64}
        })

    content.append({"type": "text", "text": user_message})

    body = {
        "model": "claude-sonnet-4-20250514",
        "max_tokens": 1024,
        "system": system,
        "messages": [{"role": "user", "content": content}]
    }

    r = httpx.post("https://api.anthropic.com/v1/messages", headers=headers, json=body)
    return r.json()["content"][0]["text"]


def classify_and_extract(text, image_url=None):
    system = """You are an intake assistant for a personal memory log.
Given a message (text, image, or both), determine:
1. Is this a QUERY (the user is asking for something) or an ENTRY (new information to store)?
2. If ENTRY: extract title, type (event/reminder/homework/note/invitation/other), date if present, tags.
3. If QUERY: extract the query intent clearly.

Respond ONLY with valid JSON like:
{"kind": "entry", "title": "...", "type": "event", "date": "2025-03-10", "tags": ["event", "family"], "summary": "..."}
or
{"kind": "query", "intent": "what events are coming up this week"}
"""
    result = call_claude(system, text or "See attached image.", image_url)
    try:
        # Strip markdown fences if present
        clean = result.strip().strip("```json").strip("```").strip()
        return json.loads(clean)
    except Exception:
        return {"kind": "entry", "title": text[:80], "type": "note", "date": None, "tags": ["note"], "summary": text}


def answer_query(intent, entries):
    system = """You are a helpful personal assistant with access to someone's memory log.
Answer the user's question based on the entries provided. Be concise and direct.
If nothing relevant exists, say so briefly."""

    entries_text = "\n\n".join([
        f"[{e['created_at']}] {e['type'].upper()}: {e['title']}\n{e['raw_content']}"
        for e in entries
    ])

    user_msg = f"Question: {intent}\n\nLog entries:\n{entries_text}"
    return call_claude(system, user_msg)


# --- Twilio webhook ---

@app.route("/webhook", methods=["POST"])
def webhook():
    sender = request.form.get("From", "")
    body = request.form.get("Body", "").strip()
    num_media = int(request.form.get("NumMedia", 0))
    image_url = request.form.get("MediaUrl0") if num_media > 0 else None

    parsed = classify_and_extract(body, image_url)

    if parsed.get("kind") == "query":
        # Pull all entries and answer
        with get_db() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("SELECT * FROM entries ORDER BY created_at DESC")
                entries = cur.fetchall()
        reply = answer_query(parsed["intent"], entries)
    else:
        # Store entry
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    INSERT INTO entries (sender, type, title, date, tags, raw_content, image_url)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                """, (
                    sender,
                    parsed.get("type", "note"),
                    parsed.get("title", ""),
                    parsed.get("date"),
                    parsed.get("tags", []),
                    parsed.get("summary") or body,
                    image_url
                ))
            conn.commit()
        reply = f"✓ Saved: {parsed.get('title', 'entry')}"

    resp = MessagingResponse()
    resp.message(reply)
    return Response(str(resp), mimetype="application/xml")


@app.route("/", methods=["GET"])
def index():
    return "MRT is running."


if __name__ == "__main__":
    init_db()
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
