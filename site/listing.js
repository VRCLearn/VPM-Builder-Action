import { createElement, createRoot, DesktopList, flushSync } from './material.js';
import { createTranslator, resolveLocale } from './messages.js';

const toolbar = document.querySelector('#listing-toolbar');
const preferenceMenus = toolbar.querySelectorAll('[data-preference]');
const details = document.querySelector('#package-details');
const menu = document.querySelector('#package-menu');
const downloadZip = document.querySelector('#download-package');
const downloadUnityPackage = document.querySelector('#download-unitypackage');
const search = document.querySelector('#package-search');
const directory = createRoot(document.querySelector('#package-directory'));
const packageTypes = {
    avatars: { label: 'Avatar', icon: 'account-circle' },
    worlds: { label: 'World', icon: 'public' },
    any: { label: 'Any', icon: 'package' },
};
const regionSubtag = /^([a-z]{2,3}(?:-[a-z]{3}){0,3}|[a-z]{4,8})(-[a-z]{4})?-(?:[a-z]{2}|[0-9]{3})(?=-|$)/;
let locale;
let t;
let openPackage;

// Material Web can mark the dialog as scrollable before its first overflow observation.
const detailScrollStyles = new CSSStyleSheet();
detailScrollStyles.replaceSync('.scrollable .scroller { overflow-y: auto; }');
details.shadowRoot.adoptedStyleSheets.push(detailScrollStyles);
details.querySelector('[data-close]').addEventListener('click', () => details.close());

function setText(parent, selector, text) {
    const element = parent.querySelector(selector);
    element.textContent = text;
    element.hidden = !text;
}

function localizedText(record, field, original = record[field]) {
    const requested = locale.toLowerCase();
    const regionalGroup = requested.replace(regionSubtag, '$1$2-*');
    let fallback;
    for (const [audience, values] of Object.entries(record.localizations ?? {})) {
        const text = values?.[field];
        if (typeof text !== 'string' || !text.trim()) continue;
        const tag = audience.toLowerCase();
        if (tag === requested) return text;
        if (tag.replace(regionSubtag, '$1$2-*') === regionalGroup && (!fallback || tag < fallback.tag)) {
            fallback = { text, tag };
        }
    }
    return fallback?.text ?? original;
}

function externalUrl(value) {
    if (!value || /[\u0000-\u0020\u007f\\]/u.test(value)) return '';
    try {
        const url = new URL(value);
        return (url.protocol === 'https:' || url.protocol === 'http:') && !url.username && !url.password ? url.href : '';
    } catch {
        return '';
    }
}

function renderOptionalLink(selector, text, href) {
    const section = details.querySelector(selector);
    const label = section.querySelector('span');
    const anchor = section.querySelector('a');
    section.hidden = !text;
    label.hidden = Boolean(href);
    label.textContent = text;
    anchor.hidden = !href;
    anchor.textContent = text;
    if (href) anchor.href = href;
    else anchor.removeAttribute('href');
}

function renderDetailsList(selector, values) {
    const section = details.querySelector(selector);
    section.querySelector('ul').replaceChildren(...values.map(value => {
        const item = document.createElement('li');
        item.textContent = value;
        return item;
    }));
    section.hidden = values.length === 0;
}

function packageTypeCell(type) {
    const { label, icon } = packageTypes[type] ?? packageTypes.any;
    return createElement('span', { className: 'package-type' },
        createElement('svg', { 'aria-hidden': true, focusable: 'false' },
            createElement('use', { href: `#icon-type-${icon}` })),
        createElement('span', null, t(label)));
}

function renderDetails(record) {
    const name = localizedText(record, 'displayName', record.displayName || record.id);
    const description = localizedText(record, 'description');
    details.ariaLabel = name;
    setText(details, '#details-title', name);
    setText(details, '#details-description', description);
    details.querySelector('#details-information').hidden = !description;
    setText(details, '#details-id', record.id);
    setText(details, '#details-version', `v${record.version}`);
    const authorUrl = externalUrl(record.authorUrl);
    renderOptionalLink('#details-author', record.authorName || (authorUrl ? t('Author website') : ''), authorUrl);
    renderDetailsList('#details-dependencies', Object.entries(record.dependencies)
        .map(([id, range]) => `${id} @ v${range}`));
    renderDetailsList('#details-keywords', record.keywords ?? []);
    const links = details.querySelector('#details-links');
    for (const [selector, value] of [['#details-docs', record.documentationUrl], ['#details-changelog', record.changelogUrl]]) {
        const link = links.querySelector(selector);
        const url = externalUrl(value);
        link.hidden = !url;
        if (url) link.href = url;
        else link.removeAttribute('href');
    }
    links.hidden = !links.querySelector('a[href]');
    const licenseUrl = externalUrl(record.licenseUrl);
    renderOptionalLink('#details-license', record.license || (licenseUrl ? t('View license') : ''), licenseUrl);
    details.querySelector('[data-source-url]').value = record.sourceUrl;
}

function showDetails(record) {
    openPackage = record;
    renderDetails(record);
    details.querySelector('[data-copy-status]').textContent = '';
    details.show();
}

menu.addEventListener('closed', () => menu.anchorElement?.setAttribute('aria-expanded', 'false'));

function rowIcon(name) {
    return createElement('md-icon', null, createElement('svg', { 'aria-hidden': true },
        createElement('use', { href: `#icon-${name}` })));
}

function setMenuLink(item, href) {
    item.hidden = !href;
    item.disabled = !href;
    item.href = href;
}

function showActions(anchor, downloadUrl, unityPackageUrl) {
    menu.anchorElement?.setAttribute('aria-expanded', 'false');
    setMenuLink(downloadZip, downloadUrl);
    setMenuLink(downloadUnityPackage, unityPackageUrl);
    menu.anchorElement = anchor;
    anchor.setAttribute('aria-expanded', 'true');
    menu.show();
}

function packageRow(record) {
    const name = localizedText(record, 'displayName', record.displayName || record.id);
    const description = localizedText(record, 'description');
    const values = { name };
    const addLabel = t('Add to ALCOMD ({name})', values);
    const downloadUrl = externalUrl(record.downloadUrl);
    const unityPackageUrl = downloadUrl && externalUrl(record.unityPackageUrl);
    return {
        key: record.id,
        className: 'package-row',
        cells: [
            createElement('div', { className: 'package-summary' },
                createElement('div', { className: 'package-heading' },
                    createElement('strong', { className: 'package-name', lang: '', title: name }, name)),
                createElement('p', { className: 'package-description', lang: '', hidden: !description }, description),
                createElement('code', { className: 'package-id' }, record.id)),
            packageTypeCell(record.type),
            createElement('div', { className: 'package-action-group' },
                createElement('md-filled-tonal-button', {
                    className: 'row-add-vcc', href: record.vccAddUrl, 'aria-label': addLabel,
                }, t('Add to ALCOMD')),
                createElement('span', { className: 'package-action-icons' },
                    createElement('md-icon-button', {
                        className: 'show-details', title: t('Package information'), 'aria-label': t('Details for {name}', values),
                        'aria-haspopup': 'dialog', 'aria-controls': 'package-details', onClick: () => showDetails(record),
                    }, rowIcon('info')),
                    downloadUrl && createElement('md-icon-button', {
                        className: 'show-menu', title: t('More actions for {name}', values), 'aria-label': t('More actions for {name}', values),
                        'aria-haspopup': 'menu', 'aria-controls': 'package-menu', 'aria-expanded': 'false',
                        onClick: event => showActions(event.currentTarget, downloadUrl, unityPackageUrl),
                    }, rowIcon('more')))),
        ],
    };
}

function renderDirectory() {
    if (menu.open) menu.close();
    const query = search.value.trim().toLowerCase();
    const columns = [
        { key: 'name', header: t('Name'), className: 'package-name-cell' },
        { key: 'type', header: t('Type'), width: 'var(--package-type-width)' },
        { key: 'actions', header: createElement('span', { className: 'visually-hidden' }, t('Actions')), className: 'package-actions', cellFlow: 'wrap', width: 'var(--package-actions-width)' },
    ];
    const rows = listing.packages.filter(record =>
        [localizedText(record, 'displayName'), record.displayName, record.id]
            .some(value => value.toLowerCase().includes(query)));
    directory.render(createElement(DesktopList, {
        label: t('Packages'), className: 'listing-desktop-list', sizing: 'fixed', scrollMode: 'page', columns,
        emptyMessage: createElement('span', { role: 'status' }, t('No matching packages.')),
        rows: rows.map(packageRow),
    }));
}

function renderLanguage() {
    locale = resolveLocale(listingPreferences.get('language'));
    t = createTranslator(locale);
    document.documentElement.lang = locale;
    const title = localizedText(listing, 'name');
    const description = localizedText(listing, 'description');
    document.title = title;
    document.querySelector('meta[name="description"]').content = description;
    setText(document, '#listing-title', title);
    setText(document, '#listing-description', description);
    for (const element of document.querySelectorAll('[data-i18n]')) {
        element.textContent = t(element.dataset.i18n);
    }
    for (const element of document.querySelectorAll('[data-i18n-label]')) {
        const label = t(element.dataset.i18nLabel);
        element.setAttribute(element.hasAttribute('label') ? 'label' : 'aria-label', label);
        if (element.hasAttribute('title')) element.title = label;
    }
    const publisherName = document.querySelector('#publisher-name');
    const [before, after] = t('Published by {publisher}').split('{publisher}');
    publisherName.parentElement.replaceChildren(before, publisherName, after);
    publisherName.parentElement.hidden = !listing.publisher;
    if (details.open && openPackage) renderDetails(openPackage);
    renderDirectory();
}

function syncPreferenceMenus() {
    for (const control of preferenceMenus) {
        const value = listingPreferences.get(control.dataset.preference);
        for (const option of control.querySelectorAll('md-menu-item')) {
            option.selected = option.dataset.value === value;
            option.setAttribute('aria-selected', String(option.selected));
        }
    }
}

for (const control of preferenceMenus) {
    const button = document.getElementById(control.getAttribute('anchor'));
    button.addEventListener('click', () => { control.open = !control.open; });
    control.addEventListener('opening', () => button.setAttribute('aria-expanded', 'true'));
    control.addEventListener('closing', () => button.setAttribute('aria-expanded', 'false'));
    control.addEventListener('close-menu', event => {
        const { reason, itemPath } = event.detail;
        const keyboardSelection = reason.kind === 'keydown' && (reason.key === 'Enter' || reason.key === 'Space');
        const selected = reason.kind === 'click-selection' || keyboardSelection;
        if (selected || (reason.kind === 'keydown' && reason.key === 'Escape')) {
            control.addEventListener('closed', () => button.focus(), { once: true });
        }
        if (!selected) return;
        const key = control.dataset.preference;
        listingPreferences.set(key, itemPath[0].dataset.value);
        if (key === 'language') renderLanguage();
        syncPreferenceMenus();
    }, { capture: true });
}

window.addEventListener('languagechange', () => {
    if (listingPreferences.get('language') === 'system') renderLanguage();
});
window.addEventListener('listing-preference-change', event => {
    if (event.detail === 'language') renderLanguage();
    syncPreferenceMenus();
});

search.addEventListener('input', renderDirectory);
// Commit the initial list before the render-blocking entry module finishes.
flushSync(renderLanguage);
syncPreferenceMenus();
toolbar.hidden = false;

details.addEventListener('closed', () => { openPackage = undefined; });

for (const controls of document.querySelectorAll('[data-repository-source]')) {
    const source = controls.querySelector('[data-source-url]');
    const status = controls.querySelector('[data-copy-status]');
    let resetCopyStatus;

    controls.hidden = false;
    controls.querySelector('[data-copy-url]').addEventListener('click', async () => {
        clearTimeout(resetCopyStatus);
        try {
            await navigator.clipboard.writeText(source.value);
            status.textContent = t('URL copied.');
        } catch {
            source.focus();
            source.select();
            status.textContent = t('Copy the selected repository URL manually.');
        }
        resetCopyStatus = setTimeout(() => { status.textContent = ''; }, 5000);
    });
}
