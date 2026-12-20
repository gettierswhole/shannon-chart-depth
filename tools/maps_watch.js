// Google Maps watch for the Shannon venue cards (owner's decision, 20 Dec 2026: "Do 1 and 3, figure out a way to do 4
// in tranches that don't slow things down"). Run by the scheduled task "Shannon reviews and menu photos", pasted into a
// google.com/maps page in the built-in browser, signed out. It changes nothing on Google; it only reads.
//
// MW.start(jobs): jobs = [{id, name, reviews: true|false, photos: true|false}, ...]
//   reviews: open the place, sort reviews by Newest, read the first page (about 10), and flag any NOT seen on an
//            earlier run whose text says the menu, owners, food or opening changed.
//   photos:  open the place's Menu tab, read the month of up to 9 menu photos, keep the newest month and the tab's
//            address (a link that opens Google's menu photos for the venue).
// One venue at a time, 8 s between venues. Stops by itself after 3 failures in a row, or at once if Google shows
// "unusual traffic", a robot check or a sign-in wall. Waits are timed in a Web Worker, because a hidden pane slows
// page timers to about one a minute.
// Results: localStorage "mw_res" (JSON list), state in MW.state; seen review ids in localStorage "mw_seen_<id>".
(function () {
  if (window.MW && window.MW.busy) return;
  const b = new Blob(["onmessage=e=>setTimeout(()=>postMessage(e.data.id),e.data.ms)"], { type: "text/javascript" });
  const wk = new Worker(URL.createObjectURL(b)), cb = {}; let n = 0;
  wk.onmessage = e => { const f = cb[e.data]; delete cb[e.data]; f && f(); };
  const W = ms => new Promise(r => { const id = ++n; cb[id] = r; wk.postMessage({ id, ms }); });
  let F = document.getElementById("MWF");
  if (!F) { document.body.replaceChildren(); F = document.createElement("iframe"); F.id = "MWF";
    F.style.cssText = "position:fixed;inset:0;width:1200px;height:900px;border:0"; document.body.append(F); }
  const D = () => F.contentDocument;
  const wait = async (fn, ms) => { const t = Date.now(); while (Date.now() - t < ms) { try { const x = fn(); if (x) return x; } catch (e) {} await W(300); } return null; };
  const BLOCK = /unusual traffic|not a robot|captcha|Sign in to continue|before you continue to Google/i;
  const FLAG = /new (owner|owners|management|menu|chef)|under new|taken over|took over|change[ds]? hands|sold|re-?opened|reopening|closed (down|for good|permanently)|now closed|shut down|no longer (serv|do|open|has|have)|stopped (serving|doing)|not serving food|no food|kitchen (was )?(closed|shut)|menu (has )?changed|changed the menu|smaller menu|limited menu|winter (menu|hours)|summer (menu|hours)/i;
  async function open(id) {
    F.src = "about:blank"; await W(300);
    F.src = (id.startsWith("0x") ? "https://www.google.com/maps?ftid=" + id : "https://www.google.com/maps/place/?q=place_id:" + id) + "&hl=en";
    const ok = await wait(() => D().title !== "Google Maps" && D().querySelector('[role=tab][aria-label^="Overview of"],[role=tab][aria-label^="Reviews for"]'), 50000);
    if (ok) await W(1500);
    let txt = ""; try { txt = D().body.innerText.slice(0, 3000); } catch (e) {}
    if (BLOCK.test(txt)) return "blocked";
    if (/Server error/i.test(txt) && !ok) return "server";
    return ok ? "ok" : "noload";
  }
  async function reviews(id) {
    const tab = D().querySelector('[role=tab][aria-label^="Reviews for"]'); if (!tab) return { err: "no reviews tab" };
    tab.click();
    const sb = await wait(() => [...D().querySelectorAll("button")].find(b => /^sort/i.test((b.getAttribute("aria-label") || b.innerText).trim())), 9000);
    let sorted = false;
    if (sb) { sb.click(); const nw = await wait(() => [...D().querySelectorAll("[role=menuitemradio]")].find(o => /newest/i.test(o.innerText)), 5000);
      if (nw) { nw.click(); sorted = true; await W(2500); } }
    await wait(() => D().querySelectorAll(".jftiEf").length >= 5, 8000);
    D().querySelectorAll(".jftiEf .MyEned button.w8nwRe").forEach(b => b.click()); await W(1200);
    const R = [];
    for (const c of D().querySelectorAll(".jftiEf")) {
      const st = (c.querySelector('[role=img][aria-label*="star"]') || { getAttribute() { return ""; } }).getAttribute("aria-label") || "";
      if (/Tripadvisor/.test(c.innerText) || /^0/.test(st)) continue;
      const t = ((c.querySelector(".MyEned .wiI7pd") || {}).innerText || "").replace(/\s+/g, " ").trim();
      R.push({ rid: c.dataset.reviewId, s: +st[0] || 0, a: ((c.querySelector(".rsqaWe") || {}).innerText || "").replace("Edited ", ""), t: t.slice(0, 600) });
    }
    const key = "mw_seen_" + id, first = !localStorage.getItem(key), seen = new Set(JSON.parse(localStorage.getItem(key) || "[]"));
    const fresh = R.filter(r => !seen.has(r.rid));
    const recent = r => /(minute|hour|day|week|a month) ago/.test(r.a);
    const flags = fresh.filter(r => r.t && FLAG.test(r.t) && (!first || recent(r)));
    R.forEach(r => seen.add(r.rid)); localStorage.setItem(key, JSON.stringify([...seen].slice(-300)));
    return { sorted, read: R.length, fresh: fresh.length, low: fresh.filter(r => r.s && r.s <= 2).length, flags };
  }
  async function photos(id) {
    const mt = D().querySelector('[role=tab][aria-label^="Menu"]'); if (!mt) return { menuTab: null };
    mt.click();
    await wait(() => /!10e9/.test(F.contentWindow.location.href), 10000); await W(2500);
    const link = F.contentWindow.location.href.replace(/[?&]g_ep=[^&]*/, "").replace(/&entry=ttu/, "");
    const first = D().querySelector('button[aria-label^="Photo 1 of"]');
    if (!first) return { menuTab: link, count: 0, dates: [] };
    const total = +(first.getAttribute("aria-label").match(/of (\d+)/) || [0, 0])[1];
    first.click(); await W(3000);
    const rd = () => ([...D().querySelectorAll("*")].find(e => e.childElementCount == 0 && /^Photo - /.test(e.textContent.trim())) || { textContent: "" }).textContent.trim().replace("Photo - ", "");
    const dates = [rd()];
    for (let k = 1; k < Math.min(total, 9); k++) {
      const nx = [...D().querySelectorAll("button")].find(b => /next/i.test(b.getAttribute("aria-label") || "")); if (!nx) break;
      nx.click(); await W(1800); dates.push(rd());
    }
    const M = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ");
    const val = d => { const m = d.match(/^(\w{3}) (\d{4})$/); return m ? +m[2] * 12 + M.indexOf(m[1]) : -1; };
    const newest = dates.filter(d => val(d) >= 0).sort((a, b) => val(b) - val(a))[0] || null;
    return { menuTab: link, count: total, dates, newest };
  }
  window.MW = {
    busy: false, state: "idle", log: [],
    async start(jobs) {
      if (this.busy) return "already running";
      this.busy = true; this.state = "running"; this.log = []; const res = []; let fails = 0;
      localStorage.setItem("mw_res", "[]");
      for (const j of jobs) {
        this.state = "reading " + j.name;
        const o = { id: j.id, name: j.name, at: new Date().toISOString() };
        try {
          const s = await open(j.id);
          if (s === "blocked") { o.err = "blocked"; res.push(o); this.state = "stopped: Google asked for a check or sign-in"; break; }
          if (s !== "ok") { o.err = s; fails++; }
          else {
            fails = 0; o.title = D().title.replace(" - Google Maps", "");
            if (j.reviews) o.reviews = await reviews(j.id);
            if (j.photos) { if (j.reviews) { const s2 = await open(j.id); if (s2 !== "ok") o.photos = { err: s2 }; } if (!o.photos) o.photos = await photos(j.id); }
          }
        } catch (e) { o.err = String(e).slice(0, 120); fails++; }
        res.push(o); localStorage.setItem("mw_res", JSON.stringify(res)); this.log.push([j.name, o.err || "ok"]);
        if (fails >= 3) { this.state = "stopped: 3 failures in a row"; break; }
        await W(8000);
      }
      if (this.state.indexOf("stopped") !== 0) this.state = "done";
      this.busy = false; F.src = "about:blank";
      return this.state;
    }
  };
})();
