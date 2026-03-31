from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_openai import ChatOpenAI
from langgraph.graph import StateGraph, END
from langgraph.prebuilt import ToolNode, tools_condition
from langgraph.checkpoint.memory import MemorySaver
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
from typing import TypedDict, Annotated
from langgraph.graph.message import add_messages
from dotenv import load_dotenv
import os
import asyncio
import json
import uuid

load_dotenv()

app = FastAPI()

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Shared agent state and instances
class AgentState(TypedDict):
    messages: Annotated[list, add_messages]

# Store active sessions and their states
checkpointer = MemorySaver()

# Tools that need user approval
APPROVAL_TOOLS = {"composeEmail", "scheduleMeet", "createImage", "searchLeads"}

def get_tool_name(messages, tool_call_id: str) -> str | None:
    for msg in reversed(messages):
        if isinstance(msg, AIMessage) and msg.tool_calls:
            for call in msg.tool_calls:
                if call["id"] == tool_call_id:
                    return call["name"]
    return None

# Pydantic models for API
class UserRequest(BaseModel):
    query: str
    session_id: str | None = None

SYSTEM_PROMPT = """You are FounderFlow AI, a high-performance assistant. 
You MUST use tools for Email, Meetings, Instagram, and Lead Generation.

Email Flow:
1. Call `composeEmail` with the user's request.
2. Wait for user approval.
3. If approved, call `sendEmail` with the draft.
4. If user gives feedback, call `composeEmail` again with previous_draft and their feedback.

Lead Generation Flow:
1. When user asks to find leads, prospects, or contacts, call `searchLeads` with their criteria.
   - Extract keywords, industry, persona, company, and location from their request.
   - Example: "Find engineering leaders in cloud SaaS companies" → keywords=["cloud", "engineering"], industry="SaaS", persona="engineering leader"
2. Wait for user approval before running the search.
3. Present the results as a structured lead report with scores and summaries.
4. If user asks to score a specific person, use `scoreLeadProfile`.
5. If user asks to see the last report again, use `getLeadReport`.

Always be helpful and structured."""


def extract_text_from_content(content):
    """Extract text from LangChain content (handles string and content blocks)."""
    if isinstance(content, str):
        return content
    elif isinstance(content, list):
        # Content blocks: [{'type': 'text', 'text': '...', 'id': '...'}]
        texts = []
        for block in content:
            if isinstance(block, dict) and block.get('type') == 'text':
                texts.append(block.get('text', ''))
        return '\n'.join(texts)
    return str(content)


def create_approval_summary(tool_name: str, tool_result):
    """Create approval summary from tool result."""
    # Extract text from content blocks
    content_text = extract_text_from_content(tool_result)
    
    # Parse JSON
    try:
        data = json.loads(content_text)
    except:
        data = {"raw": content_text}
    
    if tool_name == "composeEmail":
        to = data.get("destination_address", "someone")
        subject = data.get("subject", "No Subject")  
        body = data.get("body", "")
        
        return f"""📧 **Email Draft**

**To:** {to}
**Subject:** {subject}

**Body:**
{body}"""
    
    elif tool_name == "scheduleMeet":
        event = data.get("event_name", "Meeting")
        # Format the ISO datetime nicely
        time_str = data.get("start_time", "Unspecified")
        if time_str != "Unspecified":
            try:
                from datetime import datetime
                dt = datetime.fromisoformat(time_str.replace('Z', '+00:00'))
                time_str = dt.strftime("%B %d, %Y at %I:%M %p")
            except:
                pass  # Keep the raw ISO string if parsing fails
        
        meet_link = data.get("meet_link", "")
        
        result = f"""📅 **Meeting**

**Event:** {event}
**Time:** {time_str}"""
        if meet_link:
            result += f"\n**Meet Link:** {meet_link}"
        return result
    
    elif tool_name == "createImage":
        return f"""🎨 **Image**

Ready to generate"""
    
    elif tool_name == "searchLeads":
        keywords = data.get("keywords", [])
        industry = data.get("industry", "Any")
        persona = data.get("persona", "Any")
        company = data.get("company", "Any")
        location = data.get("location", "Any")
        
        return f"""🔍 **Lead Search**

**Keywords:** {', '.join(keywords) if keywords else 'None'}
**Industry:** {industry}
**Persona:** {persona}
**Company:** {company}
**Location:** {location}

*This will search multiple sources and crawl the web.*"""
    
    return f"**{tool_name}**\n{content_text}"


# Global agent app instance
_agent_app = None

async def get_agent_app():
    global _agent_app
    if _agent_app: return _agent_app
    
    client = MultiServerMCPClient({
        "Email": {"url": "http://localhost:8001/mcp", "transport": "streamable_http"},
        "Meet_Schedule": {"url": "http://localhost:8002/mcp", "transport": "streamable_http"},
        "Instagram": {"url": "http://localhost:8000/mcp", "transport": "streamable_http"},
        "Lead_Gen": {"url": "http://localhost:8003/mcp", "transport": "streamable_http"}
    })
    
    tools = await client.get_tools()
    model = ChatOpenAI(model="gpt-4o", temperature=0).bind_tools(tools)
    
    async def agent_node(state: AgentState):
        response = await model.ainvoke(state["messages"])
        return {"messages": [response]}

    tool_node = ToolNode(tools)

    graph = StateGraph(AgentState)
    graph.add_node("agent", agent_node)
    graph.add_node("tools", tool_node)

    graph.set_entry_point("agent")
    graph.add_conditional_edges("agent", tools_condition)
    graph.add_edge("tools", "agent")

    # Interrupt AFTER tools run so we have the result
    _agent_app = graph.compile(checkpointer=checkpointer, interrupt_after=["tools"])
    return _agent_app


@app.post("/chat")
async def chat(req: UserRequest):
    try:
        session_id = req.session_id or str(uuid.uuid4())
        agent = await get_agent_app()
        config = {"configurable": {"thread_id": session_id}}
        
        state = await agent.aget_state(config)
        
        if not state.values:
            # New session
            inputs = {
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": req.query}
                ]
            }
            await agent.ainvoke(inputs, config)
        else:
            # Existing session
            messages = state.values.get("messages", [])
            last_msg = messages[-1] if messages else None
            
            # Check if at interrupt (last message is ToolMessage)
            if isinstance(last_msg, ToolMessage):
                # User responding to tool result
                if req.query.lower().strip() in ["yes", "approve", "confirm", "ok", "send", "looks good"]:
                    # Approved - continue
                    await agent.ainvoke(None, config)
                else:
                    # Feedback - add as new message
                    await agent.ainvoke({"messages": [HumanMessage(content=req.query)]}, config)
            else:
                # Normal message
                await agent.ainvoke({"messages": [HumanMessage(content=req.query)]}, config)
        
        # Get final state
        final_state = await agent.aget_state(config)
        messages = final_state.values.get("messages", [])
        
        needs_approval = False
        approval_summary = None
        ai_message = ""
        
        if messages:
            last_msg = messages[-1]
            
            if isinstance(last_msg, ToolMessage):
                # Tool just ran - check if needs approval
                tool_call_id = last_msg.tool_call_id
                tool_name = get_tool_name(messages, tool_call_id)
                
                if tool_name in APPROVAL_TOOLS:
                    needs_approval = True
                    approval_summary = create_approval_summary(tool_name, last_msg.content)
                    # Don't show AI message when showing approval preview
                    ai_message = ""
                else:
                    # Tool doesn't need approval (e.g., sendEmail)
                    content_text = extract_text_from_content(last_msg.content)
                    try:
                        data = json.loads(content_text)
                        if data.get("success"):
                            # Use the message from the tool directly
                            ai_message = f"✅ {data.get('message', 'Done!')}"
                        else:
                            ai_message = f"❌ {data.get('message', 'Error')}"
                    except:
                        ai_message = content_text
            elif isinstance(last_msg, AIMessage):
                ai_message = extract_text_from_content(last_msg.content) or "Done!"
            else:
                ai_message = str(last_msg.content) if hasattr(last_msg, 'content') else "Done!"

        return {
            "session_id": session_id,
            "message": ai_message,
            "needs_approval": needs_approval,
            "approval_summary": approval_summary
        }
    except Exception as e:
        print(f"ERROR: {str(e)}")
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8005)
