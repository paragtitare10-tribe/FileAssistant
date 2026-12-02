"""Compatibility launcher for the application package under ``src/``."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from file_assistant.llm_file_assistant import main


if __name__ == "__main__":
    main()
