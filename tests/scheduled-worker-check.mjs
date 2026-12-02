import assert from "node:assert/strict";
import fs from "node:fs/promises";
import path from "node:path";
import { pathToFileURL } from "node:url";

const [root, oldCss] = process.argv.slice(2);
const worker = await import(pathToFileURL(path.join(root, "scripts/scheduled-worker.mjs")));
const base = path.join(root, ".scheduled-health");
const { editions } = JSON.parse(await fs.readFile(path.join(base, "routes.json")));
const { releases } = JSON.parse(await fs.readFile(path.join(root, "config/guide-releases.json")));
assert.equal(editions.length, releases.length + 1);
const assets = {
  async fetch(req) {
    const loc = new URL(req.url);
    assert.equal(loc.search, "");
    assert.deepEqual([...req.headers], []);
    assert.match(loc.pathname, /^\/objects\/[a-f0-9]{64}\.[a-z0-9]+$/);
    const bytes = await fs.readFile(path.join(base, "assets", loc.pathname));
    return new Response(bytes);
  },
};

for (const [index, { at, slug }] of releases.entries()) {
  for (const offset of [-1000, 0]) {
    const now = Date.parse(at) + offset;
    const active = index + (offset === 0 ? 1 : 0);
    const routes = editions[active].routes;
    for (const host of ["health.twtools.cc", "preview-health.example.workers.dev"]) {
      const fetch = (p, options) => worker.serveEdition(new Request("https://" + host + p, options),
        { ASSETS: assets }, now);
      for (const route of ["/", "/articles/", "/feed.xml", "/sitemap.xml", "/llms.txt",
        "/worksheet/", "/adult-report/", "/indicators/blood-pressure/", "/assets/" + oldCss]) {
        const result = await fetch(route);
        assert.equal(result.status, 200, route);
        const bytes = Buffer.from(await result.arrayBuffer());
        const expectedBytes = await fs.readFile(path.join(base, "assets/objects", routes[route]));
        assert.deepEqual(bytes, expectedBytes);
        assert.ok(result.headers.get("Content-Security-Policy").includes("frame-ancestors"));
        assert.equal(result.headers.get("X-Frame-Options"), "DENY");
        if (route.startsWith("/assets/")) {
          assert.match(result.headers.get("Cache-Control"), /immutable/);
          continue;
        }
        assert.equal(result.headers.get("Cache-Control"), "no-store");
        if (route === "/worksheet/") {
          assert.match(bytes.toString(), /window\.print\(\)/);
          assert.match(bytes.toString(), /@page/);
        }
        if (["/articles/", "/feed.xml", "/sitemap.xml", "/indicators/blood-pressure/"].includes(route)) {
          assert.equal(bytes.includes(Buffer.from("/articles/" + slug + "/")), offset === 0, route);
        }
      }
      const alias = await fetch("/worksheet/index.html?q=hello");
      assert.equal(alias.status, 308);
      assert.equal(alias.headers.get("Location"), "/worksheet/?q=hello");
      assert.equal((await fetch("/worksheet")).headers.get("location"), "/worksheet/");
      const head = await fetch("/worksheet/", { method: "HEAD" });
      assert.equal(head.status, 200);
      assert.equal(await head.text(), "");
      assert.equal((await fetch("/", { method: "POST" })).status, 405);
      const target = "/articles/" + slug + "/";
      const withOverrides = { headers: {
        Date: "Wed, 20 Dec 2102 10:00:00 GMT", "X-Original-URL": target,
        "X-Forwarded-Host": "assets.local", "Sec-Fetch-Mode": "navigate",
        "If-None-Match": "*",
      } };
      const result = await fetch(target + "?at=2200-01-01&edition=5", withOverrides);
      assert.equal(result.status, offset === 0 ? 200 : 404);
      assert.equal(result.headers.get("Cache-Control"), "no-store");
      const privateBlob = editions.at(-1).routes[target];
      for (const hidden of ["/articles/blood-pressure-report-sbp-dbp/", "/not-a-page",
        "/routes.json", "/_headers", "/.scheduled-health/routes.json", "/objects/" + privateBlob,
        "/%6fbjects/" + privateBlob, "/.scheduled-health/assets/objects/" + privateBlob]) {
        assert.equal((await fetch(hidden, withOverrides)).status, 404, hidden);
      }
    }
  }
}
