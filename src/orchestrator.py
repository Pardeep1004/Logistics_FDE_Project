import os
import sys
from pathlib import Path
from dotenv import load_dotenv
from typing import Annotated, TypedDict

from langchain_core.messages import BaseMessage, SystemMessage
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode, tools_condition
from langgraph.checkpoint.memory import MemorySaver

# ==========================================
# 1. SETUP & PATH RESOLUTION
# ==========================================
script_dir = Path(__file__).resolve().parent
project_root = script_dir.parents[0]

if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from src.agent_tools import query_telemetry_db, fetch_corridor_conditions, search_compliance_sop

load_dotenv(project_root / ".env")

class AgentState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]

# ==========================================
# 2. FACTORY INITIALIZATION: AGENT REASONER LLM
# ==========================================

AGENT_LLM_SETTING = os.getenv("Agent_llm", "OLLAMA").strip().upper()

if AGENT_LLM_SETTING == "OPENAI":
    if not os.getenv("OPENAI_API_KEY"):
        raise ValueError("Missing OPENAI_API_KEY in .env (required when Agent_llm=OPENAI)")
    print("🤖 Brain Mode: Utilizing Cloud OpenAI Reasoner (gpt-4o)...")
    from langchain_openai import ChatOpenAI
    llm = ChatOpenAI(model="gpt-4o", temperature=0)

elif AGENT_LLM_SETTING == "DEEPSEEK":
    if not os.getenv("DEEPSEEK_API_KEY"):
        raise ValueError("Missing DEEPSEEK_API_KEY in .env (required when Agent_llm=DEEPSEEK)")
    print("🐳 Brain Mode: Utilizing DeepSeek Cloud Reasoner (deepseek-v4-flash)...")
    from langchain_openai import ChatOpenAI
    
    # Fully updated to match 2026 DeepSeek API parameters and endpoint contracts
    llm = ChatOpenAI(
        model="deepseek-v4-flash",                           # deepseek-v4-flash, deepseek-v4-pro
        temperature=0,
        openai_api_key=os.getenv("DEEPSEEK_API_KEY"),
        base_url="https://api.deepseek.com",     # Fixed connection string url endpoint
        max_tokens=2048,                                   # Gives the deep reasoner plenty of output runway
    )

elif AGENT_LLM_SETTING == "GROQ":
    if not os.getenv("GROQ_API_KEY"):
        raise ValueError("Missing GROQ_API_KEY in .env (required when Agent_llm=GROQ)")
    groq_model = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip()
    print(f"⚡ Brain Mode: Utilizing Groq Cloud Reasoner ({groq_model})...")
    from langchain_openai import ChatOpenAI
    llm = ChatOpenAI(
        model=groq_model,
        temperature=0,
        openai_api_key=os.getenv("GROQ_API_KEY"),
        base_url="https://api.groq.com/openai/v1",
        max_tokens=2048,
    )

elif AGENT_LLM_SETTING == "GEMINI":
    if not os.getenv("GEMINI_API_KEY"):
        raise ValueError("Missing GEMINI_API_KEY in .env (required when Agent_llm=GEMINI)")
    gemini_model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
    print(f"✨ Brain Mode: Utilizing Google Gemini Reasoner ({gemini_model})...")
    from langchain_openai import ChatOpenAI
    llm = ChatOpenAI(
        model=gemini_model,
        temperature=0,
        openai_api_key=os.getenv("GEMINI_API_KEY"),
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        max_tokens=2048,
    )

else:  # FALLBACK / DEFAULT RUNNER MODE
    ollama_model = os.getenv("OLLAMA_MODEL", "qwen2.5:7b").strip()
    ollama_base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").strip()
    ollama_kwargs = {"model": ollama_model, "base_url": ollama_base_url, "temperature": 0, "num_predict": 1024}
    if os.getenv("OLLAMA_NUM_GPU") is not None:
        ollama_kwargs["num_gpu"] = int(os.getenv("OLLAMA_NUM_GPU"))
    if os.getenv("OLLAMA_NUM_CTX") is not None:
        ollama_kwargs["num_ctx"] = int(os.getenv("OLLAMA_NUM_CTX"))
    print(f"🤗 Brain Mode: Local Fallback Activated. Binding Local Ollama ({ollama_model})...")
    try:
        from langchain_ollama import ChatOllama
        llm = ChatOllama(**ollama_kwargs)
    except ImportError:
        from langchain_community.chat_models import ChatOllama
        llm = ChatOllama(**ollama_kwargs)

fde_tools = [query_telemetry_db, fetch_corridor_conditions, search_compliance_sop]
llm_with_tools = llm.bind_tools(fde_tools)

# Load system prompt once at module level so both CLI and Streamlit UI apply it consistently
prompt_path = project_root / "src" / "prompts" / "system_prompt.txt"
try:
    SYSTEM_INSTRUCTIONS = prompt_path.read_text(encoding="utf-8")
except FileNotFoundError:
    print(f"Warning: Could not find {prompt_path}, using fallback system prompt.")
    SYSTEM_INSTRUCTIONS = "You are a helpful AI assistant."

# ==========================================
# 3. GRAPH ARCHITECTURE ASSEMBLY
# ==========================================
def reasoning_node(state: AgentState):
    messages = list(state["messages"])
    if not messages or not isinstance(messages[0], SystemMessage):
        messages = [SystemMessage(content=SYSTEM_INSTRUCTIONS)] + messages
    response = llm_with_tools.invoke(messages)
    return {"messages": [response]}

print("⚙️ Compiling LangGraph FDE Orchestrator...")
graph_builder = StateGraph(AgentState)
graph_builder.add_node("reasoner", reasoning_node)
graph_builder.add_node("tools", ToolNode(fde_tools))

graph_builder.add_edge(START, "reasoner")
graph_builder.add_conditional_edges("reasoner", tools_condition)
graph_builder.add_edge("tools", "reasoner")

fde_agent = graph_builder.compile(checkpointer=MemorySaver())

# ==========================================
# 4. CHAT LOOP TESTING PANEL
# ==========================================
if __name__ == "__main__":
    print("\n" + "="*55)
    print("🚀 FDE Supply Chain Orchestrator State Machine Online")
    print(f"   Configured Execution: [LLM: {AGENT_LLM_SETTING}] -> [Embeddings: {os.getenv('Embeddings_model', 'LOCAL')}]")
    print("="*55 + "\n")
    
    thread_config = {"configurable": {"thread_id": "production_test_1"}}
    
    while True:
        user_input = input("\nDispatcher > ")
        if user_input.lower() in ['exit', 'quit']:
            break
            
        events = fde_agent.stream({"messages": [("user", user_input)]}, config=thread_config, stream_mode="updates")
        for event in events:
            for node_name, node_state in event.items():
                if node_name == "tools":
                    print("   [System] 🔄 Retrieving external data elements via ToolNode...")
                elif node_name == "reasoner":
                    latest_msg = node_state["messages"][-1]
                    if latest_msg.content:
                        print(f"\n🤖 FDE Agent:\n{latest_msg.content}")