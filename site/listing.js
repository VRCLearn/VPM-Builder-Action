import { createTranslator, resolveLocale } from './messages.js';

const toolbar = document.querySelector('#listing-toolbar');
const preferenceMenus = toolbar.querySelectorAll('[data-preference]');
const details = document.querySelector('#package-details');
const menu = document.querySelector('#package-menu');
const downloadZip = document.querySelector('#download-package');
const downloadUnityPackage = document.querySelector('#download-unitypackage');
const search = document.querySelector('#package-search');
const directory = document.querySelector('#package-directory tbody');
const rowTemplate = document.querySelector('#package-row');
const packageTypes = {
    avatars: { label: 'Avatar', icon: 'account-circle' },
    worlds: { label: 'World', icon: 'public' },
    any: { label: 'Any', icon: 'package' },
};
const regionSubtag = /^([a-z]{2,3}(?:-[a-z]{3}){0,3}|[a-z]{4,8})(-[a-z]{4})?-(?:[a-z]{2}|[0-9]{3})(?=-|$)/;
let locale;
let t;
let openPackage;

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

function renderDetails(record) {
    const name = localizedText(record, 'displayName', record.displayName || record.id);
    const description = localizedText(record, 'description');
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
    details.showModal();
}

let popup;

function closePopup(restoreFocus = false) {
    if (!popup) return;
    const { panel, anchor } = popup;
    popup = undefined;
    panel.hidden = true;
    anchor.setAttribute('aria-expanded', 'false');
    if (restoreFocus) anchor.focus({ preventScroll: true });
}

function positionPopup() {
    if (!popup) return;
    const { panel, anchor } = popup;
    const rect = anchor.getBoundingClientRect();
    const margin = 8;
    const right = document.documentElement.clientWidth - margin;
    const bottom = window.innerHeight - margin;
    const left = Math.min(rect.right, right) - panel.offsetWidth;
    const top = rect.bottom + panel.offsetHeight <= bottom ? rect.bottom : rect.top - panel.offsetHeight;
    panel.style.left = Math.max(margin, left) + 'px';
    panel.style.top = Math.max(margin, top) + 'px';
}

function togglePopup(panel, anchor) {
    const same = popup?.anchor === anchor;
    closePopup();
    if (same) return;
    const items = [...panel.querySelectorAll('button, a[href]')].filter(item => !item.hidden);
    popup = { panel, anchor, items };
    anchor.setAttribute('aria-expanded', 'true');
    panel.hidden = false;
    positionPopup();
    (items.find(item => item.ariaSelected === 'true') ?? items[0]).focus({ preventScroll: true });
}

document.addEventListener('pointerdown', event => {
    if (popup && !popup.panel.contains(event.target) && !popup.anchor.contains(event.target)) closePopup();
});
document.addEventListener('keydown', event => {
    if (!popup) return;
    const { items } = popup;
    const index = items.indexOf(document.activeElement);
    let next;
    switch (event.key) {
        case 'Escape':
            event.preventDefault();
            closePopup(true);
            return;
        case 'Tab':
            closePopup(true);
            return;
        case 'ArrowDown': next = (index + 1) % items.length; break;
        case 'ArrowUp': next = (index + items.length - 1) % items.length; break;
        case 'Home': next = 0; break;
        case 'End': next = items.length - 1; break;
        default: return;
    }
    event.preventDefault();
    items[next].focus();
});
window.addEventListener('resize', positionPopup);
window.addEventListener('scroll', () => closePopup());
menu.addEventListener('click', () => closePopup(true));

function packageRow(record) {
    const row = rowTemplate.content.firstElementChild.cloneNode(true);
    const name = localizedText(record, 'displayName', record.displayName || record.id);
    const values = { name };
    const type = packageTypes[record.type] ?? packageTypes.any;
    setText(row, '.package-name', name);
    row.querySelector('.package-name').title = name;
    setText(row, '.package-version', `v${record.version}`);
    setText(row, '.package-description', localizedText(record, 'description'));
    setText(row, '.package-id', record.id);
    setText(row, '.package-type span', t(type.label));
    row.querySelector('.package-type use').setAttribute('href', '#icon-type-' + type.icon);
    const add = row.querySelector('.row-add-vcc');
    add.href = record.vccAddUrl;
    add.ariaLabel = t('Add to VCC/ALCOMD ({name})', values);
    add.textContent = t('Add to VCC/ALCOMD');
    const info = row.querySelector('.show-details');
    info.title = t('Package information');
    info.ariaLabel = t('Details for {name}', values);
    info.addEventListener('click', () => showDetails(record));
    const more = row.querySelector('.show-menu');
    const downloadUrl = externalUrl(record.downloadUrl);
    more.hidden = !downloadUrl;
    more.title = more.ariaLabel = t('More actions for {name}', values);
    more.addEventListener('click', () => {
        downloadZip.href = downloadUrl;
        const manualUrl = externalUrl(record.unityPackageUrl);
        downloadUnityPackage.hidden = !manualUrl;
        if (manualUrl) downloadUnityPackage.href = manualUrl;
        else downloadUnityPackage.removeAttribute('href');
        togglePopup(menu, more);
    });
    return row;
}

function renderDirectory() {
    closePopup();
    const query = search.value.trim().toLowerCase();
    const rows = listing.packages.filter(record =>
        [localizedText(record, 'displayName'), record.displayName, record.id]
            .some(value => value.toLowerCase().includes(query)));
    directory.replaceChildren(...rows.map(packageRow));
    if (!rows.length) {
        const cell = directory.insertRow().insertCell();
        cell.colSpan = 3;
        cell.className = 'desktop-list-empty';
        cell.setAttribute('role', 'status');
        cell.textContent = t('No matching packages.');
    }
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
        element.setAttribute('aria-label', label);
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
        for (const option of control.querySelectorAll('[data-value]')) {
            option.ariaSelected = String(option.dataset.value === value);
        }
    }
}

for (const control of preferenceMenus) {
    const button = toolbar.querySelector(`[aria-controls="${control.id}"]`);
    document.body.append(control);
    button.addEventListener('click', () => togglePopup(control, button));
    button.addEventListener('keydown', event => {
        if (!popup && ['ArrowUp', 'ArrowDown'].includes(event.key)) {
            event.preventDefault();
            togglePopup(control, button);
        }
    });
    control.addEventListener('click', event => {
        const option = event.target.closest('[data-value]');
        if (!option) return;
        const key = control.dataset.preference;
        closePopup(true);
        listingPreferences.set(key, option.dataset.value);
        if (key === 'language') renderLanguage();
        syncPreferenceMenus();
    });
}

window.addEventListener('languagechange', () => {
    if (listingPreferences.get('language') === 'system') renderLanguage();
});
window.addEventListener('listing-preference-change', event => {
    if (event.detail === 'language') renderLanguage();
    syncPreferenceMenus();
});

search.addEventListener('input', renderDirectory);
renderLanguage();
document.querySelector('#package-directory').hidden = false;
search.closest('search').hidden = false;
syncPreferenceMenus();
toolbar.hidden = false;

details.addEventListener('click', event => {
    if (event.target !== details) return;
    const bounds = details.getBoundingClientRect();
    if (event.clientX < bounds.left || event.clientX > bounds.right ||
            event.clientY < bounds.top || event.clientY > bounds.bottom) details.close();
});
details.addEventListener('close', () => { openPackage = undefined; });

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
