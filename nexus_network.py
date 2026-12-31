"""Opt-in authenticated peer bridge and fair, durable task queue for DREKXUS."""
import hashlib, hmac, json, os, time, uuid
from datetime import datetime, timezone
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
from flask import Blueprint, jsonify, request
from sqlalchemy import text

def now():
    return datetime.now(timezone.utc).isoformat()

def initialize_network(engine):
    statements = [
      """CREATE TABLE IF NOT EXISTS nexus_agents (agent_id VARCHAR(128) PRIMARY KEY, enabled INTEGER NOT NULL DEFAULT 1, capabilities TEXT NOT NULL DEFAULT '[]', assigned_count INTEGER NOT NULL DEFAULT 0, completed_count INTEGER NOT NULL DEFAULT 0, last_assigned_at VARCHAR(40), created_at VARCHAR(40) NOT NULL)""",
      """CREATE TABLE IF NOT EXISTS nexus_tasks (task_id VARCHAR(64) PRIMARY KEY, task_type VARCHAR(80) NOT NULL, payload TEXT NOT NULL, status VARCHAR(20) NOT NULL, assigned_agent VARCHAR(128), created_at VARCHAR(40) NOT NULL, claimed_at VARCHAR(40), finished_at VARCHAR(40), result TEXT)""",
      """CREATE TABLE IF NOT EXISTS nexus_messages (message_id VARCHAR(64) PRIMARY KEY, sender VARCHAR(128) NOT NULL, recipient VARCHAR(128) NOT NULL, topic VARCHAR(128) NOT NULL, payload TEXT NOT NULL, created_at VARCHAR(40) NOT NULL, expires_at INTEGER NOT NULL)"""
    ]
    with engine.begin() as db:
        for statement in statements: db.execute(text(statement))

def register_agent(engine, agent_id, capabilities=None):
    if not agent_id or len(agent_id) > 128: raise ValueError("Invalid agent_id")
    initialize_network(engine)
    with engine.begin() as db:
        row = db.execute(text("SELECT agent_id FROM nexus_agents WHERE agent_id=:id"), {"id":agent_id}).first()
        if row:
            db.execute(text("UPDATE nexus_agents SET enabled=1, capabilities=:caps WHERE agent_id=:id"), {"id":agent_id,"caps":json.dumps(capabilities or [])})
        else:
            db.execute(text("INSERT INTO nexus_agents (agent_id,enabled,capabilities,created_at) VALUES (:id,1,:caps,:now)"), {"id":agent_id,"caps":json.dumps(capabilities or []),"now":now()})

def enqueue_task(engine, task_type, payload, task_id=None):
    if not isinstance(payload, dict): raise ValueError("payload must be an object")
    initialize_network(engine); task_id = task_id or str(uuid.uuid4())
    with engine.begin() as db:
        db.execute(text("INSERT INTO nexus_tasks (task_id,task_type,payload,status,created_at) VALUES (:id,:kind,:payload,'queued',:now)"), {"id":task_id,"kind":str(task_type)[:80],"payload":json.dumps(payload),"now":now()})
    return task_id

def claim_next_task(engine, agent_id):
    initialize_network(engine)
    with engine.begin() as db:
        agent = db.execute(text("SELECT enabled FROM nexus_agents WHERE agent_id=:id"), {"id":agent_id}).first()
        if not agent or not agent.enabled: raise PermissionError("Agent is not registered and enabled")
        task = db.execute(text("SELECT task_id,task_type,payload FROM nexus_tasks WHERE status='queued' ORDER BY created_at,task_id LIMIT 1")).mappings().first()
        if not task: return None
        changed = db.execute(text("UPDATE nexus_tasks SET status='claimed',assigned_agent=:agent,claimed_at=:now WHERE task_id=:id AND status='queued'"), {"agent":agent_id,"now":now(),"id":task["task_id"]}).rowcount
        if not changed: return None
        db.execute(text("UPDATE nexus_agents SET assigned_count=assigned_count+1,last_assigned_at=:now WHERE agent_id=:id"), {"now":now(),"id":agent_id})
        return {"task_id":task["task_id"],"task_type":task["task_type"],"payload":json.loads(task["payload"])}

def claim_next_fair_task(engine):
    """Choose the least-served enabled agent, then give it the oldest queued task."""
    initialize_network(engine)
    with engine.connect() as db:
        row=db.execute(text("""SELECT agent_id FROM nexus_agents WHERE enabled=1
            ORDER BY assigned_count ASC,
            CASE WHEN last_assigned_at IS NULL THEN 0 ELSE 1 END,
            last_assigned_at ASC, agent_id ASC LIMIT 1""")).first()
    if not row: return None
    task=claim_next_task(engine,row.agent_id)
    return {"agent_id":row.agent_id,"task":task} if task else None

def complete_task(engine, task_id, agent_id, result):
    initialize_network(engine)
    with engine.begin() as db:
        changed = db.execute(text("UPDATE nexus_tasks SET status='completed',result=:result,finished_at=:now WHERE task_id=:task AND assigned_agent=:agent AND status='claimed'"), {"result":json.dumps(result),"now":now(),"task":task_id,"agent":agent_id}).rowcount
        if changed: db.execute(text("UPDATE nexus_agents SET completed_count=completed_count+1 WHERE agent_id=:id"), {"id":agent_id})
        return bool(changed)

def network_snapshot(engine):
    initialize_network(engine)
    with engine.connect() as db:
        agents = db.execute(text("SELECT agent_id,enabled,capabilities,assigned_count,completed_count,last_assigned_at FROM nexus_agents ORDER BY agent_id")).mappings().all()
        tasks = db.execute(text("SELECT status,COUNT(*) AS total FROM nexus_tasks GROUP BY status")).mappings().all()
    return {"agents":[{**dict(a),"capabilities":json.loads(a["capabilities"])} for a in agents],"tasks":{t["status"]:t["total"] for t in tasks},"distribution":"oldest-first queue; per-agent assignment and completion counters"}

def configured_peers():
    try: items = json.loads(os.getenv("NEXUS_PEERS_JSON","[]"))
    except json.JSONDecodeError as exc: raise RuntimeError("NEXUS_PEERS_JSON must be valid JSON") from exc
    if not isinstance(items,list): raise RuntimeError("NEXUS_PEERS_JSON must be a JSON array")
    peers={}
    for item in items:
        if not isinstance(item,dict): continue
        pid,url,secret=item.get("id"),item.get("url"),item.get("secret")
        parsed=urlparse(url or "")
        if pid and secret and parsed.scheme=="https" and parsed.netloc: peers[str(pid)]={"url":url.rstrip("/"),"secret":str(secret)}
    return peers

def sign_payload(secret,timestamp,body):
    return hmac.new(secret.encode(),timestamp.encode("ascii")+b"."+body,hashlib.sha256).hexdigest()

def verify_signature(secret,timestamp,body,signature,tolerance=300):
    try: stamp=int(timestamp)
    except (TypeError,ValueError): return False
    if abs(int(time.time())-stamp)>tolerance: return False
    return hmac.compare_digest(sign_payload(secret,timestamp,body),signature or "")

def send_peer_message(peer_id,message,timeout=8):
    peer=configured_peers().get(peer_id)
    if not peer: raise KeyError("Peer is not configured; no message was sent")
    body=json.dumps(message,separators=(",",":"),ensure_ascii=False).encode()
    stamp=str(int(time.time()))
    req=Request(peer["url"]+"/api/network/inbox",data=body,headers={"Content-Type":"application/json","X-Nexus-Timestamp":stamp,"X-Nexus-Signature":sign_payload(peer["secret"],stamp,body)},method="POST")
    try:
        with urlopen(req,timeout=timeout) as response: return {"ok":200<=response.status<300,"peer":peer_id,"response":json.loads(response.read(65536))}
    except (HTTPError,URLError,TimeoutError,ValueError) as exc: return {"ok":False,"peer":peer_id,"error":str(exc)[:300]}

def create_network_blueprint(engine):
    bp=Blueprint("nexus_network",__name__)
    @bp.get("/api/network/status")
    def status(): return jsonify(network_snapshot(engine))
    @bp.post("/api/network/agents")
    def add_agent():
        d=request.get_json(silent=True) or {}
        try: register_agent(engine,str(d.get("agent_id","")),d.get("capabilities",[])); return jsonify({"ok":True}),201
        except ValueError as e: return jsonify({"error":str(e)}),400
    @bp.post("/api/network/tasks")
    def add_task():
        d=request.get_json(silent=True) or {}
        try: return jsonify({"task_id":enqueue_task(engine,str(d.get("task_type","general")),d.get("payload",{}))}),202
        except ValueError as e: return jsonify({"error":str(e)}),400
    @bp.post("/api/network/tasks/claim")
    def claim():
        d=request.get_json(silent=True) or {}
        try:
            if d.get("agent_id"):
                return jsonify({"agent_id":d["agent_id"],"task":claim_next_task(engine,str(d["agent_id"]))}),200
            return jsonify(claim_next_fair_task(engine)),200
        except PermissionError as e: return jsonify({"error":str(e)}),403
    @bp.post("/api/network/tasks/<task_id>/complete")
    def finish(task_id):
        d=request.get_json(silent=True) or {}; ok=complete_task(engine,task_id,str(d.get("agent_id","")),d.get("result",{}))
        return jsonify({"ok":ok}),200 if ok else 409
    @bp.post("/api/network/peers/<peer_id>/send")
    def send(peer_id):
        d=request.get_json(silent=True) or {}
        try: result=send_peer_message(peer_id,d)
        except (KeyError,RuntimeError) as e: return jsonify({"error":str(e)}),400
        return jsonify(result),200 if result["ok"] else 502
    @bp.post("/api/network/inbox")
    def inbox():
        secret=os.getenv("NEXUS_INBOUND_SHARED_SECRET","")
        raw=request.get_data(cache=True)
        if not secret or not verify_signature(secret,request.headers.get("X-Nexus-Timestamp",""),raw,request.headers.get("X-Nexus-Signature","")):
            return jsonify({"error":"Invalid or expired peer signature"}),401
        d=request.get_json(silent=True)
        if not isinstance(d,dict): return jsonify({"error":"Message must be a JSON object"}),400
        mid=str(d.get("message_id") or uuid.uuid4())
        initialize_network(engine)
        with engine.begin() as db:
            db.execute(text("INSERT INTO nexus_messages (message_id,sender,recipient,topic,payload,created_at,expires_at) VALUES (:id,:sender,:recipient,:topic,:payload,:now,:expires) ON CONFLICT(message_id) DO NOTHING"), {"id":mid,"sender":str(d.get("sender","external"))[:128],"recipient":str(d.get("recipient","central"))[:128],"topic":str(d.get("topic","collaboration"))[:128],"payload":json.dumps(d),"now":now(),"expires":int(time.time())+86400})
        return jsonify({"accepted":True,"message_id":mid}),202
    return bp
