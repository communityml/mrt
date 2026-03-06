# MRT — Personal Memory via SMS

Text a number with images or thoughts. Query anytime. Powered by Claude.

## How it works

1. Text your Twilio number with anything — a photo of a flyer, a reminder, an invitation
2. Claude extracts and stores it as a structured entry
3. Text a question like "what events are coming up?" and get a summary back

## Setup

### 1. Railway
- Create a new project at railway.app
- Add a Postgres database (one click)
- Deploy this repo — Railway auto-detects Python

### 2. Environment Variables (set in Railway dashboard)
See `.env.example` for the full list.

### 3. Twilio
- Buy a number at twilio.com
- Set the webhook URL to: `https://your-railway-url.up.railway.app/webhook`
- Method: POST

### 4. Done
Text your number. It just works.

## Stack
- Python + Flask
- PostgreSQL (Railway managed)
- Claude API (vision + classification + summarization)
- Twilio (SMS/MMS inbound)
