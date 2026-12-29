'use strict';

// Keep drafts in this browser. A key identifies the staff account, the
// object (or add page), and, for a dialog, the chain of parent fields.
window.adminDrafts = (() => {
    const active = new Map();
    const validation = new WeakMap();
    let database;

    function open() {
        if (!database) database = new Promise((resolve, reject) => {
            const request = indexedDB.open('shopnews-admin-drafts', 1);
            request.onupgradeneeded = () => {
                request.result.createObjectStore('forms');
                request.result.createObjectStore('files');
            };
            request.onsuccess = () => resolve(request.result);
            request.onerror = request.onblocked = reject;
        });
        return database;
    }

    function read(db, key) {
        return new Promise((resolve, reject) => {
            const tx = db.transaction(['forms', 'files']);
            const data = tx.objectStore('forms').get(key);
            const images = tx.objectStore('files').get(key);
            tx.oncomplete = () => resolve({draft: data.result, files: images.result || {}});
            tx.onabort = reject;
        });
    }

    // Only copy files on selection changes, in the same transaction as the text.
    function write(db, key, draft, files) {
        return new Promise((resolve, reject) => {
            const tx = db.transaction(['forms', 'files'], 'readwrite');
            tx.oncomplete = resolve;
            tx.onabort = reject;
            const forms = tx.objectStore('forms');
            const images = tx.objectStore('files');
            if (draft) {
                forms.put(draft, key);
                if (files) images.put(files, key);
            } else {
                forms.delete(key);
                images.delete(key);
            }
            tx.commit?.();
        });
    }

    function controls(form) {
        const fields = new Map();
        for (const field of form.elements) {
            if (!field.name || !field.matches('input:enabled, select:enabled, textarea:enabled') ||
                field.readOnly || ['hidden', 'password', 'submit', 'button', 'reset', 'image'].includes(field.type) ||
                /password|token|secret|permissions|^(groups|is_staff|is_superuser)$/i.test(field.name)) continue;
            if (field.name === 'is_active' && form.querySelector('[name=username]')) continue;
            if (form.id === 'changelist-form' && !/^form-\d+-/.test(field.name)) continue;
            if (field.closest('.selector') && !field.id.endsWith('_to')) continue;
            if (!fields.has(field.name)) fields.set(field.name, []);
            fields.get(field.name).push(field);
        }
        return fields;
    }

    function value(group) {
        const [field] = group;
        if (field.type === 'file') return Array.from(field.files);
        if (field.type === 'checkbox' || field.type === 'radio') return group.filter(f => f.checked).map(f => f.value);
        if (field.closest('.selector')) return SelectBox.cache[field.id].map(o => o.value);
        if (field.type === 'select-multiple') return Array.from(field.selectedOptions, o => o.value);
        return field.value;
    }

    function same(a, b) {
        return a === b || (Array.isArray(a) && a.length === b?.length && a.every((v, i) => v === b[i]));
    }

    function setValue(group, data) {
        const [field] = group;
        if (field.type === 'file') {
            const transfer = new DataTransfer();
            for (const file of data) transfer.items.add(file);
            field.files = transfer.files;
        } else if (field.type === 'checkbox' || field.type === 'radio') {
            for (const f of group) f.checked = data.includes(f.value);
        } else if (field.closest('.selector')) {
            // Django submits its full cache, including filtered-out choices.
            const base = field.id.slice(0, -3);
            const from = base + '_from';
            const all = SelectBox.cache[from].concat(SelectBox.cache[field.id]);
            SelectBox.cache[from] = all.filter(o => !data.includes(o.value));
            SelectBox.cache[field.id] = all.filter(o => data.includes(o.value));
            SelectFilter.refresh_filtered_selects(base);
            SelectFilter.refresh_filtered_warning(base);
            SelectFilter.refresh_icons(base);
        } else if (field.type === 'select-multiple') {
            for (const option of field.options) option.selected = data.includes(option.value);
        } else {
            if (field.matches('textarea.tinymce')) window.tinymce?.get(field.id)?.resetContent(data);
            // TinyMCE may normalize the markup while resetting the editor.
            field.value = data;
        }
        field.dispatchEvent(new Event('input', {bubbles: true}));
        field.dispatchEvent(new Event('change', {bubbles: true}));
    }

    async function attach(root) {
        const user = document.getElementById('admin-navigation').dataset.user;
        const previous = validation.get(root);
        validation.delete(root);
        const form = root.querySelector('form.stock-form[method=post], #changelist-form, .change-form form[method=post]');
        if (!form || !user || active.has(form) || form.elements.namedItem('set-password')) return;
        const fields = controls(form);
        if (!fields.size) return;
        const path = root.dataset.draftPath || location.pathname;
        const key = [user, path];
        // Các phiếu mới có chung đường dẫn, nhưng mỗi đơn phải có bản nháp riêng.
        const order = form.querySelector('select[name=order]:disabled');
        if (form.id === 'returnrequest_form' && order) key.push(order.value);
        if (form.id === 'changelist-form') {
            // Formset indexes can point to different rows after sorting.
            key.push(Array.from(form.querySelectorAll('input[name^="form-"][name$="-id"]'), f => f.value));
        }
        const initial = Object.fromEntries(Array.from(fields, ([name, group]) => [name, value(group)]));
        const baseline = previous || initial;
        // File inputs always start empty. Compare the existing upload's URL
        // if a draft would replace it, without storing the server image.
        const uploads = {};
        for (const [name, [field]] of fields) {
            if (field.type === 'file') uploads[name] = field.closest('.file-upload')?.querySelector('a')?.pathname || '';
        }
        const stock = form.elements.namedItem('expected_stock')?.value;
        const notice = document.createElement('div');
        notice.hidden = true;
        notice.className = 'draft-notice';
        const status = document.createElement('span');
        status.setAttribute('role', 'status');
        const restore = document.createElement('button');
        restore.type = 'button';
        restore.hidden = true;
        restore.textContent = 'Dùng bản nháp';
        const discard = document.createElement('button');
        discard.type = 'button';
        discard.textContent = 'Bỏ bản nháp';
        notice.append(status, restore, discard);
        form.prepend(notice);

        let db, pending = false, applying = false, storedFiles = {};
        function show(text) {
            notice.hidden = !text;
            if (status.textContent !== text) status.textContent = text;
        }
        function failed() {
            discard.hidden = !db;
            show('Không thể lưu hoặc đọc bản nháp. Hãy kiểm tra dung lượng và quyền lưu dữ liệu của trình duyệt.');
        }
        function apply(values) {
            applying = true;
            try {
                for (const [name, group] of fields) {
                    if (Object.hasOwn(values, name) && !same(value(group), values[name])) setValue(group, values[name]);
                }
            } finally {
                applying = false;
            }
        }
        function flush() {
            if (!pending || !db || !restore.hidden) return;
            pending = false;
            const values = {}, originals = {}, files = {}, replaced = {};
            let filesChanged = false;
            for (const [name, group] of fields) {
                const current = value(group);
                if (group[0].type === 'file') {
                    files[name] = current;
                    if (current.length) replaced[name] = uploads[name];
                    if (!same(current, storedFiles[name] || [])) filesChanged = true;
                } else if (!same(current, baseline[name])) {
                    values[name] = current;
                    originals[name] = baseline[name];
                }
            }
            const changed = Object.keys(values).length || Object.values(files).some(list => list.length);
            const draft = changed ? {values, originals, stock, replaced} : null;
            write(db, key, draft, filesChanged ? files : null).then(() => {
                storedFiles = files;
                show(changed ? 'Đã lưu nháp trên trình duyệt này' : '');
            }, failed);
        }
        function schedule(event) {
            if (applying || !active.has(form)) return;
            if (event.type === 'input' && event.target.type === 'file') return;
            if (event.target.name && !fields.has(event.target.name) && !event.target.closest('.selector')) return;
            pending = true;
            // A tab can disappear before a timer or pagehide write commits.
            // Start persisting the edit in the same event as the input.
            flush();
        }
        const listeners = new AbortController();
        const options = {signal: listeners.signal};
        form.addEventListener('input', schedule, options);
        form.addEventListener('change', schedule, options);
        // Django's shortcuts and two-column selector also change values
        // programmatically, without native input events.
        for (const type of ['click', 'dblclick', 'keyup']) {
            form.addEventListener(type, event => {
                if (event.target.closest('.selector, .datetimeshortcuts')) schedule(event);
            }, options);
        }
        if (form.querySelector('.datetimeshortcuts')) {
            for (const box of document.querySelectorAll('.calendarbox, .clockbox')) {
                box.addEventListener('click', schedule, options);
            }
        }
        function resolveConflict() {
            if (restore.hidden) return;
            for (const child of form.children) child.inert = false;
            restore.hidden = true;
        }
        discard.addEventListener('click', () => {
            if (!confirm('Bỏ bản nháp và đưa biểu mẫu về dữ liệu ban đầu?')) return;
            resolveConflict();
            apply(baseline);
            pending = false;
            storedFiles = {};
            write(db, key).then(() => show(''), failed);
        });
        active.set(form, {key, baseline, flush, stop() {
            listeners.abort();
            active.delete(form);
        }});
        try {
            const connection = await open();
            const {draft, files} = await read(connection, key);
            if (!active.has(form)) return;
            db = connection;
            storedFiles = files;
            if (previous) {
                // Use Django's bound values, including cleared invalid files.
                pending = true;
            } else if (draft) {
                const changes = {...draft.values, ...files};
                for (const [name, group] of fields) {
                    if (!same(value(group), initial[name])) delete changes[name];
                }
                const conflict = draft.stock !== stock ||
                    Object.entries(draft.replaced || {}).some(([name, old]) => uploads[name] !== old) ||
                    (!path.endsWith('/add/') &&
                        Object.entries(draft.originals).some(([name, old]) => !same(initial[name], old)));
                if (conflict) {
                    // Resolve this before accepting edits so neither version
                    // can silently overwrite the other.
                    for (const child of form.children) child.inert = child !== notice;
                    show('Dữ liệu đã thay đổi trên máy chủ. Chọn dùng bản nháp hoặc bỏ nháp để giữ dữ liệu mới.');
                    restore.hidden = false;
                    // Reload can return to a scroll position far below the notice.
                    notice.tabIndex = -1;
                    notice.focus();
                    restore.onclick = () => {
                        resolveConflict();
                        apply(changes);
                        pending = true;
                        flush();
                    };
                } else {
                    apply(changes);
                    show('Đã khôi phục bản nháp từ trình duyệt này');
                }
            }
            flush();
        } catch {
            failed();
        }
    }

    function detach(root, invalid) {
        for (const [form, state] of active) {
            if (!root.contains(form)) continue;
            state.flush();
            if (invalid) validation.set(root, state.baseline);
            state.stop();
        }
    }
    function saved(form) {
        const user = document.getElementById('admin-navigation').dataset.user;
        const state = active.get(form);
        state?.stop();
        const path = form.closest('.related-body')?.dataset.draftPath || location.pathname;
        const key = state?.key || (path.endsWith('/delete/') && [user, path.replace(/delete\/$/, 'change/')]);
        if (key) open().then(db => write(db, key)).catch(() => {
            const warning = document.createElement('p');
            warning.className = 'errornote';
            warning.setAttribute('role', 'alert');
            warning.textContent = 'Đã lưu trên máy chủ nhưng không xóa được bản nháp trong trình duyệt.';
            document.getElementById('content-start').before(warning);
        });
    }
    function flushAll() {
        for (const state of active.values()) state.flush();
    }
    window.addEventListener('pagehide', flushAll);
    document.addEventListener('visibilitychange', () => {
        if (document.hidden) flushAll();
    });
    return {attach, detach, saved};
})();
