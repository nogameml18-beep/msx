// Only handle opening the panel. No storage of pages, session data or API replies.
self.addEventListener('fetch', event => {
  const request = event.request;
  if (request.method !== 'GET' || request.mode !== 'navigate') return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin || url.pathname !== '/admin') return;

  event.respondWith(fetch(request).catch(() => new Response(
    `<!doctype html><html lang="pt-BR"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>WhoVision Web</title>
    <style>body{margin:0;background:#0b0d15;color:white;font:1rem system-ui;min-height:100vh;display:grid;place-items:center;text-align:center}
    main{padding:24px}a{display:inline-block;background:#7040c5;color:white;padding:14px 20px;border-radius:12px;text-decoration:none}</style>
    <main><h1>WhoVision Web</h1><p>Verifique sua conexão para abrir o painel.</p>
    <a href="/admin">Tentar novamente</a></main></html>`,
    {status: 503, headers: {
      'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store',
      'Content-Security-Policy': "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'"
    }}
  )));
});
