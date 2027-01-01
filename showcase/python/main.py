import sys
from pathlib import Path
# Optional project-local pygame installation in the development workspace.
local = Path(__file__).resolve().parent / 'vendor'
if local.is_dir():
    sys.path.insert(0, str(local))
from runtime import main
main()
