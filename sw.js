const CACHE_NAME = 'broute-shell-2-0-beta-2-pages-render-fix-1';
const SCOPE_URL = self.registration.scope;
const HOME_URL = new URL('./', SCOPE_URL).href;
const CONFIG_PATH = new URL('./broute-config.js', SCOPE_URL).pathname;
const API_PATH = new URL('./api/', SCOPE_URL).pathname;
const SHELL = ['./', './manifest.json', './icon.svg', './broute-config.js']
  .map(path => new URL(path, SCOPE_URL).href);

self.addEventListener('install', event => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then(cache => cache.addAll(SHELL))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys()
      .then(keys => Promise.all(keys.filter(key => key !== CACHE_NAME).map(key => caches.delete(key))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', event => {
  const request = event.request;
  const url = new URL(request.url);
  if (request.method !== 'GET' || url.origin !== self.location.origin || url.pathname.startsWith(API_PATH)) return;

  // The public API origin can be changed in broute-config.js after Render deploys.
  if (url.pathname === CONFIG_PATH) {
    event.respondWith(
      fetch(request)
        .then(response => {
          if (response.ok) caches.open(CACHE_NAME).then(cache => cache.put(request, response.clone()));
          return response;
        })
        .catch(() => caches.match(request))
    );
    return;
  }

  if (request.mode === 'navigate') {
    event.respondWith(
      fetch(request)
        .then(response => {
          if (response.ok) caches.open(CACHE_NAME).then(cache => cache.put(HOME_URL, response.clone()));
          return response;
        })
        .catch(() => caches.match(HOME_URL))
    );
    return;
  }

  event.respondWith(
    caches.match(request).then(cached => cached || fetch(request).then(response => {
      if (response.ok) caches.open(CACHE_NAME).then(cache => cache.put(request, response.clone()));
      return response;
    }))
  );
});
