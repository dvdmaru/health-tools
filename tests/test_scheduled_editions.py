"""Scheduling regression: simulate six real generated editions without private drafts."""
import hashlib
import importlib.util
import json
import pathlib
import shutil
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("scheduled", ROOT / "scripts/build-scheduled-editions.py")
scheduled = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scheduled)


class ScheduledEditionsTest(unittest.TestCase):
    def test_boundaries_and_worker(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            for name in ("config", "data", "scripts", "templates", "articles"):
                shutil.copytree(ROOT / name, root / name, ignore=shutil.ignore_patterns("__pycache__"))
            public = root / "public-health"
            (public / "assets").mkdir(parents=True)
            shutil.copy(ROOT / "public-health/_headers", public)
            body = b"body{color:maroon}"
            old_css = "hl-" + hashlib.sha256(body).hexdigest()[:10] + ".css"
            (public / "assets" / old_css).write_bytes(body)
            releases = []
            for day in range(1, 6):
                slug = f"scheduled-fixture-{day}"
                article = (f"---\ntitle: Fixture {day}\ndate: 2099-02-0{day}\n"
                           f"published_at: 2099-02-0{day}T10:00:00+08:00\nrelated_indicators: blood-pressure\n---\n\nFixture body {day}.\n").encode()
                path = root / ".audit/2026-12-03-five-guides/approved" / (slug + ".md")
                if day > 2:
                    path = root / ".audit/approved-guides" / (slug + ".md")
                if day == 1:
                    path = root / "articles" / slug / "index.md"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(article)
                releases.append({"slug": slug, "sha256": scheduled.digest(article),
                                 "at": f"2099-02-0{day}T10:00:00+08:00"})
            exclude = root / "config/draft-exclude.json"
            drafts = {r["slug"] for r in releases} | {"blood-pressure-report-sbp-dbp"}
            exclude.write_text(json.dumps({"exclude": sorted(drafts)}))
            (root / "config/guide-releases.json").write_text(json.dumps(
                {"releases": releases}))
            work = root / "scratch"
            work.mkdir()
            output = root / ".scheduled-health"
            scheduled.build(root, output, work)
            self.assertEqual(set(json.loads(exclude.read_text())["exclude"]), drafts)
            # Import this checkout's generated schedule and assets in the real Worker.
            subprocess.run(["node", str(ROOT / "tests/scheduled-worker-check.mjs"),
                            str(root), old_css], check=True)
            case = {**releases[0], "sha256": "0" * 64}
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                scheduled.approved_source(root, case)

    def test_private_source_is_pinned_and_public_updates_require_git(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            original = b"---\ntitle: Guide\ndate: 2000-01-01\npublished_at: 2000-01-01T10:00:00+08:00\n---\nFirst edition"
            spec = {"slug": "guide", "at": "2000-01-01T10:00:00+08:00",
                    "sha256": scheduled.digest(original)}
            with self.assertRaisesRegex(FileNotFoundError, "Missing approved article"):
                scheduled.approved_source(root, spec)
            source_dir = root / "approved"
            source_dir.mkdir()
            (source_dir / "guide.md").write_bytes(original)
            with patch.dict(scheduled.os.environ, {"HEALTH_GUIDE_SOURCE_DIR": str(source_dir)}):
                self.assertEqual(scheduled.approved_source(root, spec), original)
                shifted = {**spec, "at": "2000-01-01T11:00:00+08:00"}
                with self.assertRaisesRegex(ValueError, "published_at"):
                    scheduled.approved_source(root, shifted)

            public = root / "articles/guide/index.md"
            public.parent.mkdir(parents=True)
            public.write_bytes(original + b" updated")
            with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 1)):
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    scheduled.approved_source(root, spec)
            with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0, stdout=public.read_bytes())):
                self.assertEqual(scheduled.approved_source(root, spec),
                                 public.read_bytes())
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    scheduled.approved_source(root,
                                              {**spec, "at": "2099-01-01T10:00:00+08:00"})
