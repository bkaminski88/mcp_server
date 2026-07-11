import sqlite3
from pathlib import Path

from langchain_core.tools import tool
from langchain_core.messages import HumanMessage
from langchain_anthropic import ChatAnthropic
from langgraph.graph import StateGraph, START, END, MessagesState
from langgraph.prebuilt import ToolNode, tools_condition

APPLICATIONS_DB_PATH = Path(__file__).parent / "application.db"


@tool
def score_job_description(description: str) -> dict:
    """Score a job description against Brian's job search criteria:
    remote-only preference, salary floor concerns, red-flag culture language
    (e.g. 'fast-paced'), and target-role keyword matches.
    """
    text = description.lower()
    flags = []
    if any(term in text for term in ["hybrid", "onsite", "in-office", "in office"]):
        flags.append("possible hybrid/onsite requirement")
    if "fast-paced" in text or "fast paced" in text:
        flags.append("'fast-paced' culture language")

    target_keywords = [
        "ai enablement", "ai automation", "agentic", "applied ai",
        "forward deployed", "ai integration",
    ]
    matched = [k for k in target_keywords if k in text]

    if flags:
        recommendation = "review carefully — red flags present"
    elif matched:
        recommendation = "good fit signal"
    else:
        recommendation = "unclear fit — no strong keyword match"

    return {
        "matched_target_keywords": matched,
        "red_flags": flags,
        "recommendation": recommendation,
    }


@tool
def check_application_status(company: str) -> str:
    """Look up the tracked status of a job application by company name."""
    conn = sqlite3.connect(APPLICATIONS_DB_PATH)
    conn.row_factory = sqlite3.Row
    row = conn.execute(
        "SELECT company, role, status, notes FROM applications "
        "WHERE company LIKE ? ORDER BY last_updated DESC LIMIT 1",
        (f"%{company}%",),
    ).fetchone()
    conn.close()
    if row is None:
        return f"No tracked application found for '{company}'."
    return (
        f"{row['company']} — {row['role']}: status = {row['status']}"
        + (f" ({row['notes']})" if row["notes"] else "")
    )


@tool
def calculate(expression: str) -> str:
    """Evaluate a simple arithmetic expression, e.g. '42 * 3' or '(115000 / 12)'."""
    try:
        result = eval(expression, {"__builtins__": {}}, {})
        return str(result)
    except Exception as e:
        return f"ERROR: could not evaluate '{expression}': {e}"


tools = [score_job_description, check_application_status, calculate]

model = ChatAnthropic(model="claude-sonnet-4-6", temperature=0)
model_with_tools = model.bind_tools(tools)


def agent_node(state: MessagesState) -> dict:
    response = model_with_tools.invoke(state["messages"])
    return {"messages": [response]}


graph = StateGraph(MessagesState)
graph.add_node("agent", agent_node)
graph.add_node("tools", ToolNode(tools))

graph.add_edge(START, "agent")
graph.add_conditional_edges("agent", tools_condition)
graph.add_edge("tools", "agent")

app = graph.compile()


if __name__ == "__main__":
    query = (
        "Score this job description: 'Senior AI Automation Engineer, fully remote, "
        "fast-paced startup environment.' Also, what's the status of my Camunda application, "
        "and what's 125000 divided by 12?"
    )
    result = app.invoke({"messages": [HumanMessage(content=query)]})

    print("\n--- FULL MESSAGE TRACE ---")
    for msg in result["messages"]:
        print(f"[{msg.type}] {msg.content if msg.content else msg.tool_calls}")

    print("\n--- FINAL ANSWER ---")
    print(result["messages"][-1].content)

#This is a new comment
