import os
import json
import anthropic
from flask import Flask, render_template, request, jsonify
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)

# Load today's news context on startup
NEWS_CONTEXT = ""


def load_news_context():
    global NEWS_CONTEXT
    news_file = os.path.join(os.path.dirname(__file__), "today_news.json")
    if os.path.exists(news_file):
        with open(news_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        parts = []
        parts.append(f"Date: {data.get('date', 'Unknown')}")
        parts.append(f"\n=== AI Summary ===\n{data.get('ai_summary', '')}")
        parts.append("\n=== News Articles ===")
        for article in data.get("articles", []):
            parts.append(
                f"\nTitle: {article['title']}\n"
                f"Published: {article['published']}\n"
                f"Key Points: {'; '.join(article['bullets'])}"
            )
        if data.get("leader_articles"):
            parts.append("\n=== AI Leader Social Media Coverage ===")
            for article in data["leader_articles"]:
                parts.append(
                    f"\nTitle: {article['title']}\n"
                    f"Published: {article['published']}\n"
                    f"Key Points: {'; '.join(article['bullets'])}"
                )
        NEWS_CONTEXT = "\n".join(parts)
    else:
        NEWS_CONTEXT = "No news data available for today."


# Store conversation history per session (simple in-memory store)
conversations = {}


@app.route("/")
def index():
    return render_template("chat.html")


@app.route("/api/chat", methods=["POST"])
def chat():
    data = request.get_json()
    user_message = data.get("message", "").strip()
    session_id = data.get("session_id", "default")

    if not user_message:
        return jsonify({"error": "Empty message"}), 400

    # Get or create conversation history
    if session_id not in conversations:
        conversations[session_id] = []
    history = conversations[session_id]

    # Add user message to history
    history.append({"role": "user", "content": user_message})

    # Build system prompt with news context
    system_prompt = f"""You are an AI news analyst assistant. You have access to today's AI news and can answer questions about it. You can also answer general questions about the AI industry.

Here is today's news context:

{NEWS_CONTEXT}

Instructions:
- When asked about today's news, reference specific articles and provide insightful analysis.
- When asked general AI questions, provide helpful and accurate answers.
- Keep responses concise but informative.
- Use markdown formatting for readability."""

    client = anthropic.Anthropic()
    response = client.messages.create(
        model="claude-sonnet-4-5-20250929",
        max_tokens=1024,
        system=system_prompt,
        messages=history,
    )

    assistant_message = response.content[0].text
    history.append({"role": "assistant", "content": assistant_message})

    # Keep conversation history manageable (last 20 messages)
    if len(history) > 20:
        conversations[session_id] = history[-20:]

    return jsonify({"response": assistant_message})


def start_server():
    load_news_context()
    print("\n" + "=" * 50)
    print("Dig More chatbot is running!")
    print("Open http://localhost:5000 in your browser")
    print("Press Ctrl+C to stop")
    print("=" * 50 + "\n")
    app.run(host="127.0.0.1", port=5000, debug=False)


if __name__ == "__main__":
    start_server()
