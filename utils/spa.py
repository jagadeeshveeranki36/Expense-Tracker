"""Helper for serving the built React + Vite SPA with strict CSP nonces, CSRF meta, and flash preservation."""

import html
import json
import os
from typing import Any

from flask import Response, g, get_flashed_messages, render_template, session
from flask_wtf.csrf import generate_csrf

DIST_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'frontend', 'dist'))
DIST_INDEX = os.path.join(DIST_DIR, 'index.html')


def spa_available() -> bool:
    return os.path.isfile(DIST_INDEX)


def _read_dist_index() -> str:
    with open(DIST_INDEX, 'r', encoding='utf-8') as fh:
        return fh.read()


def render_spa_or_template(template_name: str, status_code: int = 200, **context: Any):
    """Serves built React SPA with injected CSP nonce + CSRF token + flashes, falling back to Jinja."""
    if not spa_available():
        return render_template(template_name, **context), status_code

    raw = _read_dist_index()
    nonce = getattr(g, 'csp_nonce', '')
    csrf_val = generate_csrf()

    out = raw.replace('<script ', f'<script nonce="{nonce}" ')
    out = out.replace('</head>', f'  <meta name="csrf-token" content="{csrf_val}" />\n  </head>')

    raw_flashes = get_flashed_messages(with_categories=True)
    flash_items: list[dict[str, str]] = []
    text_parts: list[str] = []
    for item in raw_flashes:
        if isinstance(item, tuple) and len(item) == 2:
            cat, msg = str(item[0]), str(item[1])
        else:
            cat, msg = 'info', str(item)
        flash_items.append({'category': cat, 'message': msg})
        text_parts.append(html.escape(msg))

    csv_errors = session.pop('csv_import_errors', [])
    if isinstance(csv_errors, list):
        for err in csv_errors:
            if isinstance(err, dict):
                text_parts.append(html.escape(f"Row {err.get('row')}: {err.get('reason')}"))

    if flash_items or text_parts:
        flash_json = html.escape(json.dumps(flash_items))
        flash_text = ' | '.join(text_parts)
        flash_div = f'<div id="server-flashes" data-flashes="{flash_json}" hidden>{flash_text}</div>'
        out = out.replace('<body>', f'<body>\n    {flash_div}')

    return Response(out, status=status_code, mimetype='text/html')
