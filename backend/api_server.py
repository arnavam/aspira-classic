from fastapi import FastAPI, HTTPException, BackgroundTasks, Depends, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordRequestForm
from fastapi.responses import StreamingResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel, EmailStr
from typing import Optional, Dict, List
import uuid
from datetime import datetime
import json
import asyncio

from app.config import settings
from app.database import users_collection, sessions_collection, tasks_collection
from app.auth import get_password_hash, verify_password, create_access_token, get_current_user
import logging

from aspira import celery_app, process_answer
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="Aspira API")

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------- Models ----------
class UserRegister(BaseModel):
    username: str
    password: str

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"

class SetupInterviewRequest(BaseModel):
    conversation_id: str
    company: str
    role: str
    requirements: str

class ChatRequest(BaseModel):
    message: str
    conversation_id: str
    force_end: bool = False

# ---------- Auth Endpoints ----------
@app.post("/register", response_model=TokenResponse)
async def register(user: UserRegister):
    existing = await users_collection.find_one({"username": user.username})
    if existing:
        raise HTTPException(status_code=400, detail="Username already registered")
    
    hashed = get_password_hash(user.password)
    result = await users_collection.insert_one({
        "username": user.username,
        "hashed_password": hashed,
        "created_at": datetime.utcnow()
    })
    
    access_token = create_access_token({"sub": str(result.inserted_id)})
    return TokenResponse(access_token=access_token)

@app.post("/token", response_model=TokenResponse)
async def login(form_data: OAuth2PasswordRequestForm = Depends()):
    db_user = await users_collection.find_one({"username": form_data.username})
    if not db_user:
        # Fallback to email in case of legacy users
        db_user = await users_collection.find_one({"email": form_data.username})
        
    if not db_user or not verify_password(form_data.password, db_user["hashed_password"]):
        raise HTTPException(status_code=401, detail="Invalid username or password")
        
    access_token = create_access_token({"sub": str(db_user["_id"])})
    return TokenResponse(access_token=access_token)

# ---------- Protected Endpoints ----------

@app.post("/resume")
async def upload_resume(file: UploadFile = File(...), current_user: dict = Depends(get_current_user)):
    return {"message": "Resume uploaded successfully"}

@app.post("/setup_interview")
async def setup_interview(req: SetupInterviewRequest, current_user: dict = Depends(get_current_user)):
    await sessions_collection.insert_one({
        "session_id": req.conversation_id,
        "user_id": current_user["_id"],
        "company": req.company,
        "role": req.role,
        "requirements": req.requirements,
        "qa": {},
        "kw": {},
        "history": [],
        "created_at": datetime.utcnow(),
        "updated_at": datetime.utcnow(),
    })
    return {"status": "success", "conversation_id": req.conversation_id}

@app.get("/conversations")
async def get_conversations(current_user: dict = Depends(get_current_user)):
    sessions = []
    async for session in sessions_collection.find({"user_id": current_user["_id"]}):
        sessions.append({
            "id": session["session_id"],
            "company": session.get("company", "Unknown"),
            "role": session.get("role", "Unknown"),
            "updated_at": session.get("updated_at", datetime.utcnow())
        })
    return {"conversations": sessions}

@app.get("/conversations/{id}/history")
async def get_history(id: str, current_user: dict = Depends(get_current_user)):
    session = await sessions_collection.find_one({"session_id": id, "user_id": current_user["_id"]})
    if not session:
        await sessions_collection.insert_one({
            "session_id": id,
            "user_id": current_user["_id"],
            "company": "Default",
            "role": "General",
            "requirements": "",
            "qa": {},
            "kw": {},
            "history": [],
            "created_at": datetime.utcnow(),
            "updated_at": datetime.utcnow(),
        })
        session = await sessions_collection.find_one({"session_id": id, "user_id": current_user["_id"]})
        
    history = session.get("history", [])
    if not history and session.get("qa"):
        # For legacy sessions, try to rebuild something
        history = [{"role": "assistant", "content": "Welcome to the interview."}]
        
    return {
        "history": history,
        "is_ended": session.get("is_ended", False),
        "metadata": {"company": session.get("company"), "role": session.get("role")}
    }

@app.post("/chat")
async def chat(req: ChatRequest, current_user: dict = Depends(get_current_user)):
    session = await sessions_collection.find_one({
        "session_id": req.conversation_id,
        "user_id": current_user["_id"]
    })
    if not session:
        await sessions_collection.insert_one({
            "session_id": req.conversation_id,
            "user_id": current_user["_id"],
            "company": "Default",
            "role": "General",
            "requirements": "",
            "qa": {},
            "kw": {},
            "history": [],
            "created_at": datetime.utcnow(),
            "updated_at": datetime.utcnow(),
        })
        session = await sessions_collection.find_one({"session_id": req.conversation_id, "user_id": current_user["_id"]})

    # Add user message to history
    await sessions_collection.update_one(
        {"_id": session["_id"]},
        {"$push": {"history": {"role": "user", "content": req.message}}}
    )

    async def event_stream():
        yield f"data: {json.dumps({'node': 'Analyzing response'})}\n\n"
        
        try:
            # We use Celery as in the classic architecture, but wait for it in a thread
            # to keep the async stream alive.
            task = process_answer.delay(
                session_id=req.conversation_id,
                answer=req.message,
                previous_qa=session.get("qa", {}),
                previous_kw=session.get("kw", {})
            )
            
            # Polling task result without blocking the event loop
            while not task.ready():
                await asyncio.sleep(1)
                yield f"data: {json.dumps({'node': 'Processing...'})}\n\n"
                
            if task.failed():
                raise Exception("Task failed")
                
            result = task.result
            
            next_question = result.get("next_question", "Could you elaborate on that?")
            
            # Save assistant question to history
            await sessions_collection.update_one(
                {"_id": session["_id"]},
                {
                    "$set": {
                        "kw": result["updated_kw"],
                        "qa": result["updated_qa"],
                        "updated_at": datetime.utcnow(),
                    },
                    "$push": {"history": {"role": "assistant", "content": next_question}}
                }
            )
            
            yield f"event: question\ndata: {json.dumps({'response': next_question})}\n\n"
            yield "data: Stream finished\n\n"
            
        except Exception as e:
            logger.error(f"Chat processing error: {e}")
            yield f"event: error\ndata: {json.dumps({'error': str(e)})}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")

@app.post("/transcribe")
async def transcribe(file: UploadFile = File(...), current_user: dict = Depends(get_current_user)):
    # Mock transcription for now
    return {"text": "This is a mock transcription from Aspira Classic backend."}

@app.get("/dashboard/{id}")
async def get_dashboard(id: str, current_user: dict = Depends(get_current_user)):
    # Mock dashboard metrics
    return {
        "score": 85,
        "metrics": {
            "Communication": 80,
            "Technical": 90,
            "Culture Fit": 85
        },
        "feedback": "Great interview overall, but consider being more concise."
    }

@app.get("/conversations/{id}/graph")
async def get_graph(id: str, current_user: dict = Depends(get_current_user)):
    session = await sessions_collection.find_one({"session_id": id, "user_id": current_user["_id"]})
    if not session:
        return {"nodes": [], "edges": []}
        
    kw = session.get("kw", {})
    nodes = []
    edges = []
    
    # Mock a simple graph from keywords
    for idx, (k, v) in enumerate(list(kw.items())[:10]):
        nodes.append({"id": str(idx), "label": k, "value": v[0] if isinstance(v, list) else 1})
        if idx > 0:
            edges.append({"from": "0", "to": str(idx)})
            
    return {"nodes": nodes, "edges": edges}

@app.get("/conversations/{id}/graph_html", response_class=HTMLResponse)
async def get_graph_html(id: str, current_user: dict = Depends(get_current_user)):
    session = await sessions_collection.find_one({"session_id": id, "user_id": current_user["_id"]})
    if not session:
        return "<div><h3>No Knowledge Map</h3><p>Start chatting to build a map.</p></div>"
        
    kw = session.get("kw", {})
    qa = session.get("qa", {})
    
    nodes = []
    edges = []
    
    # Root node
    nodes.append({"id": "root", "type": "topic", "content": "Interview"})
    
    # Add questions
    for i, q in enumerate(qa.keys()):
        q_id = f"q_{i}"
        nodes.append({"id": q_id, "type": "question", "content": q})
        edges.append({"source": "root", "target": q_id, "relation": "contains"})
        
    # Add keywords
    for i, (k, v) in enumerate(list(kw.items())[:20]):
        k_id = f"k_{i}"
        nodes.append({"id": k_id, "type": "keyword", "content": k})
        if i > 0:
            edges.append({"source": f"k_{i-1}", "target": k_id, "relation": "related"})
        else:
            edges.append({"source": "root", "target": k_id, "relation": "has_keyword"})
            
    graph_data = {"nodes": nodes, "edges": edges}
    
    from visualize_graph import generate_stacked_graph_html
    try:
        html_content = generate_stacked_graph_html(graph_data)
        return html_content
    except Exception as e:
        logger.error(f"Error generating graph: {e}")
        return f"<div>Error generating graph: {str(e)}</div>"

@app.get("/tts")
async def get_tts(text: str):
    # Mock TTS by returning a 404 or empty response, as Aspira Classic 
    # uses WebSockets/other methods for J_speaker usually.
    # To prevent UI breaking, we just return a JSON response.
    return JSONResponse(status_code=404, content={"detail": "TTS audio not available in this mock"})

@app.get("/health")
async def health():
    return {"status": "ok"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=settings.PORT)
