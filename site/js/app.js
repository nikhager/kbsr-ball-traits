const SHOTS = ["3PT","Mid-Range","Close-Range","Layup","Dunk"];
const TAGS = [...SHOTS,"Steal","Block","Contest","Rebound","Drive","Ankle Break","Control","Speed","Energy"];
// On cards, a trait that boosts every shot type shows one "All shots" chip instead of five.
const cardTags = tags => SHOTS.every(s => tags.includes(s)) ? ["All shots", ...tags.filter(t => !SHOTS.includes(t))] : tags;
const state = { tag: "", col: "", q: "" };
let DATA = null;
const $ = id => document.getElementById(id);
// "Report a correction" Google Form (also linked in the footer). No sign-in needed.
const FIX_FORM = "https://docs.google.com/forms/d/e/1FAIpQLScez4vCQPGyj1NFshNoJgY1Z0NA7nBTEA0qNP-B2AhR3uqCTg/viewform";
const slugify = s => s.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
// Counts filter use as GoatCounter events on the public page; does nothing where the counter isn't loaded.
function track(name, tries = 0) {
    const gc = window.goatcounter;
    if (gc && typeof gc.count === 'function') gc.count({ path: name, title: name, event: true });
    else if (tries < 10) setTimeout(() => track(name, tries + 1), 500);
}
// Builds an element from parts instead of parsing an HTML string. Strings in
// `children` become text nodes and `props` become attributes, so trait data
// (some of it from public form submissions) can never turn into markup.
// Props are plain string attributes (plus `class`); don't pass event handlers
// or objects. Children are nodes or strings.
function el(tag, props = {}, ...children) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(props)) {
        if (k === "class") e.className = v;
        else e.setAttribute(k, v);
    }
    e.append(...children);
    return e;
}

function readHash() {
    const h = decodeURIComponent(location.hash.slice(1));
    const t = TAGS.find(x => x.toLowerCase().replace(/[^a-z0-9]+/g,'-') === h);
    state.tag = t || "";
}

function buildControls() {
    const tagEl = $("tags");
    ["All", ...TAGS].forEach(t => {
        const b = document.createElement("button");
        b.className = "chip"; b.type = "button"; b.dataset.tag = t === "All" ? "" : t;
        b.append(`${t} `, el("span", { class: "n" }));
        b.addEventListener("click", () => {
            state.tag = b.dataset.tag;
            const slug = state.tag.toLowerCase().replace(/[^a-z0-9]+/g,'-');
            history.replaceState(null, "", state.tag ? "#" + slug : location.pathname + location.search);
            track("filter-" + (state.tag ? slugify(state.tag) : "all"));
            render();
        });
        tagEl.appendChild(b);
    });
    const sel = $("col");
    DATA.collections.forEach(c => { const o = document.createElement("option"); o.value = c; o.textContent = c; sel.appendChild(o); });
    sel.addEventListener("change", () => {
        state.col = sel.value;
        track("collection-" + (state.col ? slugify(state.col) : "all"));
        render();
    });
    // One listener for every "Found on" link. The tapped card stays under the finger
    // while the grid re-renders around it.
    $("grid").addEventListener("click", e => {
        const fix = e.target.closest("a.fix-link");
        if (fix) { track("contrib-fix-" + fix.closest("article").id); return; }
        const b = e.target.closest("button.col-link");
        if (!b) return;
        const id = b.closest("article").id;
        const before = b.getBoundingClientRect().top;
        state.col = nextCol(state.col, b.dataset.col);
        sel.value = state.col;
        track("found-on-" + (state.col ? slugify(state.col) : "all"));
        render();
        const again = document.getElementById(id);
        const nb = again && [...again.querySelectorAll("button.col-link")].find(x => x.dataset.col === b.dataset.col);
        if (nb) {
            window.scrollBy(0, nb.getBoundingClientRect().top - before);
            nb.focus({ preventScroll: true });
        }
    });
    $("q").addEventListener("input", e => { state.q = e.target.value.trim().toLowerCase(); render(); });
    window.addEventListener("hashchange", () => { readHash(); render(); });
}

// Other names the game uses for a trait (translation variants). Optional in the data.
const aliasesOf = t => Array.isArray(t.aliases) ? t.aliases : [];
// Search box match: trait name, other names, or effect text. `q` is already lowercased.
const matchesQuery = (t, q) => !q || [t.name, ...aliasesOf(t), t.effect].join(" ").toLowerCase().includes(q);
// With a collection picked, that box's pickup traits (gold in its shop list) come first.
// Otherwise, and within each group, traits keep their data order.
const isPickupIn = (t, col) => t.collections.some(c => c.name === col && c.pickup === true);
const pickupsFirst = (list, col) => !col ? list
    : [...list.filter(t => isPickupIn(t, col)), ...list.filter(t => !isPickupIn(t, col))];
// Tapping a collection in "Found on" filters by it; tapping the selected one again clears it.
const nextCol = (current, clicked) => current === clicked ? "" : clicked;

function card(t) {
    const aliases = aliasesOf(t);
    const anyIcon = Object.values(t.tiers).some(v => v.icon);
    // III first (left): it's the tier players compare, so it sits on the reading line.
    const vars = ["III","II"].map(tier => {
        const v = t.tiers[tier];
        const img = v.icon
            ? el("img", { src: v.icon, alt: `${t.name} tier ${tier} icon${v.iconNote === "placeholder" ? " (placeholder)" : ""}`, width: "64", height: "64", loading: "lazy" })
            : el("div", { class: "ph", role: "img", "aria-label": `Tier ${tier} not seen yet` });
        // A placeholder icon is another tier's badge recolored, so that tier is still unseen.
        const placeholder = v.icon && v.iconNote === "placeholder";
        const val = v.value
            ? el("div", { class: "val" }, v.value)
            : el("div", { class: "none" }, placeholder ? "Not seen yet (placeholder icon)"
                : v.icon ? "Numbers not logged" : "Not seen yet");
        return el("div", { class: "var" }, img, el("span", { class: `tier ${tier}` }, `Tier ${tier}`), val);
    });
    // Keep runs of plain text in one text node (split only around the <mark> and pickup names).
    // Splitting it into many nodes shifted the line by a few pixels in Chrome.
    const parts = [" "];
    if (t.collections.length) {
        // Collections whose box has this as a pickup trait (gold-lettered in its shop listing)
        // come first, in bold gold; the rest keep their data order.
        const ordered = [...t.collections.filter(c => c.pickup === true), ...t.collections.filter(c => c.pickup !== true)];
        ordered.forEach((c, i) => {
            if (i) parts.push(" · ");
            const on = c.name === state.col;
            const action = on ? "Tap to show all collections" : `Tap to show only ${c.name} traits`;
            const name = el("button", {
                class: "col-link", type: "button", "data-col": c.name, "aria-pressed": String(on),
                title: c.pickup === true ? `Pickup trait for this box. ${action}` : action,
            }, on ? el("mark", {}, c.name) : c.name);
            parts.push(c.pickup === true
                ? el("strong", { class: "pick", title: "Pickup trait for this box" }, name, el("span", { class: "sr-only" }, " (pickup)"))
                : name);
        });
    } else {
        parts.push("None logged yet");
    }
    const runs = parts.reduce((out, p) => {
        if (typeof p === "string" && typeof out[out.length - 1] === "string") out[out.length - 1] += p;
        else out.push(p);
        return out;
    }, []);
    const cols = el("p", { class: "cols" }, el("b", {}, "Found on:"), ...runs);
    // One way to report a gap or error, on every card. It sits inside the last section so the
    // cards' five-row subgrid stays aligned.
    const fix = el("span", { class: "fix" }, "Wrong or missing? ",
        el("a", { class: "fix-link", href: FIX_FORM, target: "_blank", rel: "noopener" }, "Suggest a fix", el("span", { class: "sr-only" }, ` for ${t.name} (opens in a new tab)`)));
    const body = el("div", { class: "body" },
        el("p", { class: "effect" }, t.effect),
        el("p", { class: "src" }, t.effectSource ? `In-game text, ${t.effectSource}` : "Summary. Not seen in game yet"));
    if (t.trainingCamp) body.append(el("p", { class: "camp" }, `Training Camp: ${t.trainingCamp}`));
    return el("article", { class: anyIcon ? "card" : "card missing", id: t.id },
        el("div", { class: "top" },
            el("span", { class: "cat" }, t.category),
            el("div", { class: "tags" }, ...cardTags(t.tags).map(x => el("span", { class: "tag" }, x)))),
        el("div", { class: "name" }, t.name, ...(aliases.length ? [el("span", { class: "aka" }, `Also called ${aliases.join(", ")}`)] : [])),
        el("div", { class: "vars" }, ...vars),
        body,
        el("div", { class: "foot" }, cols, fix));
}

function render() {
    document.querySelectorAll("#tags .chip").forEach(b => {
        const on = b.dataset.tag === state.tag;
        b.setAttribute("aria-pressed", String(on));
        if (on) b.scrollIntoView({ block: "nearest", inline: "nearest" });
    });
    const matchTag = (t, tag) => !tag || t.tags.includes(tag);
    const matchCol = (t, col) => !col || t.collections.some(c => c.name === col);
    const matchQ = t => matchesQuery(t, state.q);
    const list = pickupsFirst(DATA.traits.filter(t => matchTag(t, state.tag) && matchCol(t, state.col) && matchQ(t)), state.col);
    // Counts show how many traits each option would give, with the other filters kept as they are.
    document.querySelectorAll("#tags .chip").forEach(b => {
        const n = DATA.traits.filter(t => matchTag(t, b.dataset.tag) && matchCol(t, state.col) && matchQ(t)).length;
        b.querySelector(".n").textContent = n;
        b.classList.toggle("zero", n === 0);
    });
    [...$("col").options].forEach(o => {
        const n = DATA.traits.filter(t => matchTag(t, state.tag) && matchCol(t, o.value) && matchQ(t)).length;
        o.textContent = `${o.value || "All collections"} (${n})`;
    });
    $("grid").replaceChildren(...list.map(card));
    $("empty").hidden = list.length > 0;
    $("count").textContent = `${list.length} of ${DATA.traits.length} traits`;
}

fetch("data/traits.json", { cache: "no-cache" }).then(r => { if (!r.ok) throw new Error(r.status); return r.json(); }).then(d => {
    DATA = d;
    $("updated").textContent = `Last updated ${d.updated}.`;
    readHash(); buildControls(); render();
    if (state.tag) track("link-filter-" + slugify(state.tag));
}).catch(() => { $("count").textContent = "Couldn't load the trait list. Refresh the page to try again."; });
