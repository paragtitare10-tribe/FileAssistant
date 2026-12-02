"""OpenRouter chat integration that lets an LLM call local filesystem tools.

Run the CLI with ``file-assistant "Find resumes mentioning Python"``. The tool
schemas tell the model which operations are available, and this module
validates and executes each requested call before sending its result back.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
from typing import Any

from .fs_tools import list_files, read_file, search_in_file, write_file
from .response_models import AssistantResponse


_OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
_DEFAULT_MODEL = "openai/gpt-4o-mini"

_SYSTEM_PROMPT = """You are a file assistant. Use the provided tools to inspect or
manage files when needed. Paths are relative to the current working directory
unless the user provides an absolute path. For requests to read a folder, list
its files and read the relevant ones. For searches, inspect candidate files and
use search_in_file for keyword queries; report only actual matches. For each
resume requested or matching the query, read the resume before extracting its
details. Summaries belong in a resume's "summary" field; do not write summary
files. Use write_file only when the user explicitly requests another file
operation. Never invent missing details: use null for unknown name/location
and empty lists for unknown skills, experience, or education. Return exactly
one JSON object with "success" (boolean) and "resumes" (array). Each resume
must have "name", "filename", "location", "summary", "skills", "experience",
and "education". Use an empty resumes array when there are no matches or no
resume applies. In each resume, "experience" must be an array of objects with
"job_title", "company", "duration", and "responsibilities" (an array of
strings). "education" must be an array of objects with "degree", "field",
"institution", and "graduation_year". Use null for unknown scalar values and
empty arrays for unknown lists. Set success to false if the requested operation
failed."""

_TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read text from a TXT, PDF, or DOCX file with metadata.",
            "parameters": {
                "type": "object",
                "properties": {"filepath": {"type": "string"}},
                "required": ["filepath"],
                "additionalProperties": False,
            },
            "strict": True,
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_files",
            "description": "List files in a directory, optionally filtered by extension.",
            "parameters": {
                "type": "object",
                "properties": {
                    "directory": {"type": "string"},
                    "extension": {"type": ["string", "null"]},
                },
                "required": ["directory", "extension"],
                "additionalProperties": False,
            },
            "strict": True,
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Write UTF-8 text to a file, creating parent directories.",
            "parameters": {
                "type": "object",
                "properties": {
                    "filepath": {"type": "string"},
                    "content": {"type": "string"},
                },
                "required": ["filepath", "content"],
                "additionalProperties": False,
            },
            "strict": True,
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_in_file",
            "description": "Search a supported file for a case-insensitive keyword.",
            "parameters": {
                "type": "object",
                "properties": {
                    "filepath": {"type": "string"},
                    "keyword": {"type": "string"},
                },
                "required": ["filepath", "keyword"],
                "additionalProperties": False,
            },
            "strict": True,
        },
    },
]

_TOOL_FUNCTIONS = {
    "read_file": (read_file, {"filepath"}),
    "list_files": (list_files, {"directory", "extension"}),
    "write_file": (write_file, {"filepath", "content"}),
    "search_in_file": (search_in_file, {"filepath", "keyword"}),
}


def _run_tool(name: str, arguments_json: str) -> dict[str, Any] | list[Any]:
    """Validate model-supplied arguments and dispatch to an allowed file tool."""
    try:
        arguments = json.loads(arguments_json)
    except json.JSONDecodeError as error:
        return {"success": False, "error": f"Invalid tool arguments: {error}"}

    tool = _TOOL_FUNCTIONS.get(name)
    if tool is None:
        return {"success": False, "error": f"Unknown tool: {name}"}
    function, expected_keys = tool
    if not isinstance(arguments, dict) or set(arguments) != expected_keys:
        return {
            "success": False,
            "error": f"{name} requires exactly these arguments: "
            f"{', '.join(sorted(expected_keys))}",
        }
    if any(
        not isinstance(value, str) and not (key == "extension" and value is None)
        for key, value in arguments.items()
    ):
        return {"success": False, "error": "Tool arguments must be strings."}

    return function(**arguments)


def _create_openrouter_client() -> Any:
    """Build the OpenRouter client, securely prompting if no key is configured."""
    try:
        from openai import OpenAI
    except ImportError as error:
        raise RuntimeError(
            "Install dependencies with 'pip install -r requirements.txt'."
        ) from error

    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        api_key = getpass.getpass("Enter your OpenRouter API key: ")
    if not api_key.strip():
        raise ValueError("An OpenRouter API key is required.")
    os.environ["OPENROUTER_API_KEY"] = api_key.strip()
    return OpenAI(
        base_url=_OPENROUTER_BASE_URL,
        api_key=os.environ["OPENROUTER_API_KEY"],
    )


def ask_assistant(
    query: str,
    model: str = _DEFAULT_MODEL,
    client: Any | None = None,
    max_tool_rounds: int = 8,
) -> AssistantResponse:
    """Answer a query through a bounded model/tool conversation.

    Each model response may invoke one or more filesystem tools; their results
    are sent back to the model until it returns a final answer. Inject ``client``
    to use a compatible client in tests or custom applications.
    """
    if max_tool_rounds < 1:
        raise ValueError("max_tool_rounds must be at least 1.")
    if client is None:
        client = _create_openrouter_client()

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {"role": "user", "content": query},
    ]

    for _ in range(max_tool_rounds):
        response = client.chat.completions.create(
            model=model,
            messages=messages,
            tools=_TOOL_DEFINITIONS,
            tool_choice="auto",
            response_format={"type": "json_object"},
        )
        assistant_message = response.choices[0].message
        tool_calls = assistant_message.tool_calls
        if not tool_calls:
            if assistant_message.content is None:
                raise RuntimeError("The model returned neither text nor tool calls.")
            return AssistantResponse.model_validate_json(
                assistant_message.content
            )

        messages.append(
            {
                "role": "assistant",
                "content": assistant_message.content,
                "tool_calls": [
                    {
                        "id": call.id,
                        "type": "function",
                        "function": {
                            "name": call.function.name,
                            "arguments": call.function.arguments,
                        },
                    }
                    for call in tool_calls
                ],
            }
        )
        for call in tool_calls:
            result = _run_tool(call.function.name, call.function.arguments)
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.id,
                    "content": json.dumps(result, ensure_ascii=False),
                }
            )

    raise RuntimeError(
        f"The model exceeded the limit of {max_tool_rounds} tool-call rounds."
    )


def main() -> None:
    """Parse CLI arguments, show progress, and print the model's answer."""
    parser = argparse.ArgumentParser(
        description="Ask an OpenRouter model to read, search, or write local files."
    )
    parser.add_argument("query", help="What you want the assistant to do")
    parser.add_argument(
        "--model",
        default=_DEFAULT_MODEL,
        help="OpenRouter model identifier (provider/model)",
    )
    arguments = parser.parse_args()
    client = _create_openrouter_client()
    print("Processing your request...", file=sys.stderr, flush=True)
    answer = ask_assistant(
        arguments.query, model=arguments.model, client=client
    )
    print(answer.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
