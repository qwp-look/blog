import sharp from 'sharp';
import { mkdir } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';

const outDir = fileURLToPath(new URL('../src/assets/photos/', import.meta.url));
await mkdir(outDir, { recursive: true });

const palettes = [
  ['#4f8cff', '#8b5cf6', '01'],
  ['#ef4444', '#f59e0b', '02'],
  ['#10b981', '#0ea5e9', '03'],
  ['#6366f1', '#ec4899', '04'],
];

for (const [c1, c2, label] of palettes) {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="900">
    <defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="${c1}"/><stop offset="1" stop-color="${c2}"/>
    </linearGradient></defs>
    <rect width="1200" height="900" fill="url(#g)"/>
    <circle cx="300" cy="300" r="190" fill="#ffffff" fill-opacity="0.10"/>
    <circle cx="760" cy="230" r="120" fill="#ffffff" fill-opacity="0.09"/>
    <circle cx="960" cy="520" r="220" fill="#ffffff" fill-opacity="0.08"/>
    <circle cx="180" cy="640" r="110" fill="#ffffff" fill-opacity="0.07"/>
    <text x="70" y="820" font-family="Segoe UI, Arial, sans-serif" font-size="110" font-weight="700" fill="#ffffff" fill-opacity="0.9">PHOTO ${label}</text>
  </svg>`;
  await sharp(Buffer.from(svg)).jpeg({ quality: 84 }).toFile(`${outDir}demo-${label}.jpg`);
  console.log(`saved demo-${label}.jpg`);
}
