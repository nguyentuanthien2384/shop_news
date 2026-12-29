'use strict';

{
    const editorSrc = document.getElementById('admin-forms').dataset.editor;
    let editorScript;

    // Keep the edit form and its unsaved files in place while viewing an upload.
    document.addEventListener('click', event => {
        const link = event.target.closest('.file-upload a[href], .readonly a[href]');
        const root = link?.closest('.related-dialog, #content-start');
        if (!root || link.origin !== location.origin || !/\.(jpe?g|webp|gif|png)$/i.test(link.pathname) ||
            event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        const dialog = document.createElement('dialog');
        dialog.className = 'upload-preview';
        dialog.setAttribute('aria-label', 'Xem ảnh');
        const image = new Image();
        image.src = link.href;
        image.alt = link.textContent;
        const close = document.createElement('button');
        close.type = 'button';
        close.textContent = 'Đóng';
        close.addEventListener('click', () => dialog.close());
        dialog.addEventListener('close', () => dialog.remove());
        dialog.append(image, close);
        root.append(dialog);
        dialog.showModal();
    }, true);

    // Only pages with a rich-text field need TinyMCE. Use the configuration
    // rendered on that specific textarea by django-tinymce.
    async function initEditor(field, draftReady) {
        if (!editorScript) {
            editorScript = new Promise((resolve, reject) => {
                const script = document.createElement('script');
                script.src = editorSrc;
                script.onload = resolve;
                script.onerror = reject;
                document.head.append(script);
            });
        }
        try {
            await Promise.all([editorScript, draftReady]);
            if (!field.isConnected) return;
            const options = JSON.parse(field.dataset.mceConf);
            delete options.selector;
            // Menus outside a native modal are inert. Keep this editor's
            // auxiliary UI inside the same dialog, separate from the draft.
            const dialog = field.closest('.related-dialog');
            const existing = new Set(document.querySelectorAll('body > .tox-tinymce-aux'));
            const [editor] = await tinymce.init({...options, target: field});
            if (!editor || !field.isConnected) return;
            let lastHTML = editor.getContent();
            editor.on('input change Undo Redo SetContent ExecCommand', () => {
                const html = editor.getContent();
                if (html === lastHTML || !field.isConnected) return;
                lastHTML = field.value = html;
                field.dispatchEvent(new Event('input', {bubbles: true}));
            });
            if (dialog && field.isConnected) {
                for (const node of document.querySelectorAll('body > .tox-tinymce-aux')) {
                    if (!existing.has(node)) dialog.append(node);
                }
            }
        } catch {
            if (!field.isConnected) return;
            editorScript = null;
            window.tinymce?.get(field.id)?.remove();
            field.hidden = false;
            field.style.display = '';
            const warning = document.createElement('p');
            warning.className = 'help';
            warning.textContent = 'Không tải được trình soạn thảo. Bạn có thể chỉnh sửa mã HTML trực tiếp.';
            field.before(warning);
        }
    }

    // Django registers permanent Escape handlers for each calendar and clock.
    // Keep one set of shortcuts and point them at the current form's inputs.
    const dates = window.DateTimeShortcuts;
    window.removeEventListener('load', dates.init);
    const widgets = [
        {selector: '.vDateField', inputs: dates.calendarInputs, add: dates.addCalendar, close: dates.dismissCalendar, links: []},
        {selector: '.vTimeField', inputs: dates.clockInputs, add: dates.addClock, close: dates.dismissClock, links: []},
    ];

    function initDates(root) {
        dates.timezoneOffset = -new Date().getTimezoneOffset() * 60 - Number(document.body.dataset.adminUtcOffset);
        for (const {selector, inputs, add, links} of widgets) {
            root.querySelectorAll(selector).forEach(input => {
                const index = inputs.indexOf(null);
                if (index !== -1) {
                    inputs[index] = input;
                    input.after(links[index]);
                } else {
                    add(input);
                    links.push(input.nextElementSibling);
                }
                dates.addTimezoneWarning(input);
            });
        }
    }

    function releaseWidgets(root, validation = false) {
        window.adminDrafts.detach(root, validation);
        for (const field of root.querySelectorAll('textarea.tinymce')) {
            window.tinymce?.get(field.id)?.remove();
        }
        for (const {inputs, close, links} of widgets) {
            links.forEach((link, index) => {
                if (!root.contains(link)) return;
                close(index);
                link.remove();
                inputs[index] = null;
            });
        }
        for (const select of root.querySelectorAll('.selector select')) delete SelectBox.cache[select.id];
    }

    document.addEventListener('htmx:beforeSwap', event => {
        const root = event.target;
        if (event.defaultPrevented || event.detail.target !== root || !root.matches('#content-start, .related-body')) return;
        // The browser cannot repopulate a file input from the HTML returned
        // by Django. Keep a valid local selection if another field failed.
        const {requestConfig, pathInfo} = event.detail;
        if (requestConfig.verb === 'post' && (root.id !== 'content-start' || pathInfo.responsePath === location.pathname + location.search)) {
            const form = requestConfig.elt;
            for (const input of form.querySelectorAll('input[type=file]')) {
                if (!input.files.length) continue;
                root.addEventListener('htmx:afterSwap', () => {
                    const field = document.getElementById(input.id);
                    if (field?.form?.id === form.id && field.form.querySelector('.errornote') &&
                        !field.closest('.form-row.errors')) field.files = input.files;
                }, {once: true});
            }
        }
        releaseWidgets(root, requestConfig.verb === 'post');
        if (root.id === 'content-start') window.dismissChildPopups();
    });

    function initForm(root) {
        if (!root.closest('.change-form')) {
            window.adminDrafts.attach(root);
            return;
        }
        for (const select of root.querySelectorAll('select.selectfilter, select.selectfilterstacked')) {
            SelectFilter.init(select.id, select.dataset.fieldName, Number(select.dataset.isStacked));
        }
        initDates(root);
        django.jQuery(root).find('.related-widget-wrapper select').trigger('change');
        const draftReady = window.adminDrafts.attach(root);
        for (const field of root.querySelectorAll('textarea.tinymce[data-mce-conf]')) {
            initEditor(field, draftReady);
        }
        if (root.id === 'content-start' && location.pathname.endsWith('/add/')) {
            const first = Array.from(root.querySelectorAll('#content-main form :is(input, textarea, select, button):enabled'))
                .find(input => input.offsetParent);
            first?.focus({preventScroll: true});
        }
    }

    document.addEventListener('admin:mount', ({target}) => initForm(target));
    document.addEventListener('admin:unmount', ({target}) => {
        releaseWidgets(target);
        window.dismissChildPopups();
    });
    document.addEventListener('htmx:afterSettle', ({target}) => {
        if (target.matches('#content-start, .related-body')) initForm(target);
    });
    document.addEventListener('close', ({target}) => {
        if (target.matches('.related-dialog')) releaseWidgets(target);
    }, true);
}
