// Scripts get no match data, so this reads the HUD: heroes and lanes from the top bar, ranks from the
// badges before the match, bans from the feed. build.py puts DATA in front of it.
(() => {
  "use strict";

  const HOME = $.GetContextPanel();
  const RUN = {};
  HOME.matchupsRun = RUN; // a reload starts this file again, the old copy stops

  const WORTH_IT = 1.5; // points a swap has to gain to be suggested
  const PICTURES = "s2r://panorama/images/heroes/";
  const BADGES = "s2r://panorama/images/ranked/badges/rank";
  const RANKS = ["all ranks", "Initiate", "Seeker", "Acolyte", "Sentinel", "Mystic", "Ritualist", "Emissary", "Oracle", "Phantom", "Ascendant", "Eternus"];

  const valid = p => { try { return !!p && p.IsValid(); } catch (e) { return false; } };
  const has = (p, name) => valid(p) && p.BHasClass(name);
  const within = (p, name) => valid(p) && (p.BHasClass(name) || p.BAscendantHasClass(name));
  const byId = (p, id) => valid(p) ? p.FindChildTraverse(id) : null;
  const byClass = (p, name) => valid(p) ? p.FindChildrenWithClassTraverse(name) || [] : [];
  const kids = p => valid(p) ? p.Children() || [] : [];
  const remove = p => { if (valid(p)) p.DeleteAsync(0); return null; };
  const say = text => { try { $.Msg("[Matchups] " + text + "\n"); } catch (e) { /* no console */ } };

  // no stylesheet in here, so styles go on the panels
  const make = (type, parent, style, props) => {
    let p;
    try { p = $.CreatePanel(type, parent, "", props || {}); } catch (e) { p = $.CreatePanel(type, parent, ""); }
    return dress(p, style);
  };
  const dress = (p, style) => {
    for (const key in style) { try { p.style[key] = style[key]; } catch (e) { /* not known to this version */ } }
    return p;
  };
  const write = (parent, text, style) => {
    const p = make("Label", parent, Object.assign({ fontFamily: TEXT, color: WHITE, fontSize: "18px" }, style));
    p.text = text;
    return p;
  };
  const picture = (parent, hero, size, style) => {
    const p = make("Image", parent, Object.assign({ width: size + "px", height: size + "px", verticalAlign: "center" }, style));
    p.SetImage(PICTURES + D.heroes[hero].file + ".vtex");
    return p;
  };
  const badge = (parent, rank, size) => {
    const p = make("Image", parent, { width: size + "px", height: size + "px", verticalAlign: "center", marginRight: "6px" });
    p.SetImage(BADGES + (rank < 10 ? "0" : "") + rank + "_sm_psd.vtex");
    return p;
  };
  const line = (parent, style) => make("Panel", parent, Object.assign({ width: "100%", flowChildren: "right" }, style));

  const TITLE = "VALVEOracle, Reaver, sans-serif";
  const TEXT = "Radiance, Retail Demo, Noto Sans, sans-serif";
  const WHITE = "#FFEFD7";
  const PALE = "#FFEFD7AA";
  const GREEN = "#69E799";
  const RED = "#F0907C";
  const DARK = "#10130DEB";

  const points = v => { const r = Math.round(v * 10) / 10 || 0; return (r > 0 ? "+" : "") + r.toFixed(1); };
  const whole = v => (Math.round(v) > 0 ? "+" : "") + (Math.round(v) || 0);
  const tone = (v, limit) => v >= limit ? GREEN : v <= -limit ? RED : PALE;

  let D = null, N = 0; // current numbers, hero count
  let byNumber = {}, byPicture = {}, byName = {};
  const LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";

  const unpack = (packed, live) => {
    const part = String(packed).split("/"); // version, time, matches, heroes, numbers
    if (part.length !== 5 || part[0] !== "2") return null;
    const heroes = part[3].split(";").map(text => {
      const f = text.split(",");
      return { id: Number(f[0]), class: f[1], name: decodeURIComponent(f[2]), picture: f[3] };
    });
    const n = heroes.length, text = part[4];
    if (n < 20 || text.length !== 2 * (13 * n + 3 * n * (n - 1))) return null;
    let at = 0;
    const next = () => { const v = LETTERS.indexOf(text[at]) * 64 + LETTERS.indexOf(text[at + 1]) - 2048; at += 2; return v; };
    const row = () => heroes.map(next);
    const square = sign => {
      const out = new Array(n * n).fill(0);
      for (let a = 0; a < n; a++) for (let b = a + 1; b < n; b++) { const v = next(); out[a * n + b] = v; out[b * n + a] = sign * v; }
      return out;
    };
    const out = { live: live, until: Number(part[1]), matches: Number(part[2]), heroes: heroes, strength: RANKS.map(row) };
    out.laneAgainst = square(-1);
    out.mapAgainst = square(-1);
    out.laneBeside = square(1);
    out.mapBeside = square(1);
    out.souls = row();
    out.soulsAgainst = square(-1);
    out.soulsBeside = square(1);
    return out;
  };

  const unmarked = text => String(text || "").replace(/<[^>]*>/g, "").replace(/#\|\w+\|#/g, ""); // gender marks like #|f|#
  const plain = text => unmarked(text).replace(/\s+/g, " ").trim().toLowerCase();

  const use = numbers => {
    D = numbers;
    N = D.heroes.length;
    byNumber = {}; byPicture = {}; byName = {};
    D.heroes.forEach((h, i) => {
      h.file = DATA.files[h.class] || h.picture + "_sm_psd";
      byNumber[h.id] = i;
      byPicture[h.picture] = i;
      [h.name].concat(DATA.names[h.class] || []).forEach(name => { byName[plain(name)] = i; });
    });
    // other languages, and mods that rename heroes
    D.heroes.forEach((h, i) => {
      for (const token of ["#" + h.class + ":n", "#" + h.class]) {
        let name = "";
        try { name = unmarked($.Localize(token)); } catch (e) { break; }
        if (!name || name[0] === "#" || name.indexOf(h.class) === 0) continue;
        h.name = name;
        byName[plain(name)] = i;
        break;
      }
    });
    clear();
  };

  const clock = () => {
    const t = new Date(D.until * 1000), now = new Date(Date.now()), two = n => (n < 10 ? "0" : "") + n;
    const day = t.toDateString() === now.toDateString() ? "" : t.getDate() + " " + "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ")[t.getMonth()] + ", ";
    return day + two(t.getHours()) + ":" + two(t.getMinutes());
  };

  const heroOfLabel = label => {
    if (!valid(label)) return -1;
    let name = plain(label.text);
    if (!name || name.indexOf("{") >= 0 || name[0] === "#") {
      try { name = plain($.Localize("{s:hero_name}", label)); } catch (e) { return -1; }
    }
    return name in byName ? byName[name] : -1;
  };
  const heroOfPicture = (p, depth) => {
    if (!valid(p) || depth > 5) return -1;
    for (const read of [() => p.heroid, () => p.GetAttributeInt("heroid", 0)]) {
      try { const id = Number(read()); if (id in byNumber) return byNumber[id]; } catch (e) { /* not a portrait */ }
    }
    for (const read of [() => p.src, () => p.imageSrc, () => p.GetAttributeString("src", ""), () => p.style.backgroundImage]) {
      try {
        const file = /heroes\/([a-z0-9_]+?)_(?:card|sm|mm|vertical)[_.]/.exec(String(read() || ""));
        if (file && file[1] in byPicture) return byPicture[file[1]];
      } catch (e) { /* no picture here */ }
    }
    for (const child of kids(p)) {
      const found = heroOfPicture(child, depth + 1);
      if (found >= 0) return found;
    }
    return -1;
  };
  const heroOf = (panel, pictureId) => {
    const found = heroOfLabel(byClass(panel, "HeroName")[0] || byId(panel, "HeroName"));
    return found >= 0 ? found : heroOfPicture(byId(panel, pictureId), 0);
  };

  const at = (table, a, b) => table[a * N + b] / 1000;
  const chance = z => 100 / (1 + Math.exp(-z));
  const sameLane = (p, q) => p.lane > 0 && p.lane === q.lane;
  const against = (p, q) => at(sameLane(p, q) ? D.laneAgainst : D.mapAgainst, p.hero, q.hero);
  const beside = (p, q) => at(sameLane(p, q) ? D.laneBeside : D.mapBeside, p.hero, q.hero);
  const wins = (hero, rank) => chance(D.strength[rank][hero] / 1000);

  // points for your own games on a hero, only with a steam_id in settings.ini
  const habit = hero => {
    if (!DATA.games) return 0;
    const games = DATA.games[D.heroes[hero].id] || 0;
    let add = 0;
    DATA.experience.forEach(step => { if (games >= step[0]) add = step[1]; });
    return add;
  };
  // points lost by swapping to a hero right before the match
  const cost = hero => {
    const id = D.heroes[hero].id;
    return (id in DATA.change ? DATA.change[id] : DATA.changeOthers) / 40;
  };

  const odds = (team, foes, rank) => {
    const alone = side => {
      let z = 0;
      side.forEach((p, i) => {
        z += D.strength[rank][p.hero] / 1000 + (p.me ? habit(p.hero) : 0) / 25;
        side.slice(i + 1).forEach(q => { z += beside(p, q); });
      });
      return z;
    };
    let z = alone(team) - alone(foes);
    team.forEach(p => foes.forEach(q => { z += against(p, q); }));
    return z;
  };

  // souls ahead after nine minutes
  const laneSouls = (me, friends, foes) => {
    const partner = friends.filter(p => sameLane(me, p));
    const rivals = foes.filter(p => sameLane(me, p));
    if (partner.length !== 1 || rivals.length !== 2) return null;
    const side = (a, b) => D.souls[a.hero] + D.souls[b.hero] + D.soulsBeside[a.hero * N + b.hero];
    let souls = side(me, partner[0]) - side(rivals[0], rivals[1]);
    [me, partner[0]].forEach(p => rivals.forEach(q => { souls += D.soulsAgainst[p.hero * N + q.hero]; }));
    return Math.round(souls / 50) * 50;
  };
  const soulsText = souls => souls === 0 ? "even" : Math.abs(souls) + " souls " + (souls > 0 ? "ahead" : "behind");

  const work = game => {
    const known = side => side.filter(p => p.hero >= 0);
    const friends = known(game.friends), foes = known(game.foes);
    const now = chance(odds([game.me].concat(friends), foes, game.rank));
    const taken = {};
    friends.concat(foes, [game.me]).forEach(p => { taken[p.hero] = true; });
    const sum = list => list.reduce((s, e) => s + e.points, 0);

    const options = D.heroes.map((h, hero) => {
      const me = { hero: hero, lane: game.me.lane, me: true };
      const each = (list, value) => list.map(q => ({ hero: q.hero, lane: sameLane(me, q), points: 25 * value(me, q) }));
      const o = { hero: hero, taken: !!taken[hero], wins: wins(hero, game.rank), against: each(foes, against), beside: each(friends, beside) };
      o.vs = sum(o.against);
      o.with = sum(o.beside);
      o.souls = laneSouls(me, friends, foes);
      o.gain = hero === game.me.hero ? 0 : chance(odds([me].concat(friends), foes, game.rank) + cost(hero) / 25) - now;
      return o;
    });

    // would trading lanes help?
    let trade = null;
    friends.filter(p => p.lane > 0 && !sameLane(game.me, p)).forEach(p => {
      const team = [Object.assign({}, game.me, { lane: p.lane })].concat(friends.map(q => q === p ? Object.assign({}, q, { lane: game.me.lane }) : q));
      const gain = chance(odds(team, foes, game.rank)) - now;
      if (gain >= 1 && (!trade || gain > trade.gain)) trade = { hero: p.hero, gain: gain };
    });
    return { now: now, options: options, trade: trade, friends: friends, foes: foes };
  };

  const playable = hero => {
    const id = D.heroes[hero].id;
    if (locked[id] || banned[id] || (DATA.mine && DATA.mine.indexOf(id) < 0)) return false;
    return !DATA.games || (DATA.games[id] || 0) >= 15;
  };
  const best = (result, count) => result.options
    .filter(o => !o.taken && o.gain >= WORTH_IT && playable(o.hero))
    .sort((a, b) => b.gain - a.gain).slice(0, count);

  let root = null, bar = null, popups = null, intro = null, feed = null;
  let lobby = 0, locked = {}, banned = {}; // rank of the match, hero ids

  const findRoot = () => {
    let p = HOME;
    while (valid(p.GetParent())) p = p.GetParent();
    return p;
  };
  const inDraft = () => within(HOME, "PreGameHeroDraft") || within(bar, "PreGameHeroDraft");
  const inHideout = () => within(HOME, "InHideout") || within(HOME, "connectedToHideout");

  const rankNow = () => DATA.rank || lobby || root.matchupsRank || 0;

  const readPlayer = panel => ({
    hero: heroOf(panel, "HeroImageArea"),
    lane: [1, 3, 4, 6].find(n => has(panel, "LaneNum" + n)) || 0,
    me: has(panel, "LocalPlayer"),
  });
  const readGame = () => {
    const teams = ["TeamFriendly", "TeamEnemy"].map(id => kids(byId(byId(bar, id), "PlayersContainer")).map(readPlayer));
    const mine = teams.findIndex(team => team.some(p => p.me));
    if (mine < 0) return null;
    const me = teams[mine].find(p => p.me);
    if (me.hero < 0) return null;
    return { me: me, friends: teams[mine].filter(p => p !== me), foes: teams[1 - mine], rank: rankNow() };
  };

  const readRanks = () => {
    if (!valid(intro)) intro = byId(root, "Pregame");
    const screen = byId(intro, "RankedPlayerSummary");
    const ranks = [];
    ["Team1Players", "Team2Players"].forEach(id => kids(byId(screen, id)).forEach(player => {
      const mark = byId(player, "RankedBadge");
      for (let n = 1; n <= 11; n++) if (has(mark, "Rank" + n) || byClass(mark, "Rank" + n).length) { ranks.push(n); break; }
    }));
    if (ranks.length < 6) return;
    lobby = Math.round(ranks.reduce((a, b) => a + b, 0) / ranks.length);
    root.matchupsRank = lobby;
    say("rank of this match: " + RANKS[lobby] + ", from " + ranks.length + " players");
  };

  const readBans = () => {
    if (!valid(feed)) feed = byId(root, "DataFeed");
    byClass(feed, "BannedHero").forEach(p => {
      const hero = heroOfPicture(p, 0);
      if (hero >= 0) banned[D.heroes[hero].id] = true;
    });
  };

  // Scripts can't do web requests but a web panel can. docs/live-2.html loads the stats and sends them
  // back through its title.

  const born = Date.now();
  let web = null, nextTry = 0;

  const hear = title => {
    const part = title.split("|"); // "matchups", part or "failed", count, text
    if (!web) return;
    if (part[0] !== "matchups") {
      if (/404|not found/i.test(title)) web.trouble = "the mod's page is offline";
      return;
    }
    if (part[1] === "failed") { web.trouble = part[2]; return; }
    web.parts[Number(part[1])] = part[3];
    web.count = Number(part[2]);
  };

  const openPage = () => {
    web = { parts: [], count: 0, since: Date.now(), trouble: "" };
    try {
      web.panel = make("Panel", HOME.GetParent(), {
        width: DATA.note ? "300px" : "16px", height: DATA.note ? "38px" : "16px", horizontalAlign: "right", verticalAlign: "top",
        margin: "90px 28px 0px 0px", zIndex: "4",
      }, { hittest: "false", hittestchildren: "false" });
      const page = make("CitadelHTMLPanel", web.panel, { width: "100%", height: "100%" }, { hittest: "false" });
      if (page.SetAcceptsFocus) page.SetAcceptsFocus(false); // or it takes the keyboard
      $.RegisterEventHandler("HTMLTitle", page, (...told) => told.filter(x => typeof x === "string").forEach(hear));
      page.SetURL(DATA.page);
      say("asking deadlock-api.com for new numbers");
    } catch (e) { web.trouble = "no web panel (" + (e && e.message || e) + ")"; }
  };

  const keepFresh = () => {
    const now = Date.now();
    if (!web) {
      if (now < nextTry || !(now - born < 60000 || inHideout() || inDraft())) return; // not during a match
      if (!D.live || now / 1000 - D.until > 3900) openPage(); // older than an hour
      return;
    }
    if (web.count && web.parts.filter(p => p !== undefined).length === web.count) {
      const packed = web.parts.join(""), fresh = unpack(packed, true);
      web.panel = remove(web.panel);
      web = null;
      if (!fresh) { nextTry = now + 600000; say("the new numbers don't add up, keeping the old ones"); return; }
      root.matchupsPacked = packed;
      use(fresh);
      say("numbers from " + clock() + ", " + D.matches + " matches");
      if (inHideout()) showNote("Matchups: numbers from " + clock());
    } else if (web.trouble || now - web.since > 75000) {
      say("no new numbers: " + (web.trouble || "no answer in time"));
      web.panel = remove(web.panel);
      web = null;
      nextTry = now + 300000;
      if (inHideout()) showNote("Matchups: no answer from the site. Using numbers from " + clock());
    }
  };

  let note = null;
  const showNote = text => {
    if (!DATA.note) return;
    remove(note);
    const mine = note = write(HOME.GetParent(), text, {
      horizontalAlign: "right", verticalAlign: "top", margin: "90px 28px 0px 0px", padding: "8px 14px 8px 14px",
      backgroundColor: DARK, borderRadius: "4px", zIndex: "4",
    });
    $.Schedule(10, () => remove(mine));
  };

  let card = null, cardShows = "";
  const removeCard = () => { card = remove(card); cardShows = ""; };

  // 30% to 70%
  const bars = (parent, percent, width) => {
    const track = make("Panel", parent, { width: width + "px", height: "10px", backgroundColor: "#FFEFD71F", borderRadius: "2px", marginTop: "6px" });
    const reach = Math.max(-1, Math.min(1, (percent - 50) / 20)) * width / 2;
    make("Panel", track, {
      width: Math.max(2, Math.round(Math.abs(reach))) + "px", height: "10px", backgroundColor: reach >= 0 ? GREEN : RED, borderRadius: "2px",
      marginLeft: Math.round(width / 2 + Math.min(0, reach)) + "px",
    });
    make("Panel", track, { width: "2px", height: "10px", backgroundColor: WHITE, marginLeft: width / 2 - 1 + "px" });
  };

  const COLUMNS = [["Gain", 58], ["With", 54], ["Against", 66], ["Wins", 50]];
  const heading = (parent, text, columns) => {
    const row = line(parent, { marginTop: "16px" });
    write(row, text, { fontFamily: TITLE, fontSize: "20px", fontWeight: "bold", width: "fill-parent-flow(1.0)" });
    if (columns) COLUMNS.forEach(([name, width]) => write(row, name, { width: width + "px", textAlign: "right", verticalAlign: "bottom", fontSize: "16px", color: PALE }));
  };
  const heroRow = (parent, o, held) => {
    const row = line(parent, { marginTop: "6px" });
    picture(row, o.hero, 38, { marginRight: "10px" });
    write(row, D.heroes[o.hero].name, { width: "fill-parent-flow(1.0)", verticalAlign: "center", textOverflow: "shrink", maxHeight: "24px" });
    const cell = (text, i, style) => write(row, text, Object.assign({ width: COLUMNS[i][1] + "px", textAlign: "right", verticalAlign: "center" }, style));
    cell(held ? "" : points(o.gain), 0, { color: GREEN, fontSize: "22px", fontWeight: "bold" });
    cell(points(o.with), 1, { color: tone(o.with, 0.5) });
    cell(points(o.vs), 2, { color: tone(o.vs, 0.5) });
    cell(Math.round(o.wins) + "%", 3);
  };
  const rankLine = (parent, rank, style) => {
    const row = make("Panel", parent, Object.assign({ flowChildren: "right" }, style));
    if (rank) badge(row, rank, 30);
    write(row, rank ? RANKS[rank] : "All ranks", { verticalAlign: "center" });
  };

  const drawCard = (game, result) => {
    const changed = game.me.hero !== first; // only one swap allowed
    const shows = JSON.stringify([game, changed, locked, banned, D.until]);
    if (valid(card) && shows === cardShows) return;
    removeCard();
    cardShows = shows;

    card = make("Panel", HOME.GetParent(), {
      width: "430px", flowChildren: "down", horizontalAlign: "right", verticalAlign: "center", marginRight: "28px",
      padding: "16px 18px 16px 18px", backgroundColor: DARK, borderRadius: "4px", zIndex: "4",
    }, { hittest: "false", hittestchildren: "false" });

    const head = line(card);
    write(head, Math.round(result.now) + "%", { fontFamily: TITLE, fontSize: "40px", fontWeight: "bold", verticalAlign: "center" });
    write(head, "to win", { verticalAlign: "center", margin: "8px 0px 0px 10px", width: "fill-parent-flow(1.0)", color: PALE });
    rankLine(head, game.rank, { verticalAlign: "center" });
    bars(card, result.now, 394);

    heading(card, "Your hero", true);
    heroRow(card, result.options[game.me.hero], true);

    const swaps = best(result, 4);
    if (!changed && swaps.length) {
      heading(card, "Better picks");
      swaps.forEach(o => heroRow(card, o));
    } else if (!changed) {
      write(card, "No change gains much here. Stay on " + D.heroes[game.me.hero].name + ".", { width: "100%", marginTop: "14px" });
    }

    const rivals = result.foes.filter(p => sameLane(game.me, p)), partner = result.friends.filter(p => sameLane(game.me, p));
    const souls = result.options[game.me.hero].souls;
    if (rivals.length) {
      heading(card, "Your lane after 9 minutes");
      const lane = line(card, { marginTop: "6px" });
      [game.me].concat(partner).forEach(p => picture(lane, p.hero, 32, { marginRight: "4px" }));
      write(lane, "against", { verticalAlign: "center", margin: "0px 8px 0px 4px", color: PALE });
      rivals.forEach(p => picture(lane, p.hero, 32, { marginRight: "4px" }));
      if (souls !== null) write(lane, soulsText(souls), { width: "fill-parent-flow(1.0)", textAlign: "right", verticalAlign: "center", color: tone(souls, 150) });
    }
    if (result.trade) write(card, "Trade lanes with " + D.heroes[result.trade.hero].name + ": " + points(result.trade.gain), { marginTop: "10px", width: "100%" });
    write(card, (D.live ? "Live numbers from " : "Numbers from ") + clock(), { marginTop: "14px", fontSize: "16px", color: PALE });
  };

  let screen = null; // { popup, cards: [{ panel, hero, badge }], side, shows }

  const findScreen = () => {
    if (!valid(popups)) popups = byId(root, "PopupManager");
    const grid = byId(popups, "RosterHeroes");
    if (!valid(grid) || !kids(grid).length) return null;
    let popup = grid;
    while (valid(popup) && String(popup.paneltype).indexOf("CitadelPopupRosterSelect") !== 0) popup = popup.GetParent();
    if (!valid(popup)) return null;
    const cards = kids(grid).map(panel => ({ panel: panel, hero: heroOf(panel, "HeroImage"), badge: null })).filter(c => c.hero >= 0);
    return cards.length ? { popup: popup, grid: grid, cards: cards, side: null, shows: "" } : null;
  };

  const updateBadges = result => {
    const top = result ? best(result, 3).map(o => o.hero) : [];
    screen.cards.forEach(c => {
      const free = !["rankedLocked", "isBanned", "isAssigned", "disabled", "prereleaseOnly"].some(name => has(c.panel, name));
      const o = result && result.options[c.hero];
      if (!valid(c.badge)) {
        c.badge = write(c.panel, "", {
          horizontalAlign: "center", verticalAlign: "top", marginTop: "7px", padding: "0px 6px 0px 6px", borderRadius: "3px",
          fontSize: "18px", fontWeight: "bold", zIndex: "200",
        });
        try { c.badge.hittest = false; } catch (e) { /* stays clickable, the card still gets the click */ }
      }
      const picked = top.indexOf(c.hero) >= 0;
      c.badge.visible = free && !(o && o.taken);
      c.badge.text = o ? whole(o.gain) : Math.round(wins(c.hero, rankNow())) + "%";
      dress(c.badge, o
        ? { color: picked ? "#10130D" : tone(o.gain, WORTH_IT), backgroundColor: picked ? GREEN : DARK }
        : { color: WHITE, backgroundColor: DARK });
    });
  };

  const strip = (parent, title, list, sum) => {
    if (!list.length) return;
    const head = line(parent, { marginTop: "16px", marginBottom: "4px" });
    write(head, title, { color: PALE, width: "fill-parent-flow(1.0)" });
    if (sum !== undefined) write(head, points(sum), { color: tone(sum, 0.5), fontWeight: "bold" });
    const row = make("Panel", parent, { flowChildren: "right" });
    list.forEach(e => {
      const cell = make("Panel", row, { flowChildren: "down", width: "52px" });
      picture(cell, e.hero, 42, { horizontalAlign: "center" });
      write(cell, points(e.points), { horizontalAlign: "center", fontSize: "17px", color: tone(e.points, 0.4) });
      if (e.lane) write(cell, "lane", { horizontalAlign: "center", fontSize: "15px", color: WHITE });
    });
  };
  const laneFirst = list => list.slice().sort((a, b) => (b.lane ? 1 : 0) - (a.lane ? 1 : 0));

  // best and worst matchups when there is no line-up, like in the sandbox
  const general = hero => {
    const list = (lane, map) => D.heroes.map((h, i) => ({ hero: i, points: 25 * (at(lane, hero, i) + 2 * at(map, hero, i)) / 3 }))
      .filter(e => e.hero !== hero).sort((a, b) => b.points - a.points);
    const foes = list(D.laneAgainst, D.mapAgainst), friends = list(D.laneBeside, D.mapBeside);
    return { good: foes.slice(0, 6), bad: foes.slice(-6).reverse(), friends: friends.slice(0, 6) };
  };

  const updateSide = (game, result, hero) => {
    const rank = rankNow(), shows = JSON.stringify([hero, result && result.options[hero], rank, D.until]);
    if (valid(screen.side) && shows === screen.shows) return;
    remove(screen.side);
    screen.shows = shows;

    let left = 872, top = 518;
    try {
      const place = screen.grid.GetParent().GetPositionWithinWindow();
      const scale = screen.popup.actualuiscale_x || 1;
      if (place.x > 0) { left = place.x / scale + 822; top = place.y / scale + 400; }
    } catch (e) { /* the usual place on a 16:9 screen */ }
    const side = screen.side = make("Panel", screen.popup, {
      width: "352px", flowChildren: "down", horizontalAlign: "left", verticalAlign: "top",
      marginLeft: Math.round(left) + "px", marginTop: Math.round(top) + "px",
      padding: "16px 18px 18px 18px", backgroundColor: DARK, borderRadius: "4px", zIndex: "10",
    }, { hittest: "false", hittestchildren: "false" });

    const o = result && result.options[hero], held = !!game && hero === game.me.hero, out = !!o && !!banned[D.heroes[hero].id], offered = !!o && !o.taken && !out;
    const head = line(side);
    picture(head, hero, 54, { marginRight: "12px" });
    const names = make("Panel", head, { width: "fill-parent-flow(1.0)", flowChildren: "down", verticalAlign: "center" });
    write(names, D.heroes[hero].name, { width: "100%", fontFamily: TITLE, fontSize: "26px", fontWeight: "bold", textOverflow: "shrink", maxHeight: "36px" });
    if (held) write(names, "Your hero", { color: PALE });
    if (offered) write(head, points(o.gain), { verticalAlign: "center", fontSize: "32px", fontWeight: "bold", color: tone(o.gain, WORTH_IT) });
    if (out) write(head, "Banned", { verticalAlign: "center", color: RED });

    const row = line(side, { marginTop: "10px" });
    write(row, "Wins " + Math.round(wins(hero, rank)) + "%", { verticalAlign: "center", width: "fill-parent-flow(1.0)" });
    rankLine(row, rank);
    if (o) {
      strip(side, "Against", laneFirst(o.against), o.vs);
      strip(side, "With", laneFirst(o.beside), o.with);
      if (o.souls !== null) write(side, "Lane after 9 minutes: " + soulsText(o.souls), { marginTop: "16px", color: tone(o.souls, 150) });
      if (offered && cost(hero) <= -1.5) write(side, "Hard to pick up: " + points(cost(hero)), { marginTop: "4px", color: RED });
    } else {
      const g = general(hero);
      strip(side, "Strong against", g.good);
      strip(side, "Weak against", g.bad);
      strip(side, "Good with", g.friends);
    }
    if (DATA.games) {
      const games = DATA.games[D.heroes[hero].id] || 0;
      write(side, "You have " + games + (games === 1 ? " match" : " matches") + " on this hero (" + points(habit(hero)) + ")", { marginTop: "4px" });
    }
  };

  const runScreen = (game, result) => {
    if (!screen || !valid(screen.popup) || !screen.cards.every(c => valid(c.panel))) {
      screen = findScreen();
      if (!screen) return false;
      screen.cards.forEach(c => { delete locked[D.heroes[c.hero].id]; });
    }
    screen.cards.forEach(c => {
      if (has(c.panel, "isBanned")) banned[D.heroes[c.hero].id] = true;
      else if (has(c.panel, "rankedLocked")) locked[D.heroes[c.hero].id] = true;
    });
    const looked = screen.cards.find(c => { try { return c.panel.BHasHoverStyle(); } catch (e) { return false; } });
    if (looked) screen.looked = looked.hero;
    updateBadges(result);
    let hero = screen.looked;
    if (hero === undefined && result) hero = (best(result, 1)[0] || { hero: game.me.hero }).hero;
    if (hero !== undefined) updateSide(game, result, hero);
    return true;
  };

  let last = "", result = null, first = -1, started = Date.now(); // first: the hero the game gave you

  const clear = () => {
    last = "";
    removeCard();
    if (screen) {
      screen.cards.forEach(c => remove(c.badge));
      remove(screen.side);
      screen = null;
    }
  };

  const step = () => {
    if (!valid(root)) {
      root = findRoot();
      const kept = root.matchupsPacked && unpack(root.matchupsPacked, true); // still there after a map change
      if (kept) use(kept);
    }
    if (!valid(bar)) bar = byId(root, "TopBar");
    keepFresh();

    if (!inDraft()) {
      removeCard();
      if (first >= 0) { last = ""; result = null; first = -1; lobby = 0; banned = {}; started = 0; } // match started
      if (inHideout()) banned = {}; else if (started) readBans();
      if (!lobby && Date.now() - started < 300000) readRanks();
      return runScreen(null, null) ? 0.15 : 1; // hideout and sandbox
    }

    if (!lobby) readRanks();
    readBans();
    const game = readGame();
    if (!game) return 0.5;
    if (first < 0) first = game.me.hero;
    const now = JSON.stringify(game);
    if (now !== last) { last = now; result = work(game); }
    const open = runScreen(game, result);
    if (open) removeCard(); else drawCard(game, result);
    return open ? 0.15 : 0.5;
  };

  let trouble = 0;
  const tick = () => {
    if (!valid(HOME) || HOME.matchupsRun !== RUN) return;
    let wait = 5;
    try { wait = step(); } catch (e) {
      if (trouble++ < 5) say("stopped at: " + (e && e.stack || e));
    }
    $.Schedule(wait, tick);
  };
  use(unpack(DATA.packed, false));
  $.Schedule(1, tick);
  say("ready, " + N + " heroes, packed numbers from " + clock());
})();
