'use strict';

if (window.htmx) {
    const container = document.getElementById('container');
    const content = document.getElementById('content-start');
    const header = document.getElementById('header');
    const navigation = document.getElementById('admin-navigation');

    // Derive model URLs from the permission-filtered Django menu.
    const menu = '#site-name .brand, [data-admin-reports], #nav-sidebar a';
    const paths = new Set(Array.from(document.querySelectorAll(menu), link => link.pathname));
    const models = new Set(Array.from(document.querySelectorAll('#nav-sidebar th a'), link => link.pathname));
    const formPath = /\/(?:add|[^/]+\/(?:change|delete|stock))\/$/;
    container.setAttribute('hx-target', '#content-start');
    container.setAttribute('hx-select', '#content-start > *');
    container.setAttribute('hx-swap', 'innerHTML show:window:top');
    container.setAttribute('hx-sync', 'this:replace');
    container.setAttribute('hx-push-url', 'true');

    function boostLinks(root) {
        const links = root.querySelectorAll('a[href]:not([target], [download], [href^="#"], .related-widget-wrapper-link, .related-lookup)');
        for (const link of links) {
            if (link.origin !== location.origin || new URLSearchParams(link.search).has('_popup')) continue;
            if (paths.has(link.pathname) || models.has(link.pathname.replace(formPath, '/'))) {
                link.setAttribute('hx-boost', 'true');
            }
        }
        root.querySelector('#changelist-search[method="get"]')?.setAttribute('hx-boost', 'true');
    }

    boostLinks(container);

    // Django sends validation errors and bulk confirmations at the same URL.
    // Only a redirect to another destination should add a history entry.
    container.addEventListener('htmx:beforeOnLoad', ({detail}) => {
        if (detail.requestConfig.verb === 'post' && detail.pathInfo.responsePath === location.pathname + location.search) {
            detail.etc.push = 'false';
        }
    });

    content.addEventListener('htmx:beforeSwap', event => {
        const {xhr, serverResponse, shouldSwap, requestConfig} = event.detail;
        if (!shouldSwap && requestConfig.verb === 'post') {
            event.preventDefault();
            showSubmitError(xhr.status);
            return;
        }
        const page = new DOMParser().parseFromString(serverResponse, 'text/html');
        // A login redirect or permission error must leave the old admin shell.
        if (!shouldSwap || !page.getElementById('content-start') ||
            page.getElementById('admin-navigation')?.dataset.user !== navigation.dataset.user) {
            event.preventDefault();
            location.assign(xhr.responseURL);
            return;
        }

        // A successful Django save redirects to GET, even when "continue"
        // or "add another" lands on the same URL. Validation renders a POST.
        if (requestConfig.verb === 'post' && page.getElementById('admin-navigation').dataset.responseMethod === 'GET') {
            window.adminDrafts.saved(requestConfig.elt);
        }

        // A clicked breadcrumb still needs its ancestors for hx-select and hx-swap.
        content.addEventListener('htmx:afterSwap', () => updateNavigation(page), {once: true});
    });

    function updateNavigation(page) {
        document.body.className = page.body.className;
        // A store name/logo or the current user's profile may have changed.
        for (const selector of ['#site-name', '.admin-user-menu']) {
            const current = header.querySelector(selector);
            const next = page.querySelector(selector);
            if (current && next && (current.textContent !== next.textContent ||
                current.querySelector('img')?.src !== next.querySelector('img')?.src)) {
                current.replaceWith(next);
                boostLinks(next);
                htmx.process(next);
            }
        }
        document.querySelector('#header + nav')?.remove();
        const breadcrumbs = page.querySelector('#header + nav');
        if (breadcrumbs) {
            header.after(breadcrumbs);
            boostLinks(breadcrumbs);
            htmx.process(breadcrumbs);
        }
        const path = location.pathname.replace(formPath, '/');
        for (const link of document.querySelectorAll('#nav-sidebar a:not(.addlink)')) {
            if (link.classList.contains('section')) {
                link.closest('.module').classList.toggle('current-app', path.startsWith(link.pathname));
            } else {
                const active = link.pathname === path;
                link.closest('tr').classList.toggle('current-model', active);
                if (active) link.setAttribute('aria-current', 'page');
                else link.removeAttribute('aria-current');
            }
        }
        boostLinks(content);
        content.focus({preventScroll: true});
    }

    // Restore through the same validation and cancellation path. Never cache
    // orders, customer details or CSRF tokens in HTMX's history snapshot.
    function restore(path) {
        htmx.ajax('GET', path, {source: content, push: 'false'}).catch(() => {
            // A newer navigation can abort this request via hx-sync.
        });
    }
    document.addEventListener('htmx:historyCacheMiss', event => {
        event.preventDefault();
        restore(event.detail.path);
    });
    document.addEventListener('htmx:sendError', ({detail}) => {
        if (detail.target === content && detail.requestConfig.verb === 'get') location.assign(detail.pathInfo.finalRequestPath);
    });

    function showSubmitError(status) {
        const error = document.createElement('p');
        error.className = 'errornote';
        error.setAttribute('role', 'alert');
        error.textContent = status === 403
            ? 'Phiên đăng nhập hoặc quyền truy cập đã thay đổi. Hãy kiểm tra tài khoản trước khi gửi lại.'
            : 'Chưa xác nhận được kết quả. Hãy kiểm tra dữ liệu trong tab khác trước khi gửi lại.';
        content.querySelector('.errornote[role=alert]')?.remove();
        content.prepend(error);
        error.scrollIntoView({block: 'center'});
    }

    // Submit after Django's field widgets and action warnings have run.
    // Leave downloads and unrelated bulk commands to the browser.
    let submitting = false;
    container.addEventListener('htmx:confirm', event => {
        if (submitting) event.preventDefault();
    });
    content.addEventListener('submit', async event => {
        const form = event.target;
        if (event.defaultPrevented || form.method !== 'post') return;
        if (submitting) {
            event.preventDefault();
            return;
        }
        const button = event.submitter;
        if (form.id === 'changelist-form' && button?.name !== '_save' &&
            form.querySelector('select[name=action]')?.value !== 'delete_selected') return;
        if (!form.matches('#changelist-form, .change-form #content-main > form, .delete-confirmation #content form, .stock-form')) return;
        event.preventDefault();
        window.tinymce?.triggerSave();
        const request = htmx.ajax('POST', form.getAttribute('action') || location.href, {
            source: form, event, values: button?.name ? {[button.name]: button.value} : {},
        });
        submitting = true;
        form.inert = true;
        form.setAttribute('aria-busy', 'true');
        try {
            await request;
        } catch {
            showSubmitError();
        } finally {
            submitting = false;
            form.inert = false;
            form.removeAttribute('aria-busy');
        }
    });

    content.addEventListener('click', event => {
        if (!event.target.closest('.delete-confirmation .cancel-link')) return;
        event.preventDefault();
        if (document.body.classList.contains('delete-selected-confirmation')) {
            restore(location.href);
        } else {
            history.back();
        }
    });
}
