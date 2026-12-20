// Tests for functions/k/v.js, the first-party GoatCounter relay.
// Run from the repo root: node --test tests/*.test.mjs
import { test, afterEach } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { onRequest, UPSTREAM } from "../functions/k/v.js";

const realFetch = globalThis.fetch;
afterEach(() => { globalThis.fetch = realFetch; });

// Replace fetch with a stub that records its calls and returns `reply`.
function stubFetch(reply) {
    const calls = [];
    globalThis.fetch = async (url, init) => {
        calls.push({ url, init });
        if (reply instanceof Error) throw reply;
        return reply;
    };
    return calls;
}

function visit(method = "POST", headers = {}) {
    return new Request("https://kbsrlab.com/k/v?p=%2F&r=https%3A%2F%2Fdiscord.com%2F&s=390,844,3", {
        method,
        headers: {
            "CF-Connecting-IP": "203.0.113.7",
            "User-Agent": "Mozilla/5.0 Test",
            "Accept-Language": "ja-JP",
            Cookie: "secret=1",
            ...headers,
        },
    });
}

test("forwards the query string and method to GoatCounter", async () => {
    const calls = stubFetch(new Response("", { status: 202, headers: { "Content-Type": "image/gif" } }));
    const res = await onRequest({ request: visit("POST") });
    assert.equal(res.status, 202);
    assert.equal(calls.length, 1);
    assert.equal(calls[0].url, UPSTREAM + "?p=%2F&r=https%3A%2F%2Fdiscord.com%2F&s=390,844,3");
    assert.equal(calls[0].init.method, "POST");
    assert.equal(res.headers.get("Cache-Control"), "no-store");
});

test("passes the visitor's IP, user agent and language, not cookies", async () => {
    const calls = stubFetch(new Response("", { status: 202 }));
    await onRequest({ request: visit("GET") });
    const sent = calls[0].init.headers;
    assert.equal(sent.get("CF-Connecting-IP"), "203.0.113.7");
    assert.equal(sent.get("X-Real-IP"), "203.0.113.7");
    assert.equal(sent.get("X-Forwarded-For"), "203.0.113.7");
    assert.equal(sent.get("User-Agent"), "Mozilla/5.0 Test");
    assert.equal(sent.get("Accept-Language"), "ja-JP");
    assert.equal(sent.get("Cookie"), null);
});

test("rejects other methods without calling GoatCounter", async () => {
    const calls = stubFetch(new Response(""));
    const res = await onRequest({ request: new Request("https://kbsrlab.com/k/v", { method: "PUT" }) });
    assert.equal(res.status, 405);
    assert.equal(calls.length, 0);
});

test("answers 204 if GoatCounter can't be reached", async () => {
    stubFetch(new Error("network down"));
    const res = await onRequest({ request: visit() });
    assert.equal(res.status, 204);
});

test("the page's script tag points at the relay", () => {
    const html = readFileSync(new URL("../site/index.html", import.meta.url), "utf8");
    assert.match(html, /<script data-goatcounter="\/k\/v" async src="js\/vendor\/count\.js"><\/script>/);
});
