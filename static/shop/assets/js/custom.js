function highlightShopNavigation() {
    const currentPath = window.location.pathname;
    const params = new URLSearchParams(window.location.search);
    const slug = currentPath.replace(/^\//, '').replace(/\.html$/, '');

    function activate(selector, value) {
        if (!value) return;
        $(selector).filter(function () {
            return this.dataset.active === value;
        }).addClass('active');
    }
    activate('ul.list-category > li', slug);
    activate('.list-planting-method span', params.get('planting'));
    activate('ul.main-nav > li', slug);
    $('ul.main-nav > li > a').filter(function () {
        return this.pathname === currentPath;
    }).parent().addClass('active');
}
