# personal-assistant MCP server

A personal MCP server for tracking a job search, plus a small LangGraph agent exposed as
one of its tools. It runs over stdio and stores everything in a local SQLite file.

This is a personal project — a single-user tool I built to learn how MCP tool surfaces and
LangGraph agent loops fit together. It is not a library and not intended for multi-user or
production use. The two parts worth reading are the **confirm-before-write guardrail**
(below) and the **two-layer tool split** between MCP tools and agent-internal tools.

## Tools exposed over MCP

Server name: `personal-assistant` (`FastMCP`, stdio transport).

| Tool | Kind | Confirmation |
|---|---|---|
| `get_applications(status="")` | read | — |
| `add_application(company, role, status, notes="", confirm=False)` | write — SQLite INSERT | yes |
| `update_application_status(application_id, new_status, notes="", confirm=False)` | write — SQLite UPDATE | yes |
| `save_prompt(name, content="")` | write — `prompts.json` | no |
| `get_prompt(name)` | read | — |
| `ask_job_agent(query)` | read — runs the LangGraph agent | — |

Applications live in `application.db`, table `applications`
(`id, company, role, status, notes, last_updated`). `status` is one of `applied`,
`warm_contact`, `saved`.

## Confirm-before-write

The design decision this repo exists to try out. An MCP client drives these tools from a
model, and a model that can silently write to your database is a model that will eventually
write something you didn't ask for. So the two database writes — `add_application` and
`update_application_status` — are gated: they cannot take effect on a single call.

Each write tool takes a `confirm: bool = False` parameter. Called without it, the tool
builds a preview, performs no write, and returns a string that tells the model what to do
next:

```python
preview = f"Would add {company} ({role}) as '{status}'" + (f" — notes: {notes}" if notes else "")

if not confirm:
    return f"CONFIRMATION NEEDED: {preview}. Ask the user to confirm, then call again with confirm=True."
```

Only a second call with `confirm=True` reaches the `INSERT`/`UPDATE`.

`update_application_status` goes further: it reads the current row *before* building the
preview, so the preview is a real before/after diff rather than a restatement of the
arguments — and it fails fast on a bad id instead of previewing a write that could never
land:

```python
current = conn.execute(
    "SELECT company, status, notes FROM applications WHERE id = ?", (application_id,)
).fetchone()

if current is None:
    return f"No application found with id {application_id}."

preview = (
    f"Would change {current['company']}: status '{current['status']}' -> '{new_status}'"
    + (f", notes -> '{notes}'" if notes else "")
)
```

The docstrings are part of the mechanism, not decoration — they are what the model actually
reads when deciding how to call the tool:

> This is a write action. Call it first WITHOUT confirm=True to preview the change. Only
> call it again WITH confirm=True after the user has explicitly agreed to the preview.

### What this does and doesn't get you

Worth being clear about, because the gaps are real:

- **The server is stateless between the two calls.** It stores no pending-change token, so
  nothing enforces that the `confirm=True` call carries the same arguments as the previewed
  one. A model could preview one change and commit a different one. Closing this properly
  means returning a server-generated token from the preview and requiring it on commit.
- **The guardrail covers the two database writes, not every write.** `save_prompt` writes
  to `prompts.json` — overwriting any existing key — with no `confirm` parameter and no
  preview. It predates the pattern and hasn't been brought in line.
- **It is a convention, not an enforcement boundary.** The protection comes from the tool
  refusing to act on one call; a client that always passes `confirm=True` defeats it. It
  raises the bar against accidental writes, not against a determined caller.

## Agent orchestration

`ask_job_agent` is a thin MCP wrapper around a LangGraph agent defined in
`job_search_agent.py`. The agent has its own tools, which are **not** exposed over MCP — the
client sees one natural-language entry point, and the agent decides internally which of its
tools to call:

- `score_job_description(description)` — rule-based keyword/red-flag scoring
- `check_application_status(company)` — fuzzy `LIKE` lookup against `applications`
- `calculate(expression)` — arithmetic

Tools are bound to the model with `bind_tools`, which is what makes them visible to it as
callable functions:

```python
tools = [score_job_description, check_application_status, calculate]

model = ChatAnthropic(model="claude-sonnet-4-6", temperature=0)
model_with_tools = model.bind_tools(tools)
```

The graph is the standard ReAct cycle, built from LangGraph prebuilts:

```python
graph = StateGraph(MessagesState)
graph.add_node("agent", agent_node)
graph.add_node("tools", ToolNode(tools))

graph.add_edge(START, "agent")
graph.add_conditional_edges("agent", tools_condition)
graph.add_edge("tools", "agent")

app = graph.compile()
```

- **`StateGraph(MessagesState)`** — `MessagesState` is the prebuilt schema: a single
  `messages` key with an append reducer, so each node returning `{"messages": [...]}` adds
  to the transcript rather than replacing it. No custom state.
- **`ToolNode(tools)`** — prebuilt executor. It reads `tool_calls` off the last AI message,
  runs the matching functions, and appends their results as tool messages.
- **`tools_condition`** — prebuilt router on the conditional edge out of `agent`. If the
  last AI message carries tool calls it routes to `"tools"`; otherwise to `END`. The `END`
  path is implicit — the code never names `END` in an edge.
- **`tools -> agent`** is unconditional, closing the loop: the model sees tool results and
  either calls more tools or answers. The cycle terminates when it stops requesting tools.

**No checkpointer.** `graph.compile()` is called without one, so there is no persistence and
no `thread_id` — every `ask_job_agent` call starts from an empty message list. The agent has
no memory across MCP calls, by omission rather than by design.

One implementation note: `ask_job_agent` logs to **stderr**, not stdout. On stdio transport
stdout is the protocol channel, and printing there corrupts the MCP stream.

## Setup

Requires Python 3.12+. Dependencies are in `pyproject.toml`, pinned in `uv.lock`:

```bash
uv sync
```

Set an Anthropic API key. `ChatAnthropic` reads it implicitly from the environment:

```bash
export ANTHROPIC_API_KEY=...
```

It is needed at **server start**, not just when `ask_job_agent` is called — `mcp_server.py`
imports the compiled graph at module level, which constructs `ChatAnthropic` on import.

Create and seed the database. `application.db` is gitignored and not in the repo, so this
step is required or every database-backed tool will fail:

```bash
python seed_db.py     # creates application.db, inserts 16 sample rows
python check_db.py    # optional: prints the table list
```

Run these from the repo root. `seed_db.py` and `check_db.py` open `application.db` by
relative path, while the server resolves it against its own directory — they only agree
when the working directory is the repo root. Note `seed_db.py` does a plain insert with no
deduplication, so running it twice duplicates all 16 rows.

## Running

Start the MCP server (stdio):

```bash
python mcp_server.py
```

Because `mcp[cli]` is installed, `mcp run mcp_server.py` and `mcp dev mcp_server.py` also
work; the latter is the easiest way to poke at the tools without wiring up a client.

Run the agent standalone, which prints a full message trace for a hardcoded demo query —
useful for seeing the ReAct loop step through tool calls:

```bash
python job_search_agent.py
```

To connect a client, point it at the server script. The repo ships no client config; for a
stdio client the entry is roughly:

```json
{
  "mcpServers": {
    "personal-assistant": {
      "command": "python",
      "args": ["/absolute/path/to/mcp_server.py"]
    }
  }
}
```

Transport is stdio only — `mcp.run(transport="stdio")` is hardcoded, with no SSE or HTTP
option and no host/port configuration.

## Repo layout

```
mcp_server.py         MCP server — 6 tools, stdio transport
job_search_agent.py   LangGraph agent — 3 internal tools, ReAct graph
seed_db.py            Creates and seeds application.db
check_db.py           Prints the table list
pyproject.toml        Dependencies (Python >= 3.12)
```

CI (`.github/workflows/check.yaml`) runs `python -m py_compile *.py` on pull requests to
`main` — a syntax check only. There are no tests.
