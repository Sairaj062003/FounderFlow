# FounderFlow — AI-Powered Entrepreneurship Platform

FounderFlow is a multi-service platform that automates leads discovery, scheduling, and social media engagement for founders. It uses a series of **MCP (Model Context Protocol)** servers that the main AI agent coordinates.

## 🏗️ Architecture & Ports

The system consists of 4 specialized MCP servers and 1 central agent client.

| Service | Port | Folder/File | Purpose |
| :--- | :--- | :--- | :--- |
| **Instagram** | 8000 | `servers/instagram_server.py` | Handles Instagram posts, reels, and DMs. |
| **Email** | 8001 | `servers/email/` | Composes and sends automated outreach emails. |
| **Meet** | 8002 | `servers/meet/` | Schedules meetings with Google Calendar integration. |
| **Lead Gen** | **8003** | `servers/lead_gen/` | B2B Prospecting (Search, Crawl, Extract, Score). |
| **Agent API** | **8005** | `client/client.py` | Central entry point — coordinate all above services. |

---

## 🚀 Getting Started

### 1. Requirements & Setup
The project uses a Python virtual environment.

```bash
# 1. Create and activate venv (Windows)
python -m venv venv
source venv/Scripts/activate

# 2. Install all dependencies
pip install -r requirements.txt

# 3. Install Playwright (for Lead Gen web crawler)
python -m playwright install chromium
```

### 2. Environment Variables (`.env`)
Ensure you have the following keys in your `.env` file at the root:
- `OPENAI_API_KEY`: For Lead scoring and Email composition.
- `SERPAPI_KEY`: For Google searches.
- `HUNTER_API_KEY`: For email finding.
- `PROXYCURL_API_KEY`: For LinkedIn profile scraping.
- `NEWSAPI_KEY`: For latest news tracking.

---

## 🛠️ Running the Platform

To use the full platform, you need to run each server in a separate terminal:

### Lead Generation Server (Port 8003)
```bash
python -m servers.lead_gen.lead_gen_server
```

### Instagram Server (Port 8000)
```bash
python servers/instagram_server.py
```
### Email Server (Port 8001)
```bash
python servers/email_server.py
```
### Meet Server (Port 8002)
```bash
python servers/meet_schedule_server.py
```

### Central Agent API (Port 8005)
```bash
python client/client.py
```
### Frontend (Port 8006)
```bash
cd frontend
npm run dev
```

---

## 💡 Example Usage

Send a POST request to `http://localhost:8005/chat` with:
```json
{
  "query": "Find me 5 engineering leaders at AI startups in San Francisco and draft a cold email for the top match."
}
```

## ⚡ Recent Improvements
- ✅ **Batched Summarization**: Grouped lead processing to avoid OpenAI Rate Limits (429 errors).
- ✅ **Smart Deduplication**: Merges duplicate records by comparing Email, Phone, and LinkedIn IDs.
- ✅ **Phone Normalization**: Fixed matching logic for different phone formats.
