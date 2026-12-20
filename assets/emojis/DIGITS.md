# Tighter gold numeral emoji assets

`num0.png` through `num9.png` use wider glyphs to reduce the visible gutters between adjacent gold digit emojis. The image canvas remains 128×128 with transparent padding and the same pure-gold color.

Discord renders each custom emoji in its own inline box, so changing these repository assets does **not** change the already-hosted emoji images by itself. To see the tighter spacing in the bot, replace/update the existing `tazgold_num0`–`tazgold_num9` application emojis with these PNGs. If Discord assigns new IDs, update the corresponding entries in the root `emojis.json` as well. The runtime already concatenates the emoji tokens with no literal spaces.
