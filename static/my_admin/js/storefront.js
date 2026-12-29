'use strict';

if (window.htmx) {
    const {root} = document.currentScript.dataset;
    const body = document.body;
    let layout = body.hasAttribute('data-admin-utc-offset') ? 'admin' :
        body.querySelector('.auth-shell') ? 'auth' : 'store';
    const styles = new Map([[layout, [...document.head.querySelectorAll('link[rel="stylesheet"]')]]]);
    const stylesReady = new Map([[layout, Promise.resolve()]]);
    const loading = new Map();
    const ready = new Set([layout]);
    const adminScript = () => document.getElementById('admin-navigation') ||
        document.getElementById('admin-assets').content.getElementById('admin-navigation');

    function load(element) {
        return new Promise((resolve, reject) => {
            element.onload = resolve;
            element.onerror = reject;
            document.head.append(element);
        });
    }

    // A click during a warm-up must still wait for the same stylesheets.
    function prepareStyles(name) {
        if (stylesReady.has(name)) return stylesReady.get(name);
        const assets = document.getElementById(name + '-assets').content;
        const links = [...assets.querySelectorAll('link[rel="stylesheet"]')];
        for (const link of links) link.media = 'not all';
        styles.set(name, links);
        const promise = Promise.all(links.map(load));
        stylesReady.set(name, promise);
        return promise;
    }

    // Fetch only assets, never a customer or admin page. The translation
    // catalog is protected and must not be requested before sign-in.
    function warmLayout(name) {
        if (styles.has(name) || navigator.connection?.saveData) return;
        prepareStyles(name).catch(() => {
            // The click handler falls back to normal navigation on failure.
        });
        const assets = document.getElementById(name + '-assets').content;
        for (const source of assets.querySelectorAll('script[src]')) {
            if (source.id === 'admin-i18n' && layout !== 'store') continue;
            const link = document.createElement('link');
            link.rel = 'preload';
            link.as = 'script';
            link.href = source.src;
            document.head.append(link);
        }
    }
    document.addEventListener('toggle', ({target}) => {
        if (!target.open) return;
        if (target.matches('.staff-account')) warmLayout('admin');
        if (target.matches('.admin-user-menu')) warmLayout('store');
    }, true);
    document.addEventListener('input', event => {
        if (event.target.matches('#login-form input[type=password]')) warmLayout('admin');
    });
    for (const type of ['pointerover', 'focusin']) {
        document.addEventListener(type, event => {
            if (event.target.closest('[data-store-link]')) warmLayout('store');
        });
    }

    // Only load scripts declared by the initial document, in Django's dependency
    // order. Never execute scripts received in an HTMX response.
    async function loadLayout(name) {
        const assets = document.getElementById(name + '-assets').content;
        const scripts = [...assets.querySelectorAll('script[src]')].map(source => {
            const script = document.createElement('script');
            script.async = false;
            for (const {name, value} of source.attributes) script.setAttribute(name, value);
            return script;
        });
        // Django protects the translation catalog. Wait until login succeeds
        // before requesting it and don't initialize widgets if the session expired.
        const translations = scripts.find(script => script.id === 'admin-i18n');
        if (translations) {
            try {
                await load(translations);
            } catch (error) {
                // A session can expire between opening the menu and clicking.
                // No widgets have run yet. Allow the next sign-in to retry.
                translations.remove();
                loading.delete(name);
                throw error;
            }
        }
        await Promise.all(scripts.filter(script => script !== translations).map(load));
        ready.add(name);
    }

    function ensureLayout(name) {
        if (ready.has(name)) return;
        if (!loading.has(name)) loading.set(name, loadLayout(name));
        return loading.get(name);
    }

    document.addEventListener('htmx:confirm', async event => {
        const {elt, issueRequest} = event.detail;
        if (event.defaultPrevented) return;
        const name = elt.matches('[data-admin-links] a, #login-form') ? 'admin' :
            elt.matches('[data-store-link]') ? 'store' : elt.id === 'logout-form' ? 'auth' : null;
        if (!name) return;
        event.preventDefault();
        try {
            await Promise.all([prepareStyles(name), name !== 'admin' && ensureLayout(name)]);
        } catch {
            if (elt.isConnected) {
                if (elt.tagName === 'FORM') elt.submit();
                else location.assign(elt.href);
            }
            return;
        }
        if (!elt.isConnected) return;
        issueRequest(true);
        if (name === 'admin' && layout === 'store') {
            // Load the tools during the staff request, before the first swap.
            // A redirect to sign-in still takes priority over asset readiness.
            ensureLayout('admin')?.catch(() => {
                // The response handler checks readiness again before mounting.
            });
        }
    });

    // Django binds the theme switch on window.load, which has already fired.
    function setTheme(theme) {
        document.documentElement.dataset.theme = theme;
        localStorage.setItem('theme', theme);
    }
    function cycleTheme() {
        const dark = matchMedia('(prefers-color-scheme: dark)').matches;
        const modes = dark ? ['auto', 'light', 'dark'] : ['auto', 'dark', 'light'];
        setTheme(modes[(modes.indexOf(document.documentElement.dataset.theme) + 1) % modes.length]);
    }

    function setLayout(page, name) {
        layout = name;
        body.id = page.body.id;
        body.className = page.body.className;
        body.setAttribute('hx-history', 'false');
        for (const [key, links] of styles) {
            for (const link of links) link.media = key === name ? 'all' : 'not all';
        }
        htmx.config.allowEval = name === 'store';
        document.head.querySelector('meta[name=robots]')?.remove();
        if (name === 'store') {
            delete document.documentElement.dataset.theme;
        } else {
            document.head.querySelectorAll('[data-seo]').forEach(tag => tag.remove());
            const robots = page.head.querySelector('meta[name=robots]');
            if (robots) document.head.append(robots);
            setTheme(localStorage.getItem('theme') || 'auto');
            body.querySelector('.theme-toggle')?.addEventListener('click', cycleTheme);
        }
        if (name === 'admin') {
            body.removeAttribute('hx-boost');
            body.dataset.adminUtcOffset = page.body.dataset.adminUtcOffset;
            adminScript().dataset.user = page.getElementById('admin-navigation').dataset.user;
            // Reserve the sidebar's width before the first frame, including
            // while the form scripts are still loading on the first visit.
            const expanded = localStorage.getItem('django.admin.navSidebarIsOpen') !== 'false';
            document.getElementById('main').classList.toggle('shifted', expanded);
        } else {
            body.setAttribute('hx-boost', 'true');
            delete body.dataset.adminUtcOffset;
        }
    }

    function mount(name) {
        if (name === 'admin') {
            // Django binds the first sidebar when nav_sidebar.js runs. Later
            // visits get a new sidebar but reuse the already loaded script.
            const nav = document.getElementById('nav-sidebar');
            if (nav && !nav.hasAttribute('aria-expanded')) {
                const main = document.getElementById('main');
                nav.setAttribute('aria-expanded', main.classList.contains('shifted'));
                document.getElementById('toggle-nav-sidebar').addEventListener('click', () => {
                    const expanded = main.classList.toggle('shifted');
                    nav.setAttribute('aria-expanded', expanded);
                    localStorage.setItem('django.admin.navSidebarIsOpen', expanded);
                });
                window.initSidebarQuickFilter();
            }
            const main = document.getElementById('content-start');
            htmx.trigger(main, 'admin:mount');
            main.focus({preventScroll: true});
        } else if (name === 'auth') htmx.trigger(body, 'auth:mount');
    }

    function prepareLayout(html, xhr) {
        const page = new DOMParser().parseFromString(html, 'text/html');
        const admin = page.head.querySelector('#admin-navigation');
        const name = admin && page.getElementById('content-start') ? 'admin' :
            page.querySelector('body > .auth-shell') ? 'auth' :
            page.body.id === 'top' && page.getElementById('site-header') ? 'store' : null;
        if (!name || (name === 'admin' && layout !== 'auth' && admin.dataset.user !== adminScript().dataset.user)) {
            location.assign(xhr.responseURL);
            return false;
        }
        // HTMX swaps only the children of body. Restore layout attributes before
        // processing links, and keep Django's reusable calendar and clock boxes.
        const boxes = body.querySelectorAll(':scope > .calendarbox, :scope > .clockbox');
        body.addEventListener('htmx:afterSwap', async () => {
            body.append(...boxes);
            const css = prepareStyles(name);
            setLayout(page, name);
            const delayed = !ready.has(name);
            if (delayed) {
                // The destination can also be a login redirect after session expiry.
                body.inert = true;
                try {
                    await Promise.all([css, ensureLayout(name)]);
                } catch {
                    location.assign(xhr.responseURL);
                    return;
                } finally {
                    body.inert = false;
                }
            }
            if (layout !== name) return;
            mount(name);
            if (delayed) htmx.process(body);
        }, {once: true});
        return true;
    }

    document.addEventListener('htmx:beforeSwap', event => {
        const {requestConfig, serverResponse, xhr, target, shouldSwap} = event.detail;
        if (!shouldSwap || target !== body) return;
        if (layout === 'store' && !requestConfig.elt.matches('[data-admin-links] a')) return;
        if (!prepareLayout(serverResponse, xhr)) event.preventDefault();
    });

    document.addEventListener('htmx:historyCacheMissLoad', ({detail}) => {
        if (layout === 'store' && !location.pathname.startsWith(root)) return;
        if (!prepareLayout(detail.response, detail.xhr)) detail.response = '';
    });
}
