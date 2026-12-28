import { copyFileSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { build } from 'esbuild';

const out = 'static/ui';
mkdirSync(out, { recursive: true });
const packages = ['@fontsource/be-vietnam-pro', '@fontsource-variable/lora', 'lucide-static', 'swiper'];
for (const pkg of packages) {
    copyFileSync(`node_modules/${pkg}/LICENSE`, `${out}/${pkg.split('/').pop()}-LICENSE.txt`);
}

// Keep both Vietnamese accents and basic Latin glyphs available offline.
const fonts = [];
for (const [family, name, weights, styles] of [
    [packages[0], 'be-vietnam-pro', [400, 500, 600, 700], ['normal']],
    [packages[1], 'lora', ['wght'], ['normal', 'italic']],
]) {
    for (const weight of weights) {
        for (const style of styles) {
            for (const subset of ['latin', 'vietnamese']) {
                const file = `${name}-${subset}-${weight}-${style}.woff2`;
                copyFileSync(`node_modules/${family}/files/${file}`, `${out}/${file}`);
                const range = subset === 'latin' ? '' : 'unicode-range:U+0102-0103,U+0110-0111,U+0128-0129,U+0168-0169,U+01A0-01A1,U+01AF-01B0,U+0300-0301,U+0303-0304,U+0308-0309,U+0323,U+0329,U+1EA0-1EF9,U+20AB;';
                // Admin loads fonts.css directly. Tailwind also includes these rules in /static/site.css.
                fonts.push(`@font-face{font-family:${name};font-weight:${weight === 'wght' ? '400 700' : weight};font-style:${style};font-display:swap;src:url(/static/ui/${file}) format("woff2");${range}}`);
            }
        }
    }
}
writeFileSync(`${out}/fonts.css`, fonts.join('\n') + '\n');

const names = `leaf sprout sun send truck package-check phone mail map-pin arrow-right arrow-left arrow-up arrow-down zoom-in
    chevron-down chevron-right chevron-left search user-round heart shopping-bag menu x plus minus trash-2
    sliders-horizontal circle-check circle-x check check-check house clock-3 headphones rss arrow-up-right
    book-open newspaper calendar-days package shopping-cart shield-check flower-2 log-out bookmark
    qr-code credit-card wallet rotate-ccw layout-grid corner-down-left sparkles trees
    zap share-2 link external-link message-circle badge-check tag bell sun moon sun-moon
    lock-keyhole eye eye-off circle-alert pencil-line`.split(/\s+/);
const symbols = names.map(name => {
    const svg = readFileSync(`node_modules/lucide-static/icons/${name}.svg`, 'utf8');
    return `<symbol id="${name}" viewBox="0 0 24 24">${svg.match(/<svg[^>]*>([\s\S]*?)<\/svg>/)[1]}</symbol>`;
});
writeFileSync(`${out}/icons.svg`, `<svg xmlns="http://www.w3.org/2000/svg">\n${symbols.join('\n')}\n</svg>\n`);

await build({
    entryPoints: ['frontend/app.js'], bundle: true, minify: true,
    outfile: 'static/site.js', target: 'es2020', legalComments: 'inline',
});
