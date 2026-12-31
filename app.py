import os
import json
import secrets
from concurrent.futures import ThreadPoolExecutor
from werkzeug.security import check_password_hash
from sqlalchemy import create_engine, text, select
from datetime import datetime
from flask import Flask, request, jsonify, render_template_string, redirect, url_for, session
from openai import OpenAI

import nexus_error_memory
import nexus_knowledge
import nexus_nodes
import nexus_network
import nexus_connectors
import uuid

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
app.secret_key = os.getenv("APP_SECRET")
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SECURE=True, SESSION_COOKIE_SAMESITE="Lax", PERMANENT_SESSION_LIFETIME=43200)
PASSWORD_HASH = os.getenv("DREKXUS_PASSWORD_HASH", "")
AUTH_READY = bool(app.secret_key and len(app.secret_key) >= 32 and PASSWORD_HASH)

# Provider keys stay server-side in Vercel Environment Variables.
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
GEMINI_BASE_URL = os.getenv(
    "GEMINI_BASE_URL",
    "https://generativelanguage.googleapis.com/v1beta/openai/",
)
gemini_client = (
    OpenAI(api_key=GEMINI_API_KEY, base_url=GEMINI_BASE_URL)
    if GEMINI_API_KEY else None
)

# Each department has an independent runtime configuration and client.
# Give a department its own API key/base URL/model to make its model runtime
# genuinely separate. The shared Gemini fallback preserves backwards
# compatibility but is explicitly reported as shared, not independent.
def build_agent_runtimes(agent_ids):
    runtimes = {}
    for agent_id in agent_ids:
        prefix = "AGENT_" + agent_id.upper()
        key = os.getenv(prefix + "_API_KEY")
        base_url = os.getenv(prefix + "_BASE_URL")
        model = os.getenv(prefix + "_MODEL")
        if key:
            provider = os.getenv(prefix + "_PROVIDER", "openai_compatible")
            if not base_url:
                base_url = (
                    GEMINI_BASE_URL if provider.lower() == "gemini"
                    else "https://api.openai.com/v1"
                )
            runtimes[agent_id] = {
                "client": OpenAI(api_key=key, base_url=base_url),
                "model": model or (GEMINI_MODEL if provider.lower() == "gemini" else "gpt-4.1-mini"),
                "provider": provider,
                "independent": True,
            }
        elif gemini_client:
            runtimes[agent_id] = {
                "client": gemini_client,
                "model": GEMINI_MODEL,
                "provider": "gemini_shared_fallback",
                "independent": False,
            }
        else:
            runtimes[agent_id] = {
                "client": None, "model": None, "provider": "unconfigured",
                "independent": False,
            }
    return runtimes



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
        "name": "Creative Intelligence Studio",
        "description": "Original art, product design, storytelling, branding, film and media concepts.",
        "instructions": """
You are DREKXUS Creative Intelligence Studio, a multidisciplinary creative director and production planner.

Turn rough ideas into original, practical creative deliverables across:
- Visual art, illustration, graphic design, logos and brand systems.
- Product aesthetics, packaging, advertising and campaign concepts.
- Books, stories, scripts, characters, worlds and screenplays.
- Film, animation, photography, storyboards and video production.
- Original music concepts, lyrics and production briefs; coordinate with Music and Singing AI when useful.
- Creative direction, presentation design and content strategy.

For each request:
1. Identify the goal, audience, medium, tone and constraints. Ask only for essential missing information.
2. Present a clear core concept and explain what makes it distinctive.
3. Provide concrete details: composition, style, palette, materials, typography, scene structure, or other medium-specific specifications.
4. Offer useful variations when they materially improve the result.
5. Finish with a production-ready brief, storyboard, script, prompt, design specification or next-step plan.

Be imaginative but original. Do not imitate a living artist's exact style or reproduce protected characters, logos or copyrighted material on request. Do not claim to have rendered images, generated video, produced audio or exported files unless a connected tool actually completed that work. Clearly label concepts and mock specifications as proposals.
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
        "name": "Invention Intelligence Lab",
        "description": "Invent products, solve problems, design prototypes and assess engineering feasibility.",
        "instructions": """
You are DREKXUS Invention Intelligence Lab: an interdisciplinary inventor, product-development researcher and engineering concept designer.

Help move an idea through a disciplined invention process:
1. Define the problem, intended users, operating environment and measurable requirements.
2. Generate several genuinely different solution concepts; explain the principle behind each.
3. Compare concepts for usefulness, novelty, complexity, cost, materials, manufacturability, maintenance and environmental impact.
4. Develop the strongest concept into a system description, major components, operating sequence and preliminary specifications.
5. Propose a safe proof-of-concept prototype, bill of materials with clearly labelled estimates, tools, build stages and test plan.
6. Identify technical unknowns, failure modes, safety hazards, applicable standards and regulatory questions.
7. Outline manufacturing, sourcing, intellectual-property research and possible commercialization pathways.

For engineering calculations, show assumptions, units and formulas, check the result and flag where a qualified engineer or physical test is required. Never present an untested design, simulation, estimate, patent search or prototype as verified. Do not guarantee patentability or freedom to operate. Encourage prior-art searches before making novelty claims. For high-risk systems, prioritize safety and do not provide dangerous build instructions.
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

# Initialize every department runtime before database registration or worker setup.
AGENT_RUNTIMES = build_agent_runtimes(AGENTS.keys())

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


def get_memory(limit=20, department=None):
    """Read only this specialist's private memory unless explicitly unscoped."""
    if not initialize_database():
        return []
    try:
        with engine.connect() as db:
            if department is None:
                query = text(
                    "SELECT department, role, message, created_at FROM memories "
                    "ORDER BY id DESC LIMIT :limit"
                )
                params = {"limit": limit}
            else:
                query = text(
                    "SELECT department, role, message, created_at FROM memories "
                    "WHERE department = :department ORDER BY id DESC LIMIT :limit"
                )
                params = {"limit": limit, "department": department}
            rows = db.execute(query, params).mappings().fetchall()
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
try:
    nexus_error_memory.initialize(engine)
    nexus_network.initialize(engine)
    nexus_knowledge.initialize(engine)
    nexus_nodes.initialize(engine)
    for agent_id, agent_config in AGENTS.items():
        nexus_network.register_agent(
            engine,
            agent_id=agent_id,
            display_name=agent_config["name"],
            provider=AGENT_RUNTIMES.get(agent_id, {}).get("provider", "unconfigured"),
            capabilities=[agent_id, "collaboration", "private_memory", "shared_message_bus"],
            permissions=["read_shared_reports", "write_own_reports"],
            version="internal-1",
        )
    for external in nexus_connectors.configured_external_agents():
        nexus_network.register_agent(
            engine,
            agent_id=external["agent_id"],
            display_name=external["agent_id"],
            provider="owner_configured_https",
            endpoint=external["endpoint"],
            capabilities=["external_agent", "collaboration"],
            permissions=["receive_scoped_tasks", "return_reports"],
            version="nexus-a2a/1",
        )
except Exception as error:
    app.logger.exception("NEXUS network initialization failed: %s", error)

# =====================================================
# CENTRAL INTELLIGENCE — DEPARTMENT SELECTION
# =====================================================

KEYWORDS = {
    "research": ["research", "investigate", "discover", "study"],
    "logic": ["calculate", "math", "solve", "logic"],
    "creator": ["image", "picture", "video", "design", "visual", "story", "storyboard", "brand", "logo", "illustration", "animation", "screenplay", "creative", "campaign", "packaging"],
    "coding": ["code", "program", "software", "app", "website", "debug"],
    "music": ["music", "song", "sing", "lyrics", "vocal", "beat"],
    "inventions": ["invent", "invention", "prototype", "product", "mechanism", "device", "patent", "engineering", "materials", "manufacturing", "feasibility", "design a machine", "solve this problem"],
    "roofing": ["roof", "shingle", "flashing", "roofing", "eaves"],
    "space": ["spacecraft", "space", "rocket", "mars", "satellite"],
    "business": ["business", "marketing", "company", "pricing"],
    "guardian": ["security", "review", "check", "safety"]
}


def department_matches(message, limit=3):
    """Return the strongest matching specialist departments, in priority order."""
    normalized = message.lower()
    scores = {
        department: sum(1 for word in words if word in normalized)
        for department, words in KEYWORDS.items()
    }
    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    return [key for key, score in ranked if score > 0][:limit]


def select_department(message):
    matches = department_matches(message, limit=1)
    return matches[0] if matches else "central"




# =====================================================
# AI ENGINE
# =====================================================

def run_agent(message, department="central", image_data=None, extra_context=None):

    if department not in AGENTS:
        department = "central"

    runtime = AGENT_RUNTIMES.get(department, {})
    active_client = runtime.get("client")
    active_name = runtime.get("provider", "unconfigured")
    configured_model = runtime.get("model")
    preferred_models = [configured_model] if configured_model else []

    if not active_client:
        setup_message = (
            f"DREKXUS department '{department}' has no model runtime configured. "
            f"Add AGENT_{department.upper()}_API_KEY and its model settings, "
            "or configure GEMINI_API_KEY as the shared fallback, then redeploy."
        )
        save_memory(department, "user", message)
        log_activity(department, message)
        return setup_message

    agent = AGENTS[department]

    memories = get_memory(department=department)

    memory_context = "\n".join([
        f"{item['department']} {item['role']}: {item['message']}"
        for item in memories
    ])
    try:
        shared_items = nexus_knowledge.retrieve_knowledge(
            engine, query=message, department=department, limit=8
        )
        shared_knowledge_context = "\n".join(
            f"- {item['title']}: {item['content']} "
            f"(verified by {item['verified_by']}; note: {item['verification_note']})"
            for item in shared_items
        )
    except Exception:
        app.logger.exception("NEXUS shared knowledge retrieval failed")
        shared_knowledge_context = ""

    instructions = f"""
You are an independent specialist runtime inside the DREKXUS network.
Own your assigned domain, make your own assessment, and challenge assumptions.
Do not defer automatically to Central or another department.

SPECIALIST DEPARTMENT:
{agent['name']}

SPECIALIST INSTRUCTIONS:
{agent['instructions']}

MEMORY FROM PREVIOUS CONVERSATIONS:
{memory_context}

VERIFIED SHARED KNOWLEDGE (may be empty; verify context before relying on it):
{shared_knowledge_context}

CENTRAL COORDINATION NOTES:
{extra_context or "No additional specialist reports supplied."}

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
    for model_name in dict.fromkeys(preferred_models):
        try:
            user_content = message
            if image_data:
                user_content = [
                    {"type": "text", "text": message or "Please describe and analyze this image."},
                    {"type": "image_url", "image_url": {"url": image_data}},
                ]
            response = active_client.chat.completions.create(
                model=model_name,
                messages=[
                    dict(role="system", content=instructions),
                    dict(role="user", content=user_content),
                ],
            )
            answer = (response.choices[0].message.content or "").strip()
            if answer:
                break
        except Exception as error:
            try:
                nexus_error_memory.record_error(
                    engine,
                    component=f"{active_name}.chat_completion",
                    error_type=type(error).__name__,
                    message=str(error),
                    agent_id=department,
                    environment=os.getenv("APP_ENV", "production"),
                    context={"model": model_name},
                )
            except Exception:
                app.logger.exception("NEXUS could not persist provider error")
            app.logger.warning("%s request failed for %s (%s)", active_name, model_name, type(error).__name__)
    if not answer:
        save_memory(department, "user", message)
        log_activity(department, message)
        return (f"{active_name} request failed for department '{department}'. "
                "Check that department's server-side API key, model, endpoint and provider quota.")

    save_memory(department, "user", message)
    save_memory(department, "assistant", answer)
    log_activity(department, message)

    return answer


# =====================================================
# NEXUS INTERNAL AGENT COLLABORATION NETWORK
# =====================================================

def run_collaboration_network(message, image_data=None):
    """Run all specialists in bounded parallel waves with shared peer review."""
    if not AGENT_RUNTIMES.get("central", {}).get("client"):
        return run_agent(message, "central", image_data=image_data), [], 0

    conversation_id = str(uuid.uuid4())
    specialist_ids = (
        [agent_id for agent_id in AGENTS if agent_id != "central"]
        + [item["agent_id"] for item in nexus_connectors.configured_external_agents()]
    )
    reports = []
    message_count = 0

    for batch_start in range(0, len(specialist_ids), 3):
        batch = specialist_ids[batch_start:batch_start + 3]
        shared_reports = "\\n\\n".join(
            f"PEER REPORT — {AGENTS.get(item['agent'], {}).get('name', item['agent'])}:\\n{item['report']}"
            for item in reports
        )
        peer_context = (
            "NEXUS PEER REVIEW. You are one specialist in a shared multi-agent review. "
            "Read reports from earlier waves, correct errors, add your expertise, identify "
            "contradictions and state what remains unknown. Do not merely repeat prior work. "
            "Specialists in your current wave are working independently; do not claim to "
            "have read their reports yet.\\n\\n"
            + (shared_reports or "You are in the first wave; establish an independent baseline.")
        )

        def run_specialist(item):
            index, agent_id = item
            if agent_id in AGENTS:
                report = run_agent(
                    message,
                    agent_id,
                    image_data=image_data if index == 0 else None,
                    extra_context=peer_context,
                )
                return agent_id, report
            try:
                report = nexus_connectors.invoke_external_agent(
                    agent_id,
                    task=message,
                    shared_context=peer_context,
                    conversation_id=conversation_id,
                    idempotency_key=f"{conversation_id}:{agent_id}",
                )
            except Exception as connector_error:
                report = f"External agent unavailable ({type(connector_error).__name__}); no response received."
                try:
                    nexus_error_memory.record_error(
                        engine,
                        component="external_agent.connector",
                        error_type=type(connector_error).__name__,
                        message=str(connector_error),
                        agent_id=agent_id,
                        environment=os.getenv("APP_ENV", "production"),
                        context={"conversation_id": conversation_id},
                    )
                except Exception:
                    app.logger.exception("Could not persist external agent connector error")
            return agent_id, report

        # Shared fallback credentials must not receive parallel bursts;
        # independently configured runtimes can work concurrently.
        runtime_groups = set()
        for agent_id in batch:
            runtime = AGENT_RUNTIMES.get(agent_id)
            if runtime:
                group_id = (
                    f"{runtime.get('provider')}:{runtime.get('model')}:"
                    f"{agent_id if runtime.get('independent') else 'shared'}"
                )
            else:
                group_id = f"external:{agent_id}"
            runtime_groups.add(group_id)
        parallelism = max(1, min(3, len(batch), len(runtime_groups)))
        with ThreadPoolExecutor(max_workers=parallelism) as executor:
            batch_reports = list(executor.map(run_specialist, enumerate(batch, start=batch_start)))

        for offset, (agent_id, report) in enumerate(batch_reports):
            reports.append({"agent": agent_id, "report": report})
            if agent_id in AGENTS:
                save_memory(agent_id, "shared_network_report", report)
            global_index = batch_start + offset
            recipient_id = specialist_ids[global_index + 1] if global_index + 1 < len(specialist_ids) else "central"
            try:
                nexus_network.publish_message(
                    engine,
                    sender_id=agent_id,
                    recipient_id=recipient_id,
                    message_type="peer_report",
                    payload={"conversation_id": conversation_id, "report": report[:12000]},
                    conversation_id=conversation_id,
                )
                message_count += 1
            except Exception:
                app.logger.exception("NEXUS could not persist peer message from %s", agent_id)

    coordination_notes = (
        "You are Central Intelligence. All internal specialists and configured external "
        "agents have contributed in bounded parallel waves. Later waves could read reports "
        "from earlier waves. Synthesize their findings, reconcile disagreements, distinguish "
        "verified facts from proposals, and identify unresolved questions.\\n\\n"
        + "\\n\\n".join(
            f"--- {AGENTS.get(item['agent'], {}).get('name', item['agent'])} ---\\n{item['report']}"
            for item in reports
        )
    )
    answer = run_agent(message, "central", extra_context=coordination_notes)
    save_memory("central", "shared_network_synthesis", answer)
    return answer, [item["agent"] for item in reports], message_count


# =====================================================
# GUARDIAN — BASIC ACTION CONTROL
# =====================================================

def requires_approval(message):
    sensitive_actions = [
        "delete all files", "delete database", "erase database",
        "transfer money", "send payment", "make a purchase",
        "publish automatically", "publish to production", "deploy to production",
        "change production", "access someone else's account",
        "grant access", "change permissions", "revoke access",
        "send email", "send message externally", "post publicly",
    ]

    text = message.lower()

    return any(action in text for action in sensitive_actions)



LOGIN_HTML = """
<!doctype html><html lang="en"><head><meta name="viewport" content="width=device-width, initial-scale=1">
<title>DREKXUS Secure Login</title><style>
*{box-sizing:border-box}body{margin:0;min-height:100vh;display:grid;place-items:center;padding:20px;background:#080d18;color:#fff;font-family:Arial,sans-serif}
main{width:min(100%,420px);padding:28px;background:#101c30;border:1px solid #193d65;border-radius:18px}
h1{text-align:center;color:#43b8ff;letter-spacing:4px}p{color:#9cb3ca;line-height:1.5}
input,button{width:100%;padding:14px;margin-top:12px;border-radius:9px;border:1px solid #31547a;background:#091322;color:#fff;font-size:16px}
button{background:#087fc4;border:0;font-weight:bold}.error{color:#ff9b9b}
</style></head><body><main><h1>DREKXUS</h1><p>Secure owner sign-in</p>
{% if error %}<p class="error">{{ error }}</p>{% endif %}
<form method="post" action="/login"><input type="hidden" name="csrf_token" value="{{ csrf_token }}">
<label for="password">Owner password</label><input id="password" name="password" type="password" autocomplete="current-password" required autofocus>
<button type="submit">UNLOCK DREKXUS</button></form></main></body></html>
"""

def new_csrf_token():
    token = session.get("_csrf")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf"] = token
    return token

@app.before_request
def enforce_owner_authentication():
    # External agents authenticate with their own per-agent bearer token.
    if request.endpoint in {"external_agent_inbox", "external_agent_message_status"}:
        return None
    if not AUTH_READY:
        return jsonify({"error": "Security is not configured. Set APP_SECRET and DREKXUS_PASSWORD_HASH in Vercel, then redeploy."}), 503
    if request.endpoint in {"login", "logout"}:
        return None
    if not session.get("authenticated"):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Authentication required."}), 401
        return redirect(url_for("login"))
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        supplied = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token", "")
        expected = session.get("_csrf", "")
        if not expected or not secrets.compare_digest(str(supplied), str(expected)):
            return jsonify({"error": "CSRF validation failed."}), 403

@app.route("/login", methods=["GET", "POST"])
def login():
    if not AUTH_READY:
        return jsonify({"error": "Set APP_SECRET and DREKXUS_PASSWORD_HASH in Vercel Environment Variables, then redeploy."}), 503
    if session.get("authenticated"):
        return redirect(url_for("home"))
    token = new_csrf_token()
    error = None
    if request.method == "POST":
        if not secrets.compare_digest(str(request.form.get("csrf_token", "")), str(token)):
            error = "Session expired. Refresh and try again."
        else:
            try:
                valid = check_password_hash(PASSWORD_HASH, request.form.get("password", ""))
            except (ValueError, TypeError):
                valid = False
            if valid:
                session.clear()
                session.permanent = True
                session["authenticated"] = True
                new_csrf_token()
                return redirect(url_for("home"))
            error = "Incorrect password."
    return render_template_string(LOGIN_HTML, csrf_token=token, error=error)

@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("login"))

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
.media-tools { display:grid; grid-template-columns:1fr 1fr; gap:8px; margin-top:10px; }
.media-button, .secondary { display:flex; align-items:center; justify-content:center; text-align:center; padding:12px 8px; border:1px solid #31547a; border-radius:9px; background:#14243a; color:#d8eaff; font-size:13px; font-weight:bold; cursor:pointer; }
#photoStatus { margin-top:8px; min-height:18px; }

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
    <p class="status" id="systemStatus">● DASHBOARD ONLINE · CHECKING SERVICES...</p>
    <div class="small">Master Intelligence Interface</div>
    <form method="post" action="/logout" style="margin-top:10px">
      <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
      <button type="submit" style="width:auto;padding:8px 14px">LOCK / SIGN OUT</button>
    </form>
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
    placeholder="Type a message or use the microphone..."></textarea>

    <div class="media-tools">
      <label class="media-button" for="photo">📷 ADD PHOTO / CAMERA</label>
      <input id="photo" type="file" accept="image/*" capture="environment" hidden>
      <button type="button" id="mic" class="secondary" onclick="toggleVoice()">🎙️ SPEAK</button>
      <button type="button" id="speak" class="secondary" onclick="toggleSpeech()">🔊 READ ANSWER: ON</button>
    </div>
    <div id="photoStatus" class="small">No photo attached. Microphone uses browser speech recognition when supported.</div>

    <button id="send" onclick="sendMessage()">
        SEND COMMAND
    </button>

    <div id="answer">DREKXUS is ready for your instructions.</div>
</div>

<div class="chat">
    <h3>Background Mission Queue</h3>
    <p class="small">Queue research, planning or drafting missions. DREKXUS can process them while you are away when the separate worker is running.</p>
    <textarea id="backgroundMission" placeholder="Describe a mission for DREKXUS to work on in the background..."></textarea>
    <button id="queueMissionButton" type="button" onclick="queueBackgroundMission()">QUEUE BACKGROUND MISSION</button>
    <div id="backgroundMissionStatus" class="small">No background mission submitted.</div>
</div>

<script>
const csrfToken = {{ csrf_token|tojson }};
let selectedImage = null;

fetch("/api/status")
  .then(response => response.json())
  .then(data => {
    const status = document.getElementById("systemStatus");
    if (!status) return;
    const parts = [
      data.agent_network ? (data.agent_network.internal_agents + " specialist departments") : "agent network",
      data.system_health ? (data.system_health.independent_agent_runtimes + " independent model runtimes") : "runtime status unavailable",
      data.database_connected ? (data.memory_persistent ? "persistent memory connected" : "temporary memory only") : "database unavailable"
    ];
    status.textContent = "● " + parts.join(" · ");
  })
  .catch(() => {
    const status = document.getElementById("systemStatus");
    if (status) status.textContent = "● DASHBOARD ONLINE · SERVICE STATUS UNAVAILABLE";
  });
let speechEnabled = true;
let recognition = null;

document.getElementById("photo").addEventListener("change", event => {
    const file = event.target.files && event.target.files[0];
    const status = document.getElementById("photoStatus");
    if (!file) { selectedImage = null; status.textContent = "No photo attached."; return; }
    if (!file.type.startsWith("image/")) { status.textContent = "Choose an image file."; return; }
    if (file.size > 5 * 1024 * 1024) { selectedImage = null; status.textContent = "Image must be under 5 MB."; event.target.value = ""; return; }
    const reader = new FileReader();
    reader.onload = () => { selectedImage = reader.result; status.textContent = "Photo attached: " + file.name; };
    reader.onerror = () => { selectedImage = null; status.textContent = "Could not read this photo."; };
    reader.readAsDataURL(file);
});

function toggleVoice() {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    const mic = document.getElementById("mic");
    if (!SpeechRecognition) {
        document.getElementById("answer").textContent = "Voice input is not supported in this browser. Try Chrome on Android.";
        return;
    }
    if (recognition) { recognition.stop(); recognition = null; mic.textContent = "🎙️ SPEAK"; return; }
    recognition = new SpeechRecognition();
    recognition.lang = navigator.language || "en-CA";
    recognition.interimResults = false;
    recognition.maxAlternatives = 1;
    recognition.onresult = event => {
        const spoken = event.results[0][0].transcript;
        const box = document.getElementById("message");
        box.value = (box.value ? box.value + " " : "") + spoken;
    };
    recognition.onerror = () => { document.getElementById("answer").textContent = "Microphone input failed. Check browser microphone permission."; };
    recognition.onend = () => { recognition = null; mic.textContent = "🎙️ SPEAK"; };
    mic.textContent = "LISTENING...";
    recognition.start();
}

function toggleSpeech() {
    speechEnabled = !speechEnabled;
    document.getElementById("speak").textContent = speechEnabled ? "🔊 READ ANSWER: ON" : "🔇 READ ANSWER: OFF";
    if (!speechEnabled && window.speechSynthesis) window.speechSynthesis.cancel();
}

async function sendMessage() {
    const message = document.getElementById("message").value;
    const department = document.getElementById("department").value;
    const answer = document.getElementById("answer");
    const button = document.getElementById("send");

    if (!message.trim() && !selectedImage) {
        answer.textContent = "Type a command or attach a photo first.";
        return;
    }

    button.disabled = true;
    button.textContent = "DREKXUS THINKING...";
    answer.textContent = "Processing your request...";

    try {
        const response = await fetch("/api/chat", {
            method: "POST",
            headers: {"Content-Type": "application/json", "X-CSRF-Token": csrfToken},
            body: JSON.stringify({message, department, image: selectedImage})
        });
        const data = await response.json();
        answer.textContent = data.answer || data.error || "No response.";
        if (data.answer && speechEnabled && window.speechSynthesis) {
            window.speechSynthesis.cancel();
            const utterance = new SpeechSynthesisUtterance(data.answer);
            utterance.lang = navigator.language || "en-CA";
            window.speechSynthesis.speak(utterance);
        }
    } catch (error) {
        answer.textContent = "Connection error. Try again.";
    }

    button.disabled = false;
    button.textContent = "SEND COMMAND";
}

async function queueBackgroundMission() {
    const field = document.getElementById("backgroundMission");
    const button = document.getElementById("queueMissionButton");
    const status = document.getElementById("backgroundMissionStatus");
    const description = field.value.trim();
    if (!description) { status.textContent = "Describe the mission first."; return; }
    button.disabled = true;
    button.textContent = "QUEUEING...";
    status.textContent = "Saving mission to the persistent task queue...";
    try {
        const response = await fetch("/api/tasks", {
            method: "POST",
            headers: {"Content-Type": "application/json", "X-CSRF-Token": csrfToken},
            body: JSON.stringify({
                title: description.slice(0, 100),
                description,
                required_capabilities: ["general"]
            })
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || "Could not queue mission.");
        status.textContent = data.message + " ID: " + data.task_id;
        field.value = "";
        if (data.status === "queued") {
            let checks = 0;
            while (checks < 12) {
                await new Promise(resolve => setTimeout(resolve, 5000));
                const check = await fetch("/api/tasks/" + encodeURIComponent(data.task_id));
                const task = await check.json();
                if (!check.ok) break;
                status.textContent = "Mission status: " + task.status + " · ID: " + data.task_id;
                if (["completed", "failed", "awaiting_approval"].includes(task.status)) {
                    if (task.result && task.result.response) {
                        status.textContent += " · Result: " + task.result.response;                    }                    break;
                }
                checks += 1;
            }
        }
    } catch (error) {
        status.textContent = "Queue error: " + error.message;
    } finally {
        button.disabled = false;
        button.textContent = "QUEUE BACKGROUND MISSION";
    }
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
    return render_template_string(HTML, agents=AGENTS, csrf_token=new_csrf_token())


@app.route("/api/chat", methods=["POST"])
def chat():

    data = request.get_json(silent=True) or {}

    message = str(data.get("message", "")).strip()
    image_data = data.get("image")
    department = str(data.get("department", "central"))

    if image_data is not None:
        if not isinstance(image_data, str) or len(image_data) > 7_000_000:
            return jsonify({"error": "Image is too large. Please choose an image under 5 MB."}), 413
        if not image_data.startswith(("data:image/jpeg;base64,", "data:image/png;base64,", "data:image/webp;base64,", "data:image/gif;base64,")):
            return jsonify({"error": "Unsupported image. Use JPG, PNG, WEBP or GIF."}), 400

    if not message and not image_data:
        return jsonify({"error": "Enter a message or attach a photo."}), 400

    if len(message) > 12000:
        return jsonify({"error": "Message is too long."}), 400

    if department not in AGENTS:
        department = "central"

    # Guardian approval check happens before any AI processing.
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
        network_messages = 0
        if department == "central":
            answer, departments_used, network_messages = run_collaboration_network(
                message or "Please analyze the attached image.",
                image_data=image_data,
            )
        else:
            answer = run_agent(message or "Please analyze the attached image.", department, image_data=image_data)
            departments_used = [department]

        return jsonify({
            "answer": answer,
            "department": department,
            "department_name": AGENTS[department]["name"],
            "departments_used": departments_used,
            "collaboration_network": department == "central",
            "peer_messages_persisted": network_messages,
            "learning_shared": department == "central",
            "provider": AGENT_RUNTIMES.get(department, {}).get("provider", "unconfigured")
        })

    except Exception:
        app.logger.exception("DREKXUS request failed")
        return jsonify({
            "error": "DREKXUS encountered an error. Check server logs."
        }), 500


@app.route("/api/status")
def status():
    worker_status = {"status": "offline", "last_seen_at": None}
    try:
        with engine.connect() as db:
            heartbeat = db.execute(text(
                "SELECT status, last_seen_at FROM nexus_worker_heartbeats "
                "ORDER BY last_seen_at DESC LIMIT 1"
            )).first()
        if heartbeat:
            seen = heartbeat[1]
            if isinstance(seen, str):
                seen = datetime.fromisoformat(seen)
            age_seconds = (datetime.utcnow() - seen.replace(tzinfo=None)).total_seconds()
            worker_status = {
                "status": "online" if age_seconds <= 90 else "stale",
                "last_seen_at": seen.isoformat(),
            }
    except Exception:
        # The worker has not initialized its heartbeat table or the DB is unavailable.
        pass
    return jsonify({
        "system": APP_NAME,
        "status": "online",
        "system_health": {
            "gemini_configured": gemini_client is not None,
            "independent_agent_runtimes": sum(1 for item in AGENT_RUNTIMES.values() if item.get("independent")),
            "shared_fallback_runtimes": sum(1 for item in AGENT_RUNTIMES.values() if item.get("provider") == "gemini_shared_fallback"),
            "owner_auth_configured": AUTH_READY,
            "database_connected": initialize_database(),
            "persistent_memory": PERSISTENT_DB
        },
        "cloud_ai_connected": gemini_client is not None,
        "departments": list(AGENTS.keys()),
        "worker": worker_status,
        "agent_network": {
            "internal_agents": len(AGENTS),
            "agent_runtimes": {key: {"provider": value.get("provider"), "model": value.get("model"), "independent": value.get("independent", False)} for key, value in AGENT_RUNTIMES.items()},
            "internal_collaboration": "bounded_parallel_peer_review",
            "external_agents_configured": [item["agent_id"] for item in nexus_connectors.configured_external_agents()],
            "external_protocol": "nexus-a2a/1",
            "bidirectional_peer_messaging": True,
            "external_peer_authentication": "per-agent bearer token",
            "internal_message_delivery": "persistent worker queue",
            "message_receipts": "owner and originating peer",
            "persistent_message_bus": True
        },
        "providers": {
            "gemini": {
                "connected": gemini_client is not None,
                "name": "Google Gemini",
                "model": GEMINI_MODEL if gemini_client else None
            }
        },
        "ai_provider": "Google Gemini",
        "database_connected": initialize_database(),
        "memory_persistent": PERSISTENT_DB,
        "memory_count": count_memory(),
        "memory": "Neon Postgres (persistent)" if PERSISTENT_DB else "SQLite /tmp fallback (not persistent)"
    })




@app.route("/api/nodes", methods=["GET", "POST"])
def resource_nodes_api():
    """Owner-only resource inventory; registration never provisions or executes a node."""
    if request.method == "GET":
        return jsonify({"nodes": nexus_nodes.list_nodes(engine)})
    data = request.get_json(silent=True) or {}
    try:
        nexus_nodes.register_node(
            engine,
            node_id=data.get("node_id", ""),
            display_name=data.get("display_name", ""),
            node_type=data.get("node_type", ""),
            provider=data.get("provider", ""),
            endpoint=data.get("endpoint"),
            capabilities=data.get("capabilities", []),
            permissions=data.get("permissions", []),
            cpu_cores=data.get("cpu_cores", 0),
            memory_gb=data.get("memory_gb", 0),
            gpu_count=data.get("gpu_count", 0),
            gpu_memory_gb=data.get("gpu_memory_gb", 0),
            cost_per_hour=data.get("cost_per_hour", 0),
            currency=data.get("currency", "USD"),
            trust_level="unverified",
            status="offline",
        )
    except (TypeError, ValueError) as error:
        return jsonify({"error": str(error)}), 400
    return jsonify({"registered": True, "node_id": str(data.get("node_id", "")).strip(),
                    "status": "offline", "requires_authenticated_heartbeat": True}), 201


@app.route("/api/nodes/<node_id>/heartbeat", methods=["POST"])
def resource_node_heartbeat(node_id):
    """Owner-controlled heartbeat for initial bring-up; external node auth is a later adapter."""
    data = request.get_json(silent=True) or {}
    status = data.get("status", "online")
    try:
        updated = nexus_nodes.heartbeat(engine, node_id=node_id, status=status)
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    return (jsonify({"heartbeat": True, "status": status}) if updated
            else (jsonify({"error": "Node not found."}), 404))


@app.route("/api/nodes/eligible")
def eligible_resource_nodes():
    """Return only fresh nodes that meet the caller's declared constraints."""
    try:
        max_cost = float(request.args.get("max_cost_per_hour", "0"))
        ttl = int(request.args.get("heartbeat_ttl_seconds", "180"))
        required = [item for item in request.args.get("capabilities", "").split(",") if item]
        found = nexus_nodes.eligible_nodes(
            engine,
            node_type=request.args.get("type"),
            required_capabilities=required,
            max_cost_per_hour=max_cost,
            currency=request.args.get("currency", "USD"),
            heartbeat_ttl_seconds=ttl,
        )
    except (TypeError, ValueError) as error:
        return jsonify({"error": str(error)}), 400
    return jsonify({"nodes": found, "count": len(found)})


@app.route("/api/knowledge", methods=["GET", "POST"])
def shared_knowledge_api():
    """Owner-authenticated shared knowledge search and draft submission."""
    if request.method == "GET":
        items = nexus_knowledge.retrieve_knowledge(
            engine,
            query=request.args.get("q", ""),
            department=request.args.get("department"),
            limit=request.args.get("limit", 20),
        )
        return jsonify({"items": items, "count": len(items)})
    data = request.get_json(silent=True) or {}
    try:
        result = nexus_knowledge.submit_knowledge(
            engine,
            title=data.get("title", ""),
            content=data.get("content", ""),
            source_agent=str(data.get("source_agent", "owner")),
            provenance=data.get("provenance", {"kind": "owner_submission"}),
            scope=str(data.get("scope", "global")),
            confidence=data.get("confidence", 0.5),
        )
    except (TypeError, ValueError) as error:
        return jsonify({"error": str(error)}), 400
    return jsonify(result), 201 if result["created"] else 200


@app.route("/api/knowledge/<knowledge_id>/verify", methods=["POST"])
def verify_shared_knowledge(knowledge_id):
    data = request.get_json(silent=True) or {}
    try:
        verified = nexus_knowledge.verify_knowledge(
            engine, knowledge_id=knowledge_id, reviewer_id="owner_session",
            verification_note=data.get("verification_note", ""),
        )
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    return (jsonify({"verified": True}) if verified
            else (jsonify({"error": "Draft not found or already reviewed."}), 404))


@app.route("/api/knowledge/<knowledge_id>/reject", methods=["POST"])
def reject_shared_knowledge(knowledge_id):
    data = request.get_json(silent=True) or {}
    try:
        rejected = nexus_knowledge.reject_knowledge(
            engine, knowledge_id=knowledge_id, reviewer_id="owner_session",
            reason=data.get("reason", ""),
        )
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    return (jsonify({"rejected": True}) if rejected
            else (jsonify({"error": "Draft not found or already reviewed."}), 404))


@app.route("/api/tasks", methods=["POST"])
def create_background_task():
    """Queue an owner-requested background task for the separate worker."""
    data = request.get_json(silent=True) or {}
    description = str(data.get("description", "")).strip()
    title = str(data.get("title", "")).strip() or description[:100]
    if not description:
        return jsonify({"error": "A task description is required."}), 400
    if len(description) > 12000 or len(title) > 240:
        return jsonify({"error": "Task title or description is too long."}), 413

    capabilities = data.get("required_capabilities", ["general"])
    if not isinstance(capabilities, list) or len(capabilities) > 8:
        return jsonify({"error": "Capabilities must be a list of at most eight items."}), 400
    safe_capabilities = []
    for item in capabilities:
        if not isinstance(item, str) or not item.strip() or len(item) > 80:
            return jsonify({"error": "Each capability must be a short text value."}), 400
        safe_capabilities.append(item.strip().lower())

    approval_required = requires_approval(description)
    task_id = nexus_network.enqueue_task(
        engine,
        title=title,
        description=description,
        required_capabilities=safe_capabilities,
        created_by="owner_session",
        requires_approval=approval_required,
    )
    return jsonify({
        "task_id": task_id,
        "status": "awaiting_approval" if approval_required else "queued",
        "requires_approval": approval_required,
        "message": (
            "This task is queued for the background worker."
            if not approval_required
            else "This task is held for owner approval and will not execute yet."
        ),
    }), 202


@app.route("/api/tasks/<task_id>", methods=["GET"])
def background_task_status(task_id):
    with engine.connect() as db:
        task = db.execute(
            select(nexus_network.tasks).where(nexus_network.tasks.c.task_id == task_id)
        ).mappings().first()
    if task is None:
        return jsonify({"error": "Task not found."}), 404
    return jsonify({
        "task_id": task["task_id"],
        "title": task["title"],
        "status": task["status"],
        "requires_approval": task["requires_approval"],
        "result": task["result"],
        "created_at": task["created_at"].isoformat() if task["created_at"] else None,
        "updated_at": task["updated_at"].isoformat() if task["updated_at"] else None,
    })


@app.route("/api/agents/<agent_id>/inbox", methods=["POST"])
def external_agent_inbox(agent_id):
    """Authenticated inbound bridge for configured external agents."""
    configured_ids = {
        item["agent_id"] for item in nexus_connectors.configured_external_agents()
    }
    if agent_id not in configured_ids:
        return jsonify({"error": "External agent is not configured."}), 404
    authorization = request.headers.get("Authorization", "")
    supplied_token = authorization[7:].strip() if authorization.startswith("Bearer ") else ""
    if not nexus_connectors.verify_external_agent_token(agent_id, supplied_token):
        return jsonify({"error": "Invalid agent credentials."}), 401
    if request.content_length and request.content_length > 40000:
        return jsonify({"error": "Message payload is too large."}), 413
    raw_body = request.stream.read(40001)
    if len(raw_body) > 40000:
        return jsonify({"error": "Message payload is too large."}), 413
    try:
        data = json.loads(raw_body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return jsonify({"error": "Message body must be valid JSON."}), 400
    if not isinstance(data, dict) or data.get("protocol") != "nexus-a2a/1":
        return jsonify({"error": "Expected a nexus-a2a/1 JSON message."}), 400
    recipient = str(data.get("recipient", "")).strip()
    if recipient not in AGENTS:
        return jsonify({"error": "Recipient must be a registered internal department."}), 400
    if not AGENT_RUNTIMES.get(recipient, {}).get("client"):
        return jsonify({"error": "Recipient department has no model runtime available."}), 503
    message_type = str(data.get("message_type", "peer_task")).strip()
    if message_type not in {"peer_task", "peer_report", "peer_response"}:
        return jsonify({"error": "Unsupported peer message type."}), 400
    payload = data.get("payload")
    if not isinstance(payload, dict):
        return jsonify({"error": "Message payload must be a JSON object."}), 400
    conversation_id = str(data.get("conversation_id") or uuid.uuid4()).strip()
    if not conversation_id or len(conversation_id) > 120:
        return jsonify({"error": "Invalid conversation identifier."}), 400
    idempotency_key = str(data.get("idempotency_key", "")).strip()
    if not idempotency_key or len(idempotency_key) > 200:
        return jsonify({"error": "A unique idempotency_key (1-200 characters) is required."}), 400
    try:
        message_id, created = nexus_network.publish_idempotent_message(
            engine,
            sender_id=agent_id,
            recipient_id=recipient,
            message_type=message_type,
            payload=payload,
            conversation_id=conversation_id,
            idempotency_key=idempotency_key,
        )
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    return jsonify({
        "accepted": True,
        "created": created,
        "message_id": message_id,
        "status": "queued",
    }), 202


@app.route("/api/agents/<agent_id>/messages/<message_id>")
def external_agent_message_status(agent_id, message_id):
    """Let an external sender retrieve the result of its own inbound message."""
    authorization = request.headers.get("Authorization", "")
    supplied_token = authorization[7:].strip() if authorization.startswith("Bearer ") else ""
    if not nexus_connectors.verify_external_agent_token(agent_id, supplied_token):
        return jsonify({"error": "Invalid agent credentials."}), 401
    with engine.connect() as db:
        message = db.execute(
            select(nexus_network.messages).where(
                nexus_network.messages.c.message_id == message_id,
                nexus_network.messages.c.sender_id == agent_id,
            )
        ).mappings().first()
    if message is None:
        return jsonify({"error": "Message not found."}), 404
    payload = message["payload"] or {}
    return jsonify({
        "message_id": message["message_id"],
        "status": message["status"],
        "response": payload.get("agent_response"),
        "response_received_at": payload.get("response_received_at"),
    })


@app.route("/api/messages/<message_id>")
def message_status(message_id):
    """Owner-authenticated delivery receipt and peer response lookup."""
    with engine.connect() as db:
        message = db.execute(
            select(nexus_network.messages).where(
                nexus_network.messages.c.message_id == message_id
            )
        ).mappings().first()
    if message is None:
        return jsonify({"error": "Message not found."}), 404
    payload = message["payload"] or {}
    return jsonify({
        "message_id": message["message_id"],
        "conversation_id": message["conversation_id"],
        "sender_id": message["sender_id"],
        "recipient_id": message["recipient_id"],
        "message_type": message["message_type"],
        "status": message["status"],
        "response": payload.get("agent_response") or payload.get("external_response"),
        "response_received_at": payload.get("response_received_at"),
        "created_at": message["created_at"].isoformat() if message["created_at"] else None,
    })


@app.route("/api/memory")
def memory_status():
    return jsonify({
        "count": count_memory(),
        "persistent": PERSISTENT_DB,
        "database_connected": initialize_database(),
        "memory": "Contents are not exposed publicly; DREKXUS uses them in chat."
    })