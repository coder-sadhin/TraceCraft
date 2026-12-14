// Shared terminal styling for the npm scripts (no dependencies beyond Node itself).
import { existsSync, readFileSync } from 'node:fs';
import { isAbsolute, join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';
import { styleText } from 'node:util';

export const ROOT = new URL('../', import.meta.url);
export const color = Boolean(process.stdout.isTTY || process.env.FORCE_COLOR) && !process.env.NO_COLOR;
export const s = (fmt, text) => (color ? styleText(fmt, text, { validateStream: false }) : text);
export const plain = (t) => t.replace(/\x1b\[[0-9;]*m/g, '');

const truecolor =
    color &&
    ((process.stdout.getColorDepth?.() ?? 1) >= 24 ||
        /truecolor|24bit/i.test(process.env.COLORTERM ?? '') ||
        Boolean(process.env.WT_SESSION) ||
        process.env.FORCE_COLOR === '3');

/** Colors text with a left-to-right gradient (purple → cyan); falls back to bold magenta. */
export function gradient(text, from = [192, 132, 252], to = [34, 211, 238]) {
    if (!color) return text;
    if (!truecolor) return styleText(['bold', 'magenta'], text);
    const chars = [...text];
    const n = Math.max(chars.length - 1, 1);
    const out = chars.map((c, i) => {
        const [r, g, b] = from.map((f, k) => Math.round(f + (to[k] - f) * (i / n)));
        return `\x1b[38;2;${r};${g};${b}m${c}`;
    });
    return `\x1b[1m${out.join('')}\x1b[39m\x1b[22m`;
}

/** Prints a rounded box. `rows` are [label, value] pairs, or null for a blank line. */
export function box(rows, labelWidth = 7) {
    const lines = rows.map((r) => {
        if (!r) return '';
        if (r.length === 1) return r[0];
        return `${r[0]}${' '.repeat(Math.max(1, labelWidth - plain(r[0]).length))}${r[1]}`;
    });
    const width = Math.max(...lines.map((l) => plain(l).length)) + 4;
    const edge = (l, r) => s('gray', l + '─'.repeat(width) + r);
    const side = s('gray', '│');
    console.log();
    console.log('  ' + edge('╭', '╮'));
    for (const l of lines) console.log(`  ${side}  ${l}${' '.repeat(width - 2 - plain(l).length)}${side}`);
    console.log('  ' + edge('╰', '╯'));
    console.log();
}

/**
 * The virtualenv Python to use: the currently activated one (VIRTUAL_ENV) first,
 * then venv/, .venv/ or env/ inside the project. Returns null if there is none.
 */
export function venvPython() {
    const active = process.env.VIRTUAL_ENV;
    if (active) {
        const exe = join(active, process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
        if (existsSync(exe)) {
            const rel = relative(fileURLToPath(ROOT), active);
            const inside = rel && !rel.startsWith('..') && !isAbsolute(rel);
            return { dir: inside ? rel.replace(/\\/g, '/') : active, path: exe, active: true };
        }
    }
    for (const dir of ['venv', '.venv', 'env']) {
        const exe = process.platform === 'win32' ? `${dir}/Scripts/python.exe` : `${dir}/bin/python`;
        const url = new URL(exe, ROOT);
        if (existsSync(url)) return { dir, path: fileURLToPath(url) };
    }
    return null;
}

/** URL prefix the Django admin is mounted on, read from the project's urls.py. */
export function adminPath() {
    try {
        const src = readFileSync(new URL('TraceCraft/urls.py', ROOT), 'utf8');
        const m = src.match(/path\(\s*['"]([^'"]*)['"]\s*,\s*admin\.site\.urls/);
        if (m) return m[1];
    } catch {
        /* fall through to Django's default */
    }
    return 'admin/';
}

export function siteName() {
    if (process.env.SITE_NAME) return process.env.SITE_NAME;
    try {
        const src = readFileSync(new URL('TraceCraft/local_settings.py', ROOT), 'utf8');
        const m = src.match(/SITE_NAME\s*=\s*(?:os\.getenv\(\s*['"]SITE_NAME['"]\s*,\s*)?['"]([^'"]+)['"]/);
        if (m) return m[1];
    } catch {
        /* local_settings.py may not exist yet */
    }
    return 'Django Boilerplate';
}
