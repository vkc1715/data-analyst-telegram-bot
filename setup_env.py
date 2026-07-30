import os
import getpass

def main():
    print("--- Secure Environment Setup (Home Directory) ---")
    gemini_key = getpass.getpass("Enter GEMINI_API_KEY (typing hidden): ")
    bot_token = getpass.getpass("Enter TELEGRAM_BOT_TOKEN (typing hidden): ")
    
    # Resolve the absolute path of the home directory .env file
    env_path = os.path.expanduser("~/.env")
    
    with open(env_path, "w", encoding="utf-8") as f:
        f.write(f"GEMINI_API_KEY={gemini_key}\n")
        f.write(f"TELEGRAM_BOT_TOKEN={bot_token}\n")
    print(f"\nSaved credentials to {env_path} successfully.")

if __name__ == "__main__":
    main()
