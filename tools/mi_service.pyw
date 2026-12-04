"""Start the local service of Market Intelligence without a window (Windows: pythonw tools/mi_service.pyw)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from market_intelligence.service import main  # noqa: E402

sys.exit(main(["--root", str(ROOT)]))
