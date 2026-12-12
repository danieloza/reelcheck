const menuId = 'check-selection';
const pending = new Map();

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({
    id: menuId,
    title: 'Sprawdź zaznaczenie w ReelCheck',
    contexts: ['selection'],
    documentUrlPatterns: ['https://*/*', 'http://*/*'],
  });
});

chrome.action.onClicked.addListener((tab) => {
  chrome.sidePanel.open({ windowId: tab.windowId }).catch(console.warn);
});

// Keep a selection in memory only until this window's panel picks it up.
// The panel may be already listening or still loading when open() resolves.
chrome.contextMenus.onClicked.addListener((info, tab) => {
  if (info.menuItemId !== menuId || !tab || !info.selectionText) return;
  const { windowId } = tab;
  const item = { text: info.selectionText.trim() };
  pending.set(windowId, item);
  setTimeout(() => {
    if (pending.get(windowId) === item) pending.delete(windowId);
  }, 15_000);
  chrome.sidePanel
    .open({ windowId })
    .then(() => {
      if (pending.has(windowId)) {
        chrome.runtime.sendMessage({ type: 'selection-ready', windowId }).catch(() => {});
      }
    })
    .catch(console.warn);
});

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (message.type !== 'take-selection') return;
  const item = pending.get(message.windowId);
  pending.delete(message.windowId);
  sendResponse(item?.text || null);
});
