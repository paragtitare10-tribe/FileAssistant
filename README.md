# File Assistant

## Project layout

- `src/file_assistant/` contains the application modules.
- `tests/` contains the unit and integration tests.
- `resumes/` contains fictional sample resume files.

## Setup

Open a terminal and change to the project root (the folder containing
`pyproject.toml`):

```bash
cd /path/to/FileAssistant
```

Create and activate a virtual environment, then install the dependencies and
the project in editable mode. Editable installation makes the `file-assistant`
command available and ensures Python can import the package under `src/`.

**macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -e .
```

**Windows PowerShell:**
```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install -e .
```

## Configure the OpenRouter API key

The assistant supports two ways to provide your key. Create an API key in your
OpenRouter account before running it. Do not put the key in source code or
commit it to the project.

### Option 1: Hidden prompt

If `OPENROUTER_API_KEY` is not set, the assistant prompts for the key without
echoing it. It keeps the key only for that process:

```bash
file-assistant "Find resumes mentioning Python experience in the resumes folder"
```

### Option 2: Reuse the key in one terminal session

To enter the key once and reuse it for multiple commands, read it silently and
export it in your current terminal:

**macOS / Linux (bash or zsh):**

```bash
printf "OpenRouter API key: "
IFS= read -r -s OPENROUTER_API_KEY
printf '\n'
export OPENROUTER_API_KEY
```

**PowerShell:**

```powershell
$secureKey = Read-Host "OpenRouter API key" -AsSecureString
$env:OPENROUTER_API_KEY = [System.Net.NetworkCredential]::new("", $secureKey).Password
```

The key is then available to assistant commands launched from that terminal.
It is not saved by the project and will no longer be available after closing
the terminal. To clear it early:

```bash
unset OPENROUTER_API_KEY
```

In PowerShell, use:

```powershell
Remove-Item Env:OPENROUTER_API_KEY
```

## Run

Run commands from the project root with the virtual environment activated.
Use the installed command:

```bash
file-assistant "Find resumes mentioning Python experience in the resumes folder"
```

Or run the module directly:

```bash
python -m file_assistant.llm_file_assistant "Find resumes mentioning Python experience in the resumes folder"
```

For compatibility, you can also run the root-level launcher:

```bash
python llm_file_assistant.py "Find resumes mentioning Python experience in the resumes folder"
```

The application implementation is in `src/file_assistant/llm_file_assistant.py`;
the root-level `llm_file_assistant.py` only forwards to it.
If `file-assistant` is not found, activate `.venv` and run `pip install -e .`
again from the project root.

You can select another OpenRouter model with its provider/model identifier:

```bash
file-assistant --model "provider/model-name" "Your question"
```

The assistant returns a validated JSON response with a `success` field and a
`resumes` array. Each resume entry includes a name, filename, location, summary,
skills, experience, and education. Unavailable details are represented as
`null` or empty lists; no matching profiles produces an empty `resumes` array.
Each `experience` entry is an object containing `job_title`, `company`,
`duration`, and `responsibilities`. Each `education` entry contains `degree`,
`field`, `institution`, and `graduation_year`.

Resume summaries appear in each profile's `summary` field; they are not written
to a file. The `write_file` tool remains available for explicit file-writing
requests unrelated to producing a summary.

## Tests

Run all tests from the project root with the virtual environment activated.
Tests use a fake LLM client and do not require an API key:

```bash
python -m unittest discover -s tests -v
```
