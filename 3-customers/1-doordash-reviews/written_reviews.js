// Every written DoorDash review for every store in data/doordash/store_ids.csv.
// Paste into the console of a signed-in doordash.com tab while receiver.py is running. One store is one call, 2.5 seconds apart.
(async () => {
  const save = 'http://127.0.0.1:8765';
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const todo = await (await fetch(save + '/doordash_todo')).json();
  console.log(todo.length + ' stores to read');
  for (const [id, store] of todo) {
    // This is the call the page itself makes when you click "See all reviews". limit=1000 returns the whole store at once.
    const r = await fetch('/unified-gateway/ratings/v1/get_ratings_reviews_page?target.target_id=' + id +
      '&target.target_type=TARGET_TYPE_STORE&limit=1000&offset=0', {credentials: 'include'});
    if (r.status === 401) { console.log('Signed out. Sign in again, then paste this again.'); return; }
    if (r.status === 403 || r.status === 429) { console.log('DoorDash refused (' + r.status + '). Stop for now and come back later.'); return; }
    const value = r.ok ? (await r.json()).value || {} : null;
    if (value) {
      const rows = (value.reviews || []).map(v => ({
        id: v.consumer_review_uuid, store, brand: store.includes('|') ? store.split('|')[0] : 'Wingstop', doordash_id: id, date: v.reviewed_at, stars: v.num_stars,
        text: v.review_text, items: (v.items || []).map(i => i.name)}));
      await fetch(save + '/doordash_reviews', {method: 'POST', headers: {'content-type': 'application/json'},
        body: JSON.stringify({rows, done: id})});
    } else console.log('store ' + store + ': HTTP ' + r.status + ', skipped');
    await wait(2500);
  }
  console.log('finished');
})();
