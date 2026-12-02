"""Run the packaged Streamlit entry point."""

import sys
from pathlib import Path

from streamlit.web.cli import main

if __name__ == "__main__":
    sys.argv[1:1] = ["run", str(Path(__file__).with_name("app.py"))]
    main()
