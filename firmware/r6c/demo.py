"""Generate a standalone, offline example of the target dashboard."""
from pathlib import Path
import sys

here = Path(__file__).resolve().parent
page = (here.parents[1] / "app/templates/r6c.html").read_text()
demo = (here / "demo.js").read_text().replace("DEFAULT_PROFILES", (here / "streams.json").read_text())
Path(sys.argv[1]).write_text(page.replace("const demo=false;", "const demo=true;\n" + demo))
