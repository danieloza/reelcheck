import { isExtension, listenSelection, pickComment, startCapture } from './bridge.js';

const $ = (id) => document.getElementById(id);
const input = $('content');
const context = $('background');
const api = 'http://127.0.0.1:8791/api/';
const examples = {
  reel: 'W Polsce średnioroczna inflacja w 2024 roku spadła z 11,4% do 3,6%.',
  comment:
    'Czyli średnio zakupy w Polsce w 2024 były o 7,8% tańsze niż rok wcześniej.\nA w samym Krakowie ceny żywności wzrosły o 6% w tym czasie.\nDla mnie to nadal za drogo.',
};
const values = { reel: '', comment: '' };
let mode = 'reel',
  busy = false,
  original = '',
  segments = [],
  audioUrl,
  stop,
  timer,
  pending;
const labels = {
  answered: 'Odpowiedź ze źródłem',
  supported: 'Potwierdzone',
  ambiguous: 'Zależy od miary',
  contradicted: 'Sprzeczne z danymi',
  unknown: 'Brak rozstrzygnięcia',
  opinion: 'Opinia',
};
// Verdicts from the local tables. The model must not second-guess them on the same card.
const decided = ['answered', 'supported', 'ambiguous', 'contradicted'];
const icons = {
  film: 'M3 9h18M8 3l4 6m3-6 4 6M6 3h12q3 0 3 3v12q0 3-3 3H6q-3 0-3-3V6q0-3 3-3 M10 13l4 2-4 2z',
  chat: 'M6 4h12q3 0 3 3v8q0 3-3 3H9l-5 3V7q0-3 2-3M8 10h9M8 14h5',
  mic: 'M9 5a3 3 0 0 1 6 0v7a3 3 0 0 1-6 0zM5 10v2a7 7 0 0 0 14 0v-2m-7 9v3m-3 0h6',
  upload: 'M4 15v4q0 2 2 2h12q2 0 2-2v-4M7 8l5-5 5 5m-5-5v12',
  arrow: 'M4 12h16m-6-6 6 6-6 6',
  lock: 'M7 10V7a5 5 0 0 1 10 0v3M5 10h14v11H5zM12 14v3',
  trash: 'M4 6h16M9 6V3h6v3m-9 0 1 15h10l1-15M10 10v7m4-7v7',
};
function el(tag, text = '', cls = '') {
  const node = document.createElement(tag);
  node.textContent = text;
  if (cls) node.className = cls;
  return node;
}
function button(text, fn, cls = 'plain') {
  const b = el('button', text, cls);
  b.onclick = fn;
  return b;
}
function svg(tag, attrs) {
  const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  return node;
}
for (const parent of document.querySelectorAll('[data-icon]')) {
  const icon = svg('svg', {
    width: 17,
    height: 17,
    viewBox: '0 0 24 24',
    fill: 'none',
    stroke: 'currentColor',
    'stroke-width': 1.9,
    'stroke-linecap': 'round',
    'stroke-linejoin': 'round',
    'aria-hidden': 'true',
  });
  icon.append(svg('path', { d: icons[parent.dataset.icon] }));
  parent.append(icon);
}
const wave = svg('svg', { viewBox: '0 0 404 70', preserveAspectRatio: 'none' });
for (let i = 0; i < 81; i++) {
  const h = 1.5 + Math.pow(Math.sin(i * 0.165), 2) * (7 + Math.abs(Math.cos(i * 0.83)) * 21);
  wave.append(
    svg('path', {
      d: 'M' + (2 + i * 5) + ' ' + (35 - h) + 'v' + 2 * h,
      stroke: i % 5 === 1 ? '#ccfc90' : 'currentColor',
      'stroke-width': 2.6,
      'stroke-linecap': 'round',
    }),
  );
}
$('wave').append(wave);
const bars = Array.from(wave.children);
const idle = bars.map((bar) => bar.getAttribute('d'));
const levels = new Array(bars.length).fill(0);
let quiet = 0;
const recordingMessage = 'Nagrywanie dźwięku karty. Zatrzymaj po zakończeniu wypowiedzi.';
function showLevel(rms) {
  levels.shift();
  levels.push(Math.min(1, Math.sqrt(rms) * 2.5));
  if (rms > 0.001) {
    if (quiet >= 50) notify(recordingMessage, 'working');
    quiet = 0;
  } else if (++quiet === 50) notify('Nie słychać dźwięku. Włącz głos i odtwórz rolkę.');
  if (document.hidden) return;
  bars.forEach((bar, i) => {
    const h = 1 + levels[i] * 31;
    bar.setAttribute('d', 'M' + (2 + i * 5) + ' ' + (35 - h) + 'v' + 2 * h);
  });
}
$('recordTip').textContent = isExtension
  ? 'Włącz dźwięk rolki. Zatrzymaj nagrywanie przed następną rolką.'
  : 'Przy nagrywaniu wybierz kartę z rolką i zaznacz udostępnianie dźwięku.';
function notify(text = '', state = 'error') {
  $('notice').textContent = text;
  $('notice').dataset.state = state;
  $('notice').hidden = !text;
}
async function request(path, data) {
  const raw = data instanceof Blob;
  const options =
    data === undefined
      ? {}
      : {
          method: 'POST',
          headers: {
            'X-ReelCheck': '1',
            'Content-Type': raw ? 'application/octet-stream' : 'application/json',
          },
          body: raw ? data : JSON.stringify(data),
        };
  let response;
  try {
    response = await fetch(api + path, {
      ...options,
      signal: AbortSignal.timeout(raw ? 240000 : 90000),
    });
  } catch (e) {
    throw new Error(
      e.name === 'TimeoutError'
        ? 'Upłynął czas oczekiwania. Spróbuj krótszego fragmentu.'
        : 'Brak lokalnego połączenia. Uruchom Start.cmd w folderze ReelCheck.',
    );
  }
  const out = await response.json().catch(() => ({}));
  if (!response.ok)
    throw new Error(out.error || 'Nie udało się przetworzyć danych. Spróbuj ponownie.');
  return out;
}
async function health(show = false) {
  try {
    const info = await request('status');
    $('status').classList.add('online');
    $('status').lastElementChild.textContent = 'Tryb lokalny';
    const msg =
      'Whisper ' +
      (info.audio ? 'gotowy' : 'niedostępny') +
      ' · Qwen ' +
      (info.model ? 'gotowy' : 'niedostępny');
    $('status').title = msg;
    if (show) notify(msg, 'working');
  } catch (err) {
    $('status').classList.remove('online');
    $('status').lastElementChild.textContent = 'Brak serwera';
    notify(err.message);
  }
}
function lock(active) {
  busy = active;
  for (const id of [
    'record',
    'upload',
    'lang',
    'example',
    'analyze',
    'reel',
    'comment',
    'clear',
    'demo',
    'reset',
    'pick',
  ])
    $(id).disabled = active;
  input.readOnly = context.readOnly = active;
  if (!active && pending) {
    const text = pending;
    pending = null;
    setTimeout(() => selectComment(text), 0);
  }
}
function format(seconds) {
  return [Math.floor(seconds / 60), Math.floor(seconds % 60)]
    .map((n) => String(n).padStart(2, '0'))
    .join(':');
}
function invalidate() {
  $('cards').replaceChildren();
  $('total').hidden = true;
  $('empty').hidden = false;
  $('count').textContent = input.value.length.toLocaleString('pl-PL') + ' / 12 000';
  $('clear').hidden = !input.value;
  $('demo').hidden = $('example').hidden = !!input.value.trim();
  $('demoLabel').textContent =
    mode === 'reel' ? 'Sprawdź nagranie testowe' : 'Sprawdź przykładową dyskusję';
  $('sampleTip').hidden = mode !== 'reel' || $('demo').hidden;
  notify();
}
function update() {
  values[mode] = input.value;
  if (mode === 'reel') context.value = input.value;
  invalidate();
}
function switchTo(next) {
  mode = next;
  const reel = mode === 'reel';
  $('audioTools').hidden = !reel;
  $('context').hidden = reel;
  $('textLabel').textContent = reel ? 'Transkrypcja' : 'Treść komentarza';
  $('go').textContent = reel ? 'Sprawdź wypowiedzi' : 'Sprawdź komentarz';
  input.placeholder = reel
    ? 'Nagraj kartę, wybierz plik lub wklej tekst rolki…'
    : 'Wklej komentarz lub zaznacz go na stronie…';
  input.value = values[mode];
  for (const id of ['reel', 'comment']) $(id).setAttribute('aria-pressed', String(mode === id));
  invalidate();
}
function dropMedia() {
  $('playback').pause();
  $('playback').removeAttribute('src');
  $('playback').hidden = true;
  if (audioUrl) URL.revokeObjectURL(audioUrl);
  audioUrl = null;
  original = '';
  segments = [];
  $('timer').textContent = '00:00';
}
async function transcribe(blob) {
  if (blob.size > 32 * 1024 * 1024) {
    lock(false);
    notify('Plik przekracza 32 MB. Wybierz mniejszy fragment.');
    return;
  }
  lock(true);
  notify('Whisper przepisuje nagranie na tym komputerze…', 'working');
  try {
    const data = await request('transcribe?language=' + $('lang').value, blob);
    if (data.text.length > 12000)
      throw new Error('Zbyt długa transkrypcja. Wybierz krótsze nagranie.');
    dropMedia();
    $('playback').src = audioUrl = URL.createObjectURL(blob);
    $('playback').hidden = false;
    original = input.value = data.text;
    segments = data.segments;
    update();
    $('timer').textContent = format(data.duration);
    notify('Gotowe. Sprawdź słowa i liczby, a następnie kliknij „Sprawdź wypowiedzi”.', 'working');
    return true;
  } catch (err) {
    notify(err.message);
  } finally {
    lock(false);
  }
}
function resetRecording() {
  clearInterval(timer);
  stop = null;
  quiet = 0;
  levels.fill(0);
  bars.forEach((bar, i) => bar.setAttribute('d', idle[i]));
  $('recordLabel').textContent = 'Nagraj kartę';
  $('timer').textContent = '00:00';
  document.body.classList.remove('recording');
}
function recordingFailed(err) {
  resetRecording();
  lock(false);
  notify(err.message);
}
$('record').onclick = async () => {
  if (stop) {
    $('record').disabled = true;
    stop();
    return;
  }
  if (busy) return;
  $('playback').pause();
  lock(true);
  notify('Oczekiwanie na dostęp do dźwięku…', 'working');
  try {
    stop = await startCapture(
      (blob) => {
        resetRecording();
        transcribe(blob);
      },
      recordingFailed,
      showLevel,
    );
    document.body.classList.add('recording');
    $('record').disabled = false;
    $('recordLabel').textContent = 'Zatrzymaj';
    const started = Date.now();
    const tick = () => ($('timer').textContent = format((Date.now() - started) / 1000));
    tick();
    timer = setInterval(tick, 250);
    notify(recordingMessage, 'working');
  } catch (err) {
    recordingFailed(err);
  }
};
$('upload').onclick = () => $('file').click();
$('file').onchange = () => {
  const file = $('file').files[0];
  $('file').value = '';
  if (file && !busy) transcribe(file);
};
function sourceCard(source) {
  const box = el('div', '', 'source');
  const link = el('a', (source.provider ? source.provider + ' · ' : '') + source.title + ' ↗');
  link.href = source.url;
  link.target = '_blank';
  link.rel = 'noopener noreferrer';
  box.append(link);
  if (source.quote) box.append(el('blockquote', source.quote));
  return box;
}
function comparison(claim, evidence, label) {
  const panel = el('div');
  const output = el('div');
  output.setAttribute('role', 'status');
  const run = button(label, async () => {
    const fragment = typeof evidence === 'string' ? evidence : evidence.value.trim();
    if (fragment.length < 5) {
      output.replaceChildren(el('p', 'Najpierw wklej fragment tekstu.'));
      return;
    }
    run.disabled = true;
    output.replaceChildren(el('p', 'Lokalny Qwen porównuje teksty…'));
    try {
      const answer = await request('compare', { claim, evidence: fragment });
      const result = el('div', '', 'model');
      const verdict = {
        agrees: 'Zgodne z fragmentem',
        disagrees: 'Sprzeczne z fragmentem',
        unclear: 'Brak rozstrzygnięcia',
      };
      result.append(
        el('strong', 'Sugestia AI · ' + verdict[answer.relation]),
        ...(answer.quote ? [el('blockquote', '„' + answer.quote + '”')] : []),
        el('p', answer.reason),
        el('p', 'Przeczytaj fragment samodzielnie. Model może się pomylić.', 'small'),
      );
      if (typeof evidence === 'string' || fragment === evidence.value.trim())
        output.replaceChildren(result);
    } catch (err) {
      output.replaceChildren(el('p', err.message, 'alert'));
    } finally {
      run.disabled = false;
    }
  });
  if (typeof evidence !== 'string') evidence.oninput = () => output.replaceChildren();
  panel.append(run, output);
  return panel;
}
function research(item, open) {
  const details = el('details');
  details.open = open;
  const query = el('input');
  query.value = item.query;
  query.maxLength = 100;
  query.placeholder = 'Wpisz słowa kluczowe';
  query.setAttribute('aria-label', 'Hasło do wyszukania');
  const form = el('div', '', 'line');
  const results = el('div');
  results.setAttribute('aria-live', 'polite');
  const search = button(
    'Szukaj',
    async () => {
      const term = query.value.trim();
      if (term.length < 2) {
        query.focus();
        return;
      }
      results.replaceChildren(el('p', 'Szukam materiałów…'));
      search.disabled = query.disabled = true;
      try {
        const out = await request('search', { query: term });
        results.replaceChildren();
        if (out.unavailable.length)
          results.append(el('p', 'Niedostępne źródła — ' + out.unavailable.join(', '), 'small'));
        if (!out.results.length)
          results.append(el('p', 'Brak wyników. Spróbuj krótszego hasła lub wklej własne źródło.'));
        else
          results.append(
            el(
              'p',
              'Wyniki wyszukiwania mogą dotyczyć innych tez. Sprawdź treść i datę publikacji.',
              'small',
            ),
          );
        for (const row of out.results) {
          const box = sourceCard(row);
          if (row.quote) {
            box.append(el('small', 'Fragment Wikipedii · CC BY-SA'));
            if (!decided.includes(item.status))
              box.append(comparison(item.text, row.quote, 'Porównaj z tym fragmentem'));
          }
          results.append(box);
        }
      } catch (err) {
        results.replaceChildren(el('p', err.message, 'alert'));
      } finally {
        search.disabled = query.disabled = false;
      }
    },
    'outline',
  );
  query.onkeydown = (e) => {
    if (e.key === 'Enter' && !e.isComposing) search.click();
  };
  query.oninput = () => results.replaceChildren();
  form.append(query, search);
  details.append(
    el('summary', 'Znajdź źródła w sieci'),
    el(
      'p',
      'Kliknięcie „Szukaj” wyśle poniższe hasło do Demagoga i polskiej Wikipedii. Możesz je zmienić.',
      'small',
    ),
    form,
    results,
  );
  return details;
}
function render(item, index, count, background) {
  const card = el('article');
  const row = el('div', '', 'between');
  row.append(el('span', labels[item.status], 'badge ' + item.status));
  if (item.start != null && audioUrl) {
    row.append(
      button('▶ ' + format(item.start), async () => {
        try {
          $('playback').currentTime = item.start;
          await $('playback').play();
        } catch {
          notify('Nie można odtworzyć pliku w tej przeglądarce.');
        }
      }),
    );
  } else if (count > 1) row.append(el('small', index + 1 + ' / ' + count));
  card.append(row, el('h3', item.text), el('p', item.explanation));
  item.sources.forEach((s) => card.append(sourceCard(s)));
  if (item.status !== 'opinion') {
    const byRule = decided.includes(item.status);
    if (background && !byRule) {
      if (background.length <= 3500)
        card.append(comparison(item.text, background, 'Porównaj z wypowiedzią autora'));
      else
        card.append(
          el('p', 'Skróć kontekst do 3500 znaków, aby porównać teksty w Qwenie.', 'small'),
        );
    }
    card.append(research(item, item.status === 'unknown' && count === 1));
    if (!byRule) {
      const own = el('details');
      const custom = el('textarea');
      custom.maxLength = 3500;
      custom.rows = 3;
      custom.placeholder = 'Wklej istotny fragment publikacji (do 3500 znaków)…';
      custom.setAttribute('aria-label', 'Treść źródła');
      own.append(
        el('summary', 'Porównaj z własnym źródłem'),
        custom,
        comparison(item.text, custom, 'Porównaj lokalnie'),
      );
      card.append(own);
    }
  }
  const actions = el('div', '', 'actions');
  if (decided.includes(item.status)) {
    const copy = button('Kopiuj odpowiedź ze źródłem', async () => {
      const reply = item.explanation + ' ' + item.sources.map((s) => s.url).join(' ');
      try {
        await navigator.clipboard.writeText(reply);
        copy.textContent = 'Skopiowano';
      } catch {
        const box = el('textarea');
        box.value = reply;
        actions.replaceChildren(box);
        box.select();
      }
    });
    actions.append(copy);
  }
  if (mode === 'reel')
    actions.append(
      button('Sprawdź komentarz do tego zdania', () => {
        if (busy) return;
        context.value = item.text;
        switchTo('comment');
        input.focus();
      }),
    );
  card.append(actions);
  return card;
}
async function analyze() {
  if (!input.value.trim()) {
    input.focus();
    notify('Dodaj nagranie lub wpisz tekst do sprawdzenia.');
    return;
  }
  if (busy) return;
  lock(true);
  invalidate();
  const background = mode === 'comment' ? context.value.trim() : '';
  try {
    const reply = await request('analyze', {
      text: input.value,
      context: background,
      segments: mode === 'reel' && input.value === original ? segments : [],
    });
    const rows = reply.items.map((v, i) => render(v, i, reply.items.length, background));
    $('cards').replaceChildren(...rows);
    $('empty').hidden = true;
    $('total').hidden = false;
    $('total').textContent = (mode === 'reel' ? 'Rolka' : 'Komentarz') + ' · ' + rows.length;
    if (window.innerWidth <= 805) {
      $('results').focus({ preventScroll: true });
      $('results').scrollIntoView({ block: 'start' });
    }
  } catch (err) {
    notify(err.message);
  } finally {
    lock(false);
  }
}
function example() {
  if (mode === 'reel') {
    dropMedia();
    context.value = examples.reel;
  } else context.value = examples.reel;
  input.value = examples[mode];
  values[mode] = input.value;
  invalidate();
}
function selectComment(text) {
  if (busy) {
    pending = text;
    return;
  }
  switchTo('comment');
  input.value = text.slice(0, 12000);
  update();
  input.focus();
  if (text.length > 12000) notify('Zaznaczenie skrócono do 12 000 znaków. Sprawdź treść.');
  else notify('Sprawdź, czy kontekst pochodzi z właściwej rolki.', 'working');
}
$('reel').onclick = () => switchTo('reel');
$('pick').hidden = !isExtension;
$('pick').onclick = async () => {
  lock(true);
  notify('Kliknij komentarz na stronie. Esc anuluje wybór.', 'working');
  let choice;
  try {
    choice = await pickComment();
    if (!choice) notify('Anulowano wybór. Możesz też wkleić tekst.', 'working');
  } catch (err) {
    notify(err.message);
  } finally {
    lock(false);
  }
  if (choice) selectComment(choice);
};
$('comment').onclick = () => switchTo('comment');
$('clear').onclick = () => {
  if (mode === 'reel') dropMedia();
  input.value = '';
  update();
  input.focus();
};
$('analyze').onclick = analyze;
$('example').onclick = example;
$('demo').onclick = async () => {
  if (mode === 'comment') {
    example();
    analyze();
    return;
  }
  lock(true);
  $('lang').value = 'pl';
  try {
    const sample = await fetch('./sample.webm');
    if (!sample.ok) throw new Error();
    if (await transcribe(await sample.blob())) await analyze();
  } catch {
    lock(false);
    notify('Próbka jest niedostępna. Możesz wstawić przykład tekstowy.');
  }
};
$('status').onclick = () => health(true);
$('help').onclick = $('how').onclick = () => $('guide').showModal();
$('close').onclick = () => $('guide').close();
$('reset').onclick = () => {
  dropMedia();
  values.reel = values.comment = context.value = '';
  switchTo('reel');
  $('guide').close();
  input.focus();
};
input.oninput = update;
context.oninput = invalidate;
listenSelection(selectComment);
health();
