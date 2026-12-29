import Alpine from 'alpinejs';
import Swiper from 'swiper';
import { Navigation, A11y, Mousewheel } from 'swiper/modules';

function priceDigits(value) {
    const text = value.trim();
    if (!text) return '';
    const match = text.match(/^(\d+|\d{1,3}(?:\.\d{3}){1,3})\s*[đ₫]?$/i);
    const digits = match?.[1].replaceAll('.', '');
    return digits && digits.length <= 10 ? digits : null;
}

function displayPrice(value) {
    const digits = priceDigits(value);
    if (digits === null) return value;
    return digits ? Number(digits).toLocaleString('vi-VN') + 'đ' : '';
}

Alpine.data('filters', () => ({
    mobile: matchMedia('(max-width: 899px)'),
    displayPrice,
    choicesChanged: false,
    appliedPrice: {},
    counts: {},
    category: '',
    counting: false,
    countFailed: false,
    low: '',
    high: '',
    error: '',
    init() {
        const panel = this.$el.querySelector('.filters');
        this.readCounts(panel);
        this.error = panel.querySelector('#price-error').textContent;
        const sort = this.$el.querySelector('#sort-form');
        for (const name of ['minPrice', 'maxPrice']) {
            this.appliedPrice[name] = sort.elements[name]?.value || '';
        }
        this.sync = event => {
            if (event) this.resetDraft();
            if (panel.matches(':modal')) panel.close();
            // Set the layout before scroll restoration, without focusing the first filter.
            panel.open = !this.mobile.matches;
        };
        this.sync();
        this.mobile.addEventListener('change', this.sync);
    },
    readCounts(panel) {
        const radios = panel.querySelectorAll('[name=category]');
        this.appliedCounts = Object.fromEntries([...radios].map(input => [input.value, input.dataset.total]));
        this.counts = this.appliedCounts;
        this.category = panel.querySelector('[name=category]:checked').value;
    },
    get viewLabel() {
        const count = this.counts[this.category];
        if (this.counting || this.countFailed || this.error || count == null) return 'Xem sản phẩm';
        return `Xem ${count} sản phẩm`;
    },
    cancelPreview() {
        clearTimeout(this.timer);
        this.preview?.abort();
        this.counting = this.countFailed = false;
    },
    resetDraft() {
        this.cancelPreview();
        const form = this.$refs.form;
        form.reset();
        form.elements.keyword.disabled = false;
        this.counts = this.appliedCounts;
        this.category = form.elements.category.value;
        this.low = form.elements.minPrice.defaultValue;
        this.high = form.elements.maxPrice.defaultValue;
        this.error = '';
        this.choicesChanged = false;
    },
    clearFilters() {
        const form = this.$refs.form;
        for (const input of form.querySelectorAll('[type=radio], [type=checkbox]')) {
            input.checked = input.value === '';
        }
        form.elements.keyword.disabled = Boolean(form.elements.keyword.value);
        this.low = this.high = '';
        this.changeChoice();
    },
    editPrice(input) {
        // Chọn phần số để người mua có thể gõ đè hoặc dán giá mới.
        input.value = priceDigits(input.value) ?? input.value;
        input.select();
        return input.value;
    },
    matchesPrice(low, high) {
        return priceDigits(this.low) === low && priceDigits(this.high) === high;
    },
    get filtersChanged() {
        return this.choicesChanged || !this.matchesPrice(this.appliedPrice.minPrice, this.appliedPrice.maxPrice);
    },
    choosePrice(low, high) {
        const clear = this.matchesPrice(low, high);
        this.low = clear ? '' : displayPrice(low);
        this.high = clear ? '' : displayPrice(high);
        this.changeFilters();
    },
    changeChoice(name) {
        const form = this.$refs.form;
        const choices = form.querySelectorAll('[type=checkbox], [type=radio]');
        this.choicesChanged = form.elements.keyword.disabled ||
            [...choices].some(input => input.checked !== input.defaultChecked);
        this.category = form.elements.category.value;
        // Một lần đếm đã có kết quả cho tất cả danh mục.
        if (this.mobile.matches && name === 'category') return;
        this.changeFilters();
    },
    sortProducts(select) {
        // Nếu đang chờ tự lọc, gửi cả lựa chọn mới và thứ tự trong cùng yêu cầu.
        if (!this.mobile.matches && this.filtersChanged && this.validPrice()) {
            const form = this.$refs.form;
            form.elements.order.value = select.value;
            form.elements.order.disabled = select.value === 'newest';
            form.requestSubmit();
        } else {
            select.form.requestSubmit();
        }
    },
    changeFilters(delay = 180) {
        this.cancelPreview();
        this.error = '';
        // Bỏ phản hồi cũ ngay khi bắt đầu chờ lựa chọn tiếp theo.
        if (this.$refs.form.classList.contains('htmx-request')) window.htmx.trigger('#catalog', 'htmx:abort');
        if (!this.filtersChanged) {
            this.counts = this.appliedCounts;
            return;
        }
        this.counting = this.mobile.matches;
        this.timer = setTimeout(() => {
            if (!this.validPrice()) {
                this.counting = false;
                return;
            }
            if (this.mobile.matches) this.previewCounts();
            else this.$refs.form.requestSubmit();
        }, delay);
    },
    async previewCounts() {
        const form = this.$refs.form;
        const params = new FormData(form);
        this.normalizeFilters(params);
        const url = new URL(form.action);
        url.search = new URLSearchParams(params);
        const controller = this.preview = new AbortController();
        try {
            const response = await fetch(url, {
                headers: { 'HX-Request': 'true', 'HX-Target': 'filter-counts' },
                signal: controller.signal,
            });
            if (!response.ok) throw new Error('Không đếm được sản phẩm');
            const counts = await response.json();
            if (!controller.signal.aborted) this.counts = counts;
        } catch {
            // Vẫn có thể gửi bộ lọc khi không tải được số lượng xem trước.
            if (!controller.signal.aborted) this.countFailed = true;
        } finally {
            if (!controller.signal.aborted) this.counting = false;
        }
    },
    syncFilters(source) {
        // Django đã cập nhật danh mục và các điều kiện trong biểu mẫu sắp xếp.
        const sort = this.$root.querySelector('#sort-form');
        const form = this.$refs.form;
        const params = Object.fromEntries(new FormData(sort));
        form.action = sort.getAttribute('action');
        form.elements.keyword.value = params.keyword || '';
        for (const input of form.querySelectorAll('[type=checkbox], [name=planting], [name=difficulty]')) {
            input.defaultChecked = (params[input.name] || '') === input.value;
        }
        for (const name of ['minPrice', 'maxPrice']) {
            this.appliedPrice[name] = params[name] || '';
            form.elements[name].defaultValue = displayPrice(this.appliedPrice[name]);
        }
        this.readCounts(form);
        // Giữ thanh điều hướng và ô tìm kiếm khi chuyển danh mục.
        const search = document.querySelector('[data-live-catalog] input[name=keyword]');
        if (search && search.form.action !== sort.action) {
            search.form.action = sort.action;
            search.placeholder = this.category ? 'Tìm trong danh mục...' : 'Tìm kiếm sản phẩm (ví dụ: Lưỡi Hổ, Cây Sen, Trầu Bà...)';
            for (const link of document.querySelectorAll('#site-header [name=categories] a')) {
                if (this.category && link.href === sort.action) link.setAttribute('aria-current', 'true');
                else link.removeAttribute('aria-current');
            }
        }
        // Giữ con trỏ và phần số đang nhập sau mỗi lần tự lọc.
        if (source === form && !this.mobile.matches) {
            this.choicesChanged = false;
            return;
        }
        this.resetDraft();
        if (this.$refs.panel.matches(':modal')) this.$refs.panel.close();
    },
    prepareFilters({ detail }) {
        const category = detail.elt.querySelector('[name=category]:checked');
        detail.path = new URL(category.dataset.url, location.href).pathname;
        this.normalizeFilters(detail.formData);
    },
    normalizeFilters(formData) {
        formData.delete('category');
        if (!formData.get('keyword')) formData.delete('keyword');
        if (!formData.get('planting')) formData.delete('planting');
        if (!formData.get('difficulty')) formData.delete('difficulty');
        for (const [name, price] of [['minPrice', this.low], ['maxPrice', this.high]]) {
            const value = priceDigits(price);
            if (value) formData.set(name, value);
            else formData.delete(name);
        }
    },
    validPrice() {
        const low = priceDigits(this.low);
        const high = priceDigits(this.high);
        if (low === null || high === null) {
            this.error = 'Vui lòng nhập số tiền từ 0 đến 9.999.999.999đ.';
        } else if (low && high && Number(low) > Number(high)) {
            this.error = 'Giá đến phải lớn hơn hoặc bằng giá từ.';
        } else {
            this.error = '';
        }
        return !this.error;
    },
    submitFilters(event) {
        this.cancelPreview();
        const valid = this.validPrice();
        if (valid && this.filtersChanged) return;
        event.preventDefault();
        event.stopImmediatePropagation();
        if (valid) {
            if (this.mobile.matches) this.$refs.panel.close();
            return;
        }
        this.$refs.prices.open = true;
        this.$refs.form.elements[priceDigits(this.low) === null ? 'minPrice' : 'maxPrice'].focus();
    },
    destroy() {
        this.cancelPreview();
        this.mobile.removeEventListener('change', this.sync);
    },
}));
Alpine.data('productDetail', () => ({
    quantity: 1,
    showBar: false,
    init() {
        if (!this.$refs.mainBuy) return;
        this.observer = new IntersectionObserver(([entry]) => {
            this.showBar = entry.intersectionRatio < 0.85;
        }, { threshold: 0.85 });
        this.observer.observe(this.$refs.mainBuy);
    },
    destroy() {
        this.observer?.disconnect();
    },
    zoom() {
        const dialog = document.querySelector('#product-photo');
        if (!dialog.querySelector('img')) {
            const photo = this.$root.querySelector('.plant-photo img');
            const large = new Image();
            large.alt = photo.alt;
            large.src = photo.src;
            dialog.append(large);
        }
        dialog.showModal();
    },
}));
Alpine.start();

function revealActiveTab() {
    const current = document.querySelector('.chips [aria-current], .news-links [aria-current]');
    if (!current) return;
    const row = current.parentElement;
    const bounds = row.getBoundingClientRect();
    const tab = current.getBoundingClientRect();
    // Only move the horizontal list, never the whole page.
    if (tab.left < bounds.left || tab.right > bounds.right) {
        row.scrollLeft += tab.left - bounds.left - (row.clientWidth - tab.width) / 2;
    }
}

function initRichContent() {
    // TinyMCE can retain a new-tab target when an editor pastes a link.
    for (const link of document.querySelectorAll('main .prose a[target="_blank" i]')) {
        link.removeAttribute('target');
    }
    const index = document.querySelector('.article-index');
    if (!index || !index.hidden) return;
    const headings = [...document.querySelectorAll('.article .prose h2')].filter(h => h.textContent.trim());
    if (headings.length < 3) return;
    const list = index.querySelector('ol');
    headings.forEach((heading, i) => {
        if (!heading.id) {
            let id = 'muc-' + (i + 1);
            while (document.getElementById(id)) id += '-bai-viet';
            heading.id = id;
        }
        const link = document.createElement('a');
        link.href = '#' + encodeURIComponent(heading.id);
        link.textContent = heading.textContent.trim();
        const li = document.createElement('li');
        li.append(link);
        list.append(li);
    });
    index.hidden = false;
}

function searchEls(box) {
    return {
        input: box.querySelector('input[name="keyword"]'),
        panel: box.querySelector('.search-panel'),
        keywords: box.querySelector('.search-keywords'),
        results: box.querySelector('.search-results'),
        loading: box.querySelector('.search-loading'),
        catalogHint: box.querySelector('.search-catalog-hint'),
    };
}

function syncSearchView(box) {
    const { input, keywords, results, loading, catalogHint } = searchEls(box);
    const hasQuery = Boolean(input.value.trim());
    const hasResults = Boolean(results?.firstElementChild);
    if (keywords) keywords.hidden = hasQuery;
    if (results) results.hidden = !hasQuery || !hasResults;
    if (loading) loading.hidden = !hasQuery || hasResults || Boolean(box.dataset.liveCatalog);
    if (catalogHint) catalogHint.hidden = !hasQuery;
}

function getSearchItems(box) {
    const { panel, keywords, results } = searchEls(box);
    if (!panel || panel.hidden) return [];
    if (results && !results.hidden) return [...results.querySelectorAll('a')];
    if (keywords && !keywords.hidden) return [...keywords.querySelectorAll('.search-chip')];
    return [];
}

function clearActiveSearchItem(box) {
    box.querySelectorAll('.is-active').forEach(el => el.classList.remove('is-active'));
    box._activeIndex = -1;
}

function setActiveItem(box, index, { focus = true } = {}) {
    const { input } = searchEls(box);
    const items = getSearchItems(box);
    clearActiveSearchItem(box);
    if (!items.length || index < 0 || index >= items.length) {
        if (focus) input.focus();
        return;
    }
    const target = items[index];
    box._activeIndex = index;
    target.classList.add('is-active');
    target.scrollIntoView({ block: 'nearest' });
    if (focus) target.focus();
}

function openSearch(box) {
    const { input, panel, results } = searchEls(box);
    if (!panel) return;
    if (!box.classList.contains('is-open')) {
        box.classList.add('is-open');
        panel.hidden = false;
    }
    syncSearchView(box);
    if (input.value.trim() && results && !results.firstElementChild && !results.hasAttribute('aria-busy') && !box.dataset.liveCatalog) {
        window.htmx?.trigger(input, 'retrySearch');
    }
}

function closeSearch(box, { focusInput = false } = {}) {
    const { input, panel, results } = searchEls(box);
    if (!panel) return;
    box.classList.remove('is-open');
    panel.hidden = true;
    if (results) results.hidden = true;
    clearActiveSearchItem(box);
    if (focusInput) {
        box._suppressFocus = true;
        input.focus();
        box._suppressFocus = false;
    }
}

document.addEventListener('keydown', e => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k' && !document.querySelector('dialog:modal')) {
        const box = document.querySelector('.search-box');
        if (box) {
            e.preventDefault();
            const { input } = searchEls(box);
            openSearch(box);
            input.focus();
            input.select();
            return;
        }
    }
    if (e.key === 'Escape' && !document.querySelector('dialog:modal')) {
        const menu = e.target.closest('.site-header details[open]') || document.querySelector('.site-header details[open]');
        if (menu) {
            menu.open = false;
            menu.querySelector('summary').focus();
            return;
        }
    }
    const box = e.target.closest('.search-box');
    if (!box) return;
    const { input } = searchEls(box);
    if (e.key === 'Escape') {
        e.preventDefault();
        if (box.classList.contains('is-open')) closeSearch(box, { focusInput: true });
        else if (e.target === input) input.blur();
        return;
    }
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        if (!box.classList.contains('is-open')) openSearch(box);
        const items = getSearchItems(box);
        if (!items.length) return;
        e.preventDefault();
        const current = items.indexOf(e.target);
        const delta = e.key === 'ArrowDown' ? 1 : -1;
        let next;
        if (current === -1) next = delta === 1 ? 0 : items.length - 1;
        else {
            next = current + delta;
            if (next < 0 || next >= items.length) next = -1;
        }
        setActiveItem(box, next, { focus: true });
        return;
    }
    if ((e.key === 'ArrowRight' || e.key === 'ArrowLeft') && e.target.matches('.search-chip')) {
        const items = getSearchItems(box);
        const current = items.indexOf(e.target);
        if (current === -1 || !items.length) return;
        e.preventDefault();
        const delta = e.key === 'ArrowRight' ? 1 : -1;
        setActiveItem(box, (current + delta + items.length) % items.length, { focus: true });
        return;
    }
    if (e.key === 'Enter' && e.target === input) {
        const items = getSearchItems(box);
        const active = box._activeIndex >= 0 ? items[box._activeIndex] : null;
        if (active) {
            e.preventDefault();
            active.click();
        } else {
            closeSearch(box);
        }
        return;
    }
    if (e.target.matches('.search-chip, .search-results a') && !e.ctrlKey && !e.metaKey && !e.altKey && e.key.length === 1) {
        input.focus();
    }
});

document.addEventListener('focusin', e => {
    const box = e.target.closest('.search-box');
    if (!box) return;
    if (e.target.matches('input[name="keyword"]')) {
        if (!box._suppressFocus && !box._openingByPointer && !box.dataset.liveCatalog) openSearch(box);
        return;
    }
    if (e.target.matches('.search-chip, .search-results a')) {
        const items = getSearchItems(box);
        const index = items.indexOf(e.target);
        if (index !== -1) {
            clearActiveSearchItem(box);
            box._activeIndex = index;
            e.target.classList.add('is-active');
        }
    }
});

document.addEventListener('pointerdown', e => {
    const openBox = document.querySelector('.search-box.is-open');
    if (openBox && (e.target.matches('.search-backdrop') || !e.target.closest('.search-box'))) {
        if (e.target.matches('.search-backdrop')) e.preventDefault();
        closeSearch(openBox);
        return;
    }
    const box = e.target.closest('.search-box');
    if (box && !box.classList.contains('is-open') && e.target.closest('input[name="keyword"], button[type="submit"]')) {
        box._openingByPointer = true;
        box.classList.add('is-opening');
    }
});

function clearOpeningState() {
    document.querySelectorAll('.search-box.is-opening').forEach(box => {
        queueMicrotask(() => {
            box._openingByPointer = false;
            box.classList.remove('is-opening');
        });
    });
}
window.addEventListener('pointerup', clearOpeningState);
window.addEventListener('pointercancel', clearOpeningState);

document.addEventListener('mousedown', e => {
    if (e.target.closest('[data-search-move], [data-search-select], [data-search-close]')) {
        e.preventDefault();
    }
});

document.addEventListener('input', e => {
    const box = e.target.closest('.search-box');
    if (!box) return;
    if (!box.dataset.liveCatalog) openSearch(box);
    clearActiveSearchItem(box);
    syncSearchView(box);
});

document.addEventListener('click', e => {
    const clear = e.target.closest('.clear-search');
    if (clear) {
        const input = clear.form.elements.keyword;
        const box = clear.closest('.search-box');
        input.value = '';
        if (box) clearActiveSearchItem(box);
        input.focus();
        input.dispatchEvent(new Event('input', { bubbles: true }));
        return;
    }
    const box = e.target.closest('.search-box');
    if (!box) return;
    if (e.target.matches('input[name="keyword"]')) {
        box._openingByPointer = false;
        box.classList.remove('is-opening');
        openSearch(box);
        return;
    }
    if (e.target.closest('button[type="submit"]') && !box.classList.contains('is-open')) {
        const { input } = searchEls(box);
        if (!input.value.trim()) {
            e.preventDefault();
            box._openingByPointer = false;
            box.classList.remove('is-opening');
            openSearch(box);
            input.focus();
            return;
        }
    }
    const closeBtn = e.target.closest('[data-search-close]');
    if (closeBtn) {
        const { input } = searchEls(box);
        closeSearch(box);
        if (box.contains(document.activeElement) || document.activeElement === input) input.blur();
        return;
    }
    const moveBtn = e.target.closest('[data-search-move]');
    if (moveBtn) {
        if (!box.classList.contains('is-open')) openSearch(box);
        const items = getSearchItems(box);
        if (!items.length) return;
        const step = Number(moveBtn.dataset.searchMove);
        const current = box._activeIndex ?? -1;
        const next = current === -1 ? (step === 1 ? 0 : items.length - 1) : (current + step + items.length) % items.length;
        setActiveItem(box, next, { focus: true });
        return;
    }
    const selectBtn = e.target.closest('[data-search-select]');
    if (selectBtn) {
        const { input } = searchEls(box);
        const items = getSearchItems(box);
        const active = (box._activeIndex >= 0 ? items[box._activeIndex] : null) || box.querySelector('.is-active');
        if (active) active.click();
        else if (input.value.trim()) {
            closeSearch(box);
            input.form.requestSubmit();
        } else if (items.length) {
            items[0].click();
        }
        return;
    }
    const chip = e.target.closest('.search-chip');
    if (chip) {
        const { input, results } = searchEls(box);
        input.value = chip.dataset.searchKeyword;
        clearActiveSearchItem(box);
        if (box.dataset.liveCatalog) {
            closeSearch(box);
            input.form.requestSubmit();
        } else {
            if (results) results.innerHTML = '';
            syncSearchView(box);
            box._suppressFocus = true;
            input.focus();
            box._suppressFocus = false;
            window.htmx?.trigger(input, 'retrySearch');
        }
        return;
    }
    if (e.target.closest('.search-results a')) {
        closeSearch(box);
    }
});

// Save each visit separately without caching the page or its prices.
const tabSelector = '.chips, .news-links';
function savePageView(tabs, details = {}) {
    const pageView = { scroll: window.scrollY, tabsLeft: tabs?.scrollLeft, ...details };
    history.replaceState({ ...history.state, pageView }, '');
}

function scrollToPageStart(selector) {
    const start = document.querySelector(selector);
    if (!start) return;
    const padding = parseFloat(getComputedStyle(document.documentElement).scrollPaddingTop) || 0;
    const from = window.scrollY;
    const distance = start.getBoundingClientRect().top - padding;
    // Lưu điểm đến cho nút Tiến tới ngay cả khi người dùng quay lại giữa lúc cuộn.
    savePageView(document.querySelector(tabSelector), { scroll: from + distance });
    if (Math.abs(distance) < 2 || matchMedia('(prefers-reduced-motion: reduce)').matches) {
        window.scrollTo(0, from + distance);
        return;
    }

    // Nhường quyền cuộn ngay khi người dùng thao tác hoặc chuyển sang trang khác.
    const motion = new AbortController();
    for (const event of ['wheel', 'touchstart', 'pointerdown', 'keydown', 'popstate', 'htmx:beforeHistoryUpdate']) {
        window.addEventListener(event, () => motion.abort(), { passive: true, signal: motion.signal });
    }
    const duration = Math.min(520, 260 + Math.abs(distance) * 0.19);
    let started;
    function step(now) {
        if (motion.signal.aborted) return;
        started ??= now;
        const t = Math.min(1, (now - started) / duration);
        const progress = t * t * (3 - 2 * t);
        window.scrollTo(0, from + distance * progress);
        if (t < 1) requestAnimationFrame(step);
        else motion.abort();
    }
    requestAnimationFrame(step);
    return new Promise(resolve => motion.signal.addEventListener('abort', resolve, { once: true }));
}

// Giữ nguyên các thẻ cũ trong lúc chuẩn bị ảnh cho trang hoặc danh mục mới.
const outgoingProducts = new WeakMap();
async function showProductGrid(previous, grid, pageStart) {
    const stack = document.createElement('div');
    stack.className = 'product-page-stack';
    stack.setAttribute('aria-busy', 'true');
    stack.inert = true;
    if (pageStart) grid.hidden = true;
    else grid.style.visibility = 'hidden';
    grid.before(stack);
    stack.append(previous.grid, grid);
    // Trình duyệt có thể đã giới hạn vị trí cuộn khi trang cuối ngắn hơn.
    if (window.scrollY !== previous.scroll) window.scrollTo(0, previous.scroll);

    const photos = [...grid.querySelectorAll('img')];
    // Khi đổi danh mục nổi bật, chỉ chờ ảnh trong màn hình và giữ tải lười cho các hàng bên dưới.
    const needed = pageStart ? photos : photos.filter(img => {
        const rect = img.getBoundingClientRect();
        return rect.bottom > 0 && rect.top < innerHeight;
    });
    if (pageStart) for (const img of photos) img.loading = 'eager';
    const ready = Promise.allSettled(needed.map(img => img.decode()));
    // Ảnh lỗi hoặc tải quá lâu không được giữ người dùng ở trang cũ.
    let timer;
    const timeout = new Promise(resolve => { timer = setTimeout(resolve, 1500); });
    await Promise.all([pageStart && scrollToPageStart(pageStart), Promise.race([ready, timeout])]);
    clearTimeout(timer);
    if (!stack.isConnected) return;
    grid.hidden = false;
    grid.style.visibility = '';
    if (!matchMedia('(prefers-reduced-motion: reduce)').matches) {
        for (const img of photos) {
            if (!img.complete) {
                img.addEventListener('load', () => img.animate([{ opacity: 0 }, { opacity: 1 }], 180), { once: true });
            }
        }
        const fade = previous.grid.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 150, easing: 'ease-out' });
        await fade.finished.catch(() => {});
    }
    stack.replaceWith(grid);
}

document.addEventListener('htmx:beforeHistoryUpdate', e => {
    const lists = document.querySelectorAll('[data-slider]');
    const tabs = document.querySelector(tabSelector);
    const rememberScroll = lists.length || tabs || document.querySelector('.product-detail');
    // Don't let Back scroll the outgoing page while HTMX fetches the previous one.
    history.scrollRestoration = rememberScroll ? 'manual' : 'auto';
    if (!rememberScroll) return;
    const positions = {};
    for (const list of lists) {
        positions[list.dataset.slider] = list.querySelector('.swiper').swiper?.realIndex ?? 0;
    }
    // Swiper changes its active index before the outgoing headline leaves the screen.
    const headline = e.detail.requestConfig?.elt?.closest('.lead-story .swiper-slide');
    if (headline) positions.headlines = Array.from(headline.parentElement.children).indexOf(headline);
    // Loop mode moves slides in the DOM. Restore the original server order.
    const groups = Array.from(document.querySelectorAll('[data-slider="recommendations"] .swiper-slide'));
    const recommendations = groups.sort((a, b) => a.dataset.swiperSlideIndex - b.dataset.swiperSlideIndex)
        .flatMap(group => Array.from(group.querySelectorAll('.pick'), pick => pick.dataset.productId)).join(',');
    savePageView(tabs, {
        positions, recommendations,
        ticker: document.querySelector('.ticker')?.dataset.articleId,
        category: document.querySelector('.featured-tabs [aria-current]')?.dataset.category,
    });
});

// HTMX replaces history.state before fetching the page on Back/Forward.
let restoringView;
window.addEventListener('popstate', e => {
    restoringView = e.state?.pageView;
}, { capture: true });
document.addEventListener('htmx:historyCacheMiss', e => {
    const saved = restoringView;
    if (!saved) return;
    restoringView = null;
    history.replaceState({ ...history.state, pageView: saved }, '');
    if (saved.category) e.detail.xhr.setRequestHeader('X-Featured-Category', saved.category);
    if (saved.recommendations) {
        e.detail.xhr.setRequestHeader('X-Recommended-Products', saved.recommendations);
    }
    if (saved.ticker) e.detail.xhr.setRequestHeader('X-Featured-Article', saved.ticker);
});
document.addEventListener('htmx:historyRestore', () => {
    if (history.scrollRestoration !== 'manual') return;
    const saved = history.state?.pageView;
    // The restored response already contains the previously selected category.
    requestAnimationFrame(() => {
        const tabs = document.querySelector(tabSelector);
        if (tabs) tabs.scrollLeft = saved?.tabsLeft ?? 0;
        window.scrollTo(0, saved?.scroll ?? 0);
    });
});

// Mouse drags use the same slide positions as Swiper's touch and arrow controls.
function enableProductDrag(swiper) {
    const track = swiper.el;
    const events = new AbortController();
    const { signal } = events;
    let drag;

    function cancel() {
        const moved = drag?.offset != null;
        drag = null;
        if (moved) swiper.slideTo(swiper.activeIndex);
    }

    // Move the offscreen group to the other end and compensate in the same
    // frame, keeping the grabbed product under the cursor across each seam.
    function move(dx) {
        const grid = swiper.snapGrid;
        const last = grid.length - 1;
        if (!(grid[1] > 0)) return cancel();
        let position = -drag.offset - dx;
        // A second flick can start before the first one reaches the edge.
        // Make room early, but only once the opposite slide is out of view.
        const prev = dx > 0 && swiper.activeIndex === 0 && position <= grid[last - 1];
        const next = dx < 0 && swiper.activeIndex === last && position >= grid[1];
        if (prev || next || position < 0 || position > grid[last]) {
            const before = prev || position < 0;
            const shift = before ? grid[1] : -grid[1];
            do {
                swiper.loopFix({ direction: before ? 'prev' : 'next', activeSlideIndex: before ? 0 : last });
                drag.offset -= shift;
                position += shift;
            } while (before ? position < 0 : position > grid[last]);
        }
        swiper.setTranslate(-position);
    }

    track.addEventListener('pointerdown', e => {
        if (e.pointerType !== 'mouse' || e.button !== 0 || swiper.isLocked) return;
        e.preventDefault();
        e.target.setPointerCapture(e.pointerId);
        drag = { id: e.pointerId, x: e.clientX, y: e.clientY, time: e.timeStamp };
    }, { signal });
    track.addEventListener('pointermove', e => {
        if (drag?.id !== e.pointerId) return;
        if (!(e.buttons & 1)) return cancel();
        const dx = e.clientX - drag.x;
        if (drag.offset == null) {
            const dy = e.clientY - drag.y;
            if (Math.hypot(dx, dy) < 5) return;
            // Transfer the release away from the link, even for a single fast move.
            track.setPointerCapture(e.pointerId);
            if (Math.abs(dx) <= Math.abs(dy)) return cancel();
            // Grab an unfinished snap at its visible position, without a jump.
            drag.offset = swiper.getTranslate();
            if (swiper.animating) swiper.transitionEnd(false);
            swiper.setTransition(0);
        }
        move(dx);
    }, { signal });
    track.addEventListener('pointerup', e => {
        if (drag?.id !== e.pointerId) return;
        const start = drag;
        drag = null;
        if (start.offset == null) return;
        const position = -swiper.getTranslate();
        const grid = swiper.snapGrid;
        let target = grid.reduce((best, x, i) =>
            Math.abs(x - position) < Math.abs(grid[best] - position) ? i : best, 0);
        // Count each flick even when the previous snap is still in motion.
        const dx = e.clientX - start.x;
        if (Math.abs(dx) >= 32 && e.timeStamp - start.time < 280) {
            target = dx < 0 ? Math.max(target, swiper.activeIndex + 1) : Math.min(target, swiper.activeIndex - 1);
        }
        swiper.slideTo(Math.max(0, Math.min(target, grid.length - 1)));
    }, { signal });
    track.addEventListener('pointercancel', cancel, { signal });
    track.addEventListener('lostpointercapture', e => {
        if (e.target === track && drag?.id === e.pointerId) cancel();
    }, { signal });
    window.addEventListener('blur', cancel, { signal });
    swiper.once('destroy', () => events.abort());
}

function initSliders(root, positions = {}, deferProducts = false) {
    root.querySelectorAll('[data-slider]').forEach(section => {
        const track = section.querySelector('.swiper');
        if (!track || track.swiper) return;
        const products = section.classList.contains('pick-list');
        if (deferProducts && products) {
            // Product carousels sit below the first screen. Paint the new page
            // first, but restore existing slides synchronously on Back/Forward.
            requestAnimationFrame(() => requestAnimationFrame(() => {
                if (section.isConnected && !track.swiper) startSlider(section, track, positions);
            }));
        } else {
            startSlider(section, track, positions);
        }
    });
}

function startSlider(section, track, positions) {
    const products = section.classList.contains('pick-list');
    const lastSlide = track.querySelectorAll('.swiper-slide').length - 1;
    const loopProducts = products && lastSlide > 0;
    const duration = products ? 280 : 350;
    new Swiper(track, {
        modules: loopProducts ? [Navigation, A11y, Mousewheel] : [Navigation, A11y],
        initialSlide: Math.min(positions[section.dataset.slider] ?? 0, lastSlide),
        rewind: !products,
        // Let WebKit deliver taps on headline links while Swiper handles swipes.
        touchStartPreventDefault: products || !matchMedia('(pointer: coarse)').matches,
        speed: matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : duration,
        ...(loopProducts && {
            loop: true,
            loopPreventsSliding: false,
            simulateTouch: false,
            mousewheel: { enabled: true, forceToAxis: true, thresholdDelta: 6 },
            on: { init: enableProductDrag },
        }),
        spaceBetween: 20,
        navigation: {
            nextEl: section.querySelector('[data-next]'),
            prevEl: section.querySelector('[data-prev]'),
            addIcons: false,
        },
        a11y: {prevSlideMessage: 'Xem trước', nextSlideMessage: 'Xem tiếp'},
    });
}
function initShare(root = document) {
    if (typeof navigator.share !== 'function') return;
    root.querySelectorAll('[data-native-share]').forEach(btn => {
        btn.hidden = false;
    });
}

initSliders(document);
initRichContent();
initShare(document);
document.fonts.ready.then(revealActiveTab);
document.addEventListener('htmx:beforeCleanupElement', e => {
    // The entire track is about to be removed, so skip cleaning its styles.
    e.detail.elt.swiper?.destroy(true, false);
});

// A staff session may have started in another tab after this page loaded.
// Keep the normal link if the staff navigation script isn't available.
window.addEventListener('htmx:confirm', event => {
    const { elt } = event.detail;
    if (!event.defaultPrevented && elt.matches('[data-admin-links] a')) {
        event.preventDefault();
        location.assign(elt.href);
    }
});

const timers = new WeakMap();
function notify(message, retry) {
    const output = document.querySelector('dialog:modal [role=status]') || document.querySelector('#notice');
    output.textContent = message;
    if (retry) {
        const button = document.createElement('button');
        button.textContent = 'Thử lại';
        button.type = 'button';
        button.onclick = () => {
            output.textContent = '';
            retry();
        };
        output.append(button);
    }
    clearTimeout(timers.get(output));
    timers.set(output, setTimeout(() => { output.textContent = ''; }, retry ? 10000 : 3000));
}
// Giữ các nhóm đang mở khi đổi danh mục hoặc điều kiện lọc.
document.addEventListener('htmx:beforeSwap', ({ detail }) => {
    const { target, shouldSwap, requestConfig } = detail;
    if (!shouldSwap) return;
    // A click at the top already has the right scroll position. Let Alpine
    // finish its changes before the browser lays out the incoming page.
    if (target === document.body && detail.boosted && !detail.swapOverride && !detail.pathInfo.anchor &&
        requestConfig.elt.matches('a:not([hx-swap])') && !window.scrollY) {
        detail.swapOverride = 'innerHTML show:none';
    }
    const pager = requestConfig.elt.closest('[data-page-start]');
    if (pager || target.id === 'featured-products') {
        let grid = pager ? pager.previousElementSibling : target.firstElementChild;
        if (grid?.matches('.product-page-stack')) {
            const incoming = grid.lastElementChild;
            grid = incoming.hidden || incoming.style.visibility === 'hidden' ? grid.firstElementChild : incoming;
        }
        if (grid?.matches('.product-grid')) outgoingProducts.set(requestConfig, { grid, scroll: window.scrollY });
        return;
    }
    if (!target.matches('#catalog, #main, #catalog-products')) return;
    const catalog = target.closest('#catalog, #main');
    if (!catalog?.querySelector('.filters')) return;
    const scroll = window.scrollY;
    const tagScroll = catalog.querySelector('.active-filters')?.scrollLeft;
    const groups = [...catalog.querySelectorAll('.filters .filter-group')].map(group => group.open);
    const expanded = catalog.querySelector('.more-categories')?.open;
    target.addEventListener('htmx:afterSwap', () => {
        catalog.querySelectorAll('.filters .filter-group').forEach((group, index) => {
            if (groups[index] !== undefined) group.open = groups[index];
        });
        const more = catalog.querySelector('.more-categories');
        if (expanded && more) more.open = true;
        const tags = catalog.querySelector('.active-filters');
        if (tags && tagScroll) tags.scrollLeft = tagScroll;
        if (window.scrollY !== scroll) window.scrollTo(0, scroll);
    }, { once: true });
});
document.addEventListener('htmx:afterSwap', e => {
    // HTMX provides the swapped element even on history restores, which omit detail.target.
    const node = e.detail.elt;
    if (node === document.body && !document.getElementById('site-header')) return;
    // Dùng lại metadata của Django khi chuyển trang, quay lại hoặc lọc cửa hàng.
    const pageSwap = node === document.body || node.matches('#main, #catalog')
        || (node.id === 'catalog-products' && e.detail.target === node);
    if (pageSwap || node.matches('.news-layout, #review-list')) {
        const metadata = node.querySelector('template#page-seo');
        if (metadata) {
            document.title = metadata.dataset.title;
            document.head.querySelectorAll('[data-seo]').forEach(tag => tag.remove());
            const tags = metadata.content.querySelectorAll(
                'meta[data-seo], link[rel="canonical"][data-seo], script[type="application/ld+json"][data-seo]'
            );
            document.head.append(...tags);
            metadata.remove();
        }
    }
    if (node.id === 'product-suggestions' || node.id === 'article-suggestions') {
        const box = node.closest('.search-box');
        if (box) {
            clearActiveSearchItem(box);
            syncSearchView(box);
        }
    } else if (node.id === 'featured-products') {
        const slug = node.querySelector('.product-grid').dataset.category;
        document.querySelectorAll('.featured-tabs a').forEach(tab => {
            if (tab.dataset.category === slug) tab.setAttribute('aria-current', 'true');
            else tab.removeAttribute('aria-current');
        });
        revealActiveTab();
    } else if (node.id === 'notice') {
        const message = node.textContent.trim();
        node.textContent = '';
        notify(message);
    } else if (pageSwap) {
        initSliders(node, history.state?.pageView?.positions, node === document.body && !!e.detail.target);
        if (node === document.body) {
            document.querySelectorAll('.search-box.is-open').forEach(box => closeSearch(box));
            initRichContent();
            if (e.detail.target) requestAnimationFrame(revealActiveTab);
            else revealActiveTab();
        } else {
            const search = document.querySelector('.search-box input');
            if (document.activeElement !== search) search.value = document.querySelector('#catalog-heading').dataset.keyword;
        }
        initShare(node);
    }
});
document.addEventListener('htmx:afterSettle', e => {
    if (e.detail.elt !== document.body) return;
    const invalid = document.querySelector('main [aria-invalid=true], main .error-message[tabindex]');
    if (invalid) {
        invalid.focus({ preventScroll: true });
        invalid.scrollIntoView({ block: 'center' });
    }
});
const pending = new WeakMap();
document.addEventListener('htmx:beforeRequest', ({detail: {target, xhr}}) => {
    if (!target.id || target === document.body) return;
    pending.set(target, xhr);
    target.setAttribute('aria-busy', 'true');
});
document.addEventListener('htmx:afterRequest', async ({detail: {target, xhr, successful, requestConfig}}) => {
    if (successful) {
        const pager = requestConfig.elt.closest('[data-page-start]');
        const previous = outgoingProducts.get(requestConfig);
        const grid = previous && target.querySelector('.product-grid');
        if (grid) await showProductGrid(previous, grid, pager?.dataset.pageStart);
        else if (pager) scrollToPageStart(pager.dataset.pageStart);
    }
    if (pending.get(target) === xhr) {
        pending.delete(target);
        target.removeAttribute('aria-busy');
    }
    if (!successful || requestConfig.verb !== 'post') return;
    if (xhr.getResponseHeader('HX-Trigger') === 'formReset' && requestConfig.elt.matches('form[data-reset-on-success]')) {
        requestConfig.elt.reset();
    }
    const button = requestConfig.elt.querySelector('.favorite-button');
    if (button && !requestConfig.elt.querySelector('[name=favorite_page]')) {
        notify(button.getAttribute('aria-pressed') === 'true' ? 'Đã bỏ khỏi yêu thích.' : 'Đã lưu vào yêu thích.');
    }
});

function requestFailed({detail: {xhr, requestConfig, target}}) {
    if (!document.getElementById('notice')) return;
    if (!xhr.status && requestConfig.elt.matches('.checkout-form')) {
        return notify('Mất kết nối khi đặt hàng. Hãy kiểm tra đơn hàng trước khi gửi lại.');
    }
    if (xhr.status === 404) return notify('Không tìm thấy nội dung này.');
    if (xhr.status === 429) {
        const plain = xhr.getResponseHeader('Content-Type')?.startsWith('text/plain');
        return notify((plain && xhr.responseText.trim()) || 'Bạn thao tác quá nhanh. Vui lòng thử lại sau ít phút.');
    }
    // Never replay a purchase, quantity change or message after a network error.
    let retry;
    const source = requestConfig.elt;
    if (requestConfig.verb === 'get') {
        if (target.id === 'cart-content') retry = openCart;
        else if (source.matches('a')) retry = () => source.click();
        else if (source.matches('form')) retry = () => source.requestSubmit();
        else if (source.matches('input')) retry = () => {
            source.focus();
            target.hidden = false;
            window.htmx.trigger(source, 'retrySearch');
        };
    }
    notify(xhr.status ? 'Chưa xử lý được yêu cầu. Vui lòng thử lại.' : 'Không thể kết nối với máy chủ.', retry);
}
document.addEventListener('htmx:responseError', requestFailed);
document.addEventListener('htmx:sendError', requestFailed);

async function copyText(text) {
    if (navigator.clipboard?.writeText) {
        try {
            await navigator.clipboard.writeText(text);
            return true;
        } catch {}
    }
    const area = document.createElement('textarea');
    area.value = text;
    area.setAttribute('readonly', '');
    area.style.position = 'fixed';
    area.style.opacity = '0';
    document.body.append(area);
    area.select();
    let ok = false;
    try { ok = document.execCommand('copy'); } catch {}
    area.remove();
    return ok;
}

document.addEventListener('click', async e => {
    const nativeShare = e.target.closest('[data-native-share]');
    if (nativeShare) {
        try {
            await navigator.share({
                title: nativeShare.dataset.shareTitle || document.title,
                url: nativeShare.dataset.nativeShare || location.href,
            });
        } catch (err) {
            if (err?.name !== 'AbortError') notify('Không thể mở hộp thoại chia sẻ.');
        }
        return;
    }
    const copyLink = e.target.closest('[data-copy-link]');
    if (copyLink) {
        const url = copyLink.dataset.copyLink || location.href;
        const ok = await copyText(url);
        if (ok) notify(copyLink.dataset.copyNotice || 'Đã sao chép liên kết.');
        else notify('Không thể sao chép liên kết. Bạn có thể chép trên thanh địa chỉ.');
        return;
    }
    const copy = e.target.closest('[data-copy-order]');
    if (!copy) return;
    const code = document.getElementById(copy.dataset.copyOrder);
    const label = copy.dataset.copyLabel || (code.id === 'transfer-code' ? 'nội dung chuyển khoản' : 'mã đơn hàng');
    try {
        await navigator.clipboard.writeText(code.textContent);
        notify('Đã sao chép ' + label + '.');
    } catch {
        window.getSelection().selectAllChildren(code);
        notify('Đã chọn ' + label + '. Bạn có thể sao chép thủ công.');
    }
});

// The canonical cart page and the drawer use the same fragment and quantity controls.
function openCart() {
    const drawer = document.querySelector('#cart-drawer');
    if (!drawer || !window.htmx) return false;
    drawer.querySelector('[role=status]').textContent = '';
    drawer.showModal();
    drawer.scrollTop = 0;
    window.htmx.trigger('#cart-content', 'openCart');
    return true;
}
document.addEventListener('cartAdded', openCart);
document.addEventListener('htmx:confirm', event => {
    if (event.detail.elt.matches('[data-cart]') && openCart()) event.preventDefault();
});

// Polling can finish after navigation. Refresh only the receipt or filtered
// history that still owns this poll, without pushing another visit.
document.addEventListener('paymentUpdated', event => {
    const source = event.target;
    if (!source.isConnected || !source.matches('[data-payment-poll]')) return;
    htmx.ajax('GET', location.pathname + location.search, {
        source, target: 'body', swap: 'innerHTML show:none', push: 'false',
    }).catch(() => {
        // The shared HTMX error handler reports failures. The next poll retries.
    });
});
document.addEventListener('htmx:beforeSwap', event => {
    const {requestConfig: {elt}, target} = event.detail;
    if (target === document.body && elt.matches('[data-payment-poll]') && !elt.isConnected) {
        event.preventDefault();
    }
});
