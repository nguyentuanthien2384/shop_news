// HTMX thay nội dung body, còn CSS và các thư viện trong head chỉ tải một lần.
function initializePage() {
    const page = document.querySelector('#shop-page, #news-page');
    if (!page) return;
    const isShop = page.id === 'shop-page';
    const theme = isShop ? 'shop' : 'news';
    document.querySelectorAll('link[data-theme]').forEach(link => {
        link.media = link.dataset.theme === theme ? 'all' : 'not all';
    });
    document.querySelector('link[rel="icon"]').href = page.dataset.favicon;
    document.body.classList.remove('over_hid');
    if (isShop) initializeShop();
    else initializeNews();
}

document.addEventListener('DOMContentLoaded', initializePage);
document.addEventListener('htmx:afterSwap', event => {
    if (event.target === document.body) initializePage();
    if (event.target.id === 'catalog') initializeCatalog();
    if (event.target.id === 'notice') showNotice(event.target.textContent.trim());
});

// Hủy bộ hẹn giờ của slider trước khi HTMX gỡ trang cũ.
document.addEventListener('htmx:beforeCleanupElement', event => {
    if (event.target.classList?.contains('owl-loaded')) {
        $(event.target).trigger('destroy.owl.carousel');
    } else if (event.target.id === 'news-page') {
        $(event.target).find('.slick-initialized').slick('unslick');
    }
});

let noticeTimer;
function showNotice(text) {
    const notice = document.getElementById('notice');
    if (!notice) return;
    notice.textContent = text;
    clearTimeout(noticeTimer);
    noticeTimer = setTimeout(() => { notice.textContent = ''; }, 3200);
}

document.addEventListener('htmx:responseError', event => {
    showNotice(event.detail.xhr.status === 404
        ? 'Không tìm thấy nội dung này.'
        : 'Chưa xử lý được yêu cầu. Vui lòng thử lại.');
});
document.addEventListener('htmx:sendError', () => showNotice('Không thể kết nối với máy chủ.'));
