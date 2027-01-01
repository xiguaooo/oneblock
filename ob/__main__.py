from .project import init, from_sb3, to_sb3
import argparse
from pathlib import Path
p = argparse.ArgumentParser()
p.add_argument('command', choices=['init', 'import', 'export'])
p.add_argument('source', type=Path)
p.add_argument('destination', nargs='?', type=Path)
a = p.parse_args()
if a.command == 'init':
    init(a.source)
elif not a.destination:
    p.error('destination required')
elif a.command == 'import':
    from_sb3(a.source, a.destination)
else:
    to_sb3(a.source, a.destination)
