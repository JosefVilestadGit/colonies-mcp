"""MCP server for ColonyOS integration."""

import json
import os
from typing import Any

from mcp.server import Server
from mcp.types import Tool, TextContent
from pycolonies import Colonies, func_spec


# Initialize MCP server
app = Server("mcp-colonies")

# Global colonies client (initialized on first use)
_colonies_client: Colonies | None = None
_colony_name: str | None = None
_colony_prvkey: str | None = None
_executor_name: str | None = None
_executor_prvkey: str | None = None


def get_colonies_client() -> tuple[Colonies, str, str, str, str]:
    """Get or create the colonies client from environment variables."""
    global _colonies_client, _colony_name, _colony_prvkey, _executor_name, _executor_prvkey

    if _colonies_client is None:
        # Initialize from environment variables
        server_host = os.getenv("COLONIES_SERVER_HOST", "localhost")
        server_port = int(os.getenv("COLONIES_SERVER_PORT", "8080"))
        server_tls = os.getenv("COLONIES_SERVER_TLS", "false").lower() == "true"

        _colony_name = os.getenv("COLONIES_COLONY_NAME", "")
        _colony_prvkey = os.getenv("COLONIES_COLONY_PRVKEY", "")
        _executor_name = os.getenv("COLONIES_EXECUTOR_NAME", "")
        _executor_prvkey = os.getenv("COLONIES_EXECUTOR_PRVKEY", "")

        if not _colony_name:
            raise ValueError("COLONIES_COLONY_NAME environment variable is required")

        _colonies_client = Colonies(server_host, server_port, server_tls)

    return _colonies_client, _colony_name, _colony_prvkey, _executor_name, _executor_prvkey


@app.list_tools()
async def list_tools() -> list[Tool]:
    """List available ColonyOS tools."""
    return [
        # Process/Function tools
        Tool(
            name="submit_function_spec",
            description="Submit a function specification to create a process in ColonyOS. "
            "The function spec defines what computation to run, resource requirements, "
            "and execution conditions.",
            inputSchema={
                "type": "object",
                "properties": {
                    "func_name": {
                        "type": "string",
                        "description": "Name of the function to execute",
                    },
                    "executor_type": {
                        "type": "string",
                        "description": "Type of executor that should run this function",
                    },
                    "args": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Arguments to pass to the function",
                        "default": [],
                    },
                    "kwargs": {
                        "type": "object",
                        "description": "Keyword arguments to pass to the function",
                        "default": {},
                    },
                    "priority": {
                        "type": "integer",
                        "description": "Priority of the process (higher = more important)",
                        "default": 0,
                    },
                    "max_exec_time": {
                        "type": "integer",
                        "description": "Maximum execution time in seconds (-1 for unlimited)",
                        "default": -1,
                    },
                    "max_retries": {
                        "type": "integer",
                        "description": "Maximum number of retries if the process fails",
                        "default": 3,
                    },
                },
                "required": ["func_name", "executor_type"],
            },
        ),
        Tool(
            name="get_process",
            description="Get detailed information about a specific process by its ID",
            inputSchema={
                "type": "object",
                "properties": {
                    "process_id": {
                        "type": "string",
                        "description": "The process ID to query",
                    },
                },
                "required": ["process_id"],
            },
        ),
        Tool(
            name="list_waiting_processes",
            description="List all processes that are waiting to be assigned to an executor",
            inputSchema={
                "type": "object",
                "properties": {
                    "count": {
                        "type": "integer",
                        "description": "Maximum number of processes to return",
                        "default": 100,
                    },
                },
            },
        ),
        Tool(
            name="list_running_processes",
            description="List all processes that are currently running on executors",
            inputSchema={
                "type": "object",
                "properties": {
                    "count": {
                        "type": "integer",
                        "description": "Maximum number of processes to return",
                        "default": 100,
                    },
                },
            },
        ),
        Tool(
            name="list_successful_processes",
            description="List all processes that completed successfully",
            inputSchema={
                "type": "object",
                "properties": {
                    "count": {
                        "type": "integer",
                        "description": "Maximum number of processes to return",
                        "default": 100,
                    },
                },
            },
        ),
        Tool(
            name="list_failed_processes",
            description="List all processes that failed during execution",
            inputSchema={
                "type": "object",
                "properties": {
                    "count": {
                        "type": "integer",
                        "description": "Maximum number of processes to return",
                        "default": 100,
                    },
                },
            },
        ),
        # Executor tools
        Tool(
            name="list_executors",
            description="List all executors registered in the colony",
            inputSchema={
                "type": "object",
                "properties": {},
            },
        ),
        Tool(
            name="get_executor",
            description="Get detailed information about a specific executor",
            inputSchema={
                "type": "object",
                "properties": {
                    "executor_id": {
                        "type": "string",
                        "description": "The executor ID to query",
                    },
                },
                "required": ["executor_id"],
            },
        ),
        Tool(
            name="add_executor",
            description="Register a new executor in the colony",
            inputSchema={
                "type": "object",
                "properties": {
                    "executor_name": {
                        "type": "string",
                        "description": "Name for the new executor",
                    },
                    "executor_type": {
                        "type": "string",
                        "description": "Type of the executor",
                    },
                },
                "required": ["executor_name", "executor_type"],
            },
        ),
        Tool(
            name="approve_executor",
            description="Approve an executor to allow it to start processing tasks",
            inputSchema={
                "type": "object",
                "properties": {
                    "executor_id": {
                        "type": "string",
                        "description": "The executor ID to approve",
                    },
                },
                "required": ["executor_id"],
            },
        ),
        # Colony tools
        Tool(
            name="get_colony",
            description="Get information about the current colony",
            inputSchema={
                "type": "object",
                "properties": {},
            },
        ),
        # Workflow tools
        Tool(
            name="submit_workflow",
            description="Submit a workflow (DAG of processes) to ColonyOS. "
            "Each step in the workflow can depend on previous steps, allowing "
            "complex computational pipelines.",
            inputSchema={
                "type": "object",
                "properties": {
                    "workflow_spec": {
                        "type": "string",
                        "description": "JSON string containing the workflow specification "
                        "with an array of function specs and their dependencies",
                    },
                },
                "required": ["workflow_spec"],
            },
        ),
    ]


@app.call_tool()
async def call_tool(name: str, arguments: Any) -> list[TextContent]:
    """Handle tool calls for ColonyOS operations."""
    try:
        colonies, colony_name, colony_prvkey, executor_name, executor_prvkey = (
            get_colonies_client()
        )

        # Process management tools
        if name == "submit_function_spec":
            func_name = arguments["func_name"]
            executor_type = arguments["executor_type"]
            args = arguments.get("args", [])
            kwargs = arguments.get("kwargs", {})
            priority = arguments.get("priority", 0)
            max_exec_time = arguments.get("max_exec_time", -1)
            max_retries = arguments.get("max_retries", 3)

            fs = func_spec(
                func=func_name,
                args=args,
                kwargs=kwargs,
                colonyname=colony_name,
                executortype=executor_type,
                priority=priority,
                maxexectime=max_exec_time,
                maxretries=max_retries,
            )

            process = colonies.submit_func_spec(fs, executor_prvkey or colony_prvkey)

            return [
                TextContent(
                    type="text",
                    text=f"Process submitted successfully!\n\n"
                    f"Process ID: {process.processid}\n"
                    f"State: {process.state}\n"
                    f"Function: {func_name}\n"
                    f"Executor Type: {executor_type}",
                )
            ]

        elif name == "get_process":
            process_id = arguments["process_id"]
            process = colonies.get_process(process_id, executor_prvkey or colony_prvkey)

            result = {
                "process_id": process.processid,
                "state": process.state,
                "is_assigned": process.isassigned,
                "assigned_executor_id": process.assignedexecutorid,
                "submission_time": str(process.submissiontime),
                "start_time": str(process.starttime) if process.starttime else None,
                "end_time": str(process.endtime) if process.endtime else None,
                "func_name": process.functionspec.func,
                "executor_type": process.functionspec.conditions.executortype,
                "args": process.functionspec.args,
                "kwargs": process.functionspec.kwargs,
            }

            if hasattr(process, 'output') and process.output:
                result["output"] = process.output

            if hasattr(process, 'errors') and process.errors:
                result["errors"] = process.errors

            return [
                TextContent(
                    type="text",
                    text=json.dumps(result, indent=2),
                )
            ]

        elif name == "list_waiting_processes":
            count = arguments.get("count", 100)
            processes = colonies.get_waiting_processes(colony_name, count, colony_prvkey)

            result = [
                {
                    "process_id": p.processid,
                    "func_name": p.functionspec.func,
                    "executor_type": p.functionspec.conditions.executortype,
                    "submission_time": str(p.submissiontime),
                }
                for p in processes
            ]

            return [
                TextContent(
                    type="text",
                    text=f"Found {len(result)} waiting process(es):\n\n"
                    + json.dumps(result, indent=2),
                )
            ]

        elif name == "list_running_processes":
            count = arguments.get("count", 100)
            processes = colonies.get_running_processes(colony_name, count, colony_prvkey)

            result = [
                {
                    "process_id": p.processid,
                    "func_name": p.functionspec.func,
                    "executor_type": p.functionspec.conditions.executortype,
                    "assigned_executor_id": p.assignedexecutorid,
                    "start_time": str(p.starttime),
                }
                for p in processes
            ]

            return [
                TextContent(
                    type="text",
                    text=f"Found {len(result)} running process(es):\n\n"
                    + json.dumps(result, indent=2),
                )
            ]

        elif name == "list_successful_processes":
            count = arguments.get("count", 100)
            processes = colonies.get_successful_processes(colony_name, count, colony_prvkey)

            result = [
                {
                    "process_id": p.processid,
                    "func_name": p.functionspec.func,
                    "executor_type": p.functionspec.conditions.executortype,
                    "end_time": str(p.endtime),
                }
                for p in processes
            ]

            return [
                TextContent(
                    type="text",
                    text=f"Found {len(result)} successful process(es):\n\n"
                    + json.dumps(result, indent=2),
                )
            ]

        elif name == "list_failed_processes":
            count = arguments.get("count", 100)
            processes = colonies.get_failed_processes(colony_name, count, colony_prvkey)

            result = [
                {
                    "process_id": p.processid,
                    "func_name": p.functionspec.func,
                    "executor_type": p.functionspec.conditions.executortype,
                    "end_time": str(p.endtime),
                    "errors": p.errors if hasattr(p, 'errors') else None,
                }
                for p in processes
            ]

            return [
                TextContent(
                    type="text",
                    text=f"Found {len(result)} failed process(es):\n\n"
                    + json.dumps(result, indent=2),
                )
            ]

        # Executor management tools
        elif name == "list_executors":
            executors = colonies.get_executors(colony_name, colony_prvkey)

            result = [
                {
                    "executor_id": e.executorid,
                    "executor_name": e.name,
                    "executor_type": e.type,
                    "state": e.state,
                }
                for e in executors
            ]

            return [
                TextContent(
                    type="text",
                    text=f"Found {len(result)} executor(s):\n\n"
                    + json.dumps(result, indent=2),
                )
            ]

        elif name == "get_executor":
            executor_id = arguments["executor_id"]
            executor = colonies.get_executor(executor_id, colony_prvkey)

            result = {
                "executor_id": executor.executorid,
                "executor_name": executor.name,
                "executor_type": executor.type,
                "colony_name": executor.colonyname,
                "state": executor.state,
            }

            return [
                TextContent(
                    type="text",
                    text=json.dumps(result, indent=2),
                )
            ]

        elif name == "add_executor":
            executor_name = arguments["executor_name"]
            executor_type = arguments["executor_type"]

            executor = colonies.add_executor(
                colony_name,
                executor_name,
                executor_type,
                colony_prvkey,
            )

            return [
                TextContent(
                    type="text",
                    text=f"Executor added successfully!\n\n"
                    f"Executor ID: {executor.executorid}\n"
                    f"Name: {executor.name}\n"
                    f"Type: {executor.type}\n"
                    f"State: {executor.state}\n\n"
                    f"Note: The executor needs to be approved before it can process tasks.",
                )
            ]

        elif name == "approve_executor":
            executor_id = arguments["executor_id"]
            colonies.approve_executor(executor_id, colony_prvkey)

            return [
                TextContent(
                    type="text",
                    text=f"Executor {executor_id} approved successfully!",
                )
            ]

        # Colony tools
        elif name == "get_colony":
            colony = colonies.get_colony(colony_name, colony_prvkey)

            result = {
                "colony_id": colony.colonyid,
                "name": colony.name,
            }

            return [
                TextContent(
                    type="text",
                    text=json.dumps(result, indent=2),
                )
            ]

        # Workflow tools
        elif name == "submit_workflow":
            workflow_spec = json.loads(arguments["workflow_spec"])

            # The workflow spec should be an array of function specs with dependencies
            # For now, we'll submit them as a process graph
            # This is a simplified implementation - full workflow support would need
            # the process graph API

            return [
                TextContent(
                    type="text",
                    text="Workflow submission requires process graph API. "
                    "For now, please submit individual function specs with parent dependencies.",
                )
            ]

        else:
            return [
                TextContent(
                    type="text",
                    text=f"Unknown tool: {name}",
                )
            ]

    except Exception as e:
        return [
            TextContent(
                type="text",
                text=f"Error: {str(e)}",
            )
        ]


def main() -> None:
    """Run the MCP server."""
    import asyncio
    from mcp.server.stdio import stdio_server

    async def run():
        async with stdio_server() as (read_stream, write_stream):
            await app.run(
                read_stream,
                write_stream,
                app.create_initialization_options(),
            )

    asyncio.run(run())


if __name__ == "__main__":
    main()
