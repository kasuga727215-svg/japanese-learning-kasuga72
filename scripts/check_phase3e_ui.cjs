// Isolated local app only; no user browser profile or production endpoints.
const { createRequire } = require('node:module');
const fs = require('node:fs');
const path = require('node:path');
const load = createRequire(path.join(process.env.CODEX_NODE_MODULES, '__phase3e__.cjs'));
const { chromium } = load('playwright');

(async () => {
  const base = process.argv[2];
  const out = process.argv[3];
  if (!base.startsWith('http://127.0.0.1:')) throw new Error('Local test URL only');
  const browser = await chromium.launch({channel: 'msedge', headless: true});
  const results = [];
  try {
    for (const viewport of [{width: 1365, height: 900}, {width: 390, height: 844}]) {
      const page = await browser.newPage({viewport});
      const errors = [];
      page.on('pageerror', error => errors.push(error.message));
      await page.goto(base, {waitUntil: 'domcontentloaded'});
      await page.waitForSelector('[data-learning-mode="review"]', {state: 'attached', timeout: 30000});
      const badge = page.locator('[data-learning-mode="review"]');
      await badge.scrollIntoViewIfNeeded();
      const box = await badge.boundingBox();
      if (!box || box.width <= 0 || box.height <= 0) throw new Error('Review badge is not visible');
      const fit = await badge.evaluate(el => el.scrollWidth <= el.clientWidth + 1 && el.scrollHeight <= el.clientHeight + 1);
      if (!fit) throw new Error('Review label overflows');
      const counts = await page.evaluate(() => currentMaterialData.metadata.learning_counts);
      if (counts.verb_fresh !== 4 || counts.verb_review !== 1) throw new Error('Wrong fresh/review counts');
      await page.screenshot({path: path.join(out, `review-${viewport.width}.png`)});
      const history = await page.evaluate(async () => {
        const data = await fetch('/api/history/items?type=verb&limit=500').then(r => r.json());
        document.querySelectorAll('.content-tab').forEach(p => {p.style.display = 'none';});
        document.getElementById('tab-history').style.display = 'block';
        renderHistoryItems(data.items);
        return renderHistoryItem(data.items.find(i => i.review_seen_count > 0));
      });
      if (!history.includes('複習')) throw new Error('History review marker missing');
      const historyBadge = page.locator('.history-badge').filter({hasText: '複習'}).first();
      await historyBadge.scrollIntoViewIfNeeded();
      if (!await historyBadge.isVisible()) throw new Error('History badge not visible');
      await page.screenshot({path: path.join(out, `history-${viewport.width}.png`)});
      if (errors.length) throw new Error(errors.join('; '));
      results.push({viewport, visible_review_badges: await badge.count(), text_fits: fit,
                    learning_counts: counts, history_review_marker: true, javascript_errors: errors});
      await page.close();
    }
    fs.writeFileSync(path.join(out, 'ui_result.json'), JSON.stringify({results, browser: 'Playwright + installed Edge, isolated profile', production_requests: 0}, null, 2));
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
