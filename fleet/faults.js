// What a person would call out on this page, as far as a script can see it. Returns {tall, faults: [text]}.
((W) => {
  // W: how wide the screen is; a phone's own innerWidth grows with what sticks out
  const out = [], seen = new Set();
  const say = (t) => { if (!seen.has(t)) { seen.add(t); out.push(t); } };
  const box = (e) => e.getBoundingClientRect();
  const shown = (e) => {
    const r = box(e);
    if (r.width < 2 || r.height < 2 || r.right < 0 || r.left > W + 2000) return false;
    for (let n = e; n && n.nodeType === 1; n = n.parentElement) {
      const s = getComputedStyle(n);
      if (s.display === "none" || s.visibility === "hidden" || +s.opacity < 0.05) return false;
    }
    return true;
  };
  // the part of a box that is not cut away by what it lies in; null when next to nothing is left (words for screen readers, a closed menu)
  const left = (e, r) => {
    let x = r.left, y = r.top, X = r.right, Y = r.bottom;
    for (let n = e; n && n !== document.body; n = n.parentElement) {
      const s = getComputedStyle(n); if (s.clip !== "auto" || /inset\((50|100)%/.test(s.clipPath)) return null;
      if (s.overflowX === "visible" && s.overflowY === "visible") continue;
      const b = box(n); if (s.overflowX !== "visible") { x = Math.max(x, b.left); X = Math.min(X, b.right); } if (s.overflowY !== "visible") { y = Math.max(y, b.top); Y = Math.min(Y, b.bottom); }
    }
    return X - x > 3 && Y - y > 3 ? { left: x, top: y, right: X, bottom: Y, width: X - x, height: Y - y } : null;
  };
  const words = (e) => (e.innerText || e.value || e.alt || e.getAttribute("aria-label") || e.title || "").trim().replace(/\s+/g, " ").slice(0, 60);
  const at = (e) => { const r = box(e); return `at ${Math.round(r.left)},${Math.round(r.top + scrollY)}`; };
  const all = [...document.body.querySelectorAll("*")].slice(0, 6000);

  // values that are not there: a lone dash, "no data", NaN
  const blank = /^([—–-]{1,3}|\$?-{2}|n\/?a|nan|\$?nan%?|null|undefined|\[object Object\]|no data( yet)?|no .{2,24} yet|unknown|loading[.…]*)$/i;
  const off = /\b(?:offline|disconnected|unavailable|not (?:linked|connected|configured|available|signed in)|no (?:keys?|connection|feed|source)|waiting for (?:data|connection|the \w+))\b/i, away = new Set();
  const texts = [];
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n; (n = walk.nextNode()); ) {
    const t = n.data.trim(), e = n.parentElement;
    if (!t || !e || /^(SCRIPT|STYLE|NOSCRIPT|TEMPLATE)$/.test(e.tagName) || !shown(e)) continue;
    const range = document.createRange(); range.selectNodeContents(n);
    const r = left(e, range.getBoundingClientRect()); if (!r) continue;
    texts.push({ t, e, r });
    if (/â€|Ã[\u0080-\u00bf]|\ufffd/.test(t)) say(`garbled letters ${at(e)}: ${t.slice(0, 60)}`);
    if (t.length < 80 && off.test(t)) away.add(t.slice(0, 40));
    if (!blank.test(t)) continue;
    let near = e; while (near.parentElement && words(near) === t) near = near.parentElement;
    say(`says only "${t}" ${at(e)}${near !== e ? `, in: ${words(near)}` : ""}`);
  }

  // text that is cut off, or lies on other text
  for (const e of all) {
    const s = getComputedStyle(e), own = [...e.childNodes].some((n) => n.nodeType === 3 && n.data.trim());
    if (own && s.textOverflow !== "ellipsis" && !s.webkitLineClamp.match(/\d/) && shown(e) && left(e, box(e)) && ((/hidden|clip/.test(s.overflowX) && e.scrollWidth > e.clientWidth + 2) || (/hidden|clip/.test(s.overflowY) && e.scrollHeight > e.clientHeight + 6 && e.clientHeight > 8))) say(`text cut off ${at(e)}: ${words(e)}`);
  }
  const small = texts.filter((x) => x.r.width > 6 && x.r.height > 6 && x.r.width * x.r.height < W * 200).slice(0, 700);
  for (let i = 0; i < small.length; i++) for (let j = i + 1; j < small.length; j++) {
    const a = small[i], b = small[j], w = Math.min(a.r.right, b.r.right) - Math.max(a.r.left, b.r.left), h = Math.min(a.r.bottom, b.r.bottom) - Math.max(a.r.top, b.r.top);
    if (w > 4 && h > 4 && w * h > 0.25 * Math.min(a.r.width * a.r.height, b.r.width * b.r.height) && a.t !== b.t && !a.e.contains(b.e) && !b.e.contains(a.e)) {
      const mid = document.elementFromPoint(Math.max(a.r.left, b.r.left) + w / 2, Math.max(a.r.top, b.r.top) + h / 2);
      if (mid && (mid === a.e || mid === b.e || a.e.contains(mid) || b.e.contains(mid) || mid.contains(a.e))) say(`two texts lie on each other ${at(a.e)}: "${a.t.slice(0, 30)}" and "${b.t.slice(0, 30)}"`);
    }
  }

  // wider than the screen
  const over = document.documentElement.scrollWidth - W, laid = document.documentElement.clientWidth;
  if (laid > W + 100 && !document.querySelector("meta[name=viewport]")) say(`on a phone this page shows shrunk, as if the screen were ${laid} px wide: it has no <meta name="viewport">`);
  else if (over > 2) { const far = all.filter(shown).sort((a, b) => box(b).right - box(a).right)[0]; say(`the page is ${over} px wider than the screen${far ? `, because of <${far.tagName.toLowerCase()}> ${words(far)}` : ""}`); }

  // pictures, links, empty boxes
  const PICTURE = "img,svg,canvas,video,iframe,input,textarea,button,picture";
  for (const e of document.images) {
    if (e.complete && !e.naturalWidth && e.currentSrc) say(`a picture does not load: ${e.currentSrc.slice(0, 120)}`);
    const r = box(e), fit = getComputedStyle(e).objectFit;
    if (e.naturalWidth && r.width > 20 && r.height > 20 && fit === "fill" && Math.abs((r.width / r.height) / (e.naturalWidth / e.naturalHeight) - 1) > 0.07) say(`a picture is stretched ${at(e)}: ${(e.alt || e.currentSrc).slice(-60)}`);
  }
  for (const e of document.querySelectorAll("a")) if (shown(e) && (!e.getAttribute("href") || e.getAttribute("href") === "#") && !e.onclick && !e.getAttribute("role")) say(`a link that leads nowhere ${at(e)}: ${words(e)}`);
  for (const e of all) {
    const r = box(e), s = getComputedStyle(e);
    if (r.width < 180 || r.height < 110 || r.width * r.height > W * innerHeight * 0.7 || e.closest("svg") || e.matches(PICTURE) || !shown(e)) continue;
    const framed = parseFloat(s.borderTopWidth) > 0 || (s.backgroundColor !== "rgba(0, 0, 0, 0)" && e.parentElement && s.backgroundColor !== getComputedStyle(e.parentElement).backgroundColor);
    if (framed && s.backgroundImage === "none" && words(e).length < 40 && !e.querySelector(PICTURE)) say(`an almost empty box ${at(e)} (${Math.round(r.width)}x${Math.round(r.height)})${words(e) ? `: ${words(e)}` : ""}`);
  }
  // what stands there when a source is off is not what they see when it is on
  if (away.size) out.unshift(`a source is off here (${[...away].slice(0, 4).map((t) => `"${t}"`).join(", ")}), at theirs it may be on: give the page a full answer from every source, a stand-in will do, and look at the same places again`);
  return { tall: Math.max(document.documentElement.scrollHeight, document.body.scrollHeight), faults: out };
})