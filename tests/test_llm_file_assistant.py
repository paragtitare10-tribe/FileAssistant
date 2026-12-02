from copy import deepcopy
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from file_assistant.llm_file_assistant import (
    _run_tool,
    ask_assistant,
    main,
)
from file_assistant.response_models import AssistantResponse, ResumeProfile


def tool_call(call_id, name, arguments):
    return SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(
            name=name, arguments=json.dumps(arguments)
        ),
    )


def model_response(content=None, tool_calls=None):
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content=content, tool_calls=tool_calls)
            )
        ]
    )


class FakeOpenAIClient:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.requests = []
        self.chat = SimpleNamespace(
            completions=SimpleNamespace(create=self.create_completion)
        )

    def create_completion(self, **request):
        self.requests.append(deepcopy(request))
        return next(self.responses)


class LLMFileAssistantTests(unittest.TestCase):
    def test_returns_resume_summary_as_json_without_writing_output_file(self):
        with tempfile.TemporaryDirectory() as directory:
            resume = Path(directory) / "resume.txt"
            resume.write_text("Experienced Python engineer.", encoding="utf-8")
            summary_path = Path(directory) / "summary.txt"
            client = FakeOpenAIClient(
                [
                    model_response(
                        tool_calls=[
                            tool_call(
                                "list",
                                "list_files",
                                {"directory": directory, "extension": ".txt"},
                            )
                        ]
                    ),
                    model_response(
                        tool_calls=[
                            tool_call(
                                "read",
                                "read_file",
                                {"filepath": str(resume)},
                            )
                        ]
                    ),
                    model_response(
                        json.dumps(
                            {
                                "success": True,
                                "resumes": [
                                    {
                                        "name": "Alex Morgan",
                                        "filename": "resume.txt",
                                        "location": None,
                                        "summary": "Experienced Python engineer.",
                                        "skills": ["Python"],
                                        "experience": [
                                            {
                                                "job_title": "Backend Engineer",
                                                "company": "Example Systems",
                                                "duration": "2021-2025",
                                                "responsibilities": [
                                                    "Built REST APIs.",
                                                    "Added automated tests.",
                                                ],
                                            }
                                        ],
                                        "education": [
                                            {
                                                "degree": "BSc",
                                                "field": "Computer Science",
                                                "institution": "Sample University",
                                                "graduation_year": None,
                                            }
                                        ],
                                    }
                                ],
                            }
                        )
                    ),
                ]
            )

            answer = ask_assistant(
                "Summarize this resume as JSON output.",
                client=client,
            )

            self.assertIsInstance(answer, AssistantResponse)
            self.assertEqual(len(answer.resumes), 1)
            self.assertIsInstance(answer.resumes[0], ResumeProfile)
            self.assertEqual(answer.resumes[0].name, "Alex Morgan")
            self.assertEqual(answer.resumes[0].filename, "resume.txt")
            self.assertEqual(answer.resumes[0].skills, ["Python"])
            self.assertEqual(
                answer.resumes[0].experience[0].job_title,
                "Backend Engineer",
            )
            self.assertEqual(
                answer.resumes[0].experience[0].responsibilities,
                ["Built REST APIs.", "Added automated tests."],
            )
            self.assertEqual(
                answer.resumes[0].education[0].institution,
                "Sample University",
            )
            self.assertTrue(answer.success)
            self.assertFalse(summary_path.exists())
            self.assertEqual(len(client.requests), 3)
            self.assertEqual(
                client.requests[0]["tools"][0]["function"]["name"],
                "read_file",
            )
            self.assertIn(
                str(resume),
                client.requests[1]["messages"][-1]["content"],
            )
            self.assertIn(
                "Experienced Python engineer.",
                client.requests[2]["messages"][-1]["content"],
            )
            self.assertNotIn(
                "write_file",
                [
                    call["function"]["name"]
                    for request in client.requests
                    for message in request["messages"]
                    if message.get("tool_calls")
                    for call in message["tool_calls"]
                ],
            )

    def test_reports_invalid_or_unknown_tool_calls(self):
        invalid_json = _run_tool("read_file", "{")
        unknown_tool = _run_tool("delete_file", "{}")
        invalid_args = _run_tool("read_file", '{"filepath": "x", "extra": true}')

        self.assertFalse(invalid_json["success"])
        self.assertFalse(unknown_tool["success"])
        self.assertFalse(invalid_args["success"])

    def test_rejects_zero_tool_round_limit(self):
        with self.assertRaises(ValueError):
            ask_assistant("hello", client=object(), max_tool_rounds=0)

    def test_prompts_for_api_key_without_echoing_and_passes_it_to_client(self):
        client = FakeOpenAIClient(
            [
                model_response(
                    '{"success": true, "resumes": []}'
                )
            ]
        )
        openai_constructor = Mock(return_value=client)
        fake_openai_module = SimpleNamespace(OpenAI=openai_constructor)

        with (
            patch.dict(os.environ, {"OPENROUTER_API_KEY": ""}),
            patch.dict(sys.modules, {"openai": fake_openai_module}),
            patch("getpass.getpass", return_value=" test-key ") as prompt,
        ):
            answer = ask_assistant("Hello")
            self.assertEqual(os.environ["OPENROUTER_API_KEY"], "test-key")

        self.assertTrue(answer.success)
        self.assertEqual(answer.resumes, [])
        prompt.assert_called_once_with("Enter your OpenRouter API key: ")
        openai_constructor.assert_called_once_with(
            base_url="https://openrouter.ai/api/v1",
            api_key="test-key",
        )

    def test_rejects_empty_api_key_from_prompt(self):
        openai_constructor = Mock()
        fake_openai_module = SimpleNamespace(OpenAI=openai_constructor)

        with (
            patch.dict(os.environ, {"OPENROUTER_API_KEY": ""}),
            patch.dict(sys.modules, {"openai": fake_openai_module}),
            patch("getpass.getpass", return_value="  "),
        ):
            with self.assertRaisesRegex(ValueError, "OpenRouter API key is required"):
                ask_assistant("Hello")

        openai_constructor.assert_not_called()

    def test_uses_existing_openrouter_key_without_prompting(self):
        client = FakeOpenAIClient(
            [
                model_response(
                    '{"success": true, "resumes": []}'
                )
            ]
        )
        openai_constructor = Mock(return_value=client)
        fake_openai_module = SimpleNamespace(OpenAI=openai_constructor)

        with (
            patch.dict(os.environ, {"OPENROUTER_API_KEY": "env-key"}),
            patch.dict(sys.modules, {"openai": fake_openai_module}),
            patch("getpass.getpass") as prompt,
        ):
            answer = ask_assistant("Hello")

        self.assertTrue(answer.success)
        self.assertEqual(answer.resumes, [])
        prompt.assert_not_called()
        openai_constructor.assert_called_once_with(
            base_url="https://openrouter.ai/api/v1",
            api_key="env-key",
        )

    def test_cli_shows_processing_status_during_request(self):
        client = object()
        output = StringIO()
        status = StringIO()
        assistant = Mock(
            return_value=AssistantResponse(
                success=True,
                resumes=[
                    ResumeProfile(
                        name="Alex Morgan",
                        filename="candidate.txt",
                        skills=["Python"],
                    )
                ],
            )
        )

        with (
            patch("sys.argv", ["llm_file_assistant.py", "List resumes"]),
            patch(
                "file_assistant.llm_file_assistant._create_openrouter_client",
                return_value=client,
            ),
            patch("file_assistant.llm_file_assistant.ask_assistant", assistant),
            redirect_stdout(output),
            redirect_stderr(status),
        ):
            main()

        self.assertEqual(
            json.loads(output.getvalue()),
            {
                "success": True,
                "resumes": [
                    {
                        "name": "Alex Morgan",
                        "filename": "candidate.txt",
                        "location": None,
                        "summary": "",
                        "skills": ["Python"],
                        "experience": [],
                        "education": [],
                    }
                ],
            },
        )
        self.assertEqual(status.getvalue(), "Processing your request...\n")
        assistant.assert_called_once_with(
            "List resumes", model="openai/gpt-4o-mini", client=client
        )

    def test_validates_model_response_against_response_schema(self):
        client = FakeOpenAIClient([model_response("This is not JSON.")])

        with self.assertRaises(ValueError):
            ask_assistant("List resumes", client=client)

        self.assertEqual(
            client.requests[0]["response_format"],
            {"type": "json_object"},
        )


if __name__ == "__main__":
    unittest.main()
