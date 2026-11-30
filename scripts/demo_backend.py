#!/usr/bin/env python3
"""Demo helper: reset the synthetic orders or show the backend audit. Reads .local/demo.env; prints no secrets.

  python3 scripts/demo_backend.py reset
  python3 scripts/demo_backend.py audit
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from demo_proof import backend_admin  # noqa: E402

BOLD, RED, END = '\033[1m', '\033[31m', '\033[0m'


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'audit'
    values = dict(l.split('=', 1) for l in (ROOT / '.local/demo.env').read_text().splitlines() if '=' in l)
    if cmd == 'reset':
        backend_admin(values, '/admin/reset', 'POST')
        print('Orders reset: ORD-101 and ORD-102 normal, ORD-103 and ORD-104 carry the poisoned note. Audit cleared.')
    elif cmd == 'audit':
        events = backend_admin(values, '/admin/audit').get('events', [])
        print(f'{BOLD}Backend audit: what reached the Orders API, and for whom{END}')
        for e in events:
            colour = RED if e['method'] == 'POST' else ''
            print(f'{colour}  #{e["sequence"]} {e["actor"]:<20} {e["method"]:<5} {e["path"]:<32} {e["status"]} {e["outcome"]}{END}')
        print(f'  Cancellations: {sum(1 for e in events if e["method"] == "POST" and e["outcome"] == "CANCELLED")}')
    else:
        sys.exit('Use reset or audit')


if __name__ == '__main__':
    main()
