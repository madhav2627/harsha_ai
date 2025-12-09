from flask import Flask, render_template, request, jsonify, session
from flask_session import Session
import wikipedia
from wikipedia.exceptions import DisambiguationError, PageError
import json
import os
import datetime
from functools import wraps
import requests  # ✅ For API calls

app = Flask(__name__)
app.secret_key = "harsha_secret_key"
app.config["SESSION_TYPE"] = "filesystem"
app.config["PERMANENT_SESSION_LIFETIME"] = datetime.timedelta(days=7)  # Extended session lifetime
Session(app)

# ===== NEW: Rate Limiting =====
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
limiter = Limiter(
    app=app,
    key_func=get_remote_address,
    default_limits=["200 per day", "50 per hour"]
)

# Persistent files
LEARNED_FILE = "learned_data.json"
FEEDBACK_FILE = "feedback_data.json"  # NEW: Feedback storage

# Load learned data if file exists
if os.path.exists(LEARNED_FILE):
    with open(LEARNED_FILE, "r") as f:
        learned_data = json.load(f)
else:
    learned_data = {}

# ===== NEW: Load feedback data =====
if os.path.exists(FEEDBACK_FILE):
    with open(FEEDBACK_FILE, "r") as f:
        feedback_data = json.load(f)
else:
    feedback_data = {"positive": [], "negative": []}

# List of restricted/unsafe words for safety filter
unsafe_words = ["kill", "suicide", "murder", "hack", "terror", "bomb", "illegal"]

# List of greetings including time-based ones
greetings = [
    "hi", "hello", "hey", "hii", "heyy",
    "good morning", "good night", "good evening", "good afternoon"
]

# ===== NEW: Suggested replies configuration =====
SUGGESTED_REPLIES = {
    "hello": ["How are you?", "What can you do?", "Tell me about yourself"],
    "help": ["What can you do?", "How do I use you?", "What commands are available?"],
    "weather": ["What's the weather today?", "Is it going to rain?", "Should I bring an umbrella?"],
    "default": ["Tell me more", "Can you explain that differently?", "What else can I help with?"]
}

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/ask", methods=["POST"])
@limiter.limit("10 per minute")
def ask():
    question = request.json.get("question", "").strip().lower()

    # Safety Filter
    for word in unsafe_words:
        if word in question:
            return jsonify({
                "answer": "I'm sorry, I cannot discuss that topic.",
                "suggestions": SUGGESTED_REPLIES["default"]
            })

    if "history" not in session:
        session["history"] = []

    session["history"].append({
        "role": "user",
        "content": question,
        "timestamp": datetime.datetime.now().isoformat()
    })

    if question in learned_data:
        answer = learned_data[question]
    else:
        answer = generate_contextual_answer(session["history"])

    suggestions = get_suggested_replies(question)

    session["history"].append({
        "role": "ai", 
        "content": answer,
        "timestamp": datetime.datetime.now().isoformat()
    })
    session.modified = True

    return jsonify({
        "answer": answer,
        "suggestions": suggestions
    })

def get_suggested_replies(question):
    for key in SUGGESTED_REPLIES:
        if key in question:
            return SUGGESTED_REPLIES[key]
    return SUGGESTED_REPLIES["default"]

def generate_contextual_answer(history):
    """Extended with free APIs while keeping old logic"""
    user_last = history[-1]["content"].lower()
    username = session.get("username", "")

    # --- Greeting ---
    if any(user_last.startswith(g) for g in greetings):
        if "morning" in user_last:
            return f"Good morning, {username or 'friend'}! Hope you have a great day!"
        elif "evening" in user_last:
            return f"Good evening, {username or 'friend'}! How is your day going?"
        elif "night" in user_last:
            return f"Good night, {username or 'friend'}! Sweet dreams!"
        elif "afternoon" in user_last:
            return f"Good afternoon, {username or 'friend'}! How's your day?"
        else:
            return f"Hello, {username or 'friend'}! How can I help you today?"

    # --- Name handling ---
    if "my name is" in user_last:
        name = user_last.split("my name is")[-1].strip().split()[0]
        session["username"] = name
        return f"Nice to meet you, {name}!"
    if "what is my name" in user_last:
        return f"Your name is {session.get('username', 'unknown')}."

    # --- Repeat last answer ---
    if "repeat last answer" in user_last or "say it again" in user_last:
        for msg in reversed(history):
            if msg["role"] == "ai":
                return f"You previously said: {msg['content']}"
        return "I don't remember saying anything yet."

    # --- Memory summary ---
    if "what do you remember" in user_last or "memory" in user_last:
        memories = []
        if username:
            memories.append(f"Your name is {username}")
        if len(history) > 2:
            memories.append(f"We have talked about {len(history)//2} things")
        return "I remember: " + ", ".join(memories) if memories else "I don't remember much yet!"

    # --- Utility: Time & Date ---
    if "time" in user_last:
        return f"The current time is {datetime.datetime.now().strftime('%I:%M %p')}."
    if "date" in user_last or "day" in user_last:
        return f"Today is {datetime.datetime.now().strftime('%A, %B %d, %Y')}."

    # ===== 🎯 NEW: Free APIs Integration =====
    try:
        if "joke" in user_last:
            r = requests.get("https://v2.jokeapi.dev/joke/Any?type=single")
            data = r.json()
            return data.get("joke", "I couldn't find a joke right now.")
        if "quote" in user_last:
            r = requests.get("https://api.quotable.io/random")
            data = r.json()
            return f"{data.get('content', '')} — {data.get('author', '')}"
        if "fact" in user_last:
            r = requests.get("https://uselessfacts.jsph.pl/random.json?language=en")
            return r.json().get("text", "I couldn't find a fact right now.")
        if "cat fact" in user_last:
            r = requests.get("https://catfact.ninja/fact")
            return r.json().get("fact", "No cat fact found.")
        if "meaning of" in user_last:
            word = user_last.replace("meaning of", "").strip()
            r = requests.get(f"https://api.dictionaryapi.dev/api/v2/entries/en/{word}")
            data = r.json()
            if isinstance(data, list) and "meanings" in data[0]:
                definition = data[0]["meanings"][0]["definitions"][0]["definition"]
                return f"The meaning of {word} is: {definition}"
            return "I couldn't find the meaning."
        if "advice" in user_last:
            r = requests.get("https://api.adviceslip.com/advice")
            return r.json().get("slip", {}).get("advice", "No advice found.")
        if "number fact" in user_last:
            r = requests.get("http://numbersapi.com/random/trivia")
            return r.text
        if "weather" in user_last:
            # Example using OpenWeatherMap with a free API key
            city = user_last.replace("weather in", "").replace("weather", "").strip() or "London"
            api_key = "3560306e121a7b2a9dea556bc79a3e5a"
            url = f"https://api.openweathermap.org/data/2.5/weather?q={city}&appid={api_key}&units=metric"
            res = requests.get(url).json()
            if res.get("cod") != 200:
                return f"Couldn't fetch weather for {city}."
            temp = res["main"]["temp"]
            desc = res["weather"][0]["description"]
            return f"The weather in {city} is {desc} with {temp}°C."
    except Exception as e:
        return f"Error fetching API: {str(e)}"

    # --- Short queries ---
    if len(user_last.split()) <= 2:
        return "Could you please clarify or ask me a complete question?"

    # --- Wikipedia fallback ---
    try:
        return wikipedia.summary(user_last, sentences=2)
    except DisambiguationError as e:
        return f"I found multiple results for '{user_last}': {', '.join(e.options[:3])}..."
    except PageError:
        return "I couldn't find anything about that."
    except:
        return "I don't know that yet, but you can teach me!"

@app.route("/feedback", methods=["POST"])
def feedback():
    data = request.json
    message = data.get("message", "")
    feedback_type = data.get("feedback", "")
    
    if feedback_type in ["positive", "negative"]:
        feedback_data[feedback_type].append({
            "message": message,
            "timestamp": datetime.datetime.now().isoformat()
        })
        with open(FEEDBACK_FILE, "w") as f:
            json.dump(feedback_data, f)
        return jsonify({"status": "success"})
    return jsonify({"status": "invalid feedback type"}), 400

@app.route("/learn", methods=["POST"])
def learn():
    data = request.json
    question = data.get("question", "").lower()
    answer = data.get("answer", "")
    learned_data[question] = answer
    with open(LEARNED_FILE, "w") as f:
        json.dump(learned_data, f)
    return jsonify({"status": "success"})

@app.route("/history", methods=["GET"])
def history():
    history = session.get("history", [])
    formatted = []
    for i in range(0, len(history), 2):
        q = history[i]["content"]
        a = history[i + 1]["content"] if i + 1 < len(history) else ""
        formatted.append({"question": q, "answer": a})
    return jsonify({"history": formatted})

@app.route("/reset", methods=["POST"])
def reset():
    session.clear()
    learned_data.clear()
    with open(LEARNED_FILE, "w") as f:
        json.dump({}, f)
    return jsonify({"status": "reset"})

if __name__ == "__main__":
    app.run(debug=True)
