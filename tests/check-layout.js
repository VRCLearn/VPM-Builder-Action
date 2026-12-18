import assert from 'node:assert/strict';
import { chromium } from 'playwright-core';

async function checkLayout(page) {
    const widths = [1100, 747, 746, 463, 462, 390, 356, 330, 327, 326, 325, 324, 320, 280];
    const languages = ['en-US', 'zh-CN', 'zh-TW', 'ja-JP', 'ko-KR'];
    const key = 'vpm-listing:language';
    const saved = await page.evaluate(key => localStorage.getItem(key), key);
    try {
        for (const language of languages) {
            await page.evaluate(([key, value]) => localStorage.setItem(key, value), [key, language]);
            await page.reload();
            await page.waitForSelector('.package-row .show-menu');
            const total = await page.locator('#add-to-vcc').innerText();
            assert(total.includes('VCC/ALCOMD'));
            const single = total.replace('VCC/', '');
            for (const button of await page.locator('.row-add-vcc').all()) {
                assert.equal(await button.innerText(), single);
                const label = await button.locator('a').getAttribute('aria-label');
                assert(label.includes(single) && !label.includes('VCC/'));
            }
            await page.evaluate(async () => { await document.fonts.ready; });
            let reference;
            for (const width of widths) {
                await page.setViewportSize({ width, height: 850 });
                const sizes = await page.evaluate(() => {
                    const check = (ok, message) => {
                        if (!ok) throw new Error(document.documentElement.lang + ' ' + innerWidth + 'px: ' + message);
                    };
                    const box = (root, selector) => root.querySelector(selector).getBoundingClientRect();
                    const close = (a, b) => Math.abs(a - b) < 1;
                    const bar = document.querySelector('.repository-source-controls');
                    const add = box(bar, '#add-to-vcc');
                    const copy = box(bar, '[data-copy-url]');
                    const url = box(bar, '[data-source-url]');
                    const stacked = add.top >= url.bottom;
                    check(document.documentElement.scrollWidth <= innerWidth, 'page overflows');
                    check(copy.right <= bar.getBoundingClientRect().right + 1, 'copy button clipped');
                    const sizes = [add.width, copy.width];
                    const viewport = document.querySelector('.desktop-list-viewport');
                    check(viewport.scrollHeight <= viewport.clientHeight, 'nested list scrolling');
                    check(!viewport.classList.contains('alcomd-scroll-area') && !viewport.querySelector('.os-scrollbar'),
                        'page list initialized an internal scrollbar');
                    const description = document.querySelector('.package-description');
                    description.textContent = 'Long description '.repeat(50);
                    check(description.clientHeight === parseFloat(getComputedStyle(description).lineHeight) &&
                        getComputedStyle(description).textOverflow === 'ellipsis', 'description not truncated');
                    for (const row of document.querySelectorAll('.package-row')) {
                        const group = row.querySelector('.package-action-group');
                        const bounds = group.getBoundingClientRect();
                        const button = box(row, '.row-add-vcc');
                        const info = box(row, '.show-details');
                        const more = box(row, '.show-menu');
                        const gap = parseFloat(getComputedStyle(group).columnGap);
                        const fits = button.width + info.width + more.width + 2 * gap <= bounds.width;
                        check(button.width > 0 && close(info.top, more.top), 'split icon group');
                        check(close(button.top, info.top) === fits, 'incorrect button wrap');
                        check(close(more.right, bounds.right) &&
                            close(button.right, fits ? info.left - gap : bounds.right), 'actions misaligned');
                        const cell = row.querySelector('.package-actions');
                        const inset = [row, cell].reduce((sum, el) => sum + parseFloat(getComputedStyle(el).paddingRight), 0);
                        check(close(more.right, row.getBoundingClientRect().right - inset), 'actions clipped or shifted');
                        check((button.top >= box(row, '.package-summary').bottom) === stacked, 'breakpoints disagree');
                        sizes.push(button.width);
                    }
                    return sizes;
                });
                reference ??= sizes;
                if (sizes.some((size, i) => Math.abs(size - reference[i]) > 1)) {
                    throw new Error(language + ' ' + width + 'px: button sizes changed');
                }
            }
        }
        await page.locator('.show-menu').first().click();
        await page.waitForSelector('#download-package');
        return { languages: languages.length, widths: widths.length };
    } finally {
        await page.evaluate(([key, saved]) => {
            if (saved === null) localStorage.removeItem(key);
            else localStorage.setItem(key, saved);
        }, [key, saved]);
        await page.reload();
    }
}

async function checkDownloads(page, rows, packages) {
    const records = new Map(packages.map(record => [record.id, record]));
    const manual = page.locator('#download-unitypackage');
    const menu = page.locator('#package-menu .menu.open');
    for (const row of await rows.all()) {
        const id = await row.locator('.package-id').innerText();
        const record = records.get(id);
        assert(record, "Missing download metadata for " + id);
        const button = row.locator('.show-menu');
        if (!record.downloadUrl) {
            assert.equal(await button.count(), 0, id);
            continue;
        }
        await button.click();
        await page.waitForFunction(() => document.activeElement.id === 'download-package');
        const box = await menu.boundingBox();
        assert(box && box.x >= 0 && box.y >= 0 && box.x + box.width <= 390 && box.y + box.height <= 780);
        assert.equal(await page.locator('#download-package a').getAttribute('href'), new URL(record.downloadUrl).href, id);
        if (record.unityPackageUrl) {
            assert(await manual.isVisible(), id);
            assert.equal(await manual.locator('a').getAttribute('href'), new URL(record.unityPackageUrl).href, id);
        } else {
            assert(await manual.isHidden(), id);
            assert(await manual.evaluate(item => item.disabled && !item.href), id);
        }
        await page.keyboard.press('Escape');
        await button.locator('button[aria-expanded=false]').waitFor();
    }
}

async function checkInfoLink(page, { informationUrl, informationText }) {
    const link = page.locator('#listing-info-button');
    if (!informationUrl || !informationText) {
        assert(await link.isHidden(), 'Incomplete or absent infoLink must not show a button');
        assert(!await link.getAttribute('href'), 'Hidden infoLink must not retain a target');
        return;
    }

    assert(await link.isVisible());
    assert.equal(await link.getAttribute('href'), informationUrl);
    const { hostname } = new URL(informationUrl);
    const github = hostname === 'github.com' || hostname.endsWith('.github.com');
    const icon = github ? '#icon-github' : '#icon-website';
    assert.equal(await link.locator('use').getAttribute('href'), icon);
    assert.equal(await page.locator(icon + ' path').count(), 1);
    if (github) {
        assert.equal(await page.locator(icon).getAttribute('viewBox'), '0 0 512 512');
    }
}

async function checkInteractions(page, listing) {
    await page.setViewportSize({ width: 390, height: 780 });
    await page.context().grantPermissions(['clipboard-read', 'clipboard-write']);
    await page.locator('#language-button').click();
    await page.locator('#language-menu [data-value="en-US"]').click();
    assert.equal(await page.locator('html').getAttribute('lang'), 'en-US');
    await page.locator('#color-mode-button').click();
    await page.waitForFunction(() => document.activeElement.closest('#color-mode-menu md-menu-item'));
    await page.keyboard.press('End');
    await page.keyboard.press('Enter');
    assert.equal(await page.locator('html').getAttribute('data-appearance'), 'dark');
    await page.reload();
    assert.equal(await page.locator('html').getAttribute('lang'), 'en-US');
    assert.equal(await page.locator('html').getAttribute('data-appearance'), 'dark');

    await checkInfoLink(page, listing);
    const source = page.locator('.repository-source');
    await source.locator('[data-copy-url]').click();
    const rootUrl = await source.locator('input').inputValue();
    assert.equal(await page.evaluate(() => navigator.clipboard.readText()), rootUrl);
    assert.equal(new URL(await page.locator('#add-to-vcc').getAttribute('href')).searchParams.get('url'), rootUrl);

    const search = page.locator('#package-search input');
    const rows = page.locator('.package-row');
    const count = await rows.count();
    const id = await rows.first().locator('.package-id').innerText();
    await search.fill('a package that does not exist');
    assert.equal(await rows.count(), 0);
    assert.equal(await page.locator('.desktop-list-empty').innerText(), 'No matching packages.');
    await search.fill(id.toUpperCase());
    assert.equal(await rows.count(), 1);
    const addUrl = new URL(await rows.first().locator('.row-add-vcc a').getAttribute('href'));
    const expected = new URL(id + '/index.json', rootUrl).href;
    assert.equal(addUrl.searchParams.get('url'), expected);
    await page.locator('.show-details').click();
    const dialog = page.locator('#package-details');
    assert.equal(await dialog.locator('[data-source-url] input').inputValue(), expected);
    assert.equal(await dialog.locator('#details-id').innerText(), id);
    const version = await dialog.locator('#details-version').innerText();
    assert.match(version, /^v[0-9]+[.][0-9]+[.][0-9]+/);
    assert(!(await rows.first().locator('.package-summary').innerText()).includes(version));
    await dialog.locator('[data-copy-url]').click();
    assert.equal(await page.evaluate(() => navigator.clipboard.readText()), expected);
    await page.keyboard.press('Escape');
    await dialog.waitFor({ state: 'hidden' });
    assert(await page.locator('.show-details').evaluate(element => element === document.activeElement));
    await search.fill('');
    assert.equal(await rows.count(), count);
    await checkDownloads(page, rows, listing.packages);
    return { packages: count, copy: true, preferences: true, downloads: true };
}

const browser = await chromium.launch({ channel: 'chrome' });
try {
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    page.setDefaultTimeout(10000);
    const script = page.waitForResponse(response => new URL(response.url()).pathname.endsWith('/app.js'));
    await page.goto(process.argv[2] ?? 'http://127.0.0.1:8000/');
    const serialized = (await (await script).text()).split(/\r?\n/u, 1)[0].match(/^const listing = JSON\.parse\((.+)\);$/u);
    assert(serialized, 'Missing catalog data in app.js');
    const listing = JSON.parse(JSON.parse(serialized[1]));
    console.log(await checkLayout(page));
    console.log(await checkInteractions(page, listing));
    assert.deepEqual(errors, []);
} finally {
    await browser.close();
}
