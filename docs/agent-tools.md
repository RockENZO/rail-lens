# Controlled tool execution

The original Board & copilot route uses [answer](../backend/workbench/copilot.py), a typed optional Ollama plan and a constrained explanation. The Visual studio route uses [intent and workflow](../backend/workbench/visual_tools.py) for reproducible English routing. The mode selector controls retrieval and document processing. Visual grounding has its own provider selector.

| Request | Execution |
|---|---|
| Locate visual objects | POST /api/visual/ground runs a selected provider and stages proposals |
| Highlight regulators | resolve_entity → find_component → highlight_region uses exact imported BOM roles |
| What is connected to VDD? | get_connected_nets → get_component_pins returns physical membership |
| What if U7 loses power? | trace_power_dependencies → highlight_power_path follows reviewed directions |
| Check supply voltage | get_measurements → retrieve_datasheet → lookup_operating_conditions → verify_voltage → highlight_power_path |
| Report | Store.save_report records the successful workflow and GET /api/reports/{id} exports it |

Model execution is deliberately separate from analytical questions. A question highlights confirmed observations. If links are missing, the user can locate objects and review them first. Literal rails matter. A request for 1.8V cannot establish that VDD has that voltage. The router is a small grammar and can misclassify compound questions. Check the selected task and arguments in the trace.

## Limits and failures

VisualQuestion validates board, rail, optional measurement ID, selected node, scope, UUID and mode. Call restricts tool names and argument types. Session.run permits twelve distinct calls. An identical call or exhausted budget stops the workflow. Transient PostgreSQL operational failures retry twice after 100 and 200 ms. Validation failures never retry. A 25 s deadline and POST /api/visual/cancel/{execution} are checked between calls. Cancellation is cooperative. A running process can continue until its own timeout. Limits are per process, with three simultaneous workflows and one grounding operation. Node has a six-second timeout. Reports capture query, outputs, durations, retries, evidence and checks. Failed tool requests return HTTP details. Canceled attempts are not saved as successful reports.

Uploaded text is untrusted. It cannot name an executable or supply a tool plan. The grounding model can emit only proposals. Reviewer approval and structured checks remain necessary. Avoid exposing the loopback service to other users.

## Optional MCP

Run `uv run --script scripts/rail_mcp.py` from the checkout with the API on 127.0.0.1 port 8000. Configure an MCP client to start that command over stdio. [The bridge](../scripts/rail_mcp.py) exposes retrieve_datasheet(part,revision) and trace_power_dependencies(board_id,node,direction). It validates path tokens and uses a fixed loopback base without proxy inheritance. The SDK is installed separately. The local smoke test verified initialization and tool discovery. Client-specific integration was not tested.
