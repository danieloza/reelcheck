export const isExtension = location.protocol === 'chrome-extension:';

export function listenSelection(fn) {
  if (!isExtension) return;
  chrome.windows.getCurrent().then(({ id: windowId }) => {
    const take = async () => {
      const text = await chrome.runtime.sendMessage({ type: 'take-selection', windowId });
      if (text) fn(text);
    };
    chrome.runtime.onMessage.addListener((message) => {
      if (message.type === 'selection-ready' && message.windowId === windowId) take();
    });
    take();
  });
}

// Injected only by the user's pick action. In Chrome's isolated world, inspect
// the element under the pointer and read its rendered text only on a real click.
function pickInPage() {
  return new Promise((resolve) => {
    globalThis.reelCheckCancelPick?.();
    const cover = document.createElement('div');
    const mark = document.createElement('div');
    cover.setAttribute('aria-hidden', 'true');
    cover.style.cssText = 'all:initial;position:fixed;inset:0;z-index:2147483647;cursor:crosshair;';
    mark.style.cssText =
      'all:initial;position:fixed;display:none;pointer-events:none;outline:3px solid #148263;background:#d4fc7c42;border-radius:4px;';
    cover.append(mark);
    document.documentElement.append(cover);
    const listeners = new AbortController();
    const options = { capture: true, signal: listeners.signal };
    const cancel = () => finish(null);
    const timeout = setTimeout(cancel, 20_000);
    globalThis.reelCheckCancelPick = cancel;

    function finish(value) {
      listeners.abort();
      clearTimeout(timeout);
      cover.remove();
      delete globalThis.reelCheckCancelPick;
      resolve(value);
    }

    function candidate(event) {
      const target = document
        .elementsFromPoint(event.clientX, event.clientY)
        .find((node) => !cover.contains(node));
      const blocked =
        'form,input,textarea,select,button,[contenteditable],[role="textbox"],[role="button"]';
      if (!target || target.closest(blocked + ',a')) return null;
      const node =
        target.closest('span,p,blockquote,figcaption,[role="paragraph"],[dir="auto"]') ||
        (target.matches('div,li') && !target.childElementCount ? target : null);
      if (!node || node.matches('body,html') || node.querySelector(blocked)) return null;
      return node;
    }

    window.addEventListener(
      'pointermove',
      (event) => {
        const rect = candidate(event)?.getBoundingClientRect();
        if (!rect) {
          mark.style.display = 'none';
          return;
        }
        Object.assign(mark.style, {
          display: 'block',
          top: rect.top + 'px',
          left: rect.left + 'px',
          width: rect.width + 'px',
          height: rect.height + 'px',
        });
      },
      options,
    );
    window.addEventListener(
      'click',
      (event) => {
        if (!event.isTrusted) return;
        event.preventDefault();
        event.stopImmediatePropagation();
        finish(candidate(event)?.innerText?.trim() || null);
      },
      options,
    );
    window.addEventListener(
      'keydown',
      (event) => {
        if (event.key === 'Escape') {
          event.preventDefault();
          event.stopImmediatePropagation();
          cancel();
        }
      },
      options,
    );
    window.addEventListener('pagehide', cancel, options);
    document.addEventListener('visibilitychange', cancel, options);
    document.addEventListener(
      'scroll',
      () => {
        mark.style.display = 'none';
      },
      options,
    );
  });
}

export async function pickComment() {
  if (!isExtension) throw new Error('Wskazywanie komentarzy działa w rozszerzeniu ReelCheck.');
  const [tab] = await chrome.tabs.query({ currentWindow: true, active: true });
  const hint =
    'Kliknij ikonę ReelCheck na pasku przeglądarki na karcie z komentarzem i spróbuj ponownie.';
  if (!/^https?:\/\//.test(tab?.url)) throw new Error(hint);
  const target = { tabId: tab.id };
  const cancel = () =>
    chrome.scripting
      .executeScript({
        target,
        func: () => globalThis.reelCheckCancelPick?.(),
      })
      .catch(() => {});
  const escape = (event) => {
    if (event.key === 'Escape') cancel();
  };
  window.addEventListener('keydown', escape);
  window.addEventListener('pagehide', cancel);
  try {
    const [frame] = await chrome.scripting.executeScript({ target, func: pickInPage });
    return frame?.result || null;
  } catch {
    throw new Error(hint);
  } finally {
    window.removeEventListener('keydown', escape);
    window.removeEventListener('pagehide', cancel);
  }
}

async function openTab(tabId) {
  try {
    const id = await chrome.tabCapture.getMediaStreamId({ targetTabId: tabId });
    return await navigator.mediaDevices.getUserMedia({
      audio: { mandatory: { chromeMediaSource: 'tab', chromeMediaSourceId: id } },
      video: false,
    });
  } catch {
    throw new Error(
      'Otwórz rolkę, kliknij ikonę ReelCheck na pasku przeglądarki i ponów nagranie. Zamknij inne nagrania tej karty.',
    );
  }
}

async function shareTab() {
  if (!navigator.mediaDevices?.getDisplayMedia) {
    throw new Error(
      'Przechwytywanie karty wymaga Chrome lub Edge na komputerze. Możesz też wybrać plik.',
    );
  }
  try {
    // getDisplayMedia requires video. Only the audio tracks reach MediaRecorder.
    return await navigator.mediaDevices.getDisplayMedia({
      video: { displaySurface: 'browser' },
      audio: true,
      monitorTypeSurfaces: 'exclude',
      surfaceSwitching: 'exclude',
      selfBrowserSurface: 'exclude',
      systemAudio: 'exclude',
    });
  } catch {
    throw new Error('Nie udostępniono karty. Wybierz kartę z rolką i włącz udostępnianie dźwięku.');
  }
}

export async function startCapture(onStop, onError, onLevel) {
  let stream, recorder, playback, timer;
  let stopped = false;
  const disposers = [];
  const chunks = [];

  function watch(event, callback) {
    event.addListener(callback);
    disposers.push(() => event.removeListener(callback));
  }

  function close() {
    clearTimeout(timer);
    window.removeEventListener('pagehide', stop);
    for (const dispose of disposers.splice(0)) dispose();
    stream?.getTracks().forEach((track) => track.stop());
    if (playback && playback.state !== 'closed') playback.close();
  }

  function stop() {
    if (stopped) return;
    stopped = true;
    if (recorder?.state === 'recording') recorder.stop();
    close();
  }

  try {
    if (isExtension) {
      const [tab] = await chrome.tabs.query({ currentWindow: true, active: true });
      if (!tab) throw new Error('Otwórz kartę z rolką i spróbuj ponownie.');
      watch(chrome.tabs.onActivated, ({ windowId, tabId }) => {
        if (windowId === tab.windowId && tabId !== tab.id) stop();
      });
      watch(chrome.tabs.onRemoved, (id) => {
        if (id === tab.id) stop();
      });
      watch(chrome.tabs.onDetached, (id) => {
        if (id === tab.id) stop();
      });
      watch(chrome.tabs.onUpdated, (id, changes) => {
        if (id === tab.id && (changes.status === 'loading' || changes.url)) stop();
      });
      stream = await openTab(tab.id);
      if (stopped) throw new Error('Karta zmieniła się podczas uruchamiania nagrania.');
      // tabCapture redirects sound away from the speakers. Restore normal playback.
      playback = new AudioContext();
      await playback.resume();
    } else {
      stream = await shareTab();
      if (stream.getVideoTracks()[0]?.getSettings().displaySurface !== 'browser') {
        throw new Error('Wybierz kartę przeglądarki z rolką zamiast całego okna lub ekranu.');
      }
    }

    const tracks = stream.getTracks();
    if (stopped || tracks.some((track) => track.readyState === 'ended')) {
      throw new Error('Zakończono udostępnianie karty.');
    }
    const audio = stream.getAudioTracks();
    if (!audio.length) throw new Error('Udostępnij kartę ponownie z włączonym dźwiękiem.');
    // Measure the actual tab signal. Only tabCapture requires local audio playback.
    playback ??= new AudioContext();
    const source = playback.createMediaStreamSource(stream);
    if (isExtension) source.connect(playback.destination);
    if (onLevel) {
      const meter = playback.createAnalyser();
      meter.fftSize = 2048;
      source.connect(meter);
      const samples = new Float32Array(meter.fftSize);
      const id = setInterval(() => {
        meter.getFloatTimeDomainData(samples);
        const rms = Math.sqrt(samples.reduce((sum, val) => sum + val * val, 0) / samples.length);
        onLevel(rms);
      }, 80);
      disposers.push(() => clearInterval(id));
    }
    for (const track of tracks) track.addEventListener('ended', stop, { once: true });
    window.addEventListener('pagehide', stop, { once: true });
    const mimeType = 'audio/webm;codecs=opus';
    recorder = new MediaRecorder(new MediaStream(audio), { mimeType, audioBitsPerSecond: 96_000 });
    recorder.ondataavailable = ({ data }) => {
      if (data.size) chunks.push(data);
    };
    recorder.onerror = () => {
      recorder.onstop = null;
      stop();
      onError(new Error('Nie udało się nagrać dźwięku z tej karty.'));
    };
    recorder.onstop = () => {
      stop();
      if (chunks.length) onStop(new Blob(chunks, { type: mimeType }));
      else onError(new Error('Brak nagrania. Włącz dźwięk rolki i spróbuj ponownie.'));
    };
    recorder.start(1000);
    timer = setTimeout(stop, 179_500); // leave room for the encoder's last packet
    return stop;
  } catch (error) {
    close();
    throw error;
  }
}
