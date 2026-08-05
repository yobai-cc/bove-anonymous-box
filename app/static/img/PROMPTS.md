# 大屏背景图生图提示词（可选）

大屏 `/wall` 默认使用浅色渐变背景。若想更有质感，可用下方提示词在生图模型（如 Midjourney / Nano Banana / 即梦 / DALL·E 等）生成一张背景图，保存为 **`app/static/img/wall-bg.png`**（16:9，建议 ≥ 1920×1080），刷新 `/wall` 即自动启用（无需改代码）。

## 设计要求（通用）

- 比例 16:9，分辨率 ≥ 1920×1080
- 主色：薄荷绿 `#34d399` ↔ 天蓝 `#38bdf8`，底色极浅 `#f8fafc`
- 主题：「**希望 · 新点子升腾**」——柔和上升的光点 / 气泡 / 流线
- **不要**：文字、logo、人脸、具象物体；风格扁平/轻噪点
- 留白多，适合做半透明背景（上方会叠加内容层）

## Prompt A（英文，推荐直送）

> A wide 16:9 abstract background, soft mint green and sky blue gradient (#34d399, #38bdf8) flowing over a very light #f8fafc base, gentle rising light particles and faint translucent bubbles drifting upward, thin smooth flowing lines, hopeful uplifting serene mood, lots of negative space, no text, no logo, no people, no objects, subtle film grain, minimal clean modern UI backdrop, soft focus.

## Prompt B（英文，更空灵、光晕感）

> Minimalist 16:9 background, light airy gradient from mint to sky blue, glowing bokeh particles floating upward like rising ideas, dreamy soft light, pale near-white center fading to gentle color at edges, vast empty space, no text, no characters, serene and hopeful, suitable as a subtle dashboard wallpaper, 4k.

## Prompt C（中文，可直接用）

> 16:9 宽幅抽象背景，薄荷绿与天蓝柔和渐变（#34d399、#38bdf8），极浅 #f8fafc 底色，柔和上升的光点与半透明气泡如新点子般缓缓升起，细而流畅的线条，充满希望与宁静，大量留白，无文字、无 logo、无人物、无具象物体，轻微噪点的扁平极简现代风格，适合做半透明界面背景。

## 使用

1. 任选一条生成；如出来的图偏暗/偏艳，可加 `--style raw` 或调高 `light, pale, airy` 权重。
2. 命名为 `wall-bg.png` 放入 `app/static/img/`。
3. 浏览器刷新 `/wall`（或等待 5 分钟自动刷新）即可。

> 提示：内容层（轮播卡）为白底毛玻璃，背景越浅越干净，文字越清晰。
