import ast
import json
import unittest
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / 'assets' / 'emojis'
PURE_GOLD = (0xD4, 0xAF, 0x37)


class GoldEmojiAssetTests(unittest.TestCase):
    def test_generator_mapping_and_assets_match(self):
        tree = ast.parse((ROOT / 'tools' / 'make_emojis.py').read_text(encoding='utf-8'))
        generator = next(
            ast.literal_eval(node.value)
            for node in tree.body
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == 'ICONS' for target in node.targets)
        )
        mapping = json.loads((ROOT / 'emojis.json').read_text(encoding='utf-8'))
        pngs = {path.stem for path in ASSETS.glob('*.png')}
        self.assertEqual(set(generator), set(mapping))
        self.assertEqual(set(mapping), pngs)
        for name, tag in mapping.items():
            with self.subTest(emoji=name):
                self.assertRegex(tag, rf'<:tazgold_{name}:\d+>')
        self.assertNotIn('emoji_final', {path.name for path in ROOT.iterdir()})
        self.assertNotIn('bm_icons', {path.name for path in ROOT.iterdir()})
        self.assertNotIn('blue', pngs)
        self.assertNotIn('green', pngs)
        self.assertNotIn('pink', pngs)
        self.assertNotIn('teal', pngs)
        self.assertEqual({f'num{i}' for i in range(10)}, {name for name in pngs if name.startswith('num')})

    def test_gold_digit_glyphs_fill_more_of_each_emoji_for_tighter_spacing(self):
        for digit in range(10):
            image = Image.open(ASSETS / f'num{digit}.png').convert('RGBA')
            self.assertEqual(image.size, (128, 128))
            bounds = image.getchannel('A').getbbox()
            self.assertGreaterEqual(bounds[2] - bounds[0], 90)

    def test_every_visible_icon_pixel_is_the_same_pure_gold(self):
        icons = sorted(ASSETS.glob('*.png'))
        self.assertEqual(len(icons), 48)
        for path in icons:
            with self.subTest(icon=path.name):
                image = Image.open(path).convert('RGBA')
                pixels = image.load()
                colors = {
                    pixels[x, y][:3]
                    for y in range(image.height)
                    for x in range(image.width)
                    if pixels[x, y][3] > 0
                }
                self.assertEqual(colors, {PURE_GOLD})
                self.assertEqual(pixels[0, 0][3], 0)


if __name__ == '__main__':
    unittest.main()
