// First-party relay for GoatCounter (Cloudflare Pages Function, served at /k/v).
//
// count.js sends page views and clicks here instead of to kbsrlab.goatcounter.com,
// so tracker blocklists that match GoatCounter's domain don't drop them. This
// forwards the query string to GoatCounter unchanged and passes the visitor's IP,
// user agent and language along, so GoatCounter's visitor counts, bot filter and
// locations still see the real visitor rather than Cloudflare.
// The path is deliberately generic: avoid names like /count or /collect, which
// blocklists match on any site.

export const UPSTREAM = "https://kbsrlab.goatcounter.com/count";

// Request headers worth forwarding. Cookies and everything else are dropped.
const FORWARD = ["User-Agent", "Accept-Language", "Referer"];

export async function onRequest({ request }) {
    if (request.method !== "GET" && request.method !== "POST") {
        return new Response(null, { status: 405, headers: { Allow: "GET, POST" } });
    }

    const headers = new Headers();
    for (const name of FORWARD) {
        const value = request.headers.get(name);
        if (value) headers.set(name, value);
    }
    // GoatCounter reads CF-Connecting-IP first, then X-Real-IP, then X-Forwarded-For.
    const ip = request.headers.get("CF-Connecting-IP");
    if (ip) {
        headers.set("CF-Connecting-IP", ip);
        headers.set("X-Real-IP", ip);
        headers.set("X-Forwarded-For", ip);
    }

    const search = new URL(request.url).search;
    try {
        const upstream = await fetch(UPSTREAM + search, { method: request.method, headers });
        return new Response(upstream.body, {
            status: upstream.status,
            headers: {
                "Content-Type": upstream.headers.get("Content-Type") || "image/gif",
                "Cache-Control": "no-store",
            },
        });
    } catch {
        // Never let a counting failure surface as a page error.
        return new Response(null, { status: 204, headers: { "Cache-Control": "no-store" } });
    }
}
