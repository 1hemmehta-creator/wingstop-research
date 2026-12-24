// Every Wingstop ad in Meta's Ad Library (Facebook and Instagram), with the days it ran.
//
// 1. Run  python ../receiver.py
// 2. Sign in to Facebook and open the page in the README. Paste this into the console (F12).
// 3. When all ads are read, the tab opens the receiver's page and saves 200 of them. Go back and paste again until it says finished.
(async () => {
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const S = JSON.parse(localStorage.getItem('meta_ads') || '{"rows":[],"next":null,"finished":false,"sent":0}');
  const keep = () => localStorage.setItem('meta_ads', JSON.stringify(S));
  const day = t => t ? new Date(t * 1000).toISOString().slice(0, 10) : '';

  // Scrolling makes the page ask for the next 30 ads. Listen for that request once, so it can be repeated with a new page marker.
  const listen = async () => {
    let body = null;
    const send = XMLHttpRequest.prototype.send;
    XMLHttpRequest.prototype.send = function (b) {
      if (String(b).includes('AdLibrarySearchPaginationQuery')) body = String(b);
      return send.apply(this, arguments);
    };
    for (let i = 0; i < 10 && !body; i++) { window.scrollTo(0, document.body.scrollHeight); await wait(2500); }
    XMLHttpRequest.prototype.send = send;
    return body;
  };

  const ad = a => {
    const s = a.snapshot || {}, card = (s.cards || [])[0] || {};
    return {id: a.ad_archive_id, page: a.page_name || s.page_name, page_id: a.page_id, start: day(a.start_date), end: day(a.end_date),
      active: a.is_active, versions: a.collation_count, shown_on: (a.publisher_platform || []).join(';'), format: s.display_format || '',
      title: s.title || card.title || '', text: ((s.body && s.body.text) || card.body || '').slice(0, 500), button: s.cta_text || card.cta_text || '',
      link: s.link_url || card.link_url || ''};
  };

  if (!S.finished) {
    const request = await listen();
    if (!request) { console.log('The page did not ask for more ads. Reload it and paste again.'); return; }
    while (!S.finished) {
      const p = new URLSearchParams(request), v = JSON.parse(p.get('variables'));
      v.cursor = S.next;
      p.set('variables', JSON.stringify(v));
      const r = await fetch('/api/graphql/', {method: 'POST', body: p, credentials: 'include', headers: {'content-type': 'application/x-www-form-urlencoded'}});
      if (!r.ok) { console.log('Facebook refused (' + r.status + '). Everything so far is kept. Stop now and paste again another day.'); return; }
      const list = JSON.parse((await r.text()).split('\n')[0]).data.ad_library_main.search_results_connection;
      for (const e of list.edges) S.rows.push(...e.node.collated_results.map(ad));
      S.next = list.page_info.end_cursor;
      S.finished = !list.page_info.has_next_page;
      keep();
      console.log(S.rows.length + ' read');
      await wait(1500);
    }
  }
  if (S.sent >= S.rows.length) { console.log('finished: all ' + S.rows.length + ' are saved'); localStorage.removeItem('meta_ads'); return; }
  const batch = S.rows.slice(S.sent, S.sent + 200);
  S.sent += batch.length;
  keep();
  location.href = 'http://127.0.0.1:8765/save/meta_ads#' + encodeURIComponent(JSON.stringify(batch));
})();
