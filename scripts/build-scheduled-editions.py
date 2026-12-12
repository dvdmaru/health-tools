#!/usr/bin/env python3
"""Build immutable site editions from the checked release schedule and approved guides."""
import fcntl
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUTPUT = ".scheduled-health"
SCRIPTS = ("build-articles.py", "gen-indicator.py", "gen-indicators-index.py",
           "gen-worksheet.py", "build-sitemap.py")


def digest(content):
    return hashlib.sha256(content).hexdigest()


def read_schedule(root):
    schedule = json.loads((root / "config/guide-releases.json").read_text())
    seen = set()
    prior = None
    for release in schedule["releases"]:
        slug = release["slug"]
        at = datetime.fromisoformat(release["at"])
        if (not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug) or slug in seen
                or at.utcoffset() is None or (prior is not None and at <= prior)
                or not re.fullmatch(r"[a-f0-9]{64}", release["sha256"])):
            raise ValueError(f"Invalid or unordered release: {slug}")
        seen.add(slug)
        prior = at
    return schedule


def approved_source(root, release):
    slug = release["slug"]
    relative = pathlib.Path("articles") / slug / "index.md"
    public_source = root / relative
    configured = os.getenv("HEALTH_GUIDE_SOURCE_DIR")
    source_dir = pathlib.Path(configured) if configured else root / ".audit/approved-guides"
    staging = source_dir / (slug + ".md")
    # The first release predates the shared local manuscript directory.
    if not configured and not staging.exists():
        original = root / ".audit/2026-12-03-five-guides/approved" / staging.name
        if original.is_file():
            staging = original
    if public_source.is_file():
        source = public_source
    elif staging.is_file():
        source = staging
    else:
        raise FileNotFoundError(f"Missing approved article {slug} in {source_dir}")
    content = source.read_bytes()
    if digest(content) != release["sha256"]:
        already_due = datetime.fromisoformat(release["at"]) <= datetime.now(timezone.utc)
        committed = None
        if source == public_source and already_due:
            committed = subprocess.run(["git", "show", "HEAD:" + relative.as_posix()],
                                       cwd=root, capture_output=True)
        if committed is None or committed.returncode or committed.stdout != content:
            raise ValueError(f"Approved SHA-256 mismatch: {slug} ({source})")
    # The generators use the frontmatter slug in preference to the directory name.
    frontmatter = re.match(r"\A---\r?\n(.*?)\r?\n---(?:\r?\n|$)", content.decode(), re.S)
    if not frontmatter:
        raise ValueError(f"Missing frontmatter: {slug}")
    explicit_slug = re.search(r"(?m)^slug:\s*([^\n]*)$", frontmatter[1])
    if explicit_slug and explicit_slug[1].strip().strip('"') != slug:
        raise ValueError(f"Article slug does not match schedule: {slug}")
    for field, value in (("date", release["at"][:10]), ("published_at", release["at"])):
        entry = re.search(rf"(?m)^{field}:[ \t]*(.+)$", frontmatter[1])
        if not entry or entry[1].strip().strip('"') != value:
            raise ValueError(f"Publication {field} does not match schedule: {slug}")
    return content


def header_rules(path):
    rules = {}
    current = None
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if not raw[0].isspace():
            if not re.fullmatch(r"/[a-zA-Z0-9/._-]*\*?", line):
                raise ValueError(f"Unsupported static header route: {line}")
            current = rules.setdefault(line, {})
        else:
            name, value = line.split(":", 1)
            if current is None or name.startswith("!"):
                raise ValueError(f"Unsupported static header rule: {line}")
            current[name] = value.strip()
    return rules


def capture_routes(public, assets, future):
    routes = {}
    for path in sorted(public.rglob("*")):
        if not path.is_file() or path.name.startswith((".", "_")):
            continue
        relative = "/" + path.relative_to(public).as_posix()
        route = relative.removesuffix("index.html") if path.name == "index.html" else relative
        body = path.read_bytes()
        if path.suffix in (".html", ".xml", ".txt"):
            for slug in future:
                if ("/articles/" + slug + "/").encode() in body:
                    raise ValueError(f"Unreleased article linked from {route}: {slug}")
        filename = digest(body) + path.suffix.lower()
        blob = assets / filename
        if not blob.exists():
            blob.write_bytes(body)
        routes[route] = filename
    return routes


def build(root, output, temporary):
    schedule = read_schedule(root)
    releases = schedule["releases"]
    work = temporary / "project"
    work.mkdir()
    # Only the isolated copy is writable by the original generators, including sitemap-parts.
    for name in ("articles", "config", "data", "scripts", "templates"):
        shutil.copytree(root / name, work / name, ignore=shutil.ignore_patterns("__pycache__"))
    for release in releases:
        source = approved_source(root, release)
        article = work / "articles" / release["slug"] / "index.md"
        article.parent.mkdir(parents=True, exist_ok=True)
        article.write_bytes(source)

    public = work / "public-health"
    exclude = work / "config/draft-exclude.json"
    base = json.loads(exclude.read_text())
    scheduled = [r["slug"] for r in releases]
    other_drafts = set(base["exclude"]) - set(scheduled)
    editions = []
    assets = output / "assets" / "objects"
    assets.mkdir(parents=True)
    legacy_css = root / "public-health/assets"
    for index in range(len(releases) + 1):
        future = scheduled[index:]
        exclude.write_text(json.dumps({**base, "exclude": sorted(other_drafts | set(future))}))
        if public.exists():
            shutil.rmtree(public)
        (public / "assets").mkdir(parents=True)
        # Carry only content-verified historical stylesheets, never a stale page or feed.
        for css in legacy_css.glob("hl-*.css"):
            if css.name == "hl-" + digest(css.read_bytes())[:10] + ".css":
                shutil.copy2(css, public / "assets" / css.name)
        for script in SCRIPTS:
            subprocess.run([sys.executable, str(work / "scripts" / script)],
                           cwd=work, check=True, stdout=subprocess.DEVNULL)
        routes = capture_routes(public, assets, future)
        for position, slug in enumerate(scheduled):
            if (f"/articles/{slug}/" in routes) != (position < index):
                raise ValueError(f"Wrong article visibility in edition {index}: {slug}")
        at = None if index == 0 else releases[index - 1]["at"]
        editions.append({"at": at, "routes": routes})
        print(f"Edition {index}: {at or 'baseline'}, {len(routes)} public routes")
    manifest = {"editions": editions, "headers": header_rules(root / "public-health/_headers")}
    (output / "routes.json").write_text(json.dumps(manifest, separators=(",", ":")) + "\n")


def main():
    # Publish the build only after all input and visibility checks pass.
    with tempfile.TemporaryDirectory(dir=ROOT, prefix=".scheduled-build-") as directory:
        temporary = pathlib.Path(directory)
        output = temporary / "output"
        build(ROOT, output, temporary)
        dest = ROOT / OUTPUT
        with (ROOT / ".scheduled-build.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if dest.exists():
                dest.rename(temporary / "previous")
            try:
                output.rename(dest)
            except OSError:
                if (temporary / "previous").exists():
                    (temporary / "previous").rename(dest)
                raise


if __name__ == "__main__":
    main()
