// End-to-end test. Run with ReelCheck serving :8791, Playwright Chromium installed,
// and the Polish two-sentence inflation sample: node tests/extension.cjs [clip.webm]
const assert = require('node:assert/strict');
const fs = require('node:fs');
const { on } = require('node:events');
const path = require('node:path');
const { setTimeout: delay } = require('node:timers/promises');
const { chromium } = require(process.env.PLAYWRIGHT_CORE || 'playwright-core');

const extension = path.resolve(__dirname, '../extension');
const sample = process.argv[2] || path.resolve(extension, 'sample.webm');
const id = 'jdianpkomnapeappagpeglmcbkgofade';
const comment = 'Czyli średnio zakupy w Polsce w 2024 były o 7,8% tańsze niż rok wcześniej.';

async function until(label, probe, timeout = 10000) {
  const end = Date.now() + timeout;
  do {
    const value = await probe();
    if (value) return value;
    await delay(150);
  } while (Date.now() < end);
  throw new Error('Timed out waiting for ' + label);
}

// Side panels aren't Playwright pages. Trigger the real action on the tab target,
// then attach a separate CDP session to the extension panel it opens.
async function openPanel(context, url) {
  const cdp = await context.browser().newBrowserCDPSession();
  const { targetInfos } = await cdp.send('Target.getTargets', { filter: [{ type: 'tab' }] });
  const tab = targetInfos.find((t) => t.url === url);
  await cdp.send('Extensions.triggerAction', { id, targetId: tab.targetId });
  const panel = await until('side panel', async () => {
    const targets = await cdp.send('Target.getTargets');
    return targets.targetInfos.find((t) => t.url === 'chrome-extension://' + id + '/index.html');
  });
  const { sessionId } = await cdp.send('Target.attachToTarget', { targetId: panel.targetId });
  let seq = 0;
  return async (expression) => {
    const message = JSON.stringify({
      id: ++seq,
      method: 'Runtime.evaluate',
      params: { expression, userGesture: true, returnByValue: true },
    });
    const replies = on(cdp, 'Target.receivedMessageFromTarget', {
      signal: AbortSignal.timeout(10000),
    });
    await cdp.send('Target.sendMessageToTarget', { sessionId, message });
    for await (const [event] of replies) {
      if (event.sessionId !== sessionId) continue;
      const reply = JSON.parse(event.message);
      if (reply.id !== seq) continue;
      assert.ifError(reply.error);
      assert.ifError(reply.result.exceptionDetails);
      return reply.result.result.value;
    }
  };
}

async function checkCommentPicker(page, panel, transcript) {
  await panel('document.querySelector("#comment").click()');
  const active = () =>
    page.evaluate(() => document.documentElement.lastElementChild.tagName === 'DIV');
  async function pointAt(selector) {
    await until('picker ready', () => panel('!document.querySelector("#pick").disabled'));
    await panel('document.querySelector("#pick").click()');
    await until('picker overlay', active);
    const box = await page.locator(selector).boundingBox();
    await page.mouse.move(box.x + 8, box.y + box.height / 2);
  }
  async function stopped() {
    await until('overlay removed', async () => !(await active()));
    await until('picker ended', () => panel('!document.querySelector("#pick").disabled'));
  }
  await pointAt('#note');
  await page.keyboard.press('Escape');
  await stopped();
  for (const selector of ['a', 'input']) {
    await pointAt(selector);
    await page.mouse.down();
    await page.mouse.up();
    await stopped();
    assert.equal(page.url(), 'https://reelcheck.test/');
    assert.equal(await panel('document.querySelector("#content").value'), '');
  }
  await pointAt('#note');
  await page.mouse.down();
  await page.mouse.up();
  await stopped();
  assert.equal(await panel('document.querySelector("#content").value'), comment);
  assert.equal(await panel('document.querySelector("#background").value.trim()'), transcript);
  await panel('document.querySelector("#analyze").click()');
  await until('comment result', () =>
    panel('document.querySelector("#cards").innerText.includes("Sprzeczne z danymi")'),
  );
  await page.locator('a').click();
  assert.equal(page.url(), 'https://reelcheck.test/#clicked');
}

async function test() {
  const clip = fs.readFileSync(sample).toString('base64');
  const health = await fetch('http://127.0.0.1:8791/api/status', {
    signal: AbortSignal.timeout(6000),
  });
  assert.equal((await health.json()).audio, true, 'Local Whisper model required');
  const context = await chromium.launchPersistentContext('', {
    channel: 'chromium',
    headless: true,
    // Muting Chromium silences tab capture too. Disable only the speaker sink.
    ignoreDefaultArgs: ['--mute-audio'],
    args: [
      '--disable-audio-output',
      '--disable-extensions-except=' + extension,
      '--load-extension=' + extension,
    ],
  });
  let panel;
  try {
    const page = context.pages()[0];
    await page.route('https://reelcheck.test/**', (route) =>
      route.fulfill({
        contentType: 'text/html',
        body:
          '<!doctype html><meta charset="utf-8"><audio controls src="data:audio/webm;base64,' +
          clip +
          '"></audio><p><span id="note" style="user-select:none">' +
          comment +
          '</span></p><a href="#clicked">Link</a><form><input type="password" value="private"></form>',
      }),
    );
    await page.goto('https://reelcheck.test/');
    const worker = context.serviceWorkers()[0] || (await context.waitForEvent('serviceworker'));
    assert.equal(worker.url(), 'chrome-extension://' + id + '/worker.js');
    panel = await openPanel(context, page.url());
    await until('loaded panel', () => panel('document.readyState === "complete"'));
    await panel('document.querySelector("#record").click()');
    await until('recording', () =>
      panel('document.querySelector("#recordLabel").textContent === "Zatrzymaj"'),
    );
    assert.equal(
      await worker.evaluate(async () =>
        (await chrome.tabCapture.getCapturedTabs()).some((tab) => tab.status === 'active'),
      ),
      true,
    );
    await page.locator('audio').evaluate((audio) => audio.play());
    await page.waitForFunction(() => document.querySelector('audio').ended, null, {
      timeout: 35000,
    });
    await panel('document.querySelector("#record").click()');
    const transcript = await until(
      'transcription',
      () => panel('document.querySelector("#content").value.trim()'),
      60000,
    );
    assert.match(transcript, /inflac/i);
    await panel('document.querySelector("#analyze").click()');
    await until('two results', () =>
      panel('document.querySelector("#cards").childElementCount >= 2'),
    );
    const cards = await panel(
      'Array.from(document.querySelector("#cards").children, el => el.innerText)',
    );
    assert.match(cards[0], /Potwierdzone/);
    assert.match(cards[0], /11,4\s*%/);
    assert.match(cards[1], /cen/i);
    assert.match(cards[1], /Odpowiedź ze źródłem/);
    assert.match(cards[1], /Nie\. W 2024 r\./);
    console.log('PASS: toolbar → tab audio → Whisper →', cards.length, 'separate results');
    await panel('document.querySelector("#cards article:nth-child(2) .between button").click()');
    await delay(700);
    const position = await panel('document.querySelector("#playback").currentTime');
    await panel('document.querySelector("#playback").pause()');
    assert.ok(position > 6, 'Expected playback at the second sentence, got ' + position);
    console.log('PASS: timestamp plays the second fragment of a fresh tab recording');
    await checkCommentPicker(page, panel, transcript);
    console.log('PASS: picker → Esc, link & password exclusion, comment + context → contradiction');
  } catch (error) {
    if (panel)
      console.error(await panel('document.querySelector("#notice")?.textContent').catch(() => ''));
    throw error;
  } finally {
    await context.close();
  }
}

test().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
