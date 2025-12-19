/**
 * PWA Icon Generator Script
 *
 * This script generates placeholder PWA icons.
 * For production, replace with your actual logo.
 *
 * Usage: node scripts/generate-icons.js
 *
 * Requires: npm install canvas (optional, for actual generation)
 *
 * Alternative: Use an online tool like:
 * - https://realfavicongenerator.net/
 * - https://www.pwabuilder.com/imageGenerator
 */

const fs = require('fs');
const path = require('path');

const ICONS_DIR = path.join(__dirname, '../public/icons');
const SIZES = [72, 96, 128, 144, 152, 192, 384, 512];

// Create icons directory if it doesn't exist
if (!fs.existsSync(ICONS_DIR)) {
  fs.mkdirSync(ICONS_DIR, { recursive: true });
}

// Try to use canvas if available
try {
  const { createCanvas } = require('canvas');

  SIZES.forEach(size => {
    const canvas = createCanvas(size, size);
    const ctx = canvas.getContext('2d');

    // Background gradient
    const gradient = ctx.createLinearGradient(0, 0, size, size);
    gradient.addColorStop(0, '#1a1a2e');
    gradient.addColorStop(1, '#0a0a0f');
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, size, size);

    // Gold circle
    ctx.beginPath();
    ctx.arc(size / 2, size / 2, size * 0.35, 0, Math.PI * 2);
    const goldGradient = ctx.createLinearGradient(0, 0, size, size);
    goldGradient.addColorStop(0, '#d4a017');
    goldGradient.addColorStop(1, '#b8860b');
    ctx.fillStyle = goldGradient;
    ctx.fill();

    // Infinity symbol
    ctx.strokeStyle = '#0a0a0f';
    ctx.lineWidth = size * 0.04;
    ctx.lineCap = 'round';
    ctx.beginPath();
    const cx = size / 2;
    const cy = size / 2;
    const r = size * 0.15;
    // Draw infinity symbol using bezier curves
    ctx.moveTo(cx, cy);
    ctx.bezierCurveTo(cx - r, cy - r, cx - r * 2, cy, cx - r, cy);
    ctx.bezierCurveTo(cx, cy, cx, cy, cx, cy);
    ctx.bezierCurveTo(cx + r, cy + r, cx + r * 2, cy, cx + r, cy);
    ctx.bezierCurveTo(cx, cy, cx, cy, cx, cy);
    ctx.stroke();

    // Save
    const buffer = canvas.toBuffer('image/png');
    fs.writeFileSync(path.join(ICONS_DIR, `icon-${size}x${size}.png`), buffer);
    console.log(`Generated icon-${size}x${size}.png`);
  });

  console.log('\\nAll icons generated successfully!');

} catch (e) {
  console.log('Canvas module not found. Creating placeholder SVGs instead.');
  console.log('For PNG icons, install canvas: npm install canvas');
  console.log('Or use an online generator: https://realfavicongenerator.net/\\n');

  // Create SVG placeholder
  const svgContent = (size) => `<svg xmlns="http://www.w3.org/2000/svg" width="${size}" height="${size}" viewBox="0 0 ${size} ${size}">
  <defs>
    <linearGradient id="bg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" style="stop-color:#1a1a2e"/>
      <stop offset="100%" style="stop-color:#0a0a0f"/>
    </linearGradient>
    <linearGradient id="gold" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" style="stop-color:#d4a017"/>
      <stop offset="100%" style="stop-color:#b8860b"/>
    </linearGradient>
  </defs>
  <rect width="${size}" height="${size}" fill="url(#bg)"/>
  <circle cx="${size/2}" cy="${size/2}" r="${size*0.35}" fill="url(#gold)"/>
  <text x="${size/2}" y="${size/2 + size*0.08}" text-anchor="middle" font-family="Arial Black, sans-serif" font-size="${size*0.25}" font-weight="bold" fill="#0a0a0f">IB</text>
</svg>`;

  SIZES.forEach(size => {
    fs.writeFileSync(
      path.join(ICONS_DIR, `icon-${size}x${size}.svg`),
      svgContent(size)
    );
    console.log(`Generated icon-${size}x${size}.svg`);
  });

  console.log('\\nSVG icons created. Convert to PNG using an online tool or install canvas.');
}
