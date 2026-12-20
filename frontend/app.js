import Alpine from 'alpinejs';
import Swiper from 'swiper';
import { Navigation, A11y } from 'swiper/modules';

Alpine.data('filters', () => ({
    mobile: matchMedia('(max-width: 899px)'),
    init() {
        this.sync = () => {
            const panel = this.$refs.panel;
            if (!panel) return;
            if (panel.open) panel.close();
            if (!this.mobile.matches) panel.show();
        };
        this.mobile.addEventListener('change', this.sync);
        this.$nextTick(this.sync);
    },
    destroy() {
        this.mobile.removeEventListener('change', this.sync);
    },
}));
Alpine.start();

function initSliders(root) {
    root.querySelectorAll('[data-slider]').forEach(section => {
        const track = section.querySelector('.swiper');
        if (!track || track.swiper) return;
        new Swiper(track, {
            modules: [Navigation, A11y],
            rewind: true,
            speed: matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : 350,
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
    const node = e.detail.target;
    if (node.id === 'notice') {
        const message = node.textContent.trim();
        node.textContent = '';
        notify(message);
    } else {
        initSliders(node);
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
