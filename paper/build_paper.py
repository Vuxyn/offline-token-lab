"""Compile paper/paper.html into FinalProject_F1D02410052.pdf via headless Chromium."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from pypdf import PdfReader

CHROME_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]


def find_browser() -> str:
    for candidate in CHROME_CANDIDATES:
        if Path(candidate).exists():
            return candidate
    for name in ("chrome", "chromium", "google-chrome", "msedge"):
        found = shutil.which(name)
        if found:
            return found
    raise FileNotFoundError("No Chromium-based browser found to print HTML to PDF")


def build_pdf() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    html_path = repo_root / "paper" / "paper.html"
    out_pdf = repo_root / "FinalProject_F1D02410052.pdf"

    browser = find_browser()
    file_url = html_path.resolve().as_uri()
    cmd = [
        browser,
        "--headless=new",
        "--disable-gpu",
        "--no-sandbox",
        "--no-pdf-header-footer",
        f"--print-to-pdf={out_pdf}",
        file_url,
    ]
    print(f"Building PDF using: {browser}")
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0 or not out_pdf.exists():
        print("STDOUT:", proc.stdout)
        print("STDERR:", proc.stderr)
        sys.exit(1)

    reader = PdfReader(str(out_pdf))
    page_count = len(reader.pages)
    print(f"Generated {out_pdf} ({page_count} pages)")
    if page_count > 4:
        print("WARNING: Paper exceeds 4-page limit!")
        sys.exit(2)


if __name__ == "__main__":
    build_pdf()
