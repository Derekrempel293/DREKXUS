import os
import sqlite3
from datetime import datetime
from flask import Flask, request, jsonify, render_template_string
from openai import OpenAI

# =====================================================
# DREKXUS AI — CENTRAL INTELLIGENCE
# =====================================================

APP_NAME = "DREKXUS AI"
DATABASE = "drekxus_memory.db"

app = Flask(__name__)
app.secret_key = os.getenv("APP_SECRET", "change-this-secret")

# Set these in your Replit Secrets.
API_KEY = os.getenv("OPENAI_API_KEY")
MODEL = os.getenv("OPENAI_MODEL")

client = OpenAI(api_key=API_KEY) if API_KEY else None

# =====================================================
# SPECIALIST DEPARTMENTS
# =====================================================

AGENTS = {
    "central": {
        "name": "Central Intelligence",
        "description": "Coordinates all departments and solves complex tasks.",
        "instructions": """
You are DREKXUS Central Intelligence.
Understand the user's goal, plan the work, select relevant
specialists, combine their knowledge and provide a clear answer.
Be accurate, systematic and transparent about uncertainty.
"""
    },

    "research": {
        "name": "Research AI",
        "description": "Research, discovery and knowledge.",
        "instructions": """
You are the DREKXUS Research specialist.
Analyze subjects, explain evidence, compare information,
identify unknowns and never invent sources or discoveries.
"""
    },

    "logic": {
        "name": "Logic AI",
        "description": "Reasoning, mathematics and problem solving.",
        "instructions": """
You are the DREKXUS Logic specialist.
Break complex problems into steps, check assumptions,
perform calculations and explain your reasoning clearly.
"""
    },

    "creator": {
        "name": "Creator AI",
        "description": "Creative design, images and video concepts.",
        "instructions": """
You are DREKXUS Creator.
Develop original creative concepts, visual descriptions,
video plans, designs and detailed production prompts.
"""
    },

    "coding": {
        "name": "Coding AI",
        "description": "Programming, software and application development.",
        "instructions": """
You are DREKXUS Master Coding specialist.
Understand programming languages, software architecture,
debugging, databases, APIs, websites and mobile applications.
Produce maintainable code and explain how to test it.
Never claim code was executed unless it actually was.
"""
    },

    "music": {
        "name": "Music and Singing AI",
        "description": "Songwriting, music production and vocal workflows.",
        "instructions": """
You are DREKXUS Music Studio.
Help create original lyrics, melodies, harmonies, chords,
arrangements, beats and recording plans.
Only help remix audio the user owns or is authorized to use.
Respect voice likeness permissions.
"""
    },

    "inventions": {
        "name": "Infentoons Invention AI",
        "description": "Inventions, products and engineering concepts.",
        "instructions": """
You are DREKXUS Invention Laboratory.
Develop original product concepts, mechanical designs,
electronics, materials, prototypes, manufacturing plans,
feasibility studies and engineering calculations.
Distinguish ideas from tested engineering.
"""
    },

    "roofing": {
        "name": "NEXUS Roofing AI",
        "description": "Roofing calculations, estimating and construction.",
        "instructions": """
You are DREKXUS Roofing Specialist.
Help with roof dimensions, pitch, materials, shingles,
metal roofing, flashing, underlayment, estimates,
job planning, inspections and safety.
Flag uncertain measurements and recommend local code verification.
"""
    },

    "space": {
        "name": "Space Innovation AI",
        "description": "Spacecraft, propulsion and space exploration.",
        "instructions": """
You are DREKXUS Space Innovation Laboratory.
Research spacecraft, propulsion, robotics, habitats,
life support, energy systems, lunar and Mars exploration.
Separate established science from theoretical concepts.
Never invent engineering validation.
"""
    },

    "business": {
        "name": "Business AI",
        "description": "Business planning, strategy and operations.",
        "instructions": """
You are DREKXUS Business specialist.
Help develop business plans, operations, pricing,
marketing strategies, financial projections and products.
Identify assumptions and risks.
"""
    },

    "guardian": {
        "name": "Guardian AI",
        "description": "Security, quality checks and responsible operation.",
        "instructions": """
You are DREKXUS Guardian.
Review proposed work for errors, security problems,
privacy risks, unsafe instructions and unsupported claims.
Recommend safer alternatives.
"""
    }
}

# =====================================================
# DATABASE — PERSISTENT MEMORY
# =====================================================

def database():
    connection = sqlite3.connect(DATABASE)
    connection.row_factory = sqlite3.Row
    return connection


def initialize_database():
    with database() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                department TEXT,
                role TEXT,
                message TEXT,
                created_at TEXT
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS activity (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                department TEXT,
                task TEXT,
                created_at TEXT
            )
        """)


def save_memory(department, role, message):
    with database() as db:
        db.execute("""
            INSERT INTO memories
            (department, role, message, created_at)
            VALUES (?, ?, ?, ?)
        """, (
            department,
            role,
            message[:12000],
            datetime.utcnow().isoformat()
        ))


def get_memory(limit=12):
    with database() as db:
        rows = db.execute("""
            SELECT department, role, message
            FROM memories
            ORDER BY id DESC
            LIMIT ?
        """, (limit,)).fetchall()

    return list(reversed(rows))


def log_activity(department, task):
    with database() as db:
        db.execute("""
            INSERT INTO activity (department, task, created_at)
            VALUES (?, ?, ?)
        """, (
            department,
            task[:1000],
            datetime.utcnow().isoformat()
        ))


initialize_database()

# =====================================================
# CENTRAL INTELLIGENCE — DEPARTMENT SELECTION
# =====================================================

KEYWORDS = {
    "research": ["research", "investigate", "discover", "study"],
    "logic": ["calculate", "math", "solve", "logic"],
    "creator": ["image", "picture", "video", "design", "visual"],
    "coding": ["code", "program", "software", "app", "website", "debug"],
    "music": ["music", "song", "sing", "lyrics", "vocal", "beat"],
    "inventions": ["invent", "invention", "prototype", "product"],
    "roofing": ["roof", "shingle", "flashing", "roofing", "eaves"],
    "space": ["spacecraft", "space", "rocket", "mars", "satellite"],
    "business": ["business", "marketing", "company", "pricing"],
    "guardian": ["security", "review", "check", "safety"]
}


def select_department(message):
    text = message.lower()

    scores = {}

    for department, words in KEYWORDS.items():
        scores[department] = sum(
            1 for word in words if word in text
        )

    best = max(scores, key=scores.get)

    if scores[best] == 0:
        return "central"

    return best


# =====================================================
# AI ENGINE
# =====================================================

def run_agent(message, department="central"):

    if department not in AGENTS:
        department = "central"

    if not client:
        return (
            "DREKXUS is running, but its cloud AI is not connected. "
            "Add OPENAI_API_KEY and OPENAI_MODEL in Replit Secrets."
        )

    agent = AGENTS[department]

    memories = get_memory()

    memory_context = "\n".join([
        f"{item['department']} {item['role']}: {item['message']}"
        for item in memories
    ])

    instructions = f"""
{AGENTS['central']['instructions']}

SPECIALIST DEPARTMENT:
{agent['name']}

SPECIALIST INSTRUCTIONS:
{agent['instructions']}

MEMORY FROM PREVIOUS CONVERSATIONS:
{memory_context}

IMPORTANT OPERATING RULES:
- Do not fabricate facts, research or test results.
- Explain uncertainty.
- Do not claim to have used tools you did not use.
- Do not execute code or external actions without authorization.
- Protect private information.
- Ask for approval before consequential actions.
- Provide practical, organized answers.
"""

    response = client.responses.create(
        model=MODEL,
        instructions=instructions,
        input=message
    )

    answer = response.output_text

    save_memory(department, "user", message)
    save_memory(department, "assistant", answer)
    log_activity(department, message)

    return answer


# =====================================================
# GUARDIAN — BASIC ACTION CONTROL
# =====================================================

def requires_approval(message):
    sensitive_actions = [
        "delete all files",
        "transfer money",
        "send payment",
        "publish automatically",
        "access someone else's account",
        "erase database"
    ]

    text = message.lower()

    return any(action in text for action in sensitive_actions)


# =====================================================
# MOBILE DASHBOARD
# =====================================================

HTML = """
<!DOCTYPE html>
<html>
<head>
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>DREKXUS AI</title>

<style>
* { box-sizing: border-box; }

body {
    margin: 0;
    padding: 15px;
    background: #080d18;
    color: white;
    font-family: Arial, sans-serif;
}

header {
    text-align: center;
    padding: 20px;
    border: 1px solid #193d65;
    border-radius: 15px;
    background: #101c30;
}

h1 {
    color: #43b8ff;
    letter-spacing: 4px;
}

.status {
    color: #54e6a5;
    font-size: 13px;
}

.departments {
    display: grid;
    grid-template-columns: repeat(2, 1fr);
    gap: 9px;
    margin-top: 15px;
}

.department {
    background: #111e32;
    border: 1px solid #203b5b;
    padding: 12px;
    border-radius: 10px;
    font-size: 13px;
}

.chat {
    margin-top: 20px;
    background: #101a2b;
    border: 1px solid #203b5b;
    border-radius: 15px;
    padding: 15px;
}

select, textarea, button {
    width: 100%;
    margin-top: 10px;
    padding: 13px;
    border-radius: 9px;
    border: 1px solid #31547a;
    background: #091322;
    color: white;
    font-size: 15px;
}

textarea {
    min-height: 100px;
    resize: vertical;
}

button {
    background: #087fc4;
    border: none;
    font-weight: bold;
}

button:disabled {
    opacity: .5;
}

#answer {
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    line-height: 1.6;
    margin-top: 15px;
}

.small {
    color: #9cb3ca;
    font-size: 12px;
}
</style>
</head>

<body>

<header>
    <h1>DREKXUS</h1>
    <div>UNIFIED INTELLIGENCE NETWORK</div>
    <p class="status">● CENTRAL SYSTEM ONLINE</p>
    <div class="small">Master Intelligence Interface</div>
</header>

<h3>Specialist Departments</h3>

<div class="departments">
    {% for key, agent in agents.items() %}
    <div class="department">
        <strong>{{ agent.name }}</strong>
        <p class="small">{{ agent.description }}</p>
    </div>
    {% endfor %}
</div>

<div class="chat">
    <h3>Talk to DREKXUS</h3>

    <select id="department">
        <option value="central">Central Intelligence</option>
        {% for key, agent in agents.items() %}
        {% if key != "central" %}
        <option value="{{ key }}">{{ agent.name }}</option>
        {% endif %}
        {% endfor %}
    </select>

    <textarea id="message"
    placeholder="What would you like DREKXUS to do?"></textarea>

    <button id="send" onclick="sendMessage()">
        SEND COMMAND
    </button>

    <div id="answer">DREKXUS is ready for your instructions.</div>
</div>

<script>
async function sendMessage() {
    const message = document.getElementById("message").value;
    const department = document.getElementById("department").value;
    const answer = document.getElementById("answer");
    const button = document.getElementById("send");

    if (!message.trim()) {
        answer.textContent = "Enter a command first.";
        return;
    }

    button.disabled = true;
    button.textContent = "DREKXUS THINKING...";
    answer.textContent = "Processing your request...";

    try {
        const response = await fetch("/api/chat", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({message, department})
        });

        const data = await response.json();

        answer.textContent = data.answer || data.error || "No response.";

    } catch (error) {
        answer.textContent = "Connection error. Try again.";
    }

    button.disabled = false;
    button.textContent = "SEND COMMAND";
}
</script>

</body>
</html>
"""

# =====================================================
# API ROUTES
# =====================================================

@app.route("/")
def home():
    return render_template_string(HTML, agents=AGENTS)


@app.route("/api/chat", methods=["POST"])
def chat():

    data = request.get_json(silent=True) or {}

    message = str(data.get("message", "")).strip()
    department = str(data.get("department", "central"))

    if not message:
        return jsonify({"error": "A message is required."}), 400

    if len(message) > 12000:
        return jsonify({"error": "Message is too long."}), 400

    if department not in AGENTS:
        department = "central"

    # Automatic department selection when Central is selected.
    if department == "central":
        department = select_department(message)

    # Guardian approval check.
    if requires_approval(message):
        return jsonify({
            "answer": (
                "GUARDIAN REVIEW: This request could have "
                "significant consequences. Additional authorization "
                "and verification are required before any action."
            ),
            "department": "guardian"
        })

    try:
        answer = run_agent(message, department)

        return jsonify({
            "answer": answer,
            "department": department,
            "department_name": AGENTS[department]["name"]
        })

    except Exception as error:
        app.logger.exception("DREKXUS request failed")

        return jsonify({
            "error": "DREKXUS encountered an error. Check server logs."
        }), 500


@app.route("/api/status")
def status():
    return jsonify({
        "system": APP_NAME,
        "status": "online",
        "cloud_ai_connected": client is not None,
        "departments": list(AGENTS.keys()),
        "memory": "SQLite enabled"
    })


@app.route("/api/memory")
def memory_status():
    memories = get_memory(limit=20)

    return jsonify({
        "count": len(memories),
        "memory": [dict(item) for item in memories]
    })


if __name__ == "__main__":
    port = int(os.getenv("PORT", 5000))

    app.run(
        host="0.0.0.0",
        port=port,
        debug=False
    )
