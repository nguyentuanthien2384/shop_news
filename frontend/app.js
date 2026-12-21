import Alpine from 'alpinejs';
import Swiper from 'swiper';
import { Navigation, A11y, Mousewheel } from 'swiper/modules';

Alpine.data('filters', () => ({
    mobile: matchMedia('(max-width: 899px)'),
    init() {
        const panel = this.$el.querySelector('.filters');
        this.sync = () => {
            if (panel.matches(':modal')) panel.close();
            // Set the layout before scroll restoration, without focusing the first filter.
            panel.open = !this.mobile.matches;
        };
        this.sync();
        this.mobile.addEventListener('change', this.sync);
    },
    destroy() {
        this.mobile.removeEventListener('change', this.sync);
    },
}));
Alpine.start();

// Save each visit separately without caching the page or its prices.
const tabSelector = '.chips, .news-links';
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
    const pageView = {
        positions, recommendations, scroll: window.scrollY, tabsLeft: tabs?.scrollLeft,
        ticker: document.querySelector('.ticker')?.dataset.articleId,
    };
    pageView.category = document.querySelector('#featured-products .product-grid')?.dataset.category;
    history.replaceState({ ...history.state, pageView }, '');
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

function initSliders(root, positions = {}) {
    root.querySelectorAll('[data-slider]').forEach(section => {
        const track = section.querySelector('.swiper');
        if (!track || track.swiper) return;
        const lastSlide = track.querySelectorAll('.swiper-slide').length - 1;
        const products = section.classList.contains('pick-list');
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
    });
}
initSliders(document);
document.addEventListener('htmx:beforeCleanupElement', e => {
    e.detail.elt.swiper?.destroy();
});

const timers = new WeakMap();
function notify(message) {
    const output = document.querySelector('dialog:modal [role=status]') || document.querySelector('#notice');
    output.textContent = message;
    clearTimeout(timers.get(output));
    timers.set(output, setTimeout(() => { output.textContent = ''; }, 3000));
}
document.addEventListener('htmx:afterSwap', e => {
    // HTMX provides the swapped element even on history restores, which omit detail.target.
    const node = e.detail.elt;
    // Dùng lại metadata của Django khi chuyển trang, quay lại hoặc lọc cửa hàng.
    if (node === document.body || node.id === 'catalog') {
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
    if (node.id === 'featured-products') {
        const slug = node.querySelector('.product-grid').dataset.category;
        document.querySelectorAll('.featured-tabs a').forEach(tab => {
            if (tab.dataset.category === slug) tab.setAttribute('aria-current', 'true');
            else tab.removeAttribute('aria-current');
        });
    } else if (node.id === 'notice') {
        const message = node.textContent.trim();
        node.textContent = '';
        notify(message);
    } else if (node === document.body || node.id === 'catalog') {
        initSliders(node, history.state?.pageView?.positions);
    }
});
document.addEventListener('htmx:responseError', e => {
    notify(e.detail.xhr.status === 404 ? 'Không tìm thấy nội dung này.' : 'Chưa xử lý được yêu cầu. Vui lòng thử lại.');
});
document.addEventListener('htmx:sendError', () => notify('Không thể kết nối với máy chủ.'));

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
document.addEventListener('click', e => {
    if (e.target.closest('[data-cart]') && !e.ctrlKey && !e.metaKey && !e.shiftKey && openCart()) {
        e.preventDefault();
    }
});
document.addEventListener('change', e => {
    if (e.target.id === 'sort-product') e.target.form.requestSubmit();
});
