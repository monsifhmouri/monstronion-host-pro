import http.client
import json
import os
import shutil
import socket
import tarfile
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from monstronion import (auth, backup, bridges, config, deps, diagnose, panel, runner, scan, server,
                         service, templates, vanity)

FAKE_TOR = Path(__file__).with_name("fake_tor.py")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        env = mock.patch.dict(os.environ, {"MONSTRONION_HOME": str(self.tmp / "data dir")})
        env.start()
        self.addCleanup(env.stop)
        self.web = templates.create("landing", self.tmp / "web")

    def serve(self, httpd):
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        return httpd.server_address[1]

    def request(self, port, path, method="GET", headers=None, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request(method, path, body=body, headers=headers or {})
        response = conn.getresponse()
        data = response.read()
        conn.close()
        return response, data


class ConfigTests(Base):
    def test_names(self):
        for bad in ("", "../x", "A", "-a", "a b", "a\n", "x" * 33):
            with self.assertRaises(config.AppError):
                config.validate_name(bad)
        self.assertEqual(config.validate_name("my-site1"), "my-site1")

    def test_duration(self):
        self.assertIsNone(config.parse_duration("forever"))
        self.assertEqual(config.parse_duration("90m"), 5400)
        for bad in ("0m", "5", "1w", "-1h"):
            with self.assertRaises(config.AppError):
                config.parse_duration(bad)

    def test_dangerous_folders_refused(self):
        config.add_site("one", self.web)
        for bad in ("/", "/etc", str(Path.home()), str(config.home()), str(self.tmp)):
            with self.assertRaises(config.AppError):
                config.check_root_folder(bad)

    def test_registry(self):
        first = config.add_site("one", self.web)
        second = config.add_site("two", app_port=3000)
        self.assertNotEqual(first["port"], second["port"])
        with self.assertRaises(config.AppError):
            config.add_site("one", self.web)
        config.delete_site("one")
        self.assertEqual(list(config.load_sites()), ["two"])


class ServerTests(Base):
    def setUp(self):
        super().setUp()
        (self.tmp / "secret.txt").write_text("TOPSECRET")
        (self.web / ".env").write_text("TOPSECRET")
        os.symlink(self.tmp / "secret.txt", self.web / "leak.txt")
        os.symlink(self.web / ".env", self.web / "env.txt")
        (self.web / "empty").mkdir()
        (self.web / "trap").mkdir()
        os.symlink(self.tmp / "secret.txt", self.web / "trap" / "index.html")
        self.port = self.serve(server.create_server(self.web, 0))

    def test_serves_site_with_safe_headers(self):
        response, data = self.request(self.port, "/")
        self.assertEqual(response.status, 200)
        self.assertIn(b"<html", data)
        self.assertEqual(response.getheader("Server"), "server")
        self.assertIsNone(response.getheader("Last-Modified"))
        self.assertIn("default-src 'self'", response.getheader("Content-Security-Policy"))

    def test_blocks_private_files(self):
        for path in ("/.env", "/%2eenv", "/env.txt", "/leak.txt", "/trap/", "/trap/index.html",
                     "/empty/", "/../secret.txt", "/%2e%2e/secret.txt", "/%00"):
            response, data = self.request(self.port, path)
            self.assertIn(response.status, (400, 404), path)
            self.assertNotIn(b"TOPSECRET", data, path)

    def test_write_methods_rejected(self):
        response, _ = self.request(self.port, "/", method="POST")
        self.assertEqual(response.status, 501)


class RunnerTests(Base):
    def setUp(self):
        super().setUp()
        FAKE_TOR.chmod(0o755)
        patcher = mock.patch.dict(os.environ, {"MONSTRONION_TOR": str(FAKE_TOR)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.site = config.add_site("demo", self.web)

    def test_start_serve_stop(self):
        current = runner.start_background("demo", wait=20)
        self.addCleanup(runner.stop, "demo")
        self.assertTrue(current["running"])
        self.assertEqual(current["bootstrap"], 100)
        self.assertTrue(current["onion"].endswith(".onion"))
        self.assertEqual(self.request(self.site["port"], "/")[0].status, 200)
        with self.assertRaises(config.AppError):
            runner.start_background("demo")
        self.assertTrue(runner.stop("demo"))
        self.assertFalse(runner.is_running("demo"))
        with self.assertRaises(OSError):
            self.request(self.site["port"], "/")

    def test_duration_expires(self):
        runner.start_background("demo", duration=3, wait=20)
        self.addCleanup(runner.stop, "demo")
        for _ in range(60):
            if not runner.is_running("demo") and runner.status("demo")["message"]:
                break
            threading.Event().wait(0.2)
        self.assertFalse(runner.is_running("demo"))
        self.assertIn("duration ended", runner.status("demo")["message"])


class SecurityFeatureTests(Base):
    def setUp(self):
        super().setUp()
        config.add_site("demo", self.web)

    @unittest.skipUnless(shutil.which("openssl"), "openssl not installed")
    def test_client_authorization(self):
        private = auth.add_client("demo", "friend")
        self.assertEqual(len(private), 52)
        text = (auth.clients_dir("demo") / "friend.auth").read_text()
        self.assertRegex(text, r"^descriptor:x25519:[A-Z2-7]{52}\n$")
        self.assertEqual(auth.list_clients("demo"), ["friend"])
        auth.remove_client("demo", "friend")
        self.assertFalse(auth.clients_dir("demo").exists())

    def test_backup_roundtrip(self):
        folder = config.ensure_private_dir(config.hs_dir("demo"))
        for name in backup.KEY_FILES:
            (folder / name).write_text(name)
        archive = backup.export_keys("demo", self.tmp / "keys.tar.gz")
        self.assertEqual(archive.stat().st_mode & 0o777, 0o600)
        config.add_site("copy", self.web)
        self.assertEqual(backup.import_keys("copy", archive), "hostname")

    def test_restore_rejects_traversal(self):
        evil = self.tmp / "evil.tar.gz"
        with tarfile.open(evil, "w:gz") as tar:
            tar.add(self.web / "index.html", arcname="../../evil")
        with self.assertRaises(config.AppError):
            backup.import_keys("demo", evil)

    def test_privacy_scan(self):
        self.assertEqual(scan.scan_folder(self.web), [])
        (self.web / ".env").write_text("x")
        (self.web / "photo.jpg").write_bytes(b"\xff\xd8\xff\xe1\x00\x10Exif\x00\x00")
        (self.web / "x.html").write_text('<script src="https://cdn.example.com/a.js"></script>')
        messages = " ".join(f[2] for f in scan.scan_folder(self.web))
        for word in ("Sensitive", "EXIF", "external"):
            self.assertIn(word, messages)

    def test_systemd_unit(self):
        text = service.unit_text("demo")
        self.assertIn('"_run" "demo"', text)
        self.assertIn("Restart=on-failure", text)


class TroubleshootingTests(Base):
    def test_busy_port_is_explained(self):
        site = config.add_site("demo", self.web)
        with socket.socket() as busy, mock.patch.dict(os.environ, {"MONSTRONION_TOR": str(FAKE_TOR)}):
            FAKE_TOR.chmod(0o755)
            busy.bind(("127.0.0.1", site["port"]))
            busy.listen()
            with self.assertRaisesRegex(config.AppError, "port"):
                runner.start_background("demo", wait=10)

    def test_log_hints(self):
        hints = diagnose.log_hints(["[warn] Your clock is 2 hours behind", "Network is unreachable"])
        self.assertEqual(len(hints), 2)
        self.assertEqual(diagnose.log_hints(["Bootstrapped 100%"]), [])

    def test_missing_folder_reported(self):
        config.add_site("demo", self.web)
        shutil.rmtree(self.web)
        self.assertIn(False, [good for good, _ in diagnose.check_site("demo")])

    def test_bridges(self):
        line = "Bridge 192.0.2.1:443 " + "A" * 40
        bridges.add(line)
        self.assertIn("UseBridges 1", bridges.torrc_lines())
        for bad in ("hello", "192.0.2.1:443\nControlPort 9051"):
            with self.assertRaises(config.AppError):
                bridges.add(bad)
        bridges.clear()
        self.assertEqual(bridges.torrc_lines(), [])

    def test_help_page_is_publishable(self):
        self.assertEqual(config.check_root_folder(config.DOCS_DIR), config.DOCS_DIR)
        self.assertEqual(scan.scan_folder(config.DOCS_DIR), [])


class VanityTests(Base):
    def setUp(self):
        super().setUp()
        fake = Path(__file__).with_name("fake_mkp224o.py")
        fake.chmod(0o755)
        patcher = mock.patch.dict(os.environ, {"MONSTRONION_MKP224O": str(fake)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_build_from_source(self):
        calls = []

        def fake_run(command, cwd=None, **kwargs):
            calls.append(command[0])
            if command[0] == "git":
                Path(command[-1]).mkdir()
            elif command[0] == "make":
                Path(cwd, "mkp224o").write_text("#!/bin/sh\n")
            return mock.Mock(returncode=0, stdout="", stderr="")

        with mock.patch.dict(os.environ, {"MONSTRONION_MKP224O": ""}), \
                mock.patch("monstronion.deps.subprocess.run", fake_run):
            deps.build_mkp224o()
            built = deps.find("mkp224o")
        self.assertEqual(built, str(config.home() / "bin" / "mkp224o"))
        self.assertEqual(calls[:2], ["git", "./autogen.sh"])
        self.assertEqual(list(config.home().glob("build-*")), [])

    def test_prefix_validation(self):
        for bad in ("", "a" * 8, "mon0", "mon1", "MON!", "a-b"):
            with self.assertRaises(config.AppError):
                vanity.validate(bad)
        self.assertEqual(vanity.validate("MonSif"), "monsif")

    def test_generate_places_keys(self):
        config.add_site("demo", self.web)
        address = vanity.generate("demo", "monsif")
        self.assertTrue(address.startswith("monsif"))
        self.assertEqual(config.onion_address("demo"), address)
        secret = config.hs_dir("demo") / "hs_ed25519_secret_key"
        self.assertEqual(secret.stat().st_mode & 0o777, 0o600)
        self.assertEqual(config.hs_dir("demo").stat().st_mode & 0o777, 0o700)
        self.assertEqual(list(config.home().glob("vanity-*")), [])
        with self.assertRaises(config.AppError):
            vanity.generate("demo", "other")

    def test_failed_generation_leaves_no_site(self):
        from monstronion import cli
        with self.assertRaises(config.AppError):
            cli.add("demo", folder=str(self.web), prefix="fail")
        self.assertEqual(config.load_sites(), {})
        self.assertFalse(config.site_dir("demo").exists())
        cli.add("demo", folder=str(self.web), prefix="ok")
        self.assertTrue(config.onion_address("demo").startswith("ok"))


class PanelTests(Base):
    def setUp(self):
        super().setUp()
        config.add_site("demo", self.web)
        httpd, self.token = panel.create_panel(0)
        self.port = self.serve(httpd)

    def test_requires_token_and_local_host(self):
        self.assertEqual(self.request(self.port, "/api/sites")[0].status, 401)
        headers = {"X-Token": self.token, "Host": "attacker.example"}
        self.assertEqual(self.request(self.port, "/api/sites", headers=headers)[0].status, 403)
        self.assertEqual(self.request(self.port, "/api/stop", "POST", body=b"{}")[0].status, 401)

    def test_lists_sites(self):
        response, data = self.request(self.port, "/api/sites", headers={"X-Token": self.token})
        self.assertEqual(response.status, 200)
        self.assertEqual(json.loads(data)[0]["name"], "demo")


if __name__ == "__main__":
    unittest.main()
