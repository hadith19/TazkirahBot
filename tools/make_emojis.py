"""Create colourful Tazkirah application emojis from Lucide's ISC-licensed SVGs."""
import concurrent.futures
import pathlib
import urllib.request
import cairosvg

OUT = pathlib.Path(__file__).resolve().parent.parent / 'assets' / 'emojis'
# One distinctive colour per semantic group. All drawings are Lucide line icons.
ICONS = {
 'bell':('bell','#f59e0b'), 'blue':('circle','#3b82f6'), 'book':('library-big','#8b5cf6'),
 'chart':('chart-no-axes-combined','#06b6d4'), 'check':('check','#10b981'), 'clock':('clock-3','#f97316'),
 'crescent':('moon-star','#8b5cf6'), 'cross':('x','#ef4444'), 'crown':('crown','#eab308'),
 'eye':('eye','#06b6d4'), 'gear':('settings','#64748b'), 'gold':('circle','#eab308'),
 'green':('circle','#10b981'), 'heart':('heart','#f43f5e'), 'info':('info','#3b82f6'),
 'lamp':('lamp-desk','#f59e0b'), 'lock':('lock-keyhole','#8b5cf6'), 'mic':('mic','#ec4899'),
 'mosque':('landmark','#06b6d4'), 'pen':('pen-line','#3b82f6'), 'pink':('circle','#ec4899'),
 'play':('circle-play','#f43f5e'), 'prayer':('hand-heart','#10b981'), 'quran':('book-open','#10b981'),
 'share':('share-2','#06b6d4'), 'shield':('shield-check','#3b82f6'), 'sparkle':('sparkles','#eab308'),
 'star':('star','#f59e0b'), 'teal':('circle','#14b8a6'), 'warn':('triangle-alert','#f97316'),
 'bmsave':('bookmark-plus','#10b981'), 'bmfill':('bookmark-check','#f59e0b'),
 'bmsearch':('search','#3b82f6'), 'bmtrash':('trash-2','#ef4444'), 'bmrename':('pencil','#8b5cf6'),
 'previous':('chevron-left','#64748b'), 'next':('chevron-right','#64748b'),
 'copy':('copy','#3b82f6'), 'language':('languages','#8b5cf6'), 'shuffle':('shuffle','#ec4899'),
 'quiz':('circle-help','#f59e0b'), 'video':('clapperboard','#f43f5e'), 'search':('search','#06b6d4'),
}

def build(item):
 key,(icon,color)=item
 url=f'https://raw.githubusercontent.com/lucide-icons/lucide/0.468.0/icons/{icon}.svg'
 req=urllib.request.Request(url, headers={'User-Agent':'TazkirahBot-icon-builder'})
 with urllib.request.urlopen(req,timeout=20) as response: svg=response.read().decode()
 # Keep only Lucide's inner SVG shapes. Each glyph is white on a colourful tile.
 inner=svg.split('>',1)[1].rsplit('</svg>',1)[0]
 badge=f'''<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128" viewBox="0 0 128 128"><defs><linearGradient id="g" x1="0" x2="1" y1="0" y2="1"><stop stop-color="{color}"/><stop offset="1" stop-color="#25295b"/></linearGradient></defs><rect x="4" y="4" width="120" height="120" rx="35" fill="url(#g)"/><rect x="7" y="7" width="114" height="114" rx="32" fill="none" stroke="#ffffff" stroke-opacity=".22" stroke-width="3"/><g transform="translate(24 24) scale(3.3333)" fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{inner}</g></svg>'''
 OUT.mkdir(parents=True,exist_ok=True)
 cairosvg.svg2png(bytestring=badge.encode(),write_to=str(OUT / f'{key}.png'))
 return key

if __name__ == '__main__':
 with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
  for key in ex.map(build, ICONS.items()): print('Created',key)
