'use strict';

if (window.htmx && window.HTMLDialogElement) {
    let listPaths;
    let sequence = 0;

    // Keep the native select. Offer a searchable list when Django also grants
    // access to the model's changelist. An app can have its own Category model.
    function addLookups(root) {
        for (const wrapper of root.querySelectorAll('.related-widget-wrapper[data-model-ref]')) {
            if (!wrapper.querySelector('select:enabled') || wrapper.querySelector('.related-choose')) continue;
            let link = wrapper.querySelector('.add-related, [data-href-template]');
            if (!link) {
                // Multi-select fields can lack an Add link for view-only access.
                const matches = document.querySelectorAll('#nav-sidebar .model-' + CSS.escape(wrapper.dataset.modelRef) + ' th a');
                if (matches.length !== 1) continue;
                link = matches[0];
            }
            const url = new URL(link.dataset.hrefTemplate || link.href, location.href);
            url.pathname = url.pathname.replace(/\/(add|__fk__\/(change|delete))\/$/, '/');
            if (!listPaths.has(url.pathname)) continue;
            const button = document.createElement('button');
            button.type = 'button';
            button.className = 'related-choose';
            button.textContent = 'Tìm và chọn';
            button.dataset.url = url.href;
            button.setAttribute('aria-haspopup', 'dialog');
            wrapper.append(button);
        }
    }

    // Django's horizontal selector serializes its cache, not just visible options.
    function applyChoice(field, {action, value, new_value, obj}) {
        const id = new_value ?? value;
        if (field.matches('input')) {
            const many = field.classList.contains('vManyToManyRawIdAdminField');
            const values = many && field.value ? field.value.split(',') : [];
            field.value = [...new Set([...values, id])].join(',');
        } else if (field.closest('.selector')) {
            const base = field.id.replace(/_from$/, '');
            const from = base + '_from';
            const to = base + '_to';
            if (SelectBox.cache_contains(from, id)) SelectBox.delete_from_cache(from, id);
            if (!SelectBox.cache_contains(to, id)) SelectBox.add_to_cache(to, new Option(obj, id));
            SelectFilter.refresh_filtered_selects(base);
            SelectFilter.refresh_filtered_warning(base);
            SelectFilter.refresh_icons(base);
        } else {
            const existing = Array.from(field.options).find(option => option.value === value);
            if (action === 'delete') {
                existing?.remove();
                field.value = '';
            } else {
                const option = existing || new Option(obj, id);
                if (!existing) field.add(option);
                option.value = id;
                option.text = obj;
                option.selected = true;
            }
        }
        field.dispatchEvent(new Event('change', {bubbles: true}));
    }

    // Parent and child may both contain id_name, id_category or a TinyMCE
    // editor. Keep form field names intact for Django and scope DOM references.
    function scopeIds(root, prefix) {
        for (const element of root.querySelectorAll('[id]')) element.id = prefix + element.id;
        for (const attr of ['for', 'aria-describedby', 'aria-labelledby', 'aria-controls']) {
            for (const element of root.querySelectorAll('[' + attr + ']')) {
                const refs = element.getAttribute(attr).split(/\s+/);
                element.setAttribute(attr, refs.map(id => prefix + id).join(' '));
            }
        }
    }

    function openRelated(trigger, field, url) {
        const user = document.getElementById('admin-navigation').dataset.user;
        const dialog = document.getElementById('admin-related-dialog').content.firstElementChild.cloneNode(true);
        const title = dialog.querySelector('h2');
        const panel = dialog.querySelector('.related-body');
        const error = dialog.querySelector('[role=alert]');
        const close = dialog.querySelector('.related-close');
        panel.id = 'related-' + ++sequence;
        title.id = panel.id + '-title';
        title.textContent = trigger.title || 'Tìm và chọn';
        dialog.setAttribute('aria-labelledby', title.id);
        let current = url;
        let pending;

        function fail(message) {
            error.textContent = message;
            error.hidden = false;
        }

        async function load(destination, form) {
            if (pending || destination.origin !== location.origin) return;
            destination.searchParams.set('_popup', '1');
            const method = form ? 'POST' : 'GET';
            pending = method;
            close.disabled = !!form;
            error.hidden = true;
            panel.inert = true;
            panel.setAttribute('aria-busy', 'true');
            try {
                await htmx.ajax(method, destination.href, {
                    source: form || dialog, target: panel, push: 'false',
                    swap: 'innerHTML ignoreTitle:true', headers: {'X-Admin-Related': '1'},
                });
            } catch {
                if (dialog.open) fail(form ? 'Chưa xác nhận được kết quả lưu. Hãy kiểm tra lại trước khi gửi lần nữa.'
                    : 'Không tải được dữ liệu. Hãy kiểm tra kết nối và thử lại.');
            } finally {
                pending = null;
                panel.inert = false;
                close.disabled = false;
                panel.removeAttribute('aria-busy');
                if (dialog.open) {
                    const focus = panel.querySelector('.errors :is(input,select,textarea), input:not([type=hidden]):enabled');
                    (focus || close).focus({preventScroll: true});
                }
            }
        }

        panel.addEventListener('htmx:beforeSwap', event => {
            const {xhr, serverResponse, shouldSwap} = event.detail;
            const page = new DOMParser().parseFromString(serverResponse, 'text/html');
            const result = page.getElementById('django-admin-popup-response-constants');
            if (shouldSwap && result && pending === 'POST') {
                event.preventDefault();
                window.adminDrafts.saved(event.detail.requestConfig.elt);
                applyChoice(field, JSON.parse(result.dataset.popupResponse));
                dialog.close();
                return;
            }
            const fragment = page.getElementById('content');
            if (!shouldSwap || !fragment || page.querySelector('meta[name=admin-related-user]')?.content !== user) {
                event.preventDefault();
                fail('Không thể mở dữ liệu liên quan. Hãy kiểm tra phiên đăng nhập và quyền truy cập. Nội dung đang nhập vẫn được giữ lại.');
                return;
            }
            current = new URL(xhr.responseURL);
            const parent = field.closest('.related-body')?.dataset.draftPath || location.pathname;
            panel.dataset.draftPath = parent + '|' + field.name + '|' + current.pathname;
            const heading = fragment.querySelector('h1');
            title.textContent = heading?.textContent || trigger.title || 'Tìm và chọn';
            heading?.remove();
            fragment.querySelectorAll('script').forEach(script => script.remove());
            const notice = fragment.querySelector('form > div > .errornote');
            if (notice) notice.textContent = 'Vui lòng kiểm tra các trường được đánh dấu bên dưới.';
            const search = fragment.querySelector('.related-choices input[name=q]');
            if (search) search.placeholder = 'Nhập từ khóa tìm kiếm';
            if (field.matches('select')) {
                const selected = new Set(field.closest('.selector')
                    ? SelectBox.cache[field.id.replace(/_from$/, '_to')].map(item => item.value)
                    : Array.from(field.selectedOptions, option => option.value));
                for (const choice of fragment.querySelectorAll('[data-popup-opener]')) {
                    if (!selected.has(choice.dataset.popupOpener)) continue;
                    choice.setAttribute('aria-current', 'true');
                    choice.querySelector('strong').textContent = 'Đã chọn';
                }
            }
            scopeIds(fragment, panel.id + '-');
            panel.classList.toggle('change-form', page.body.classList.contains('change-form'));
            event.detail.serverResponse = fragment.innerHTML;
            panel.scrollTop = 0;
        });

        panel.addEventListener('submit', event => {
            event.preventDefault();
            const form = event.target;
            if (form.method === 'get') {
                const search = new URL(current);
                search.search = new URLSearchParams(new FormData(form));
                load(search);
            } else if (form.querySelector('input[name=_popup]')) {
                for (const editor of form.querySelectorAll('textarea.tinymce')) window.tinymce?.get(editor.id)?.save();
                load(new URL(form.getAttribute('action') || current, current), form);
            }
        });
        panel.addEventListener('click', event => {
            const choice = event.target.closest('[data-popup-opener]');
            if (choice) {
                applyChoice(field, {value: choice.dataset.popupOpener, obj: choice.querySelector('span').textContent});
                dialog.close();
                return;
            }
            const link = event.target.closest('a[href]');
            if (!link || link.getAttribute('href') === '#' && !link.matches('.cancel-link')) return;
            event.preventDefault();
            if (link.matches('.cancel-link, .closelink')) dialog.close();
            else if (link.closest('.related-choices')) load(new URL(link.getAttribute('href'), current));
        });
        close.addEventListener('click', () => dialog.close());
        dialog.addEventListener('cancel', event => {
            if (pending === 'POST') event.preventDefault();
        });
        dialog.addEventListener('close', () => {
            if (pending === 'GET') htmx.trigger(dialog, 'htmx:abort');
            dialog.remove();
            trigger.focus({preventScroll: true});
        });
        document.body.append(dialog);
        dialog.showModal();
        load(url);
    }

    // Intercept before Django's delegated popup listener on body.
    document.addEventListener('click', event => {
        const trigger = event.target.closest('.related-widget-wrapper-link, .related-lookup, .related-choose');
        if (!trigger) return;
        const field = trigger.matches('.related-lookup')
            ? trigger.parentElement.querySelector('input')
            : trigger.closest('.related-widget-wrapper')?.querySelector('select');
        const href = trigger.dataset.url || trigger.getAttribute('href');
        if (!field || !href) return;
        event.preventDefault();
        event.stopPropagation();
        openRelated(trigger, field, new URL(href, location.href));
    }, true);

    document.addEventListener('admin:mount', ({target}) => {
        listPaths = new Set(Array.from(document.querySelectorAll('#nav-sidebar th a'), a => a.pathname));
        addLookups(target);
    });
    document.addEventListener('htmx:afterSettle', ({target}) => {
        if (target.matches('#content-start, .related-body')) addLookups(target);
    });
    document.addEventListener('htmx:beforeSwap', event => {
        if (event.target.id !== 'content-start' || event.defaultPrevented) return;
        for (const dialog of document.querySelectorAll('.related-dialog[open]')) dialog.close();
    });
}
