"""Create a consistent gold emoji set from Lucide and Google's Material mosque icon."""
import concurrent.futures
import pathlib
import urllib.request
import cairosvg
from PIL import Image, ImageDraw, ImageFont

OUT = pathlib.Path(__file__).resolve().parent.parent / 'assets' / 'emojis'
GOLD = '#D4AF37'
# Every symbol uses the same flat gold. Lucide line icons; real Material mosque.
ICONS = {
 'bell': 'bell', 'book': 'library-big', 'chart': 'chart-no-axes-combined',
 'check': 'check', 'clock': 'clock-3', 'crescent': 'moon-star',
 'cross': 'x', 'crown': 'crown', 'eye': 'eye', 'gear': 'settings',
 'heart': 'heart', 'info': 'info', 'lamp': 'lamp-desk',
 'lock': 'lock-keyhole', 'mic': 'mic', 'mosque': 'mosque', 'pen': 'pen-line',
 'play': 'circle-play', 'prayer': 'hand-heart', 'quran': 'book-open',
 'share': 'share-2', 'shield': 'shield-check', 'sparkle': 'sparkles',
 'star': 'star', 'warn': 'triangle-alert', 'bmsave': 'bookmark-plus',
 'bmfill': 'bookmark-check', 'bmsearch': 'search', 'bmtrash': 'trash-2',
 'bmrename': 'pencil', 'previous': 'chevron-left', 'next': 'chevron-right',
 'copy': 'copy', 'language': 'languages', 'shuffle': 'shuffle',
 'quiz': 'circle-help', 'video': 'clapperboard', 'search': 'search',
 'num0': '0', 'num1': '1', 'num2': '2', 'num3': '3', 'num4': '4',
 'num5': '5', 'num6': '6', 'num7': '7', 'num8': '8', 'num9': '9',
}

def build_number(key, digit):
 OUT.mkdir(parents=True, exist_ok=True)
 size = 512
 image = Image.new('RGBA', (size, size), (0, 0, 0, 0))
 draw = ImageDraw.Draw(image)
 font = ImageFont.truetype('DejaVuSans-Bold.ttf', 500)
 bounds = draw.textbbox((0, 0), digit, font=font)
 width, height = bounds[2] - bounds[0], bounds[3] - bounds[1]
 position = ((size - width) / 2 - bounds[0], (size - height) / 2 - bounds[1])
 draw.text(position, digit, font=font, fill=GOLD)
 image = image.resize((128, 128), Image.Resampling.LANCZOS).convert('RGBA')
 # Discord renders every custom emoji in its own fixed inline box. Expand the
 # numeral inside that box to reduce the transparent side gutters between digits.
 bbox = image.getchannel('A').getbbox()
 glyph = image.crop(bbox)
 expanded_width = min(110, round(glyph.width * 1.32))
 glyph = glyph.resize((expanded_width, glyph.height), Image.Resampling.LANCZOS)
 compact = Image.new('RGBA', (128, 128), (0, 0, 0, 0))
 compact.alpha_composite(glyph, ((128 - expanded_width) // 2, (128 - glyph.height) // 2))
 image = compact
 rgb = tuple(int(GOLD[index:index + 2].lstrip('#'), 16) for index in (1, 3, 5))
 pixels = image.load()
 for y in range(128):
  for x in range(128):
   alpha = pixels[x, y][3]
   pixels[x, y] = (*rgb, alpha) if alpha else (0, 0, 0, 0)
 path = OUT / f'{key}.png'
 image.save(path)
 return key

def build(item):
 key, icon = item
 if key.startswith('num') and icon.isdigit():
  return build_number(key, icon)
 if key == 'mosque':
  url = 'https://raw.githubusercontent.com/google/material-design-icons/10ecc14790612ca8fd164e3f4ffe9c16fc50d5b7/src/maps/mosque/materialiconsoutlined/24px.svg'
 else:
  url = f'https://raw.githubusercontent.com/lucide-icons/lucide/0.468.0/icons/{icon}.svg'
 req = urllib.request.Request(url, headers={'User-Agent': 'TazkirahBot-icon-builder'})
 with urllib.request.urlopen(req, timeout=20) as response:
  svg = response.read().decode()
 inner = svg.split('>', 1)[1].rsplit('</svg>', 1)[0]
 # Transparent backgrounds keep every icon pure gold on either Discord theme.
 if key == 'mosque':
  drawing = f'<g fill="{GOLD}" stroke="none">{inner}</g>'
 else:
  drawing = f'<g fill="none" stroke="{GOLD}" stroke-width="2.35" stroke-linecap="round" stroke-linejoin="round">{inner}</g>'
 badge = f'''<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128" viewBox="0 0 128 128"><g transform="translate(15 15) scale(4.0833)">{drawing}</g></svg>'''
 OUT.mkdir(parents=True, exist_ok=True)
 path = OUT / f'{key}.png'
 cairosvg.svg2png(bytestring=badge.encode(), write_to=str(path))
 # Cairo may nudge RGB values while antialiasing translucent edge pixels.
 # Keep the anti-alias alpha but make every visible pixel the exact same gold.
 rgb = tuple(int(GOLD[index:index + 2].lstrip('#'), 16) for index in (1, 3, 5))
 image = Image.open(path).convert('RGBA')
 pixels = image.load()
 for y in range(image.height):
  for x in range(image.width):
   alpha = pixels[x, y][3]
   pixels[x, y] = (*rgb, alpha) if alpha else (0, 0, 0, 0)
 image.save(path)
 return key

if __name__ == '__main__':
 with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
  for key in ex.map(build, ICONS.items()): print('Created',key)
