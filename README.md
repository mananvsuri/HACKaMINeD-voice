# HACKaMINeD

## Overview

HACKaMINeD is a Point-of-Sale (POS) tool and revenue dashboard created for the Petpooja Hackathon. It enhances standard restaurant systems with voice-based ordering, automatic upselling, and deep sales analytics.

---

## Features

### AI Voice Agent
- Take customer orders using a LLaMA 3.3 model instead of manual input
- Remember cart contents and handle order changes across the conversation
- Automatically suggest high-margin items based on what is in the cart
- Native browser speech synthesis for fast spoken responses
- Speech-to-text processing that understands mixed Hindi and English (Hinglish)

### Revenue Intelligence
- Calculate profit margins in real time
- Categorize menu items based on past sales data and profitability
- Highlight highly profitable items that need more promotion
- Warn about items that sell well but have low profit margins
- Create smart combo suggestions based on items frequently bought together

### Petpooja Integrations
- Suggest small price increases during busy hours to protect margins
- Track how fast items sell to warn before ingredients run out
- Generate promotional WhatsApp messages with one click to boost sales

### Tech Stack
- Frontend: React, Vite, Recharts
- Backend: FastAPI, SQLAlchemy, SQLite
- AI: Groq Cloud, Whisper-Large-v3, GPT-OSS 120B (override with `GROQ_MODEL`)

---

## Setup & Installation

### Backend
- Requires Python 3.10+ and a Groq API Key
- Navigate to the `backend` folder and create a virtual environment
- Run `pip install -r requirements.txt` to install Python packages
- Copy `.env.example` to `.env` and add your Groq API Key
- Start the server with `uvicorn main:app --reload` (runs on port 8000)
- Demo data is seeded automatically on first start. Run `python seed.py` manually if you prefer, or set `AUTO_SEED=false` to skip it

### Frontend
- Requires Node.js and npm
- Navigate to the `frontend` folder
- Run `npm install` to install JavaScript packages
- Start the development server with `npm run dev` (runs on port 5173)
- The dev server proxies `/api` to `http://localhost:8000`, so no extra config is needed

---

## Deployment

Run the whole stack as one container:

```bash
docker build -t hackamined .
docker run -p 8000:8000 -e GROQ_API_KEY=your_key_here hackamined
```

`render.yaml` deploys that same image as a single Render service. For split
frontend/backend hosting (Vercel, Netlify, Railway, Fly.io, Cloud Run) and the
full environment variable reference, see [DEPLOY.md](DEPLOY.md).

---
*Developed for the Hackamined Petpooja Hackathon by Manan Suri, Dhaval Khandelwal and Sambhav Jain.*
