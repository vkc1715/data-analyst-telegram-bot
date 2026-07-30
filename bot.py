import os
import sys
import json
import time
import threading
from datetime import datetime
import argparse
from flask import Flask, request, jsonify, send_file
import requests
from dotenv import load_dotenv

# Load environment variables from home directory .env
env_path = os.path.expanduser("~/.env")
if os.path.exists(env_path):
    load_dotenv(env_path)
else:
    load_dotenv() # fallback to standard load

# Import the agent
from agent import run_agent

app = Flask(__name__)

# Constants (Using home directory for writable files)
TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
BASE_URL = os.environ.get("BASE_URL", "http://localhost:5000")
LOG_FILE_PATH = os.path.expanduser("~/run.jsonl")
CONVO_FILE_PATH = os.path.expanduser("~/conversations.json")

# In-memory storage for backup (thread-safe lock)
lock = threading.Lock()

def write_log(entry: dict):
    """Appends a log entry to run.jsonl with a timestamp."""
    entry["timestamp"] = datetime.utcnow().isoformat() + "Z"
    with lock:
        try:
            with open(LOG_FILE_PATH, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry) + "\n")
        except Exception as e:
            print(f"Error writing log: {e}", file=sys.stderr)

def get_chat_history(chat_id: str) -> list[str]:
    """Loads chat history for a specific chat_id."""
    with lock:
        if os.path.exists(CONVO_FILE_PATH):
            try:
                with open(CONVO_FILE_PATH, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    return data.get(str(chat_id), [])
            except Exception:
                pass
        return []

def save_chat_history(chat_id: str, history: list[str]):
    """Saves chat history for a specific chat_id."""
    with lock:
        data = {}
        if os.path.exists(CONVO_FILE_PATH):
            try:
                with open(CONVO_FILE_PATH, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except Exception:
                pass
        data[str(chat_id)] = history
        try:
            with open(CONVO_FILE_PATH, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
        except Exception as e:
            print(f"Error saving chat history: {e}", file=sys.stderr)

def send_telegram_message(chat_id: int, text: str):
    """Sends a plain text message to the specified Telegram chat_id."""
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text
    }
    try:
        res = requests.post(url, json=payload, timeout=15)
        if res.status_code != 200:
            print(f"Failed to send Telegram message: {res.text}", file=sys.stderr)
    except Exception as e:
        print(f"Exception sending Telegram message: {e}", file=sys.stderr)

def process_message(chat_id: int, message_text: str):
    """Processes an incoming message, runs the agent, and sends back the reply."""
    chat_id_str = str(chat_id)
    
    # 1. Retrieve history and append new message
    history = get_chat_history(chat_id_str)
    history.append(message_text)
    save_chat_history(chat_id_str, history)
    
    # Define log callback specific to this chat session
    def session_logger(entry):
        entry["chat_id"] = chat_id
        write_log(entry)
        
    write_log({"event": "message_received", "chat_id": chat_id, "text": message_text})
    
    # 2. Run the agent on the history
    agent_output = run_agent(history, session_logger)
    
    # 3. Format the final reply
    if "error" in agent_output:
        reply_data = {
            "answer": {"error": agent_output["error"]},
            "log_url": f"{BASE_URL.rstrip('/')}/run.jsonl"
        }
    else:
        reply_data = {
            "answer": agent_output["answer"],
            "log_url": f"{BASE_URL.rstrip('/')}/run.jsonl"
        }
        
    reply_json_str = json.dumps(reply_data)
    write_log({"event": "sending_reply", "chat_id": chat_id, "reply": reply_data})
    
    # 4. Send the JSON reply back to the Telegram chat
    send_telegram_message(chat_id, reply_json_str)
    
    # 5. Save the reply in history so the agent knows what it said last
    history.append(reply_json_str)
    save_chat_history(chat_id_str, history)

# --- Flask Server Endpoints ---

@app.route("/", methods=["GET"])
def home():
    return "Data Analyst Bot is running!"

@app.route("/run.jsonl", methods=["GET"])
def get_logs():
    """Serves the agent execution log file."""
    if os.path.exists(LOG_FILE_PATH):
        return send_file(LOG_FILE_PATH, mimetype="text/plain")
    return "No logs found yet.", 404

@app.route("/webhook", methods=["POST"])
def webhook():
    """Receives Telegram webhook updates."""
    update = request.get_json()
    if not update:
        return "Invalid payload", 400
        
    if "message" in update and "text" in update["message"]:
        msg = update["message"]
        chat_id = msg["chat"]["id"]
        text = msg["text"]
        
        # Process asynchronously to return 200 OK to Telegram quickly
        threading.Thread(target=process_message, args=(chat_id, text)).start()
        
    return "OK", 200

# --- Telegram Polling Thread ---

def run_polling():
    """Long polling loop to fetch updates from Telegram."""
    print("Starting Telegram polling thread...")
    offset = 0
    while True:
        if not TOKEN:
            print("No TELEGRAM_BOT_TOKEN set. Polling thread suspended.", file=sys.stderr)
            time.sleep(10)
            continue
            
        url = f"https://api.telegram.org/bot{TOKEN}/getUpdates"
        params = {"offset": offset, "timeout": 30}
        try:
            res = requests.get(url, params=params, timeout=35)
            if res.status_code == 200:
                data = res.json()
                for update in data.get("result", []):
                    offset = update["update_id"] + 1
                    if "message" in update and "text" in update["message"]:
                        msg = update["message"]
                        chat_id = msg["chat"]["id"]
                        text = msg["text"]
                        
                        # Process message in a separate thread to keep polling fast
                        threading.Thread(target=process_message, args=(chat_id, text)).start()
            else:
                print(f"Polling error: {res.text}", file=sys.stderr)
                time.sleep(5)
        except Exception as e:
            print(f"Exception in polling thread: {e}", file=sys.stderr)
            time.sleep(5)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Start the Telegram Data Analyst Bot.")
    parser.add_argument("--polling", action="store_true", help="Enable local Telegram long polling.")
    args = parser.parse_args()

    if not TOKEN:
        print("WARNING: TELEGRAM_BOT_TOKEN env variable not set!")
        
    # Start polling thread if specified or if running locally
    if args.polling or os.environ.get("TELEGRAM_POLLING") == "True":
        polling_thread = threading.Thread(target=run_polling, daemon=True)
        polling_thread.start()
        
    port = int(os.environ.get("PORT", 5000))
    print(f"Starting Flask server on port {port}...")
    app.run(host="0.0.0.0", port=port)
else:
    # If imported by Gunicorn (e.g. on Render), we can also optionally start the polling thread
    if os.environ.get("TELEGRAM_POLLING") == "True":
        polling_thread = threading.Thread(target=run_polling, daemon=True)
        polling_thread.start()
