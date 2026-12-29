'use strict';

{
    const filterKey = 'django.admin.filtersState';

    function initFilters(content) {
        const filters = JSON.parse(sessionStorage.getItem(filterKey) || '{}');
        for (const group of content.querySelectorAll('details[data-filter-title]')) {
            const title = group.dataset.filterTitle;
            if (Object.hasOwn(filters, title)) group.open = filters[title];
            group.addEventListener('toggle', () => {
                filters[title] = group.open;
                sessionStorage.setItem(filterKey, JSON.stringify(filters));
            });
        }
    }

    // Django's Actions() installs document and pageshow listeners per call.
    // Bind to the current form so removed rows can be collected after each swap.
    function initActions() {
        const form = document.getElementById('changelist-form');
        const toggle = form?.querySelector('#action-toggle');
        if (!toggle) return;

        const rows = Array.from(form.querySelectorAll('input.action-select'));
        let lastIndex = -1;
        let edited = false;

        function update(across = false) {
            let sel = 0;
            for (const row of rows) {
                row.closest('tr').classList.toggle('selected', row.checked);
                if (row.checked) sel++;
            }
            toggle.checked = sel === rows.length;
            for (const bar of form.querySelectorAll('.actions')) {
                const counter = bar.querySelector('.action-counter');
                if (!counter) continue;
                const message = '%(sel)s of %(cnt)s selected';
                counter.textContent = interpolate(ngettext(message, message, sel), {sel, cnt: rows.length}, true);
                counter.classList.toggle('hidden', across);
                bar.querySelector('.select-across').value = across ? '1' : '0';
                bar.querySelector('.question')?.classList.toggle('hidden', across || !toggle.checked);
                bar.querySelector('.all')?.classList.toggle('hidden', !across);
                bar.querySelector('.clear')?.classList.toggle('hidden', !across);
            }
        }

        form.addEventListener('click', event => {
            const target = event.target;
            if (target === toggle || target.closest('.actions .clear a')) {
                if (target !== toggle) event.preventDefault();
                for (const row of rows) row.checked = target === toggle && toggle.checked;
                update();
            } else if (target.closest('.actions .question a')) {
                event.preventDefault();
                update(true);
            } else if (target.matches('input.action-select')) {
                const index = rows.indexOf(target);
                if (event.shiftKey && lastIndex !== -1) {
                    for (let i = Math.min(index, lastIndex); i <= Math.max(index, lastIndex); i++) {
                        rows[i].checked = target.checked;
                    }
                }
                lastIndex = index;
                update();
            }
        });
        form.addEventListener('change', event => {
            if (event.target.closest('tbody') && !event.target.matches('.action-select')) edited = true;
        });
        form.addEventListener('submit', event => {
            let message;
            if (event.submitter?.name === 'index' && edited) {
                message = gettext('You have unsaved changes on individual editable fields. If you run an action, your unsaved changes will be lost.');
            } else if (event.submitter?.name === '_save' && form.querySelector('[name=action]').value) {
                message = edited
                    ? gettext('You have selected an action, but you haven’t saved your changes to individual fields yet. Please click OK to save. You’ll need to re-run the action.')
                    : gettext('You have selected an action, and you haven’t made any changes on individual fields. You’re probably looking for the Go button rather than the Save button.');
            }
            if (message && !confirm(message)) event.preventDefault();
        });
        return update;
    }

    let syncSelection;
    function initList({target}) {
        if (target.id !== 'content-start') return;
        syncSelection = initActions();
        syncSelection?.();
        initFilters(target);
    }
    document.addEventListener('admin:mount', initList);
    document.addEventListener('htmx:afterSwap', initList);
    document.addEventListener('admin:unmount', () => { syncSelection = null; });
    window.addEventListener('pageshow', () => syncSelection?.());
}
