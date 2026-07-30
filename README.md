# Data Analyst Telegram Bot

An LLM-powered Telegram bot that acts as an autonomous data analyst agent. When sent a data-analysis question, the agent executes a ReAct loop: it writes and runs Python code (using Pandas/Numpy) on datasets in a secure subprocess, computes the answer, and replies with a single JSON object.

The bot serves its step-by-step reasoning and tool execution logs at a public, wget-able JSONL URL for verification and grading.

---

## Architecture

- **`agent.py`**: The core LLM ReAct agent powered by `google-genai` (Gemini API). It parses user input, generates and runs data-analysis python code dynamically, captures results, and formats the final answer as JSON.
- **`bot.py`**: A Flask server hosting the public log URL (`/run.jsonl`) and the Telegram webhook processor (`/webhook`). It also contains a background polling mode (`--polling`) for easy local development.

---

## Local Setup

### 1. Prerequisites
Ensure you have Python 3.10+ installed.

### 2. Install Dependencies
```bash
pip install -r requirements.txt
```

### 3. Setup Credentials
Create a `.env` file in the root directory. You can use the helper script to enter these securely:
```bash
python setup_env.py
```
Or manually create `.env` with:
```env
TELEGRAM_BOT_TOKEN=your_telegram_bot_token
GEMINI_API_KEY=your_gemini_api_key
PORT=5000
BASE_URL=http://localhost:5000
```

### 4. Run the Bot
To run the bot locally with Telegram polling enabled:
```bash
python bot.py --polling
```

This starts the Flask server on `http://localhost:5000` (which serves `/run.jsonl`) and starts a background thread that polls Telegram for new messages.

---

## Local Verification (Grading Pipeline)

To run tests locally using the official grading pipeline:
1. Make sure your local bot is running (`python bot.py --polling`).
2. Set up the grading pipeline (using Telethon). You will need `TELEGRAM_API_ID` and `TELEGRAM_API_HASH` from [my.telegram.org](https://my.telegram.org) and run the grader's `login.py`.
3. Add questions to `evals/questions.json`.
4. Point `students.csv` to your bot username (e.g. `@kumar49_bot`).
5. Run the grading pipeline scripts `generate.py` and `collect.py` to evaluate your agent.

---

## Deployment to Render

To keep the bot online 24/7 during grading:

1. **Push your code** to your public GitHub repository:
   ```bash
   git add .
   git commit -m "Implement data-analyst agent and bot"
   git push origin master
   ```
2. **Deploy on Render**:
   - Create a new **Web Service** on [Render](https://render.com).
   - Connect your GitHub repository `vkc1715/data-analyst-telegram-bot`.
   - Render will automatically detect the `Procfile` and use the start command:
     `gunicorn -w 1 -b 0.0.0.0:$PORT bot:app`
3. **Configure Environment Variables** in Render Settings:
   - `GEMINI_API_KEY`: Your Google Gemini API Key.
   - `TELEGRAM_BOT_TOKEN`: Your Telegram Bot Token.
   - `BASE_URL`: The public URL of your Render web service (e.g., `https://your-service.onrender.com`).
   - `TELEGRAM_POLLING`: Set to `False` (we will use Webhook instead for faster response and stability).
4. **Register the Webhook with Telegram**:
   Configure Telegram to send messages to your Render endpoint by running the following command (replace `<TELEGRAM_BOT_TOKEN>` and `<RENDER_URL>`):
   ```bash
   curl -X POST "https://api.telegram.org/bot<TELEGRAM_BOT_TOKEN>/setWebhook?url=<RENDER_URL>/webhook"
   ```
   *Example:*
   ```bash
   curl -X POST "https://api.telegram.org/bot123456789:ABCdefGhIJKlmNoPQRsTUVwxyZ/setWebhook?url=https://my-data-bot.onrender.com/webhook"
   ```
