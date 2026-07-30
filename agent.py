import os
import sys
import subprocess
import json
import re
import traceback
from google import genai
from google.genai import types
from dotenv import load_dotenv

# Load credentials from home directory .env
env_path = os.path.expanduser("~/.env")
if os.path.exists(env_path):
    load_dotenv(env_path)
else:
    load_dotenv()

MODEL_NAME = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")

SYSTEM_INSTRUCTIONS = """You are an expert data analyst assistant.
You are tasked with answering data-analysis questions.
To do this, you have access to a Python interpreter. You can write Python code to:
1. Download datasets from public URLs (using requests or urllib).
2. Load and inspect datasets (CSV, Excel, JSON, etc.) using pandas and numpy.
3. Compute averages, aggregates, statistics, filters, or any required mathematical formulas.
4. Print the computed findings.

### Instructions:
- When you need to run Python code, output exactly one block starting with ```python and ending with ```.
- I will execute your code in a subprocess and return the stdout and stderr output.
- You can write and execute code multiple times in sequence to explore the data and verify your results.
- Keep your scripts robust, handle missing values if necessary, and print clear results.
- **IMPORTANT**: When you have the final answer, you must output exactly one JSON block starting with ```json and ending with ```.
- The JSON must follow the exact shape requested by the user, under the key "answer". For example:
```json
{
  "answer": {
    "state": "Assam"
  }
}
```
- Do not include any other explanations, notes, or markdown formatting outside of the final JSON block once you have the answer.
"""

def execute_python_code(code_str: str) -> tuple[str, str, bool]:
    """Executes the given Python code in a subprocess and returns (stdout, stderr, success)."""
    try:
        # Run using the same python interpreter
        res = subprocess.run(
            [sys.executable, "-c", code_str],
            capture_output=True,
            text=True,
            timeout=30
        )
        return res.stdout, res.stderr, res.returncode == 0
    except subprocess.TimeoutExpired as e:
        return "", "Error: Code execution timed out (30s limit).", False
    except Exception as e:
        return "", f"Error running subprocess: {str(e)}", False

def extract_code_block(text: str, lang: str = "python") -> str | None:
    """Extracts content from a markdown code block of the specified language."""
    pattern = rf"```{lang}\n(.*?)\n```"
    match = re.search(pattern, text, re.DOTALL | re.IGNORECASE)
    if match:
        return match.group(1).strip()
    return None

def extract_json_block(text: str) -> dict | None:
    """Attempts to extract and parse a JSON block from the text."""
    # First, look for a ```json ... ``` code block
    json_str = extract_code_block(text, "json")
    if json_str:
        try:
            return json.loads(json_str)
        except json.JSONDecodeError:
            pass
            
    # Fallback: find any substring that looks like a JSON object
    match = re.search(r"(\{.*?\})", text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(1))
        except json.JSONDecodeError:
            pass
            
    # Try parsing the entire text as JSON
    try:
        return json.loads(text.strip())
    except json.JSONDecodeError:
        pass
        
    return None

def run_agent(conversation_history: list[str], log_fn) -> dict:
    """
    Runs the ReAct agent on a list of user messages (conversation history).
    log_fn is a callback to write entries to the run log.
    Returns a dict containing the final parsed answer or an error.
    """
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        err = "Error: GEMINI_API_KEY not configured in environment."
        log_fn({"event": "error", "message": err})
        return {"error": err}
        
    client = genai.Client(api_key=api_key)
    
    # Construct the messages for Gemini
    gemini_messages = [
        types.Content(
            role="user",
            parts=[types.Part.from_text(text=SYSTEM_INSTRUCTIONS)]
        )
    ]
    
    # Append the conversation history
    for i, msg in enumerate(conversation_history):
        role = "user" if i % 2 == 0 else "model"
        gemini_messages.append(
            types.Content(
                role=role,
                parts=[types.Part.from_text(text=msg)]
            )
        )
        
    # Start the ReAct loop
    max_steps = 10
    current_step = 0
    
    log_fn({"event": "agent_start", "conversation_history": conversation_history})
    
    while current_step < max_steps:
        current_step += 1
        log_fn({"event": "llm_call_start", "step": current_step})
        
        try:
            response = client.models.generate_content(
                model=MODEL_NAME,
                contents=gemini_messages,
            )
            response_text = response.text
        except Exception as e:
            err_msg = f"Gemini API Call failed: {str(e)}"
            log_fn({"event": "error", "message": err_msg, "traceback": traceback.format_exc()})
            return {"error": err_msg}
            
        log_fn({"event": "llm_call_end", "step": current_step, "response": response_text})
        
        # Check for Python code block
        python_code = extract_code_block(response_text, "python")
        if python_code:
            log_fn({"event": "code_execution_start", "code": python_code})
            stdout, stderr, success = execute_python_code(python_code)
            log_fn({
                "event": "code_execution_end",
                "stdout": stdout,
                "stderr": stderr,
                "success": success
            })
            
            # Feed code and execution output back into the message history
            # We must represent this as a model turn (the code output suggestion) followed by a user turn (the output)
            gemini_messages.append(
                types.Content(
                    role="model",
                    parts=[types.Part.from_text(text=response_text)]
                )
            )
            
            feedback_prompt = f"Execution output:\n---\nStdout:\n{stdout}\n\nStderr:\n{stderr}\n---\nPlease proceed."
            gemini_messages.append(
                types.Content(
                    role="user",
                    parts=[types.Part.from_text(text=feedback_prompt)]
                )
            )
            continue
            
        # Check for JSON answer block
        json_data = extract_json_block(response_text)
        if json_data and "answer" in json_data:
            log_fn({"event": "agent_success", "answer": json_data["answer"]})
            return json_data
            
        # If no code block and no valid JSON answer, ask the model to format it
        gemini_messages.append(
            types.Content(
                role="model",
                parts=[types.Part.from_text(text=response_text)]
            )
        )
        format_prompt = "I did not detect any python code block or a valid JSON block containing an 'answer' key. If you have the final answer, please reply with a single JSON block: ```json\n{\n  \"answer\": <answer>\n}\n```. If you need to write more python code to solve it, output a ```python code block."
        gemini_messages.append(
            types.Content(
                role="user",
                parts=[types.Part.from_text(text=format_prompt)]
            )
        )
        
    err_msg = "ReAct loop reached maximum step limit without yielding an answer."
    log_fn({"event": "agent_failure", "reason": err_msg})
    return {"error": err_msg}
