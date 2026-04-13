"""
Entry point. Run the Streamlit app.

Usage:
    python main.py
    -- or --
    streamlit run ui/app.py
"""

import subprocess
import sys
import os


def main():
    app_path = os.path.join(os.path.dirname(__file__), "ui", "app.py")
    subprocess.run([sys.executable, "-m", "streamlit", "run", app_path], check=True)


if __name__ == "__main__":
    main()
