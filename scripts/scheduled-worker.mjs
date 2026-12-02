import schedule from "../.scheduled-health/routes.json" with { type: "json" };

const editions = schedule.editions.map(({ at, routes }) => ({
  startsAt: at === null ? -Infinity : Date.parse(at),
  routes,
}));

function responseHeaders(path, initial) {
  const headers = new Headers(initial);
  for (const [pattern, settings] of Object.entries(schedule.headers)) {
    const matches = pattern.endsWith("*") ? path.startsWith(pattern.slice(0, -1)) : path === pattern;
    if (matches) {
      for (const [name, value] of Object.entries(settings)) headers.set(name, value);
    }
  }
  // Mutable pages and pre-release misses must never survive a publication boundary.
  if (!path.startsWith("/assets/")) headers.set("Cache-Control", "no-store");
  return headers;
}

function errorResponse(request, status, message) {
  const headers = responseHeaders("/", { "Content-Type": "text/plain; charset=utf-8" });
  if (status === 405) headers.set("Allow", "GET, HEAD");
  return new Response(request.method === "HEAD" ? null : message, { status, headers });
}

// Tests inject an instant here. The HTTP handler always supplies the Worker clock.
export async function serveEdition(request, env, nowMilliseconds) {
  if (request.method !== "GET" && request.method !== "HEAD") {
    return errorResponse(request, 405, "Method Not Allowed");
  }
  const { pathname, search } = new URL(request.url);
  const edition = editions.findLast(({ startsAt }) => nowMilliseconds >= startsAt);
  if (!edition) return errorResponse(request, 503, "Service Unavailable");
  const { routes } = edition;
  let route = pathname;
  if (route.endsWith("/index.html")) route = route.slice(0, -"index.html".length);
  if (!Object.hasOwn(routes, route) && !route.endsWith("/")) route += "/";
  if (!Object.hasOwn(routes, route)) return errorResponse(request, 404, "找不到這個頁面");
  if (route !== pathname) {
    const headers = responseHeaders("/", { Location: route + search });
    return new Response(null, { status: 308, headers });
  }
  // Only a manifest value can address physical storage. No client headers or query
  // parameters travel to the binding; assets have no alternate public entry point.
  const internal = new URL("/objects/" + routes[route], "https://assets.local");
  const asset = await env.ASSETS.fetch(new Request(internal));
  if (asset.status !== 200) return errorResponse(request, 503, "Service Unavailable");
  const headers = responseHeaders(route, asset.headers);
  return new Response(request.method === "HEAD" ? null : asset.body, { headers });
}

export default {
  fetch(request, env) {
    return serveEdition(request, env, Date.now());
  },
};
