#!/usr/bin/env node
/**
 * `npm run dev` — runs the Tailwind watcher and the Django dev server side by side
 * with a startup banner and badge-style, timestamped log prefixes.
 *
 * Usage:
 *   npm run dev                    # serves on 127.0.0.1:8000
 *   npm run dev -- 0.0.0.0:9000    # custom address (or set DJANGO_ADDR)
 *
 * Uses the project's venv/.venv Python automatically; override with PYTHON=...
 */
import concurrently from 'concurrently';
import { adminPath, box, color, gradient, s, siteName, venvPython } from './ui.mjs';

const addr = process.argv[2] || process.env.DJANGO_ADDR || '127.0.0.1:8000';
const venv = venvPython();
const python = process.env.PYTHON || (venv ? `"${venv.path}"` : 'python');

const url = `http://${addr.replace(/^0\.0\.0\.0/, 'localhost')}/`;
box([
    [gradient('◆ ' + siteName()) + ' ' + s('dim', 'dev server')],
    null,
    [s('dim', 'Local'), s(['bold', 'cyan'], url)],
    [s('dim', 'Admin'), s('cyan', url + adminPath())],
    [s('dim', 'CSS'), s('white', 'static_src/input.css → static/css/tailwind.css')],
    [s('dim', 'Python'), s('white', process.env.PYTHON ? process.env.PYTHON : venv ? (venv.active ? `${venv.dir} (active)` : `${venv.dir}/`) : 'system (no venv found)')],
    null,
    [s('dim', 'Press'), s('white', 'Ctrl+C') + s('dim', ' to stop both processes')],
]);

const env = { PYTHONUNBUFFERED: '1', ...(color && { FORCE_COLOR: '1' }) };
const { result } = concurrently(
    [
        {
            name: s(['bgCyan', 'black', 'bold'], ' CSS '),
            command: 'tailwindcss -i ./static_src/input.css -o ./static/css/tailwind.css --watch',
            env,
        },
        {
            name: s(['bgGreen', 'black', 'bold'], ' WEB '),
            command: `${python} manage.py runserver_plus ${addr}`,
            env,
        },
    ],
    {
        prefix: `${s('gray', '{time}')} {name} ${s('gray', '│')}`,
        prefixColors: ['reset', 'reset'],
        timestampFormat: 'HH:mm:ss',
        killOthersOn: ['failure', 'success'],
        handleInput: true,
    },
);

result.then(
    () => process.exit(0),
    () => {
        console.log('\n  ' + s(['bold', 'red'], '✖') + ' ' + s('dim', 'dev server stopped'));
        process.exit(1);
    },
);
