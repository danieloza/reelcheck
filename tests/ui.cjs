// Run against the local server. --live explicitly sends the public phrase "Ziemia płaska".
const { chromium } = require(process.env.PLAYWRIGHT_CORE || 'playwright-core');
const assert = require('node:assert/strict');
const path = require('node:path');
const live = process.argv.includes('--live');
const sample = path.resolve(__dirname, '../extension/sample.webm');

async function run() {
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage({ viewport: { width: 1290, height: 930 } });
    const failures = [],
      searches = [];
    page.on('pageerror', (err) => failures.push(err.message));
    page.on('request', (req) => {
      if (req.url().endsWith('/api/search')) searches.push(req.postDataJSON());
    });
    await page.goto('http://127.0.0.1:8791');
    await page.waitForSelector('#status.online');
    await page.click('#demo');
    await page.waitForSelector('.supported');
    await page.getByText('Sprawdź komentarz do tego zdania').first().click();
    assert.match(await page.inputValue('#background'), /11,4%/);
    await page.click('#demo');
    await page.waitForSelector('.contradicted');
    assert.deepEqual(await page.locator('.badge').allTextContents(), [
      'Sprzeczne z danymi',
      'Brak rozstrzygnięcia',
      'Opinia',
    ]);
    // The local model may comment only on cards that no table has decided.
    const cards = page.locator('article');
    const ai = ['Porównaj z wypowiedzią autora', 'Porównaj z własnym źródłem'];
    for (const label of ai) {
      assert.equal(await cards.nth(0).getByText(label).count(), 0, label);
      assert.equal(await cards.nth(1).getByText(label).count(), 1, label);
    }
    await page.fill('#content', 'W Polsce w 2022 roku inflacja wyniosła 16,6%.');
    await page.click('#analyze');
    await page.waitForSelector('.ambiguous');
    assert.equal(await page.innerText('.badge'), 'Zależy od miary');
    assert.match(await page.innerText('article'), /grudzień 2022 \| 116,6/);
    assert.equal(await page.getByText('Kopiuj odpowiedź ze źródłem').count(), 1);
    await page.click('#reel');
    await page.fill('#content', '<img src=x onerror=alert(1)>');
    await page.click('#analyze');
    await page.waitForSelector('.unknown');
    assert.equal(await page.locator('article img').count(), 0);
    assert.match(await page.innerText('article h3'), /img src/);
    for (const width of [310, 380, 768, 1280]) {
      await page.setViewportSize({ width, height: 800 });
      assert.ok(
        await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
        'width ' + width,
      );
    }
    await page.setInputFiles('#file', {
      name: 'sample.webm',
      mimeType: 'audio/webm',
      buffer: Buffer.from('bad'),
    });
    await page.waitForFunction(() =>
      document.querySelector('#notice').textContent.includes('Wybierz nagranie'),
    );
    await page.setInputFiles('#file', sample);
    await page.waitForFunction(
      () => document.querySelector('#content').value.includes('11,4'),
      null,
      { timeout: 60000 },
    );
    await page.click('#analyze');
    await page.waitForSelector('.supported');
    const times = page.locator('article .between button');
    assert.equal(await times.count(), 2);
    await times.last().click();
    await page.waitForFunction(() => document.querySelector('audio').currentTime > 6);
    await page.evaluate(() => document.querySelector('audio').pause());
    await page.fill('#content', 'Ziemia jest płaska.');
    await page.click('#analyze');
    await page.waitForSelector('.unknown');
    assert.equal(await times.count(), 0);
    assert.deepEqual(searches, []);
    console.log(
      'PASS: demo, context, inert HTML, four widths, invalid file, audio, timestamps, local-only',
    );
    if (live) {
      await page.getByRole('button', { name: 'Szukaj', exact: true }).click();
      await page.waitForSelector('.source');
      assert.deepEqual(searches, [{ query: 'Ziemia płaska' }]);
      const links = await page
        .locator('.source a')
        .evaluateAll((nodes) => nodes.map((el) => el.hostname));
      assert(links.includes('demagog.org.pl') && links.includes('pl.wikipedia.org'));
      await page.getByText('Porównaj z tym fragmentem').first().click();
      await page.waitForSelector('.model', { timeout: 90000 });
      const verdict = await page.innerText('.model strong');
      const quotes = await page.locator('.model blockquote').allTextContents();
      assert.equal(quotes.length, verdict.includes('Brak rozstrzygnięcia') ? 0 : 1);
      for (const quote of quotes)
        assert.ok(
          await page
            .locator('.source > blockquote')
            .evaluateAll(
              (nodes, q) => nodes.some((n) => n.textContent.includes(q)),
              quote.slice(1, -1),
            ),
        );
      console.log(
        'PASS: live lookup, local comparison, grounded citation',
        await page.innerText('.model strong'),
      );
    }
    await page.click('#help');
    await page.click('#reset');
    assert.equal(await page.inputValue('#content'), '');
    assert.equal(await page.locator('article').count(), 0);
    assert.equal(await page.getAttribute('#playback', 'src'), null);
    assert.deepEqual(failures, []);
    console.log('PASS: reset and no page errors');
  } finally {
    await browser.close();
  }
}
run().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
