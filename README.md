# IMF — Intelligent Medical Facilitator

AI-assisted lab report interpretation system. Stateless, in-memory, no database.

---

## Setup

### 1. Clone / place the project
```
IMF/
├── app.py
├── .env
├── requirements.txt
├── config/
├── core/
├── utils/
└── templates/
```

### 2. Create and activate a virtual environment
```bash
# Create
python -m venv venv

# Activate — Windows
venv\Scripts\activate

# Activate — macOS / Linux
source venv/bin/activate
```

### 3. Install dependencies
```bash
pip install -r requirements.txt
```

### 4. Add your Groq API key
Open `.env` and replace the placeholder:
```
GROQ_API_KEY=your_actual_key_here
```
Get a free key at https://console.groq.com

### 5. Run the server
```bash
python app.py
```
Open http://localhost:5000 in your browser.

---

## PDF Upload Notes
- Only **digital PDFs** are accepted (those with a real text layer).
- Scanned PDFs (photo-based) are detected and rejected with a clear message.
- Maximum file size: **2 MB**.

## Architecture
- **No data is saved.** Everything lives in memory for one request-response cycle.
- Once the patient downloads their PDF, the server memory is wiped.
- Two LLM calls via Groq: (1) PDF parser, (2) plain-English synthesizer.
- Rule engine is fully deterministic — no LLM involved in flagging.
