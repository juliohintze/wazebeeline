'use strict';

const {readFileSync, readdirSync, writeFileSync} = require('node:fs');
const {join} = require('node:path');

const base = 'en';
const displayLimit = 15;
const displayKeys = [
    'FUEL', 'PARKING', 'SAVED_PLACES', 'CAPTURE_SAVED', 'SEARCHING',
    'SEARCH_FAILED', 'NO_RESULTS', 'CALCULATING', 'REPLACE_STOP', 'ROUTE_ERROR',
    'SAVED_PLACE', 'FUEL_STOP', 'PARKING_STOP',
];

function readCatalog(path) {
    try {
        const catalog = JSON.parse(readFileSync(path, 'utf8'));
        if (catalog === null || Array.isArray(catalog) || typeof catalog !== 'object') {
            throw new Error('Expected an object mapping keys to strings');
        }
        for (const [key, value] of Object.entries(catalog)) {
            if (!/^[A-Z][A-Z0-9_]*$/.test(key) || typeof value !== 'string' || !value.trim()) {
                throw new Error(`Invalid key or empty/non-string translation: ${key}`);
            }
        }
        return catalog;
    } catch (error) {
        throw new Error(`${path}: ${error.message}`);
    }
}

function compileLocales(directory, output) {
    const catalogs = new Map();
    for (const file of readdirSync(directory).sort()) {
        if (!file.endsWith('.json')) continue;
        const language = file.slice(0, -5);
        if (!/^[a-z]{2,3}$/.test(language)) {
            throw new Error(`${file}: expected a lowercase language code as the filename`);
        }
        catalogs.set(language, readCatalog(join(directory, file)));
    }

    const baseCatalog = catalogs.get(base);
    if (!baseCatalog) throw new Error(`Missing ${base}.json in ${directory}`);
    const keys = Object.keys(baseCatalog);
    const extraKeys = new Set();
    const errors = displayKeys.filter(key => !keys.includes(key))
        .map(key => `${base}.json: missing Moto II display key ${key}`);
    for (const [language, catalog] of catalogs) {
        for (const key of Object.keys(catalog)) {
            if (!Object.hasOwn(baseCatalog, key)) extraKeys.add(key);
        }
        const missing = keys.filter(key => !Object.hasOwn(catalog, key));
        if (missing.length) errors.push(`${language}.json: missing keys from ${base}.json: ${missing.join(', ')}`);
        for (const key of displayKeys) {
            const text = catalog[key];
            if (text !== undefined && (text.length > displayLimit || /[^ -~]/.test(text))) {
                errors.push(`${language}.json: ${key} must fit in ${displayLimit} printable ASCII bytes`);
            }
        }
    }
    if (errors.length) throw new Error(errors.join('\n'));
    for (const key of [...extraKeys].sort()) {
        console.warn(`Warning: not all languages have the key ${key}`);
    }

    const cases = [...catalogs].map(([language, catalog]) => {
        const selector = language === base ? 'default' : `case "${language}"`;
        const values = keys.map(key => `                    case ${key} -> ${JSON.stringify(catalog[key])};`);
        return `                ${selector} -> switch (this) {\n${values.join('\n')}\n                };`;
    });
    writeFileSync(output, `// Generated from the JSON catalogs by compile-locales.js.
final class Moto2Strings {
    static final int DISPLAY_LIMIT = ${displayLimit};

    enum Text {
        ${keys.join(',\n        ')};

        String get() {
            return switch (Moto2Language.current()) {
${cases.join('\n')}
            };
        }
    }

    private Moto2Strings() {}
}
`);
}

try {
    const [, , directory, output] = process.argv;
    if (!directory || !output) throw new Error('Usage: node compile-locales.js <locales-dir> <Moto2Strings.java>');
    compileLocales(directory, output);
} catch (error) {
    console.error(error.message);
    process.exitCode = 1;
}
