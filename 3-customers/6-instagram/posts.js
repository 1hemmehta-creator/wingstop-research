// Every post on Wingstop's Instagram with its likes, comments, shares and plays.
//
// 1. Run  python ../receiver.py
// 2. Sign in to Instagram, open instagram.com/wingstop and paste this into the console (F12).
// 3. When all posts are read, the tab opens the receiver's page and saves 400 of them. Go back and paste again until it says finished.
// 4. Do the same on instagram.com/wingstop/reels. That page is the only one that shows plays.
(async () => {
  const reels = location.pathname.includes('/reels');
  const name = reels ? 'instagram_reels' : 'instagram_posts';
  const query = reels ? 'ProfileReelsTabContentQuery' : 'ProfilePostsTabContentQuery';
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const S = JSON.parse(localStorage.getItem(name) || '{"rows":[],"next":null,"finished":false,"sent":0}');
  const keep = () => localStorage.setItem(name, JSON.stringify(S));

  // The page asks for 12 posts at a time as you scroll. Listen for that request once, so it can be repeated with a new page marker.
  const listen = async () => {
    let found = null;
    const open = XMLHttpRequest.prototype.open, send = XMLHttpRequest.prototype.send, fetch0 = window.fetch;
    const check = (url, body) => {
      if (String(url).includes('graphql') && (new URLSearchParams(String(body)).get('fb_api_req_friendly_name') || '').includes(query))
        found = {url: String(url), body: String(body)};
    };
    XMLHttpRequest.prototype.open = function (m, u) { this.address = u; return open.apply(this, arguments); };
    XMLHttpRequest.prototype.send = function (b) { check(this.address, b); return send.apply(this, arguments); };
    window.fetch = function (u, o) { check(u && u.url ? u.url : u, o && o.body); return fetch0.apply(this, arguments); };
    for (let i = 0; i < 10 && !found; i++) { window.scrollTo(0, document.body.scrollHeight); await wait(2500); }
    XMLHttpRequest.prototype.open = open; XMLHttpRequest.prototype.send = send; window.fetch = fetch0;
    return found;
  };

  const post = n => ({id: n.code, date: new Date(n.taken_at * 1000).toISOString().slice(0, 10), kind: n.product_type, likes: n.like_count,
    comments: n.comment_count, reshares: n.reshare_count ?? null, reposts: n.media_repost_count ?? null, paid: !!n.is_paid_partnership,
    with: (n.coauthor_producers || []).map(u => u.username).join(';'), counts_hidden: !!n.like_and_view_counts_disabled,
    caption: ((n.caption && n.caption.text) || '').slice(0, 500)});
  const reel = n => ({id: n.code, plays: n.play_count ?? n.ig_play_count ?? null, likes: n.like_count, comments: n.comment_count});

  if (!S.finished) {
    const request = await listen();
    if (!request) { console.log('The page did not ask for more posts. Reload it and paste again.'); return; }
    const cookie = (document.cookie.match(/csrftoken=([^;]+)/) || [])[1];
    while (!S.finished) {
      const p = new URLSearchParams(request.body), v = JSON.parse(p.get('variables'));
      v.after = S.next;
      p.set('variables', JSON.stringify(v));
      const r = await fetch(request.url, {method: 'POST', body: p, credentials: 'include', headers: {
        'content-type': 'application/x-www-form-urlencoded', 'x-csrftoken': cookie, 'x-fb-lsd': p.get('lsd') || '',
        'x-ig-app-id': '936619743392459', 'x-fb-friendly-name': p.get('fb_api_req_friendly_name')}});
      if (!r.ok) { console.log('Instagram refused (' + r.status + '). Everything so far is kept. Stop now and paste again another day.'); return; }
      const d = (await r.json()).data, first = d[Object.keys(d)[0]], list = reels ? first.clips_connection : first;
      S.rows.push(...list.edges.map(e => reels ? reel(e.node.media) : post(e.node)));
      S.next = list.page_info.end_cursor;
      S.finished = !list.page_info.has_next_page;
      keep();                                           // saved after every page, so a stop loses nothing
      console.log(S.rows.length + ' read');
      await wait(2500);
    }
  }
  if (S.sent >= S.rows.length) { console.log('finished: all ' + S.rows.length + ' are saved'); localStorage.removeItem(name); return; }
  const batch = S.rows.slice(S.sent, S.sent + 400);
  S.sent += batch.length;
  keep();
  location.href = 'http://127.0.0.1:8765/save/' + name + '#' + encodeURIComponent(JSON.stringify(batch));
})();
