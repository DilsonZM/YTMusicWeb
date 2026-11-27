# -*- coding: utf-8 -*-
from __future__ import annotations

import http.client
import json
import os
import threading
import time
import unittest
import urllib.error
import urllib.request

from core.archive import ArchiveStore
from core.inspector import InspectionManager
from core.jobs import JobManager
from core.pipeline import ItemOutcome
from core.server import Application, create_server
from core.settings import SettingsStore
from tests.support import TemporaryWorkspace, wait_until


class HttpResult:
    def __init__(self, status, payload, headers):
        self.status = status
        self.payload = payload
        self.headers = headers

    @property
    def data(self):
        return self.payload.get("data") if isinstance(self.payload, dict) else None

    @property
    def error(self):
        return self.payload.get("error") if isinstance(self.payload, dict) else None


class FakeInspector:
    def analyze(self, url, *, max_entries=500, timeout=120, cancel_event=None):
        return {
            "source_url": url,
            "playlist": {"id": "fake", "title": "Lista de prueba", "count": 1,
                         "known_duration": 10, "truncated": False},
            "entries": [{
                "id": "aqz-KE-bpKQ", "video_id": "aqz-KE-bpKQ", "title": "Canción de prueba",
                "artist": "Artista", "channel": "Artista", "duration": 10,
                "url": "https://www.youtube.com/watch?v=aqz-KE-bpKQ",
                "thumbnail": None, "available": True, "availability": "public",
            }],
            "warnings": [],
        }


class ApiFakeProcessor:
    def process(self, item, ctx):
        ctx.status("downloading", message="fake")
        time.sleep(0.05)
        path = os.path.join(ctx.config["output"]["directory"], item["title"] + ".mp3")
        with open(path, "wb") as handle:
            handle.write(b"x" * 2048)
        output = {"kind": "audio", "path": path, "size": 2048, "validated": True,
                  "format": "mp3", "cover_embedded": False}
        ctx.output(output)
        return ItemOutcome("completed", outputs=[output])


class TestAPI(TemporaryWorkspace):
    def setUp(self):
        super().setUp()
        self.settings = SettingsStore(os.path.join(self.tmp, "settings.json"))
        self.archive = ArchiveStore(os.path.join(self.tmp, "archive.json"))
        self.inspections = InspectionManager(FakeInspector())
        self.jobs = JobManager(archive=self.archive, processor_factory=ApiFakeProcessor)
        self.app = Application(
            settings=self.settings,
            archive=self.archive,
            inspections=self.inspections,
            jobs=self.jobs,
            token="token-de-prueba-123",
            port=0,
        )
        self.server = create_server(self.app, port=0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        self.addCleanup(self._cleanup)

    def _cleanup(self):
        try:
            self.server.shutdown()
            self.server.server_close()
        finally:
            self.app.shutdown()
            self.thread.join(timeout=5)

    def request(self, path, method="GET", body=None, token=True, origin=None,
                headers=None, content_type="application/json"):
        url = self.base + path
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
        hdrs = {"Accept": "application/json"}
        if data is not None:
            hdrs["Content-Type"] = content_type
        if token:
            hdrs["X-YTMusic-Token"] = self.app.token
        if origin:
            hdrs["Origin"] = origin
        if headers:
            hdrs.update(headers)
        req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(req, timeout=15) as response:
                raw = response.read()
                ctype = response.headers.get("Content-Type", "")
                try:
                    payload = json.loads(raw) if raw and "json" in ctype else raw
                except json.JSONDecodeError:
                    payload = raw
                return HttpResult(response.status, payload, dict(response.headers))
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            try:
                payload = json.loads(raw) if raw else None
            except json.JSONDecodeError:
                payload = {"raw": raw.decode("utf-8", "replace")}
            try:
                exc.close()
            except Exception:
                pass
            return HttpResult(exc.code, payload, dict(exc.headers))

    def test_index_token_and_security_headers(self):
        response = urllib.request.urlopen(self.base + "/", timeout=10)
        html = response.read().decode("utf-8")
        self.assertEqual(response.status, 200)
        self.assertIn('name="ytmw-token" content="token-de-prueba-123"', html)
        self.assertIn("Content-Security-Policy", response.headers)
        self.assertEqual(response.headers["X-Frame-Options"], "DENY")
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_health_public_without_token(self):
        result = self.request("/api/health", token=False)
        self.assertEqual(result.status, 200)
        self.assertEqual(result.data["app"], "ytmusic-web")
        self.assertIn("dependencies", result.data)
        diagnostics = result.data["diagnostics"]
        self.assertIn("python", diagnostics)
        self.assertIn("platform", diagnostics)
        self.assertIn("warnings", diagnostics)
        self.assertIn("js_runtimes", diagnostics)
        self.assertIn("deno", diagnostics["js_runtimes"])
        refreshed = self.request("/api/health?refresh=1", token=False)
        self.assertEqual(refreshed.status, 200)
        self.assertEqual(refreshed.data["status"], "ok")

    def test_token_required(self):
        result = self.request("/api/env", token=False)
        self.assertEqual(result.status, 401)
        self.assertEqual(result.error["code"], "UNAUTHORIZED")
        result = self.request("/api/env", token=False, headers={"X-YTMusic-Token": "incorrecto"})
        self.assertEqual(result.status, 401)

    def test_host_and_origin_protection(self):
        result = self.request("/api/env", headers={"Host": "evil.example"})
        self.assertEqual(result.status, 403)
        result = self.request("/api/env", origin="http://evil.example")
        self.assertEqual(result.status, 403)
        result = self.request("/api/settings", origin=f"http://127.0.0.1:{self.server.server_port}")
        self.assertEqual(result.status, 200)

    def test_options_not_allowed(self):
        result = self.request("/api/settings", method="OPTIONS")
        self.assertEqual(result.status, 405)

    def test_environment_and_profiles(self):
        result = self.request("/api/env")
        self.assertEqual(result.status, 200)
        self.assertIn("mounts", result.data)
        self.assertIn("default_output", result.data)
        result = self.request("/api/profiles")
        self.assertEqual(result.status, 200)
        self.assertEqual(len(result.data["profiles"]), 6)
        result = self.request("/api/storage")
        self.assertEqual(result.status, 200)
        self.assertIn("mounts", result.data)

    def test_settings_roundtrip(self):
        result = self.request("/api/settings")
        self.assertEqual(result.status, 200)
        self.assertEqual(result.data["audio"]["format"], "mp3")
        result = self.request("/api/settings", method="PUT", body={"theme": "light"})
        self.assertEqual(result.status, 200)
        self.assertEqual(result.data["theme"], "light")
        result = self.request("/api/settings", method="PUT", body={"audio": {"quality": "vbr-99"}})
        self.assertEqual(result.status, 400)
        self.assertEqual(result.error["code"], "VALIDATION_ERROR")

    def test_static_and_traversal(self):
        self.assertEqual(self.request("/app.css", token=False).status, 200)
        self.assertEqual(self.request("/favicon.svg", token=False).status, 200)
        self.assertEqual(self.request("/assets/nope.png", token=False).status, 404)
        # Ruta cruda con traversal.
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        conn.request("GET", "/assets/../app.js")
        response = conn.getresponse()
        self.assertIn(response.status, (400, 404, 403))
        conn.close()
        self.assertEqual(self.request("/api/does-not-exist").status, 404)

    def test_browser_rejects_outside_roots(self):
        result = self.request("/api/storage/browse", method="POST", body={"path": "/etc"})
        self.assertEqual(result.status, 403)
        self.assertEqual(result.error["code"], "FORBIDDEN_PATH")
        result = self.request("/api/storage/browse", method="POST", body={"path": self.tmp})
        self.assertEqual(result.status, 200)
        self.assertEqual(result.data["path"], os.path.realpath(self.tmp))

    def test_storage_create_check_and_fat_rejection(self):
        result = self.request("/api/storage/create", method="POST",
                              body={"parent": self.tmp, "name": "Nueva"})
        self.assertEqual(result.status, 200)
        self.assertTrue(os.path.isdir(os.path.join(self.tmp, "Nueva")))
        result = self.request("/api/storage/create", method="POST",
                              body={"parent": self.tmp, "name": "../escape"})
        self.assertEqual(result.status, 400)
        result = self.request("/api/storage/check", method="POST", body={"path": self.tmp})
        self.assertEqual(result.status, 200)
        self.assertTrue(result.data["storage"]["writable"])

    def test_content_type_and_json_errors(self):
        result = self.request("/api/jobs", method="POST", body={"items": []},
                              content_type="text/plain")
        self.assertEqual(result.status, 415)
        # Enviar JSON inválido con longitud correcta.
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        body = b"{no-json"
        conn.request("POST", "/api/jobs", body=body, headers={
            "Host": f"127.0.0.1:{self.server.server_port}",
            "X-YTMusic-Token": self.app.token,
            "Content-Type": "application/json",
            "Content-Length": str(len(body)),
        })
        response = conn.getresponse()
        payload = json.loads(response.read())
        self.assertEqual(response.status, 400)
        self.assertEqual(payload["error"]["code"], "INVALID_JSON")
        conn.close()

    def test_payload_too_large_without_body(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        conn.putrequest("POST", "/api/jobs")
        conn.putheader("Host", f"127.0.0.1:{self.server.server_port}")
        conn.putheader("X-YTMusic-Token", self.app.token)
        conn.putheader("Content-Type", "application/json")
        conn.putheader("Content-Length", str(3 * 1024 * 1024))
        conn.endheaders()
        response = conn.getresponse()
        payload = json.loads(response.read())
        self.assertEqual(response.status, 413)
        self.assertEqual(payload["error"]["code"], "PAYLOAD_TOO_LARGE")
        conn.close()

    def test_inspect_flow(self):
        result = self.request("/api/inspect", method="POST",
                              body={"url": "https://www.youtube.com/watch?v=aqz-KE-bpKQ"})
        self.assertEqual(result.status, 202)
        inspection_id = result.data["inspection_id"]
        final = wait_until(
            lambda: (self.request(f"/api/inspect/{inspection_id}").data or {}).get("status") == "completed",
            timeout=8,
        )
        self.assertTrue(final)
        result = self.request(f"/api/inspect/{inspection_id}")
        self.assertEqual(result.data["result"]["entries"][0]["title"], "Canción de prueba")
        # Compatibilidad síncrona opcional.
        result = self.request("/api/inspect", method="POST", body={
            "url": "https://www.youtube.com/watch?v=aqz-KE-bpKQ", "wait": True,
        })
        self.assertEqual(result.status, 200)
        self.assertEqual(result.data["status"], "completed")
        result = self.request("/api/inspect", method="POST", body={"url": "https://vimeo.com/x"})
        self.assertEqual(result.status, 400)

    def test_cancel_endpoint_consumes_body_for_keepalive(self):
        result = self.request("/api/inspect", method="POST",
                              body={"url": "https://www.youtube.com/watch?v=aqz-KE-bpKQ"})
        inspection_id = result.data["inspection_id"]
        wait_until(
            lambda: (self.request(f"/api/inspect/{inspection_id}").data or {}).get("status") == "completed",
            timeout=8,
        )
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        headers = {
            "Host": f"127.0.0.1:{self.server.server_port}",
            "X-YTMusic-Token": self.app.token,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        try:
            body = b"{}"
            conn.request("POST", f"/api/inspect/{inspection_id}/cancel", body=body,
                         headers={**headers, "Content-Length": str(len(body))})
            first = conn.getresponse()
            first.read()
            self.assertEqual(first.status, 200)
            conn.request("GET", "/api/env", headers=headers)
            second = conn.getresponse()
            payload = json.loads(second.read())
            self.assertEqual(second.status, 200, payload)
            self.assertTrue(payload["success"])
        finally:
            conn.close()

    def test_jobs_flow(self):
        payload = {
            "items": [{
                "client_key": "aqz-KE-bpKQ:0",
                "video_id": "aqz-KE-bpKQ", "title": "Canción",
                "url": "https://www.youtube.com/watch?v=aqz-KE-bpKQ",
                "duration": 10, "available": True,
            }],
            "mode": "audio",
            "profile": "car_audio",
            "audio": {"format": "mp3", "quality": "320k", "sample_rate": 44100,
                      "channels": 2, "cover": True, "enrich": False},
            "output": {"directory": os.path.join(self.tmp, "out"), "organization": "flat",
                       "ascii_names": False},
            "duplicates": {"policy": "skip"},
        }
        result = self.request("/api/jobs", method="POST", body=payload)
        self.assertEqual(result.status, 202, result.payload)
        job_id = result.data["job_id"]
        final = wait_until(
            lambda: (self.request(f"/api/jobs/{job_id}").data or {}).get("status")
                    in ("completed", "completed_with_errors", "failed", "cancelled"),
            timeout=10,
        )
        self.assertTrue(final)
        result = self.request(f"/api/jobs/{job_id}")
        self.assertEqual(result.data["status"], "completed")
        self.assertEqual(result.data["counts"]["completed"], 1)
        self.assertEqual(result.data["items"][0]["client_key"], "aqz-KE-bpKQ:0")
        self.assertIn("timings", result.data["summary"])
        self.assertTrue(result.data["logs"]["entries"])
        cursor = result.data["logs"]["next_cursor"]
        result2 = self.request(f"/api/jobs/{job_id}?cursor={cursor}")
        self.assertEqual(result2.data["logs"]["entries"], [])
        listing = self.request("/api/jobs")
        self.assertEqual(listing.status, 200)
        self.assertTrue(any(job["job_id"] == job_id for job in listing.data["jobs"]))
        retry = self.request(f"/api/jobs/{job_id}/retry", method="POST", body={})
        self.assertEqual(retry.status, 409)
        cancel = self.request(f"/api/jobs/{job_id}/cancel", method="POST", body={})
        self.assertEqual(cancel.status, 409)

    def test_duplicate_job_validation(self):
        result = self.request("/api/jobs", method="POST", body={"items": []})
        self.assertEqual(result.status, 400)
        result = self.request("/api/jobs", method="POST", body={
            "items": [{"url": "https://vimeo.com/x"}], "mode": "audio", "profile": "car_audio",
        })
        self.assertEqual(result.status, 400)
        result = self.request("/api/jobs", method="POST", body={
            "items": [], "mode": "audio", "profile": "car_audio",
        })
        self.assertEqual(result.status, 400)


if __name__ == "__main__":
    unittest.main()
