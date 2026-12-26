import os
from sqlalchemy import create_engine, text
from datetime import datetime
from flask import Flask, request, jsonify, render_template_string
from openai import OpenAI

# =====================================================
# DREKXUS AI — CENTRAL INTELLIGENCE
# =====================================================

APP_NAME = "DREKXUS AI"
# Persistent memory: Neon Postgres via DATABASE_URL (Vercel Storage).
# /tmp SQLite is only a boot fallback and is NOT persistent on Vercel.
DATABASE_URL = os.getenv("DATABASE_URL", "")
PERSISTENT_DB = bool(DATABASE_URL)
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = "postgresql+psycopg://" + DATABASE_URL[len("postgres://"): ]
elif DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = "postgresql+psycopg://" + DATABASE_URL[len("postgresql://"): ]
engine = create_engine(DATABASE_URL or "sqlite:////tmp/drekxus_memory.db", pool_pre_ping=True)
DB_READY = False

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024
app.secret_key = os.getenv("APP_SECRET") or os.urandom(32).hex()

# Gemini free key: Drek pastes GEMINI_API_KEY server-side only in Vercel Environment Variables. Never in code or the browser.
API_KEY = os.getenv("GEMINI_API_KEY")
MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

client = (
    OpenAI(
        api_key=API_KEY,
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
    )
    if API_KEY
    else None
)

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

def initialize_database():
    global DB_READY
    if DB_READY:
        return True
    id_type = "SERIAL PRIMARY KEY" if PERSISTENT_DB else "INTEGER PRIMARY KEY AUTOINCREMENT"
    try:
        with engine.begin() as db:
            db.execute(text(f"CREATE TABLE IF NOT EXISTS memories (id {id_type}, department TEXT NOT NULL, role TEXT NOT NULL, message TEXT NOT NULL, created_at TEXT NOT NULL)"))
            db.execute(text(f"CREATE TABLE IF NOT EXISTS activity_log (id {id_type}, department TEXT NOT NULL, event TEXT NOT NULL, created_at TEXT NOT NULL)"))
        DB_READY = True
    except Exception as error:
        print(f"Database initialization failed: {error}")
        DB_READY = False
    return DB_READY


def save_memory(department, role, message):
    if not initialize_database():
        return False
    try:
        with engine.begin() as db:
            db.execute(text("INSERT INTO memories (department, role, message, created_at) VALUES (:department, :role, :message, :created_at)"), {"department": department, "role": role, "message": message, "created_at": datetime.utcnow().isoformat()})
        return True
    except Exception as error:
        print(f"Memory save failed: {error}")
        return False


def get_memory(limit=20):
    if not initialize_database():
        return []
    try:
        with engine.connect() as db:
            rows = db.execute(text("SELECT department, role, message, created_at FROM memories ORDER BY id DESC LIMIT :limit"), {"limit": limit}).mappings().fetchall()
        return [dict(row) for row in reversed(rows)]
    except Exception as error:
        print(f"Memory read failed: {error}")
        return []


def count_memory():
    if not initialize_database():
        return 0
    try:
        with engine.connect() as db:
            return int(db.execute(text("SELECT COUNT(*) FROM memories")).scalar() or 0)
    except Exception:
        return 0


def log_activity(department, event):
    if not initialize_database():
        return
    try:
        with engine.begin() as db:
            db.execute(text("INSERT INTO activity_log (department, event, created_at) VALUES (:department, :event, :created_at)"), {"department": department, "event": event, "created_at": datetime.utcnow().isoformat()})
    except Exception as error:
        print(f"Activity log failed: {error}")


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
        save_memory(department, "user", message)
        log_activity(department, message)
        return (
            "DREKXUS is running, but Gemini is not connected yet. "
            "Drek: paste GEMINI_API_KEY (free Google AI Studio key) in Vercel Settings, Environment Variables, then redeploy. It stays server-side."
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

    answer = None
    for model_name in dict.fromkeys([MODEL, "gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-helium", "gemini-flash-latest"]):
        try:
            response = client.chat.completions.create(
                model=model_name,
                messages=[
                    dict(role="system", content=instructions),
                    dict(role="user", content=message),
                ],
            )
            answer = (response.choices[0].message.content or "").strip()
            if answer:
                break
        except Exception as error:
            print(f"Gemini request failed for {model_name}: {error}")
    if not answer:
        save_memory(department, "user", message)
        log_activity(department, message)
        return ("Gemini request failed. Check GEMINI_API_KEY and GEMINI_MODEL in Vercel "
                "and the free-tier quota, then try again.")

    save_memory(department, "user", message)
    save_memory(department, "assistant", answer)
    log_activity(department, message)

    return answer

# =====================================================
# DREKXUS VISION AI
# =====================================================

import base64
import binascii

def analyze_image(message, image_data, department="central"):
    if not client:
        return "Gemini AI is not connected."

    if department not in AGENTS:
        department = "central"

    if not isinstance(image_data, str) or "," not in image_data:
        return "Invalid image upload."

    header, encoded = image_data.split(",", 1)

    allowed_types = {
        "data:image/jpeg;base64": "image/jpeg",
        "data:image/png;base64": "image/png",
        "data:image/webp;base64": "image/webp"
    }

    mime_type = allowed_types.get(header)

    if not mime_type:
        return "Please upload a JPEG, PNG or WebP image."

    try:
        raw_image = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        return "The uploaded image is invalid."

    if not raw_image or len(raw_image) > 5 * 1024 * 1024:
        return "Image must be smaller than 5 MB."

    agent = AGENTS[department]

    instructions = f"""
You are DREKXUS Vision AI.

CENTRAL INTELLIGENCE:
{AGENTS['central']['instructions']}

SPECIALIST:
{agent['name']}
{agent['instructions']}

Analyze the supplied image carefully.
Describe visible details accurately.
Do not invent objects or details that cannot be seen.
Clearly distinguish observations from estimates.
"""

    try:
        response = client.chat.completions.create(
            model=MODEL,
            messages=[
                {"role": "system", "content": instructions},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": message},
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": image_data
                            }
                        }
                    ]
                }
            ]
        )

        answer = (
            response.choices[0].message.content or ""
        ).strip()

        if answer:
            save_memory(department, "user", "[Image analysis] " + message)
            save_memory(department, "assistant", answer)
            log_activity(department, "Image analysis")

            return answer

        return "DREKXUS could not analyze this image."

    except Exception:
        app.logger.exception("Vision AI failed")
        return "Vision AI encountered an error. Check the server logs and Gemini model compatibility."

# =====================================================
# DREKXUS VISION AI
# =====================================================

import base64
import binascii

def analyze_image(message, image_data, department="central"):
    if not client:
        return "Gemini AI is not connected."

    if department not in AGENTS:
        department = "central"

    if not isinstance(image_data, str) or "," not in image_data:
        return "Invalid image upload."

    header, encoded = image_data.split(",", 1)

    allowed_types = {
        "data:image/jpeg;base64": "image/jpeg",
        "data:image/png;base64": "image/png",
        "data:image/webp;base64": "image/webp"
    }

    mime_type = allowed_types.get(header)

    if not mime_type:
        return "Please upload a JPEG, PNG or WebP image."

    try:
        raw_image = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        return "The uploaded image is invalid."

    if not raw_image or len(raw_image) > 5 * 1024 * 1024:
        return "Image must be smaller than 5 MB."

    agent = AGENTS[department]

    instructions = f"""
You are DREKXUS Vision AI.

CENTRAL INTELLIGENCE:
{AGENTS['central']['instructions']}

SPECIALIST:
{agent['name']}
{agent['instructions']}

Analyze the supplied image carefully.
Describe visible details accurately.
Do not invent objects or details that cannot be seen.
Clearly distinguish observations from estimates.
"""

    try:
        response = client.chat.completions.create(
            model=MODEL,
            messages=[
                {"role": "system", "content": instructions},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": message},
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": image_data
                            }
                        }
                    ]
                }
            ]
        )

        answer = (
            response.choices[0].message.content or ""
        ).strip()

        if answer:
            save_memory(department, "user", "[Image analysis] " + message)
            save_memory(department, "assistant", answer)
            log_activity(department, "Image analysis")

            return answer

        return "DREKXUS could not analyze this image."

    except Exception:
        app.logger.exception("Vision AI failed")
        return "Vision AI encountered an error. Check the server logs and Gemini model compatibility."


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
placeholder="Speak or type your instructions to DREKXUS..."></textarea>

<div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:10px;">
    <button type="button" onclick="startVoice()">
        🎤 SPEAK
    </button>

    <button type="button" onclick="stopVoice()">
        ⏹ STOP LISTENING
    </button>
</div>

<input
    id="imageFile"
    type="file"
    accept="image/jpeg,image/png,image/webp"
    capture="environment"
    style="display:none"
    onchange="prepareImage(event)"
>

<button type="button"
onclick="document.getElementById('imageFile').click()">
    📷 UPLOAD PHOTO / CAMERA
</button>

<div id="imagePreview"></div>

<button type="button" onclick="analyzeUploadedImage()">
    🔍 ANALYZE IMAGE
</button>

<button type="button" onclick="speakAnswer()">
    🔊 SPEAK ANSWER
</button>
 </textarea>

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

// =====================================================
// DREKXUS ANDROID VOICE AI
// =====================================================

let drekxusRecognition = null;

function startVoice() {
    const SpeechRecognition =
        window.SpeechRecognition ||
        window.webkitSpeechRecognition;

    if (!SpeechRecognition) {
        alert("Voice recognition is not supported in this browser. Try Chrome on Android.");
        return;
    }

    drekxusRecognition = new SpeechRecognition();
    drekxusRecognition.lang = "en-CA";
    drekxusRecognition.continuous = false;
    drekxusRecognition.interimResults = false;

    drekxusRecognition.onresult = function(event) {
        const spoken = event.results[0][0].transcript;
        document.getElementById("message").value = spoken;
    };

    drekxusRecognition.onerror = function(event) {
        document.getElementById("answer").textContent =
            "Microphone error: " + event.error;
    };

    drekxusRecognition.start();
}

function stopVoice() {
    if (drekxusRecognition) {
        drekxusRecognition.stop();
    }
}

// =====================================================
// DREKXUS SPOKEN RESPONSES
// =====================================================

function speakAnswer() {
    const answer = document.getElementById("answer").textContent;

    if (!("speechSynthesis" in window)) {
        alert("Speech playback is not supported.");
        return;
    }

    window.speechSynthesis.cancel();

    const speech = new SpeechSynthesisUtterance(answer);
    speech.lang = "en-CA";
    speech.rate = 1;
    speech.pitch = 1;

    window.speechSynthesis.speak(speech);
}

// =====================================================
// DREKXUS IMAGE UPLOAD AND ANALYSIS
// =====================================================

let selectedImageData = null;

async function prepareImage(event) {
    const file = event.target.files[0];

    if (!file) return;

    if (!file.type.startsWith("image/")) {
        alert("Please select an image.");
        return;
    }

    try {
        const bitmap = await createImageBitmap(file);

        const maxDimension = 1600;
        const scale = Math.min(
            1,
            maxDimension / Math.max(bitmap.width, bitmap.height)
        );

        const canvas = document.createElement("canvas");

        canvas.width = Math.round(bitmap.width * scale);
        canvas.height = Math.round(bitmap.height * scale);

        const context = canvas.getContext("2d");

        context.fillStyle = "#ffffff";
        context.fillRect(0, 0, canvas.width, canvas.height);
        context.drawImage(
            bitmap, 0, 0, canvas.width, canvas.height
        );

        bitmap.close();

        selectedImageData = canvas.toDataURL(
            "image/jpeg", 0.75
        );

        document.getElementById("imagePreview").innerHTML =
            '<img src="' + selectedImageData +
            '" style="width:100%;max-height:300px;object-fit:contain;border-radius:12px;margin-top:12px;">';

        document.getElementById("answer").textContent =
            "Image ready for DREKXUS Vision AI.";

    } catch (error) {
        selectedImageData = null;
        alert("Could not process this image.");
    }
}

async function analyzeUploadedImage() {
    if (!selectedImageData) {
        alert("Upload a photograph first.");
        return;
    }

    const answer = document.getElementById("answer");
    answer.textContent = "DREKXUS is analyzing your image...";

    const message =
        document.getElementById("message").value.trim() ||
        "Describe this image in detail.";

    try {
        const response = await fetch("/api/vision", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                message: message,
                image: selectedImageData,
                department:
                    document.getElementById("department").value
            })
        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.error || "Image analysis failed.");
        }

        answer.textContent = data.answer || "No analysis returned.";

    } catch (error) {
        answer.textContent = error.message ||
            "Vision AI connection failed.";
    }
}

</script>

</body>
</html>
"""

# =====================================================
# API ROUTES
# =====================================================

@app.route("/api/vision", methods=["POST"])
def vision():

    data = request.get_json(silent=True) or {}

    message = str(data.get("message", "Describe this image.")).strip()
    image_data = data.get("image", "")
    department = str(data.get("department", "central"))

    if not image_data:
        return jsonify({"error": "Please upload an image."}), 400

    if len(image_data) > 7 * 1024 * 1024:
        return jsonify({"error": "Image upload is too large."}), 413

    if department not in AGENTS:
        department = "central"

    if department == "central":
        department = select_department(message)

    answer = analyze_image(message, image_data, department)

    return jsonify({
        "answer": answer,
        "department": department,
        "department_name": AGENTS[department]["name"]
    })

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
        "ai_provider": "Google Gemini (OpenAI-compatible)",
        "model": MODEL if client else None,
        "database_connected": initialize_database(),
        "memory_persistent": PERSISTENT_DB,
        "memory_count": count_memory(),
        "memory": "Neon Postgres (persistent)" if PERSISTENT_DB else "SQLite /tmp fallback (not persistent)"
    })


@app.route("/api/memory")
def memory_status():

    return jsonify({
        "count": count_memory(),
        "persistent": PERSISTENT_DB,
        "database_connected": initialize_database(),
        "memory": "Contents are not exposed publicly; DREKXUS uses them in chat."
    })


if __name__ == "__main__":
    port = int(os.getenv("PORT", 5000))

    app.run(
        host="0.0.0.0",
        port=port,
        debug=False
    )
