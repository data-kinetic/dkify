"""Optional terminal presentation. Selection never authorizes a mutation."""
from __future__ import annotations

import contextlib
import json
import os
import select
import sys


def read_line(prompt: str) -> str:
    """Wait in bounded polls so terminal input cannot indefinitely defer signals."""
    print(prompt, end='', flush=True)
    data = bytearray()
    while not data.endswith(b'\n'):
        if select.select([sys.stdin], [], [], 0.1)[0]:
            value = os.read(sys.stdin.fileno(), 1)
            if not value:
                raise EOFError
            data.extend(value)
    return data.decode(sys.stdin.encoding or 'utf-8').rstrip('\r\n')


def review(current: dict, target: dict) -> dict | None:
    from dkify import upgrade

    plan = upgrade.build_plan(current, target, [])
    cursor, offset, inspecting = 0, 0, False

    def lines():
        header = ['Upgrade target: ' + str(target['source']), 'Digest: ' + plan['action_digest']]
        if inspecting:
            scope = upgrade.operation_review(plan, 'apply')
            # Expose fingerprints and ownership, never arbitrary setting values or file bytes.
            actions = [{key: action[key] for key in ('id', 'kind', 'scope', 'root', 'path',
                'ownership', 'before', 'after', 'backup_required', 'validation_ids', 'outcome')}
                for action in scope['actions']]
            return header + json.dumps(dict(scope, actions=actions), indent=2).splitlines() + [
                'Unresolved findings:'] + [str(f) for f in plan['findings'] if f['severity'] != 'info']
        return header + [f"{'>' if n == cursor else ' '} {n + 1}. "
            f"[{'x' if row['root'] in plan['selected_roots'] else ' '}] {row['root']} "
            f"({row['format']}, {'eligible' if eligible(row) else 'excluded'})"
            for n, row in enumerate(plan['projects'])]

    def eligible(row):
        return row['registered'] and row['reachable'] and row['common_dir'] and row['format'] == 'modern-toml' and row['worktree'] != 'scratch'

    def command(key):
        nonlocal plan, cursor, offset, inspecting
        rows = plan['projects']
        selected = set(plan['selected_roots'])
        if key in ('q', '\x04', '\x1b'):
            return 'cancel'
        if key in ('b',):
            inspecting, offset = False, 0
        elif key in ('i', '\n', '\r', 'y'):
            if inspecting and key != 'i':
                return 'apply'
            inspecting, offset = True, 0
        elif key in ('j', 'k'):
            step = 1 if key == 'j' else -1
            if inspecting:
                offset = max(0, min(len(lines()) - 1, offset + step))
            elif rows:
                cursor = (cursor + step) % len(rows)
        elif key in ('a', 'r', ' ') or key.isdecimal():
            if key.isdecimal() and 0 < int(key) <= len(rows):
                cursor, key = int(key) - 1, ' '
            if key == 'a':
                selected = {row['root'] for row in rows if eligible(row)}
            elif key == ' ' and rows and eligible(rows[cursor]):
                root = rows[cursor]['root']
                selected.symmetric_difference_update([root])
            plan = upgrade.build_plan(current, target, sorted(selected))
            inspecting, offset = False, 0
        return None

    def clean(line):
        return ''.join(char if char.isprintable() else '?' for char in line)

    def numbered():
        while True:
            print('\n'.join(clean(line) for line in lines()))
            try:
                key = read_line('Number toggle; a all; i inspect; b back; r replan; y continue; q cancel: ').strip()
            except EOFError:
                return None
            outcome = command(key)
            if outcome:
                return plan if outcome == 'apply' else None

    def screen(window):
        nonlocal offset
        window.keypad(True)
        window.timeout(100)  # Let Python deliver signals even when ncurses retries EINTR.
        hangup = select.poll()
        hangup.register(sys.stdin, select.POLLHUP | select.POLLERR)
        while True:
            height, width = window.getmaxyx()
            window.erase()
            content = lines()
            start = offset if inspecting else max(0, cursor - max(0, height - 5))
            visible = content[start:start + max(0, height - 2)]
            for y, line in enumerate(visible + ['j/k move; space toggle; a all; i inspect; b back; r replan; Enter continue; q cancel']):
                if y < height - 1 and width > 1:
                    window.addnstr(y, 0, clean(line), width - 1)
            window.refresh()
            key = window.getch()
            if key == curses.KEY_RESIZE:
                continue
            if key == -1:
                if hangup.poll(0):
                    return None
                continue
            key = {curses.KEY_DOWN: 'j', curses.KEY_UP: 'k', curses.KEY_ENTER: '\n'}.get(key, chr(key) if 0 <= key <= 255 else '')
            outcome = command(key)
            if outcome:
                return plan if outcome == 'apply' else None

    if os.environ.get('TERM', '') not in ('', 'dumb', 'unknown'):
        try:
            import curses
            import termios
        except ImportError:
            pass
        else:
            saved = termios.tcgetattr(sys.stdin.fileno())
            try:
                return curses.wrapper(screen)
            except curses.error:
                pass
            finally:
                with contextlib.suppress(termios.error):  # A disconnected terminal cannot be restored.
                    termios.tcsetattr(sys.stdin.fileno(), termios.TCSADRAIN, saved)
    return numbered()
