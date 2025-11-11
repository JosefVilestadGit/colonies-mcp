"""MCP server for ColonyOS integration."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from mcp.server import Server
from mcp.types import Tool, TextContent
from pycolonies import Colonies, func_spec, Crypto


# Initialize MCP server
app = Server("mcp-colonies")

# Global colonies client (initialized on first use)
_colonies_client: Colonies | None = None
_colony_name: str | None = None
_colony_prvkey: str | None = None
_executor_name: str | None = None
_executor_prvkey: str | None = None

# Track running executors (name -> subprocess.Popen)
_running_executors: dict[str, subprocess.Popen] = {}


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


def get_colonies_repo_path() -> Path:
    """Get the path to the colonies repository."""
    # Try common locations
    repo_path_env = os.getenv("COLONIES_REPO_PATH")
    if repo_path_env:
        return Path(repo_path_env)

    # Try relative to this MCP server
    possible_paths = [
        Path("/home/ayag/git/colonies"),
        Path.home() / "git" / "colonies",
        Path(__file__).parent.parent.parent.parent / "colonies",
    ]

    for path in possible_paths:
        if path.exists() and (path / "docker-compose.yml").exists():
            return path

    raise FileNotFoundError(
        "Could not find colonies repository. Set COLONIES_REPO_PATH environment variable."
    )


def run_docker_compose(args: list[str], cwd: Path) -> tuple[int, str, str]:
    """Run docker-compose command and return exit code, stdout, stderr."""
    try:
        result = subprocess.run(
            ["docker-compose"] + args,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=120,
        )
        return result.returncode, result.stdout, result.stderr
    except subprocess.TimeoutExpired:
        return 1, "", "Command timed out after 120 seconds"
    except FileNotFoundError:
        return 1, "", "docker-compose command not found. Please install Docker Compose."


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
        Tool(
            name="close_process_successful",
            description="Mark a running process as successfully completed. "
            "This closes the process with a successful status. "
            "Requires executor privileges.",
            inputSchema={
                "type": "object",
                "properties": {
                    "process_id": {
                        "type": "string",
                        "description": "The process ID to close as successful",
                    },
                },
                "required": ["process_id"],
            },
        ),
        Tool(
            name="close_process_failed",
            description="Mark a running process as failed. "
            "This closes the process with a failed status and optional error message. "
            "Requires executor privileges.",
            inputSchema={
                "type": "object",
                "properties": {
                    "process_id": {
                        "type": "string",
                        "description": "The process ID to close as failed",
                    },
                    "error_message": {
                        "type": "string",
                        "description": "Error message explaining why the process failed",
                    },
                },
                "required": ["process_id"],
            },
        ),
        Tool(
            name="delete_process",
            description="Delete a process from the system. "
            "This permanently removes the process and its history. "
            "Use with caution - this action cannot be undone.",
            inputSchema={
                "type": "object",
                "properties": {
                    "process_id": {
                        "type": "string",
                        "description": "The process ID to delete",
                    },
                },
                "required": ["process_id"],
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
        Tool(
            name="list_functions_by_executor",
            description="List all functions registered by a specific executor. "
            "This shows what capabilities/functions the executor can execute.",
            inputSchema={
                "type": "object",
                "properties": {
                    "executor_name": {
                        "type": "string",
                        "description": "The executor name to query for functions",
                    },
                },
                "required": ["executor_name"],
            },
        ),
        Tool(
            name="list_functions_by_colony",
            description="List all functions available in the colony. "
            "This shows all capabilities across all executors in the colony.",
            inputSchema={
                "type": "object",
                "properties": {},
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
        # Development server management tools
        Tool(
            name="start_colonies_dev_server",
            description="Start a local ColonyOS development server using Docker Compose. "
            "This will start TimescaleDB, MinIO, and the Colonies server with all "
            "dependencies. Useful for local development and testing.",
            inputSchema={
                "type": "object",
                "properties": {
                    "detached": {
                        "type": "boolean",
                        "description": "Run containers in the background (default: true)",
                        "default": True,
                    },
                },
            },
        ),
        Tool(
            name="stop_colonies_dev_server",
            description="Stop the local ColonyOS development server and remove containers",
            inputSchema={
                "type": "object",
                "properties": {
                    "remove_volumes": {
                        "type": "boolean",
                        "description": "Remove data volumes (will delete all data!)",
                        "default": False,
                    },
                },
            },
        ),
        Tool(
            name="check_colonies_server_status",
            description="Check if the ColonyOS development server is running and healthy",
            inputSchema={
                "type": "object",
                "properties": {},
            },
        ),
        Tool(
            name="get_colonies_logs",
            description="Get logs from the ColonyOS development server containers",
            inputSchema={
                "type": "object",
                "properties": {
                    "service": {
                        "type": "string",
                        "description": "Specific service to get logs from (e.g., 'colonies-server', 'timescaledb', 'minio'). "
                        "If not specified, shows logs from all services.",
                    },
                    "tail": {
                        "type": "integer",
                        "description": "Number of lines to show from the end of logs",
                        "default": 100,
                    },
                },
            },
        ),
        # Executor runtime management tools
        Tool(
            name="start_python_executor",
            description="Start a Python executor that can process tasks from the dev server. "
            "The executor will automatically register with the colony, get approved, "
            "and start listening for tasks to execute.",
            inputSchema={
                "type": "object",
                "properties": {
                    "executor_name": {
                        "type": "string",
                        "description": "Name for this executor instance (default: mcp-executor)",
                        "default": "mcp-executor",
                    },
                    "executor_type": {
                        "type": "string",
                        "description": "Type of executor (default: python-executor)",
                        "default": "python-executor",
                    },
                },
            },
        ),
        Tool(
            name="stop_python_executor",
            description="Stop a running Python executor",
            inputSchema={
                "type": "object",
                "properties": {
                    "executor_name": {
                        "type": "string",
                        "description": "Name of the executor to stop (default: mcp-executor)",
                        "default": "mcp-executor",
                    },
                },
            },
        ),
        Tool(
            name="list_running_executors",
            description="List all Python executors started by this MCP server",
            inputSchema={
                "type": "object",
                "properties": {},
            },
        ),
        # Security/Crypto tools
        Tool(
            name="generate_keypair",
            description="Generate a new Ed25519 keypair (ID and private key). "
            "This is equivalent to 'colonies security generate' command. "
            "Use this to create identities for colonies, executors, users, or servers. "
            "Returns both the ID (public identity) and private key.",
            inputSchema={
                "type": "object",
                "properties": {
                    "purpose": {
                        "type": "string",
                        "description": "Description of what this keypair will be used for (e.g., 'colony', 'executor', 'user', 'server')",
                        "default": "general",
                    },
                },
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

        elif name == "close_process_successful":
            process_id = arguments["process_id"]

            try:
                # Close the process as successful
                colonies.close_successful(process_id, executor_prvkey or colony_prvkey)

                return [
                    TextContent(
                        type="text",
                        text=f"✅ Process {process_id} marked as successful!",
                    )
                ]

            except Exception as e:
                return [
                    TextContent(
                        type="text",
                        text=f"Error closing process as successful: {str(e)}\n\n"
                        f"Note: You need executor privileges to close processes. "
                        f"Make sure COLONIES_EXECUTOR_PRVKEY is set.",
                    )
                ]

        elif name == "close_process_failed":
            process_id = arguments["process_id"]
            error_message = arguments.get("error_message", "Process marked as failed")

            try:
                # Close the process as failed
                colonies.close_failed(
                    process_id,
                    error_message,
                    executor_prvkey or colony_prvkey,
                )

                return [
                    TextContent(
                        type="text",
                        text=f"✅ Process {process_id} marked as failed!\n\n"
                        f"Error message: {error_message}",
                    )
                ]

            except Exception as e:
                return [
                    TextContent(
                        type="text",
                        text=f"Error closing process as failed: {str(e)}\n\n"
                        f"Note: You need executor privileges to close processes. "
                        f"Make sure COLONIES_EXECUTOR_PRVKEY is set.",
                    )
                ]

        elif name == "delete_process":
            process_id = arguments["process_id"]

            try:
                # Delete the process
                colonies.delete_process(process_id, colony_prvkey)

                return [
                    TextContent(
                        type="text",
                        text=f"✅ Process {process_id} deleted successfully!\n\n"
                        f"⚠️  This action cannot be undone. The process and its history "
                        f"have been permanently removed.",
                    )
                ]

            except Exception as e:
                return [
                    TextContent(
                        type="text",
                        text=f"Error deleting process: {str(e)}\n\n"
                        f"Note: You need colony owner privileges to delete processes. "
                        f"Make sure COLONIES_COLONY_PRVKEY is set.",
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

        elif name == "list_functions_by_executor":
            executor_name = arguments["executor_name"]

            try:
                # Get functions registered by this executor
                functions = colonies.get_functions_by_executor(
                    colony_name,
                    executor_name,
                    colony_prvkey,
                )

                if not functions:
                    return [
                        TextContent(
                            type="text",
                            text=f"No functions registered by executor '{executor_name}'",
                        )
                    ]

                result = [
                    {
                        "function_name": f.funcname,
                        "executor_name": f.executorname,
                    }
                    for f in functions
                ]

                return [
                    TextContent(
                        type="text",
                        text=f"Functions registered by executor '{executor_name}' ({len(result)}):\n\n"
                        + json.dumps(result, indent=2),
                    )
                ]

            except Exception as e:
                return [
                    TextContent(
                        type="text",
                        text=f"Error getting functions for executor: {str(e)}",
                    )
                ]

        elif name == "list_functions_by_colony":
            try:
                # Get all functions available in the colony
                functions = colonies.get_functions_by_colony(
                    colony_name,
                    colony_prvkey,
                )

                if not functions:
                    return [
                        TextContent(
                            type="text",
                            text=f"No functions registered in colony '{colony_name}'",
                        )
                    ]

                result = [
                    {
                        "function_name": f.funcname,
                        "executor_name": f.executorname,
                    }
                    for f in functions
                ]

                # Group by executor for better readability
                by_executor = {}
                for f in functions:
                    if f.executorname not in by_executor:
                        by_executor[f.executorname] = []
                    by_executor[f.executorname].append(f.funcname)

                summary = "\n".join([
                    f"  {executor}: {', '.join(funcs)}"
                    for executor, funcs in sorted(by_executor.items())
                ])

                return [
                    TextContent(
                        type="text",
                        text=f"Functions available in colony '{colony_name}' ({len(result)} total):\n\n"
                        f"{summary}\n\n"
                        f"Detailed list:\n"
                        + json.dumps(result, indent=2),
                    )
                ]

            except Exception as e:
                return [
                    TextContent(
                        type="text",
                        text=f"Error getting functions for colony: {str(e)}",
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

        # Development server management tools
        elif name == "start_colonies_dev_server":
            detached = arguments.get("detached", True)

            try:
                repo_path = get_colonies_repo_path()

                # Check if .env file exists
                env_file = repo_path / ".env"
                if not env_file.exists():
                    return [
                        TextContent(
                            type="text",
                            text=f"Error: .env file not found at {env_file}\n\n"
                            f"Please create a .env file in the colonies repository with required configuration.\n"
                            f"You can use .env.example as a template.",
                        )
                    ]

                # Start docker-compose
                args = ["up"]
                if detached:
                    args.append("-d")

                returncode, stdout, stderr = run_docker_compose(args, repo_path)

                if returncode == 0:
                    status_msg = "ColonyOS development server started successfully!"
                    if detached:
                        status_msg += "\n\nContainers are running in the background."
                        status_msg += "\nUse 'check_colonies_server_status' to verify the server is ready."
                        status_msg += "\nUse 'get_colonies_logs' to view logs."

                    return [
                        TextContent(
                            type="text",
                            text=f"{status_msg}\n\nOutput:\n{stdout}\n{stderr}",
                        )
                    ]
                else:
                    return [
                        TextContent(
                            type="text",
                            text=f"Error starting ColonyOS server:\n{stderr}\n{stdout}",
                        )
                    ]

            except FileNotFoundError as e:
                return [
                    TextContent(
                        type="text",
                        text=f"Error: {str(e)}\n\n"
                        f"Please ensure the colonies repository is cloned and accessible.",
                    )
                ]

        elif name == "stop_colonies_dev_server":
            remove_volumes = arguments.get("remove_volumes", False)

            try:
                repo_path = get_colonies_repo_path()

                args = ["down"]
                if remove_volumes:
                    args.append("-v")

                returncode, stdout, stderr = run_docker_compose(args, repo_path)

                if returncode == 0:
                    msg = "ColonyOS development server stopped successfully!"
                    if remove_volumes:
                        msg += "\n\nWarning: All data volumes have been removed!"
                    return [
                        TextContent(
                            type="text",
                            text=f"{msg}\n\nOutput:\n{stdout}",
                        )
                    ]
                else:
                    return [
                        TextContent(
                            type="text",
                            text=f"Error stopping ColonyOS server:\n{stderr}\n{stdout}",
                        )
                    ]

            except FileNotFoundError as e:
                return [
                    TextContent(
                        type="text",
                        text=f"Error: {str(e)}",
                    )
                ]

        elif name == "check_colonies_server_status":
            try:
                repo_path = get_colonies_repo_path()

                # Get running containers
                returncode, stdout, stderr = run_docker_compose(["ps"], repo_path)

                if returncode != 0:
                    return [
                        TextContent(
                            type="text",
                            text=f"Error checking status:\n{stderr}\n{stdout}",
                        )
                    ]

                # Check if colonies-server is running and healthy
                status_lines = stdout.strip().split('\n')
                server_running = any('colonies-server' in line and 'Up' in line for line in status_lines)

                if server_running:
                    # Try to connect to the server API
                    try:
                        import httpx
                        response = httpx.get("http://localhost:50080/health", timeout=5.0)
                        if response.status_code == 200:
                            status = "✅ ColonyOS server is running and healthy!"
                        else:
                            status = "⚠️  ColonyOS server is running but not responding to health checks"
                    except Exception:
                        status = "⚠️  ColonyOS server containers are up but API is not yet ready"

                    return [
                        TextContent(
                            type="text",
                            text=f"{status}\n\nContainer status:\n{stdout}",
                        )
                    ]
                else:
                    return [
                        TextContent(
                            type="text",
                            text=f"❌ ColonyOS server is not running\n\nContainer status:\n{stdout}",
                        )
                    ]

            except FileNotFoundError as e:
                return [
                    TextContent(
                        type="text",
                        text=f"Error: {str(e)}",
                    )
                ]

        elif name == "get_colonies_logs":
            service = arguments.get("service")
            tail = arguments.get("tail", 100)

            try:
                repo_path = get_colonies_repo_path()

                args = ["logs", f"--tail={tail}"]
                if service:
                    args.append(service)

                returncode, stdout, stderr = run_docker_compose(args, repo_path)

                if returncode == 0:
                    return [
                        TextContent(
                            type="text",
                            text=f"Logs (last {tail} lines):\n\n{stdout}",
                        )
                    ]
                else:
                    return [
                        TextContent(
                            type="text",
                            text=f"Error getting logs:\n{stderr}\n{stdout}",
                        )
                    ]

            except FileNotFoundError as e:
                return [
                    TextContent(
                        type="text",
                        text=f"Error: {str(e)}",
                    )
                ]

        # Executor runtime management tools
        elif name == "start_python_executor":
            global _running_executors

            executor_name = arguments.get("executor_name", "mcp-executor")
            executor_type = arguments.get("executor_type", "python-executor")

            # Check if executor with this name is already running
            if executor_name in _running_executors:
                proc = _running_executors[executor_name]
                if proc.poll() is None:  # Still running
                    return [
                        TextContent(
                            type="text",
                            text=f"Executor '{executor_name}' is already running (PID: {proc.pid})",
                        )
                    ]
                else:
                    # Process died, remove it
                    del _running_executors[executor_name]

            try:
                # Get the path to the executor template
                executor_script = Path(__file__).parent / "executor_template.py"

                if not executor_script.exists():
                    return [
                        TextContent(
                            type="text",
                            text=f"Error: Executor template not found at {executor_script}",
                        )
                    ]

                # Get environment variables
                env = os.environ.copy()
                env["EXECUTOR_NAME"] = executor_name
                env["EXECUTOR_TYPE"] = executor_type

                # Start the executor as a subprocess
                proc = subprocess.Popen(
                    [sys.executable, str(executor_script)],
                    env=env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                )

                _running_executors[executor_name] = proc

                # Wait a moment and check if it started successfully
                time.sleep(2)
                if proc.poll() is not None:
                    # Process died immediately
                    output = proc.stdout.read() if proc.stdout else ""
                    return [
                        TextContent(
                            type="text",
                            text=f"Error starting executor '{executor_name}':\n{output}",
                        )
                    ]

                return [
                    TextContent(
                        type="text",
                        text=f"✅ Python executor '{executor_name}' started successfully!\n\n"
                        f"Name: {executor_name}\n"
                        f"Type: {executor_type}\n"
                        f"PID: {proc.pid}\n\n"
                        f"The executor is now listening for tasks. You can submit tasks using:\n"
                        f"submit_function_spec with executor_type='{executor_type}'",
                    )
                ]

            except Exception as e:
                return [
                    TextContent(
                        type="text",
                        text=f"Error starting executor: {str(e)}",
                    )
                ]

        elif name == "stop_python_executor":
            global _running_executors

            executor_name = arguments.get("executor_name", "mcp-executor")

            if executor_name not in _running_executors:
                return [
                    TextContent(
                        type="text",
                        text=f"Executor '{executor_name}' is not running",
                    )
                ]

            proc = _running_executors[executor_name]

            if proc.poll() is not None:
                # Already stopped
                del _running_executors[executor_name]
                return [
                    TextContent(
                        type="text",
                        text=f"Executor '{executor_name}' was not running",
                    )
                ]

            # Stop the process
            proc.terminate()

            # Wait up to 5 seconds for graceful shutdown
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                # Force kill if it doesn't stop gracefully
                proc.kill()
                proc.wait()

            del _running_executors[executor_name]

            return [
                TextContent(
                    type="text",
                    text=f"✅ Executor '{executor_name}' stopped successfully",
                )
            ]

        elif name == "list_running_executors":
            global _running_executors

            if not _running_executors:
                return [
                    TextContent(
                        type="text",
                        text="No executors are currently running",
                    )
                ]

            # Check which executors are actually still running
            running = []
            to_remove = []

            for name, proc in _running_executors.items():
                if proc.poll() is None:  # Still running
                    running.append({
                        "name": name,
                        "pid": proc.pid,
                        "status": "running",
                    })
                else:
                    to_remove.append(name)

            # Clean up dead processes
            for name in to_remove:
                del _running_executors[name]

            if not running:
                return [
                    TextContent(
                        type="text",
                        text="No executors are currently running",
                    )
                ]

            return [
                TextContent(
                    type="text",
                    text=f"Running executors ({len(running)}):\n\n"
                    + json.dumps(running, indent=2),
                )
            ]

        # Security/Crypto tools
        elif name == "generate_keypair":
            purpose = arguments.get("purpose", "general")

            try:
                # Create a new Crypto instance which generates a new keypair
                crypto = Crypto()

                # Get the private key
                prvkey = crypto.prvkey()

                # Derive the ID from the private key
                identity_id = crypto.id(prvkey)

                return [
                    TextContent(
                        type="text",
                        text=f"✅ New Ed25519 keypair generated!\n\n"
                        f"Purpose: {purpose}\n\n"
                        f"ID (Public Identity):\n{identity_id}\n\n"
                        f"Private Key:\n{prvkey}\n\n"
                        f"⚠️  IMPORTANT: Keep the private key secure and never share it!\n"
                        f"The ID is public and can be shared.\n\n"
                        f"Example usage:\n"
                        f"- Colony: Use ID as COLONIES_COLONY_ID and prvkey as COLONIES_COLONY_PRVKEY\n"
                        f"- Executor: Use ID as COLONIES_EXECUTOR_ID and prvkey as COLONIES_EXECUTOR_PRVKEY\n"
                        f"- Server: Use ID as COLONIES_SERVER_ID and prvkey as COLONIES_SERVER_PRVKEY",
                    )
                ]

            except Exception as e:
                return [
                    TextContent(
                        type="text",
                        text=f"Error generating keypair: {str(e)}",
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
