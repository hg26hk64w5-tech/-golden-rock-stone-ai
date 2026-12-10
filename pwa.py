"""Phone app: Golden Rock Stone AI as an installable web app (PWA).

The manifest, service worker and icons are public static files -- a phone fetches the manifest
without the session cookie, and it must be installable from the sign-in page. They hold no
project data. Every page and API still needs login (see auth.PUBLIC_PATHS).

The service worker caches nothing: pages and APIs carry the signed-in user's drawings and
must not be stored on the device. It only shows an offline notice when the network is down.
"""
import os

from fastapi import APIRouter
from fastapi.responses import FileResponse, JSONResponse, Response

router = APIRouter(include_in_schema=False)
_ICONS = os.path.join(os.path.dirname(__file__), 'static', 'icons')
ICON_FILES = ('icon-192.png', 'icon-512.png', 'icon-maskable-512.png', 'apple-touch-icon.png')
PUBLIC_PATHS = {'/manifest.webmanifest', '/sw.js', *(f'/icons/{name}' for name in ICON_FILES)}

THEME = '#17251c'

# Tags for every page's <head>: manifest, iOS home-screen icon/title, theme colour, SW registration.
HEAD = ('<link rel="manifest" href="/manifest.webmanifest">'
        '<link rel="apple-touch-icon" href="/icons/apple-touch-icon.png">'
        '<link rel="icon" type="image/png" sizes="192x192" href="/icons/icon-192.png">'
        f'<meta name="theme-color" content="{THEME}">'
        '<meta name="mobile-web-app-capable" content="yes">'
        '<meta name="apple-mobile-web-app-capable" content="yes">'
        '<meta name="apple-mobile-web-app-title" content="Golden Rock">'
        '<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">'
        '<script>if("serviceWorker" in navigator){addEventListener("load",function(){'
        'navigator.serviceWorker.register("/sw.js",{scope:"/"})})}</script>')

MANIFEST = {
    'id': '/',
    'name': 'Golden Rock Stone AI',
    'short_name': 'Golden Rock',
    'description': 'Stone cladding shop drawings: PDF analysis, panelization, GRES sheets.',
    'start_url': '/',
    'scope': '/',
    'display': 'standalone',
    'orientation': 'any',
    'background_color': '#ffffff',
    'theme_color': THEME,
    'icons': [
        {'src': '/icons/icon-192.png', 'sizes': '192x192', 'type': 'image/png', 'purpose': 'any'},
        {'src': '/icons/icon-512.png', 'sizes': '512x512', 'type': 'image/png', 'purpose': 'any'},
        {'src': '/icons/icon-maskable-512.png', 'sizes': '512x512', 'type': 'image/png', 'purpose': 'maskable'},
    ],
}

SERVICE_WORKER = """// Golden Rock Stone AI -- network only, nothing is cached on the device.
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()));
self.addEventListener('fetch', (event) => {
  if (event.request.mode !== 'navigate') return;
  event.respondWith(fetch(event.request).catch(() => new Response(
    '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">' +
    '<title>Offline - Golden Rock</title><body style="font-family:system-ui;padding:32px;text-align:center">' +
    '<h1 style="color:#71501c">Golden Rock Stone AI</h1><p>No connection. Reconnect and try again.</p>' +
    '<p dir="rtl">لا يوجد اتصال بالإنترنت. أعد الاتصال وحاول مرة أخرى.</p>' +
    '<button onclick="location.reload()" style="padding:12px 20px">Retry / إعادة المحاولة</button>',
    {headers: {'Content-Type': 'text/html; charset=utf-8'}})));
});
"""


def add_head(page: str) -> str:
    """Insert the PWA tags just before </head>."""
    return page.replace('</head>', HEAD + '</head>', 1)


@router.get('/manifest.webmanifest')
def manifest():
    return JSONResponse(MANIFEST, media_type='application/manifest+json')


@router.get('/sw.js')
def service_worker():
    return Response(SERVICE_WORKER, media_type='text/javascript',
                    headers={'Service-Worker-Allowed': '/', 'Cache-Control': 'no-cache'})


def _icon_route(name: str):
    def icon():
        return FileResponse(os.path.join(_ICONS, name), media_type='image/png',
                            headers={'Cache-Control': 'public, max-age=86400'})
    return icon


for _name in ICON_FILES:
    router.add_api_route(f'/icons/{_name}', _icon_route(_name), methods=['GET'])
