"""The regular reads that stop Supabase pausing the free project (sign-in and files)."""

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from config.settings import settings
from db.client import SupabaseClient


@pytest.fixture
def supabase_server(monkeypatch):
    """A local stand-in for the Supabase HTTP API. `.broken` holds path prefixes that answer 500."""
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = self.path.split("?")[0]
            server.requests.append(self.path)
            ok = not any(path.startswith(p) for p in server.broken)
            body = json.dumps(({"users": []} if path.startswith("/auth") else []) if ok else {"message": "down"})
            self.send_response(200 if ok else 500)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body.encode())

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.requests, server.broken = [], []
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setattr(settings, "SUPABASE_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setattr(settings, "SUPABASE_SERVICE_KEY", "a.b.c")
    monkeypatch.setattr(SupabaseClient, "_supabase", None)
    yield server
    server.shutdown()
    server.server_close()


def _paths(server):
    return [r.split("?")[0] for r in server.requests]


def test_ping_reads_one_row_from_the_supabase_database(supabase_server):
    from services.supabase_keep_alive import ping

    assert asyncio.run(ping()) is True
    assert sorted(_paths(supabase_server)) == ["/auth/v1/admin/users", "/rest/v1/documents"]
    assert all("limit=1" in r or "per_page=1" in r for r in supabase_server.requests)


def test_one_failing_read_does_not_stop_the_other(supabase_server):
    from services.supabase_keep_alive import ping

    supabase_server.broken = ["/rest"]
    assert asyncio.run(ping()) is True
    assert "/auth/v1/admin/users" in _paths(supabase_server)


def test_ping_reports_when_supabase_is_down(supabase_server):
    from services.supabase_keep_alive import ping

    supabase_server.broken = ["/rest", "/auth"]
    assert asyncio.run(ping()) is False


def test_loop_keeps_pinging_after_a_failure(supabase_server):
    from services.supabase_keep_alive import keep_alive_loop

    supabase_server.broken = ["/rest", "/auth"]

    async def run():
        task = asyncio.create_task(keep_alive_loop(interval_seconds=0.01))
        for _ in range(500):
            if _paths(supabase_server).count("/auth/v1/admin/users") >= 3:
                break
            await asyncio.sleep(0.01)
        task.cancel()

    asyncio.run(run())
    assert _paths(supabase_server).count("/auth/v1/admin/users") >= 3
