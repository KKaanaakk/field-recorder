# Design: Field Recorder

The locked system. Every Hallmark run reads this first and pages share it. Change it on purpose; the file is the rule.

## System
- Genre: atmospheric
- Shape of the first page: app screen
- Theme: Spore
- Axes: dark/roman-serif/warm · posture: committed
- Colourway: head-torch

## Tokens
`tokens.css` is the source of truth. The roles:
```css
:root {
  --color-paper: oklch(12% 0.008 60);  --color-paper-2: oklch(17% 0.012 58);  --color-paper-3: oklch(22% 0.016 52);
  --color-ink: oklch(93% 0.03 85);  --color-ink-2: oklch(84% 0.024 78);  --color-muted: oklch(68% 0.02 70);  --color-rule: oklch(30% 0.014 60);
  --color-accent: oklch(74% 0.13 80);  --color-accent-ink: oklch(16% 0.02 70);  --color-focus: oklch(82% 0.1 80);
  --font-display: "Young Serif", Georgia, serif;  --font-body: "Instrument Sans", ui-sans-serif, system-ui, sans-serif;
  --radius-card: 14px;  --radius-pill: 999px;  --rule-hair: 1px;  --shadow-card: 0 16px 40px oklch(8% 0.01 60 / 0.4);
}
```
The spacing scale, the type scale, the easings and the durations are the scaffold's and live in `tokens.css`.

## Controls
- Primary: ochre fill · pill · 40px with a 44px hit target
- Secondary: parchment outline · same radius and height

## Motion
- Character: still; state only; under reduced motion everything ends at once.

## Exports
`tokens.css` in this project. Tailwind, DTCG or shadcn blocks are added here on request, per `export-formats.md`.
