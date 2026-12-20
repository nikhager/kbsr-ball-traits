// Tests for site/js/app.js. Node's built-in runner, no dependencies.
// Run from the repo root: node --test tests/*.test.mjs
//
// app.js is a plain browser script, so each test loads it into a sandbox with
// a tiny fake DOM (just enough for el() and card()) and a fetch that never
// resolves, then calls its functions directly. app.js itself is not changed.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const ROOT = new URL("../", import.meta.url);
const APP = readFileSync(new URL("site/js/app.js", ROOT), "utf8");
const DATA = JSON.parse(readFileSync(new URL("site/data/traits.json", ROOT), "utf8"));

class FakeElement {
    constructor(tag) { this.tag = tag; this.attrs = {}; this.children = []; this.className = ""; }
    setAttribute(k, v) { this.attrs[k] = String(v); }
    append(...kids) { this.children.push(...kids); }
    get textContent() {
        return this.children.map(c => (typeof c === "string" ? c : c.textContent)).join("");
    }
    // Every text node in this element and its children, one string each.
    texts() {
        return this.children.flatMap(c => (typeof c === "string" ? [c] : c.texts()));
    }
    // Every attribute value in this element and its children.
    allAttrs() {
        const own = Object.values(this.attrs);
        return own.concat(...this.children.filter(c => typeof c !== "string").map(c => c.allAttrs()));
    }
    find(cls) {
        if (this.className.split(" ").includes(cls)) return this;
        for (const c of this.children) {
            const hit = typeof c === "string" ? null : c.find(cls);
            if (hit) return hit;
        }
        return null;
    }
}

function loadApp() {
    const sandbox = {
        document: { createElement: tag => new FakeElement(tag), getElementById: () => null },
        window: {},
        location: { hash: "", pathname: "/", search: "" },
        history: { replaceState() {} },
        fetch: () => new Promise(() => {}),
        setTimeout: () => 0,
    };
    vm.createContext(sandbox);
    vm.runInContext(APP + "\n;globalThis.__app = { cardTags, slugify, card, state, TAGS, SHOTS, matchesQuery, pickupsFirst, nextCol };", sandbox);
    return sandbox.__app;
}

const trait = (overrides = {}) => ({
    id: "sharp-drive",
    name: "Sharp Drive",
    category: "Handling",
    tags: ["Ankle Break"],
    effect: "Increases Ankle Breaker Chance.",
    effectSource: "Tier III",
    trainingCamp: "",
    tiers: {
        II: { value: "+1.2%", icon: "images/icons/sharp-drive-ii.webp", seenOn: "" },
        III: { value: "+1.5%", icon: "images/icons/sharp-drive-iii.webp", seenOn: "" },
    },
    collections: [{ name: "Akashi Collection" }, { name: "Nash" }],
    ...overrides,
});

test("slugify makes lowercase hyphenated slugs", () => {
    const { slugify } = loadApp();
    assert.equal(slugify("Ankle Break"), "ankle-break");
    assert.equal(slugify("LAST GAME Kise"), "last-game-kise");
    assert.equal(slugify("3PT"), "3pt");
});

test("cardTags collapses all five shot tags into one All shots chip", () => {
    const { cardTags, SHOTS } = loadApp();
    assert.deepEqual([...cardTags([...SHOTS, "Energy"])], ["All shots", "Energy"]);
    assert.deepEqual([...cardTags(["3PT", "Steal"])], ["3PT", "Steal"]);
});

test("a card shows the trait name and its tag chips", () => {
    const { card, SHOTS } = loadApp();
    assert.equal(card(trait()).find("name").textContent, "Sharp Drive");
    const chips = card(trait({ tags: [...SHOTS, "Energy"] })).find("tags").children.map(c => c.textContent);
    assert.deepEqual(chips, ["All shots", "Energy"]);
});

test("Found on lists collection names only", () => {
    const { card } = loadApp();
    const cols = card(trait()).find("cols");
    assert.equal(cols.textContent, "Found on: Akashi Collection · Nash");
});

test("Found on highlights the selected collection", () => {
    const app = loadApp();
    app.state.col = "Nash";
    const cols = app.card(trait()).find("cols");
    const links = cols.children.filter(c => typeof c !== "string" && c.tag === "button");
    const marks = links.flatMap(b => b.children.filter(c => typeof c !== "string" && c.tag === "mark"));
    assert.equal(marks.length, 1);
    assert.equal(marks[0].textContent, "Nash");
    assert.equal(cols.textContent, "Found on: Akashi Collection · Nash");
});

test("Found on lists pickup collections first, in bold", () => {
    const { card } = loadApp();
    const cols = card(trait({ collections: [{ name: "Akashi Collection" }, { name: "Nash", pickup: true }, { name: "Seirin Spirit" }] })).find("cols");
    assert.equal(cols.textContent, "Found on: Nash (pickup) · Akashi Collection · Seirin Spirit");
    assert.deepEqual(cols.texts(), ["Found on:", " ", "Nash", " (pickup)", " · ", "Akashi Collection", " · ", "Seirin Spirit"]);
    assert.ok(!cols.textContent.includes("★"));
    const pick = cols.find("pick");
    assert.equal(pick.tag, "strong");
    assert.equal(pick.attrs.title, "Pickup trait for this box");
});

test("pickupsFirst puts the selected collection's pickups first, keeping data order", () => {
    const { pickupsFirst } = loadApp();
    const t = (id, collections) => ({ id, collections });
    const list = [
        t("a", [{ name: "Nash" }]),
        t("b", [{ name: "Nash", pickup: true }]),
        t("c", [{ name: "Akashi Collection", pickup: true }, { name: "Nash" }]),
        t("d", [{ name: "Nash", pickup: true }]),
    ];
    assert.deepEqual([...pickupsFirst(list, "Nash").map(x => x.id)], ["b", "d", "a", "c"]);
    assert.deepEqual([...pickupsFirst(list, "").map(x => x.id)], ["a", "b", "c", "d"]);
    assert.deepEqual([...pickupsFirst(list, "Seirin Spirit").map(x => x.id)], ["a", "b", "c", "d"]);
});

test("several pickups keep their data order ahead of the rest", () => {
    const { card } = loadApp();
    const cols = card(trait({ collections: [{ name: "A" }, { name: "B", pickup: true }, { name: "C" }, { name: "D", pickup: true }] })).find("cols");
    assert.equal(cols.textContent, "Found on: B (pickup) · D (pickup) · A · C");
});

test("a highlighted collection can also be a pickup", () => {
    const app = loadApp();
    app.state.col = "Akashi Collection";
    const cols = app.card(trait({ collections: [{ name: "Akashi Collection", pickup: true }, { name: "Nash" }] })).find("cols");
    assert.equal(cols.textContent, "Found on: Akashi Collection (pickup) · Nash");
    const pick = cols.find("pick");
    assert.equal(pick.find("col-link").children.filter(c => typeof c !== "string" && c.tag === "mark").length, 1);
});

test("each Found on collection is a button that filters by it", () => {
    const app = loadApp();
    app.state.col = "Nash";
    const cols = app.card(trait()).find("cols");
    const links = cols.children.filter(c => typeof c !== "string" && c.tag === "button");
    assert.deepEqual(links.map(b => b.attrs["data-col"]), ["Akashi Collection", "Nash"]);
    assert.deepEqual(links.map(b => b.attrs.type), ["button", "button"]);
    assert.deepEqual(links.map(b => b.attrs["aria-pressed"]), ["false", "true"]);
    assert.ok(links.every(b => b.className === "col-link"));
});

test("tapping a collection selects it, tapping it again clears it, another switches", () => {
    const { nextCol } = loadApp();
    assert.equal(nextCol("", "Nash"), "Nash");
    assert.equal(nextCol("Nash", "Nash"), "");
    assert.equal(nextCol("Nash", "Akashi Collection"), "Akashi Collection");
});

test("search matches the name, an alias or the effect", () => {
    const { matchesQuery } = loadApp();
    const t = trait({ name: "Clutch Player", aliases: ["Mr. Clutch"], effect: "Increases 3-Pointer Accuracy." });
    assert.equal(matchesQuery(t, "mr. clutch"), true);
    assert.equal(matchesQuery(t, "3-pointer"), true);
    assert.equal(matchesQuery(t, "rebound"), false);
    assert.equal(matchesQuery(trait(), "sharp"), true);
    assert.equal(matchesQuery(trait(), ""), true);
});

test("only pickup: true gets a star", () => {
    const { card } = loadApp();
    const cols = card(trait({ collections: [{ name: "Nash", pickup: "yes" }] })).find("cols");
    assert.equal(cols.textContent, "Found on: Nash");
});

test("a card lists aliases under the name, and none when absent", () => {
    const { card } = loadApp();
    const name = card(trait({ aliases: ["Quick Drive", "Fast Break"] })).find("name");
    assert.equal(name.find("aka").textContent, "Also called Quick Drive, Fast Break");
    assert.equal(card(trait()).find("name").find("aka"), null);
    assert.equal(card(trait({ aliases: [] })).find("name").textContent, "Sharp Drive");
});

test("Found on says None logged yet with no collections", () => {
    const { card } = loadApp();
    assert.equal(card(trait({ collections: [] })).find("cols").textContent, "Found on: None logged yet");
});

test("every card ends with a Suggest a fix link to the corrections form", () => {
    const { card } = loadApp();
    for (const t of [trait(), trait({ collections: [] })]) {
        const c = card(t);
        assert.equal(c.find("fix").textContent, `Wrong or missing? Suggest a fix for ${t.name} (opens in a new tab)`);
        assert.equal(c.find("sr-only").textContent, ` for ${t.name} (opens in a new tab)`);
        const link = c.find("fix-link");
        assert.equal(link.tag, "a");
        assert.match(link.attrs.href, /^https:\/\/docs\.google\.com\/forms\/d\/e\/1FAIpQLScez4vCQPGyj1NFshNoJgY1Z0NA7nBTEA0qNP-B2AhR3uqCTg\/viewform$/);
        assert.equal(link.attrs.target, "_blank");
        assert.equal(link.attrs.rel, "noopener");
    }
});

test("a card keeps five top-level sections for the subgrid", () => {
    const { card } = loadApp();
    const c = card(trait());
    assert.equal(c.children.length, 5);
    assert.ok(c.children[4].find("cols") && c.children[4].find("fix"));
});

test("tiers without numbers or icons show the right placeholder", () => {
    const { card } = loadApp();
    const t = trait({
        tiers: {
            II: { value: "", icon: "images/icons/sharp-drive-ii.webp", seenOn: "" },
            III: { value: "", icon: null, seenOn: "" },
        },
    });
    // III (no icon) is on the left, II (icon, no numbers) on the right.
    const vars = card(t).find("vars").children;
    assert.deepEqual(vars.map(v => v.find("none").textContent), ["Not seen yet", "Numbers not logged"]);
});

test("a placeholder icon keeps its tier marked as not seen", () => {
    // A placeholder is another tier's badge recolored, so its tier hasn't been seen on a ball.
    const { card } = loadApp();
    const t = trait({
        tiers: {
            II: { value: "", icon: "images/icons/sharp-drive-ii.webp", seenOn: "" },
            III: { value: "", icon: "images/icons/sharp-drive-iii.webp", seenOn: "", iconNote: "placeholder" },
        },
    });
    const vars = card(t).find("vars").children;
    assert.deepEqual(vars.map(v => v.find("none").textContent),
        ["Not seen yet (placeholder icon)", "Numbers not logged"]);
    assert.equal(vars[0].children[0].attrs.alt, "Sharp Drive tier III icon (placeholder)");
});

test("a corrected icon renders like any real icon", () => {
    // "corrected" is a real crop with the tap dimming undone; only "placeholder" changes the card.
    const { card } = loadApp();
    const t = trait({
        tiers: {
            II: { value: "", icon: "images/icons/sharp-drive-ii.webp", seenOn: "", iconNote: "corrected" },
            III: { value: "", icon: null, seenOn: "" },
        },
    });
    const vars = card(t).find("vars").children;
    assert.equal(vars[1].find("none").textContent, "Numbers not logged");
    assert.equal(vars[1].children[0].attrs.alt, "Sharp Drive tier II icon");
});

test("tier III shows first (left), then tier II", () => {
    // III is the tier people compare, so it sits on the reading line under the name.
    const { card } = loadApp();
    const vars = card(trait()).find("vars").children;
    assert.deepEqual(vars.map(v => v.find("tier").textContent), ["Tier III", "Tier II"]);
    assert.deepEqual(vars.map(v => v.find("val").textContent), ["+1.5%", "+1.2%"]);
    assert.deepEqual(vars.map(v => v.children[0].attrs.src),
        ["images/icons/sharp-drive-iii.webp", "images/icons/sharp-drive-ii.webp"]);
});

test("a summary effect is labelled as not seen in game", () => {
    const { card } = loadApp();
    assert.match(card(trait({ effectSource: "" })).textContent, /Summary\. Not seen in game yet/);
    assert.match(card(trait()).textContent, /In-game text, Tier III/);
});

test("every real trait renders without undefined or null text", () => {
    // Catches the code and data drifting apart, like the "(undefined)" bug after #41.
    const { card } = loadApp();
    for (const t of DATA.traits) {
        const c = card(t);
        // Check each text node on its own: joined text like "Tier IIundefined"
        // has no word boundary before "undefined".
        const bad = /\bundefined\b|\bnull\b|\[object /;
        for (const s of c.texts()) assert.doesNotMatch(s, bad, `${t.id} text: ${s}`);
        for (const v of c.allAttrs()) assert.doesNotMatch(v, bad, `${t.id} attribute: ${v}`);
    }
});

test("app.js uses no HTML-string sinks blocked by Trusted Types", () => {
    const banned = /\.innerHTML|\.outerHTML|insertAdjacentHTML|document\.write|\beval\(|new Function\(|setTimeout\(\s*["'`]|srcdoc|createContextualFragment|DOMParser/;
    assert.doesNotMatch(APP, banned);
});
