"""Template executor that can be started by the MCP server."""

import os
import signal
import sys
from typing import Any

from pycolonies import Colonies, colonies_client, PythonExecutor


class SimplePythonExecutor(PythonExecutor):
    """A simple Python executor for testing and development."""

    def __init__(self, executor_name: str | None = None, executor_type: str | None = None):
        """Initialize the executor."""
        # Get configuration from environment
        server_host = os.getenv("COLONIES_SERVER_HOST", "localhost")
        server_port = int(os.getenv("COLONIES_SERVER_PORT", "50080"))
        server_tls = os.getenv("COLONIES_SERVER_TLS", "false").lower() == "true"

        colony_name = os.getenv("COLONIES_COLONY_NAME", "dev")
        colony_prvkey = os.getenv("COLONIES_COLONY_PRVKEY", "")

        # Use provided executor name/type or get from environment
        self.executor_name = executor_name or os.getenv("COLONIES_EXECUTOR_NAME", "mcp-executor")
        self.executor_type = executor_type or os.getenv("COLONIES_EXECUTOR_TYPE", "python-executor")

        # Initialize Colonies client
        self.colonies = Colonies(server_host, server_port, server_tls)
        self.colony_name = colony_name
        self.colony_prvkey = colony_prvkey

        # Register the executor
        print(f"Registering executor: {self.executor_name} (type: {self.executor_type})")
        executor = self.colonies.add_executor(
            colony_name,
            self.executor_name,
            self.executor_type,
            colony_prvkey,
        )
        self.executor_id = executor.executorid
        self.executor_prvkey = executor.executorprvkey

        print(f"Executor registered with ID: {self.executor_id}")

        # Approve the executor
        print("Approving executor...")
        self.colonies.approve_executor(self.executor_id, colony_prvkey)
        print("Executor approved and ready to process tasks!")

        # Set up signal handler for graceful shutdown
        signal.signal(signal.SIGINT, self.signal_handler)
        signal.signal(signal.SIGTERM, self.signal_handler)

        self.running = True

    def signal_handler(self, signum: Any, frame: Any) -> None:
        """Handle shutdown signals."""
        print("\nShutting down executor...")
        self.running = False
        sys.exit(0)

    def execute(self, process: Any) -> None:
        """Execute a process."""
        func_name = process.functionspec.func
        print(f"\n{'='*60}")
        print(f"Executing function: {func_name}")
        print(f"Process ID: {process.processid}")
        print(f"{'='*60}")

        # Get function arguments
        args = process.functionspec.args if hasattr(process.functionspec, 'args') else []
        kwargs = process.functionspec.kwargs if hasattr(process.functionspec, 'kwargs') else {}

        print(f"Args: {args}")
        print(f"Kwargs: {kwargs}")

        try:
            # Execute based on function name
            if func_name == "echo":
                result = self.echo(*args, **kwargs)
            elif func_name == "add":
                result = self.add(*args, **kwargs)
            elif func_name == "hello":
                result = self.hello(*args, **kwargs)
            else:
                result = f"Unknown function: {func_name}"
                print(f"Warning: {result}")

            # Add output attribute
            print(f"Result: {result}")
            self.colonies.add_attribute(
                process.processid,
                "result",
                str(result),
                "Out",
                self.executor_prvkey,
            )

            # Close process as successful
            self.colonies.close_successful(process.processid, self.executor_prvkey)
            print("Process completed successfully!")

        except Exception as e:
            error_msg = f"Error executing {func_name}: {str(e)}"
            print(f"ERROR: {error_msg}")
            self.colonies.close_failed(
                process.processid,
                error_msg,
                self.executor_prvkey,
            )

    def echo(self, *args: Any, **kwargs: Any) -> str:
        """Echo function - returns the arguments."""
        message = kwargs.get("message") or (args[0] if args else "Hello, World!")
        return f"Echo: {message}"

    def add(self, *args: Any, **kwargs: Any) -> int:
        """Add function - adds two numbers."""
        a = int(kwargs.get("a", args[0] if len(args) > 0 else 0))
        b = int(kwargs.get("b", args[1] if len(args) > 1 else 0))
        return a + b

    def hello(self, *args: Any, **kwargs: Any) -> str:
        """Hello function - greets a person."""
        name = kwargs.get("name") or (args[0] if args else "World")
        return f"Hello, {name}!"

    def start(self) -> None:
        """Start the executor main loop."""
        print(f"\nExecutor '{self.executor_name}' is now running...")
        print(f"Listening for processes of type: {self.executor_type}")
        print("Press Ctrl+C to stop\n")

        while self.running:
            try:
                # Try to assign a process (with 10 second timeout)
                process = self.colonies.assign(
                    self.colony_name,
                    10,  # timeout in seconds
                    self.executor_prvkey,
                )

                if process:
                    self.execute(process)

            except KeyboardInterrupt:
                print("\nReceived interrupt signal")
                break
            except Exception as e:
                if "no processess can be selected for assignment" not in str(e).lower():
                    print(f"Error: {e}")


def main() -> None:
    """Main entry point."""
    executor_name = os.getenv("EXECUTOR_NAME")
    executor_type = os.getenv("EXECUTOR_TYPE")

    executor = SimplePythonExecutor(executor_name, executor_type)
    executor.start()


if __name__ == "__main__":
    main()
