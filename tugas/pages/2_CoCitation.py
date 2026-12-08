import sys
from pathlib import Path


APP_DIR = Path(__file__).resolve().parents[1]
SCRIPT_DIR = (
    APP_DIR.parent
    / "Network Analiysis dari referensi"
    / "1_skrip_python"
)
sys.path.insert(0, str(SCRIPT_DIR))

import app_smart_parking


app_smart_parking.main()
