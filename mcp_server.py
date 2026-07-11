import sqlite3
import json
import datetime
from pathlib import Path
from mcp.server.fastmcp import FastMCP
from job_search_agent import app as langgraph_app

mcp = FastMCP("personal-assistant")

APPLICATION_DB_PATH = Path(__file__).parent / "application.db"

PROMPTS_PATH = Path(__file__).parent / "prompts.json"
if not PROMPTS_PATH.exists():
    PROMPTS_PATH.write_text("{}")


@mcp.tool()
def get_applications(status: str = "") -> list[dict]:
    """Get tracked job applications, optionally filtered by status.

    Args:
        status: Filter by 'applied', 'warm_contact', or 'saved'. Leave blank for all.
    """
    conn = sqlite3.connect(APPLICATION_DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    if status:
        cur.execute(
            "SELECT id, company, role, status, notes, last_updated "
            "FROM applications WHERE status = ? ORDER BY last_updated DESC",
            (status,),
        )
    else:
        cur.execute(
            "SELECT id, company, role, status, notes, last_updated "
            "FROM applications ORDER BY last_updated DESC"
        )
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows


@mcp.tool()
def add_application(company: str, role: str, status: str, notes: str = "", confirm: bool = False) -> str:
    """Add a new tracked application, contact, or saved role.

    This is a write action. Call it first WITHOUT confirm=True to preview
    the change. Only call it again WITH confirm=True after the user has
    explicitly agreed to the preview.

    Args:
        company: Company name.
        role: Job title/role.
        status: One of 'applied', 'warm_contact', 'saved'.
        notes: Optional free-text notes.
        confirm: Must be True to actually write. False (default) returns a preview only.
    """
    preview = f"Would add {company} ({role}) as '{status}'" + (f" — notes: {notes}" if notes else "")

    if not confirm:
        return f"CONFIRMATION NEEDED: {preview}. Ask the user to confirm, then call again with confirm=True."

    conn = sqlite3.connect(APPLICATION_DB_PATH)
    conn.execute(
        "INSERT INTO applications (company, role, status, notes, last_updated) "
        "VALUES (?, ?, ?, ?, ?)",
        (company, role, status, notes, datetime.datetime.now().isoformat()),
    )
    conn.commit()
    conn.close()
    return f"Confirmed and added {company} as '{status}'."


@mcp.tool()
def update_application_status(application_id: int, new_status: str, notes: str = "", confirm: bool = False) -> str:
    """Update the status/notes of an existing tracked application by its id.

    This is a write action. Call it first WITHOUT confirm=True to preview
    the change. Only call it again WITH confirm=True after the user has
    explicitly agreed to the preview.

    Args:
        application_id: The id from get_applications.
        new_status: New status value.
        notes: Optional updated notes (replaces existing notes if provided).
        confirm: Must be True to actually write. False (default) returns a preview only.
    """
    conn = sqlite3.connect(APPLICATION_DB_PATH)
    conn.row_factory = sqlite3.Row
    current = conn.execute(
        "SELECT company, status, notes FROM applications WHERE id = ?", (application_id,)
    ).fetchone()
    conn.close()

    if current is None:
        return f"No application found with id {application_id}."

    preview = (
        f"Would change {current['company']}: status '{current['status']}' -> '{new_status}'"
        + (f", notes -> '{notes}'" if notes else "")
    )

    if not confirm:
        return f"CONFIRMATION NEEDED: {preview}. Ask the user to confirm, then call again with confirm=True."

    conn = sqlite3.connect(APPLICATION_DB_PATH)
    if notes:
        conn.execute(
            "UPDATE applications SET status = ?, notes = ?, last_updated = ? WHERE id = ?",
            (new_status, notes, datetime.datetime.now().isoformat(), application_id),
        )
    else:
        conn.execute(
            "UPDATE applications SET status = ?, last_updated = ? WHERE id = ?",
            (new_status, datetime.datetime.now().isoformat(), application_id),
        )
    conn.commit()
    conn.close()
    return f"Confirmed and updated application {application_id} to status '{new_status}'."


@mcp.tool()
def save_prompt(name: str, content: str = "") -> str:
    """Save a named prompt (e.g. cover letter guidelines) for reuse.

    Args:
        name: Short identifier, e.g. 'cover_letter_tone'.
        content: The prompt text to store.
    """
    prompts = json.loads(PROMPTS_PATH.read_text())
    prompts[name] = content
    PROMPTS_PATH.write_text(json.dumps(prompts, indent=2))
    return f"Saved '{name}' ({len(content)} chars)."


@mcp.tool()
def get_prompt(name: str) -> str:
    """Retrieve a previously saved prompt by name.

    Args:
        name: The identifier used when saving.
    """
    prompts = json.loads(PROMPTS_PATH.read_text())
    return prompts.get(name, f"No prompt '{name}' found.")

@mcp.tool()
def ask_job_agent(query: str) -> str:
    """Ask the job-search agent a natural-language question. Internally, this
    runs a full LangGraph agent loop that may call one or more of: job
    description scoring, application status lookup, or arithmetic — the
    LangGraph agent itself decides which, this MCP tool just returns its
    final answer.

    Args:
        query: A natural-language question, e.g. "what's the status of my
            Camunda application" or "score this job description: ...".
    """
    import sys
    print(f"DEBUG: received query = {query!r}", file=sys.stderr)  # stderr, not stdout
    from job_search_agent import app as langgraph_app
    from langchain_core.messages import HumanMessage

    result = langgraph_app.invoke({"messages": [HumanMessage(content=query)]})
    return result["messages"][-1].content




if __name__ == "__main__":
    mcp.run(transport="stdio")