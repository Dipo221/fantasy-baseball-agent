"""把 slides/index.html 轉成 PDF（一頁一張 1280×720）：python slides/build_pdf.py → slides/FantasyBaseball_期末簡報.pdf"""
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
out = HERE / "FantasyBaseball_期末簡報.pdf"
subprocess.run(["google-chrome", "--headless=new", "--disable-gpu", "--no-pdf-header-footer", f"--user-data-dir={tempfile.mkdtemp()}",
                "--virtual-time-budget=8000", f"--print-to-pdf={out}", (HERE / "index.html").as_uri()],
               check=True, capture_output=True)
print("已產生", out)
