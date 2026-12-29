import {expect, test} from '@playwright/test';
import {readFile} from 'node:fs/promises';

const products = '/admin/shop/product/';
const reviews = '/admin/shop/review/';
const reports = '/admin/bao-cao/';
const entry = path => `.store-entry a[href="${path}"]`;
const demoPhotos = JSON.parse(await readFile('fixtures/demo.json', 'utf8'))
    .filter(row => row.model === 'shop.product').map(row => 'media/' + row.fields.image);
const errors = new WeakMap();

async function login(page, account = 'admin') {
    await page.goto('/admin/login/');
    await signIn(page, account);
}

async function signIn(page, account) {
    await page.getByLabel('Tên đăng nhập').fill(account + '_e2e');
    await page.getByLabel('Mật khẩu', {exact: true}).fill(account + '-test-only');
    await page.getByRole('button', {name: 'Đăng nhập', exact: true}).click();
    await expect(page).toHaveURL('/admin/');
    if (await page.evaluate(() => !!window.htmx)) {
        await expect(page.locator('#site-name .brand')).toHaveAttribute('hx-boost', 'true');
    }
}

test.beforeEach(async ({page}) => {
    errors.set(page, []);
    page.on('pageerror', error => errors.get(page).push(error.message));
    await page.route('https://**/*', route => route.abort());
    await login(page);
});
test.afterEach(async ({page}) => expect(errors.get(page)).toEqual([]));

test('Xem cửa hàng switches layouts in the same tab without reloading', async ({page}) => {
    const loads = watchPageLoads(page);
    const popups = [];
    page.on('popup', popup => popups.push(popup));
    const viewStore = async () => {
        await page.locator('.admin-user-trigger').click();
        const link = page.getByRole('link', {name: 'Xem cửa hàng', exact: true});
        await expect(link).not.toHaveAttribute('target', '_blank');
        await link.click();
        await expect(page).toHaveURL('/');
        await expect(page.locator('.garden-hero')).toBeVisible();
        await expect(page.locator('#site-header .masthead')).toHaveCSS('display', 'flex');
        await expect(page.locator('#header, #nav-sidebar')).toHaveCount(0);
        await expect(page.locator('link[rel=canonical]')).toHaveCount(1);
        expect(popups).toEqual([]);
        expect(loads).toEqual([]);
    };
    await viewStore();
    await page.locator('[data-cart]').click();
    await expect(page.locator('#cart-drawer')).toBeVisible();
    await page.keyboard.press('Escape');
    await page.goBack();
    await expect(page.locator('.store-sections')).toBeVisible();
    await page.goForward();
    await expect(page.locator('.garden-hero')).toBeVisible();
    await page.getByLabel('Tài khoản admin_e2e').click();
    await page.getByRole('link', {name: 'Quản lý sản phẩm'}).click();
    await expect(page.locator('#result_list')).toBeVisible();
    await viewStore();
    await page.goBack();
    await expect(page).toHaveURL(products);
    await expect(page.locator('.model-product #result_list')).toBeVisible();
    await expect(page.locator('#header')).toHaveCSS('display', 'flex');
    await expect(page.locator('link[rel=canonical]')).toHaveCount(0);
    expect(loads).toEqual([]);
});

test('storefront staff links open admin in place and restore the shop on Back', async ({page}) => {
    await page.goto('/');
    const loads = watchPageLoads(page);
    const title = await page.title();
    const menu = page.getByRole('navigation', {name: 'Quản lý cửa hàng'});
    for (const [label, path, selector] of [
        ['Trang quản trị', '/admin/', '.store-sections'],
        ['Quản lý sản phẩm', products, '.model-product #result_list'],
        ['Quản lý đơn hàng', '/admin/shop/order/', '.model-order #changelist'],
        ['Đổi mật khẩu', '/admin/password_change/', '#id_old_password'],
    ]) {
        await page.getByLabel('Tài khoản admin_e2e').click();
        await menu.getByRole('link', {name: label}).click();
        await expect(page).toHaveURL(path);
        await expect(page.locator(selector)).toBeVisible();
        expect(loads).toEqual([]);
        await expect(page.locator('#header')).toHaveCSS('display', 'flex');
        await expect(page.locator('html')).toHaveAttribute('data-theme', 'auto');
        await expect(page.locator('meta[name=robots]')).toHaveAttribute('content', /NOARCHIVE/);
        await expect(page.locator('link[rel=canonical]')).toHaveCount(0);
        await expect(page.locator('#site-name .brand')).toHaveAttribute('hx-boost', 'true');
        await page.goBack();
        await expect(page.locator('.garden-hero')).toBeVisible();
        await expect(page.locator('#site-header .masthead')).toHaveCSS('display', 'flex');
        await expect(page.locator('html')).not.toHaveAttribute('data-theme');
        await expect(page).toHaveTitle(title);
        await expect(page.locator('link[rel=canonical]')).toHaveCount(1);
    }
    await page.goForward();
    await expect(page.locator('#id_new_password1')).toBeVisible();
    await page.locator('#header .theme-toggle').click();
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
    await page.locator('.breadcrumbs a').click();
    await page.locator(entry(products)).click();
    await page.locator('#action-toggle').check();
    await expect(page.locator('.action-select').first()).toBeChecked();
    await page.locator('.admin-user-trigger').click();
    await page.getByRole('link', {name: 'Đổi mật khẩu'}).click();
    await expect(page.locator('#id_old_password')).toBeVisible();
    await page.locator('.admin-user-trigger').click();
    await page.getByRole('link', {name: 'Xem cửa hàng', exact: true}).click();
    await expect(page.locator('.garden-hero')).toBeVisible();
    expect(loads).toEqual([]);
});

test('the admin sidebar reserves its width before scripts finish and keeps its state', async ({page, isMobile}) => {
    await page.goto('/');
    const loads = watchPageLoads(page);
    let finish;
    const delayed = new Promise(resolve => { finish = resolve; });
    let sidebarRequests = 0;
    await page.route('**/admin/js/nav_sidebar.js', async route => {
        sidebarRequests++;
        await delayed;
        await route.continue();
    });
    const openProducts = async () => {
        await page.locator('.staff-account summary').click();
        await page.locator('[data-admin-links]').getByText('Quản lý sản phẩm').click();
        await expect(page.locator('.model-product #result_list')).toBeVisible();
    };
    const left = () => page.locator('#content-start').evaluate(el => el.getBoundingClientRect().left);
    let initial;
    try {
        await openProducts();
        await expect(page.locator('body')).toHaveJSProperty('inert', true);
        await expect(page.locator('#main')).toHaveClass(/shifted/);
        initial = await left();
    } finally {
        finish();
    }
    await expect(page.locator('body')).toHaveJSProperty('inert', false);
    expect(await left()).toBe(initial);
    const toggle = page.locator('#toggle-nav-sidebar');
    if (!isMobile) {
        await toggle.click();
        await expect(page.locator('#nav-sidebar')).toHaveAttribute('aria-expanded', 'false');
    }
    await page.locator('.admin-user-trigger').click();
    await page.locator('[data-store-link]').click();
    await openProducts();
    if (!isMobile) {
        await expect(page.locator('#main')).not.toHaveClass(/shifted/);
        await toggle.click();
        await expect(page.locator('#nav-sidebar')).toHaveAttribute('aria-expanded', 'true');
        expect(await left()).toBe(initial);
    }
    expect(sidebarRequests).toBe(1);
    expect(loads).toEqual([]);
});

test('Xem cửa hàng keeps the product draft when returning to a directly opened form', async ({page}) => {
    const edit = products + '22/change/';
    await page.goto(edit);
    const loads = watchPageLoads(page);
    const editor = page.frameLocator('#id_content_ifr').locator('body');
    await expect(editor).toBeVisible();
    await page.locator('#id_name').fill('Tên cây đang chỉnh sửa');
    await page.locator('.admin-user-trigger').click();
    await page.getByRole('link', {name: 'Xem cửa hàng', exact: true}).click();
    await expect(page.locator('.garden-hero')).toBeVisible();
    await expect(page.locator('.tox-tinymce, .tox-tinymce-aux')).toHaveCount(0);
    await page.goBack();
    await expect(page).toHaveURL(edit);
    await expect(page.locator('#id_name')).toHaveValue('Tên cây đang chỉnh sửa');
    await expect(editor).toBeVisible();
    expect(loads).toEqual([]);
});

test('expired storefront staff links keep the requested admin destination', async ({page, context}) => {
    await page.goto('/');
    const loads = watchPageLoads(page);
    await context.clearCookies();
    await page.getByLabel('Tài khoản admin_e2e').click();
    await page.getByRole('link', {name: 'Quản lý sản phẩm'}).click();
    await expect(page.locator('#login-form input[name=next]')).toHaveValue(products);
    await expect(page.locator('#site-header, #nav-sidebar')).toHaveCount(0);
    await page.getByRole('button', {name: 'Hiện mật khẩu'}).click();
    await expect(page.locator('#id_password')).toHaveAttribute('type', 'text');
    expect(loads).toEqual([]);
});

test('admin navigation keeps the header, sidebar and history across lists and reports', async ({page, isMobile}) => {
    const loads = [];
    page.on('request', request => {
        if (request.isNavigationRequest()) loads.push(request.url());
    });
    await page.evaluate(() => {
        window.originalHeader = document.querySelector('#header');
        window.originalSidebar = document.querySelector('#nav-sidebar');
    });
    const nav = page.locator('#nav-sidebar');
    await expect(nav).toBeHidden();
    const request = page.waitForRequest(req => req.url().endsWith(products));
    await page.locator(entry(products)).click();
    expect((await request).headers()['hx-target']).toBe('content-start');
    await expect(page).toHaveURL(products);
    await expect(page.locator('body')).toHaveClass(/model-product/);
    await expect(page).toHaveTitle(/sản phẩm/i);
    await expect(page.locator('.breadcrumbs')).toContainText(/sản phẩm/i);
    await expect(nav.locator('a[aria-current]')).toHaveAttribute('href', products);
    await page.locator('.breadcrumbs a[href="/admin/shop/"]').click();
    await expect(page).toHaveURL('/admin/shop/');
    await expect(page.locator('.store-sections')).toBeVisible();
    await page.locator(entry(products)).click();
    await expect(page).toHaveURL(products);
    if (!isMobile) {
        await nav.locator('#nav-filter').fill('đơn');
        await nav.locator('a[href="/admin/shop/order/"]').click();
        await expect(page.locator('body')).toHaveClass(/model-order/);
        await expect(nav.locator('#nav-filter')).toHaveValue('đơn');
        await nav.locator('#nav-filter').fill('');
        await nav.locator('a[href="/admin/news/article/"]').click();
        await expect(nav.locator('.current-app .current-model a[aria-current]')).toHaveAttribute('href', '/admin/news/article/');
    }
    await page.locator('.admin-user-trigger').click();
    await page.locator('[data-admin-reports]').click();
    await expect(page).toHaveURL(reports);
    await expect(nav.locator('.current-model')).toHaveCount(0);
    await page.locator('.report-toolbar a[href*="range=7&"]').click();
    await expect(page.locator('.report-toolbar a.active').first()).toContainText('7 ngày');
    await page.goBack();
    await expect(page.locator('.report-toolbar a.active').first()).toContainText('30 ngày');
    await page.goForward();
    await expect(page.locator('.report-toolbar a.active').first()).toContainText('7 ngày');
    await page.locator('.breadcrumbs a').click();
    await expect(page.locator('.store-sections')).toBeVisible();
    await expect(nav).toBeHidden();
    await expect(page.locator('.breadcrumbs')).toHaveCount(0);
    expect(await page.evaluate(() => originalHeader === document.querySelector('#header') &&
        originalSidebar === document.querySelector('#nav-sidebar'))).toBe(true);
    expect(await page.evaluate(() => sessionStorage.getItem('htmx-history-cache'))).toBeNull();
    expect(loads).toEqual([]);
});

test('every admin dashboard section and its list links use in-page navigation', async ({page}) => {
    test.setTimeout(90000);
    const loads = watchPageLoads(page);
    const links = page.locator('.store-sections a:not(.addlink)');
    const paths = await links.evaluateAll(items => items.map(a => a.pathname));
    expect(paths).toContain(products);
    await expect(page.locator('#container a[target="_blank"]')).toHaveCount(0);
    for (const path of paths) {
        await page.locator(entry(path)).click();
        await expect(page.locator('#changelist, #content-main > form')).toBeVisible();
        const ordinary = await page.locator('#container a[href]:not([hx-boost], [href^="#"], [download])')
            .evaluateAll(items => items.filter(a => a.origin === location.origin &&
                !a.matches('.related-widget-wrapper-link, .related-lookup, .file-upload a'))
                .map(a => a.pathname));
        expect(ordinary, path).toEqual([]);
        await page.locator('#site-name .brand').click();
        await expect(page.locator('.store-sections')).toBeVisible();
        expect(loads, path).toEqual([]);
    }
});

test('admin product history, image and storefront preview stay in the same tab', async ({page}) => {
    const loads = watchPageLoads(page);
    await page.locator(entry(products)).click();
    await page.locator('#result_list .field-name a').first().click();
    await page.locator('.file-upload a').first().click();
    await expect(page.locator('.upload-preview img')).toBeVisible();
    await page.getByRole('button', {name: 'Đóng', exact: true}).click();
    await page.locator('.historylink').click();
    await expect(page).toHaveURL(/\/history\//);
    await page.goBack();
    await expect(page.locator('#product_form')).toBeVisible();
    await page.locator('.viewsitelink').click();
    await expect(page).toHaveURL(/preview=1/);
    await expect(page.locator('#site-header')).toBeVisible();
    await page.goBack();
    await expect(page.locator('#id_content_ifr')).toBeAttached();
    expect(loads).toEqual([]);
});

test('admin pagination, filters, sorting and search keep working with bulk actions', async ({page}) => {
    await page.locator(entry(products)).click();
    await expect(page.locator('.paginator')).toBeVisible();
    const loads = [];
    page.on('request', request => {
        if (request.isNavigationRequest()) loads.push(request.url());
    });
    const group = page.locator('details[data-filter-title="Giá khuyến mãi"]');
    await group.locator('summary').click();
    await page.locator('.paginator a[href="?p=2"]').click();
    await expect(page.locator('.this-page')).toHaveText('2');
    await expect(group).not.toHaveAttribute('open', '');
    await page.locator('.column-name .text a').click();
    await expect(page.locator('.column-name')).toHaveClass(/sorted/);
    await page.locator('#changelist-filter a[href*="inventory=low"]').click();
    await expect(page.locator('.active-filter-chip')).toContainText('Sắp hết hàng');
    await page.locator('.active-filter-reset').click();
    await expect(page.locator('.active-filter-chip')).toHaveCount(0);
    const boxes = page.locator('input.action-select');
    await boxes.first().click();
    await boxes.nth(3).click({modifiers: ['Shift']});
    await expect(page.locator('#result_list tr.selected')).toHaveCount(4);
    await page.locator('#action-toggle').click();
    await page.locator('.actions .question a').click();
    await expect(page.locator('.select-across')).toHaveValue('1');
    await page.locator('.actions .clear a').click();
    await expect(page.locator('input.action-select:checked')).toHaveCount(0);
    await boxes.first().check();
    // Cây Vạn Lộc đã được đặt trong các ca checkout, nên Django chặn xóa.
    await page.locator('#searchbar').fill('Cẩm Tú Mai');
    await page.locator('#searchbar').press('Enter');
    await expect(boxes).toHaveCount(1);
    await expect(page.locator('#result_list')).toContainText('Cây Cẩm Tú Mai');
    expect(new URL(page.url()).searchParams.get('q')).toBe('Cẩm Tú Mai');
    await page.goBack();
    await expect(boxes).toHaveCount(25);
    await expect(page.locator('.action-counter')).toHaveText(/^\s*0\D+25/);
    await expect(page.locator('input.action-select:checked')).toHaveCount(0);
    await page.goForward();
    await expect(boxes).toHaveCount(1);
    expect(loads).toEqual([]);
    await boxes.first().check();
    await page.locator('select[name=action]').selectOption('delete_selected');
    await page.locator('button[name=index]').click();
    await expect(page.locator('input[name=post]')).toHaveValue('yes');
    await page.locator('.cancel-link').click();
    await expect(page.locator('#searchbar')).toHaveValue('Cẩm Tú Mai');
    expect(loads).toEqual([]);
});

async function deliverSample(page, stages = ['confirm', 'delivery', 'finish']) {
    await page.goto('/thanh-toan/?mau=1');
    await page.getByRole('button', {name: 'Đặt hàng'}).click();
    const code = await page.locator('#order-code').innerText();
    const receipt = page.url();
    await page.goto('/admin/shop/order/?env=sandbox&q=' + code);
    await page.locator('#result_list .field-code a').click();
    await expect(page.locator('#id_notify_customer')).toBeDisabled();
    await page.locator('#id_carrier').fill('Giao cây');
    await page.locator('#id_tracking_code').fill('SHIP-' + code);
    for (const status of stages) {
        await page.locator('#id_status').selectOption(status);
        const save = page.waitForResponse(r => r.request().method() === 'POST' && r.url().includes('/admin/shop/order/'));
        await page.locator('input[name=_continue]').click();
        expect((await save).status()).toBe(302);
        await expect(page.locator('#id_status option:checked')).toHaveAttribute('selected', '');
        await expect(page.locator('#id_status')).toHaveValue(status);
    }
    return {code, receipt};
}

test('admin delivery and return request stay in sync with the sample receipt', async ({page}) => {
    const {code, receipt} = await deliverSample(page, ['confirm', 'delivery', 'failed_delivery', 'delivery', 'finish']);
    const loads = watchPageLoads(page);
    await page.getByRole('link', {name: 'In phiếu giao hàng'}).click();
    await expect(page.locator('.sheet')).toContainText(code);
    await page.emulateMedia({media: 'print'});
    await expect(page.locator('#header')).toBeHidden();
    await expect(page.locator('.no-print')).toBeHidden();
    await expect(page.locator('.sheet')).toBeVisible();
    await page.emulateMedia({media: 'screen'});
    await page.getByRole('link', {name: 'Quay lại đơn hàng'}).click();
    await expect(page.locator('#id_tracking_code')).toHaveValue('SHIP-' + code);
    expect(loads).toEqual([]);
    await page.goto(receipt);
    loads.length = 0;
    await expect(page.locator('.bill')).toContainText('SHIP-' + code);
    await page.getByRole('link', {name: /Yêu cầu đổi trả/}).click();
    await page.locator('#id_item').selectOption({index: 1});
    await page.locator('#id_resolution').selectOption('exchange');
    await page.locator('#id_reason').fill('Chậu bị nứt');
    await page.getByRole('button', {name: 'Gửi yêu cầu'}).click();
    await expect(page.locator('.bill')).toContainText('Đổi cây · Chờ xử lý');
    expect(loads).toEqual([]);
    await page.goto('/admin/shop/returnrequest/?q=' + code);
    await expect(page.locator('#result_list')).toContainText(code);
    await expect(page.locator('#result_list')).toContainText('Đổi cây');
});

test('admin drafts keep new return requests separate by order', async ({page}) => {
    test.setTimeout(60000);
    const first = await deliverSample(page);
    const second = await deliverSample(page);
    const add = '/admin/shop/returnrequest/add/';
    async function openTicket(code) {
        await page.goto(add);
        const loads = watchPageLoads(page);
        await page.locator('#order-code').fill(code);
        await expect(page.locator('.draft-notice')).toHaveCount(0);
        await page.getByRole('button', {name: 'Tiếp tục'}).click();
        await expect(page.locator('#id_order option:checked')).toHaveText(code);
        await expect(page.locator('#id_order')).toBeDisabled();
        await expect(page.locator('#returnrequest_form .draft-notice')).toBeAttached();
        expect(loads).toEqual([]);
    }
    const reason = page.locator('#id_reason');
    for (const {code} of [first, second]) {
        await openTicket(code);
        await expect(reason).toHaveValue('');
        await reason.fill('Cần đổi chậu ' + code);
        await expect(page.locator('.draft-notice')).toContainText('Đã lưu');
    }
    await openTicket(first.code);
    await expect(reason).toHaveValue('Cần đổi chậu ' + first.code);
});

test('admin refund matches the customer receipt, coupon report and saleable stock', async ({page, browser, baseURL, viewport}) => {
    test.setTimeout(60000);
    const customer = await browser.newPage({baseURL, viewport});
    await customer.route('https://**/*', route => route.abort());
    try {
        await page.goto(products + '23/stock/');
        await page.locator('#id_movement_type').selectOption('adjust');
        const current = Number(await page.locator('#id_expected_stock').inputValue());
        const stock = current + 3;
        await page.locator('#id_quantity').fill(String(stock));
        await page.locator('#id_note').fill('Kiểm đếm cây trước khi bán');
        await page.locator('.stock-form button[type=submit]').click();
        await expect(page.locator('.stock-tools').first()).toContainText('Tồn kho · ' + stock);

        const plant = '/san-pham/cay-truong-sinh/';
        await customer.goto(plant);
        await expect(customer.locator('.availability')).toContainText('Còn ' + stock);
        await customer.locator('#buy-product button[type=submit]').click();
        const drawer = customer.locator('#cart-drawer');
        await drawer.getByLabel('Mã giảm giá').fill('XANH10');
        await drawer.getByRole('button', {name: 'Áp dụng'}).click();
        await expect(drawer.locator('.total')).toContainText('196.000đ');
        await customer.goto('/thanh-toan/');
        await customer.getByLabel('Họ và tên').fill('Minh An');
        await customer.getByLabel('Email', {exact: true}).fill('minhan@example.invalid');
        await customer.getByLabel('Số điện thoại').fill('0912345678');
        await customer.getByLabel('Địa chỉ giao hàng').fill('Hà Nội');
        await customer.getByRole('button', {name: 'Đặt hàng'}).click();
        const code = await customer.locator('#order-code').innerText();
        const receipt = customer.url();
        await page.goto('/admin/shop/order/?env=live&q=' + code);
        await page.locator('#result_list .field-code a').click();
        await page.locator('#id_admin_note').fill('Chỉ lưu nội bộ');
        await page.locator('#id_tracking_code').fill('VC-' + code);
        for (const status of ['confirm', 'delivery', 'finish']) {
            await page.locator('#id_status').selectOption(status);
            await page.locator('input[name=_continue]').click();
            await expect(page.locator('#id_status option:checked')).toHaveAttribute('selected', '');
            await expect(page.locator('#id_status')).toHaveValue(status);
        }
        await customer.goto(plant);
        await expect(customer.locator('.availability')).toContainText('Còn ' + (stock - 1));
        await customer.goto(receipt);
        await expect(customer.locator('.bill')).toContainText('VC-' + code);
        await expect(customer.locator('.order-events li')).toHaveCount(4);
        await expect(customer.locator('main')).not.toContainText('Chỉ lưu nội bộ');
        await expect(customer.locator('.bill')).toContainText('Còn có thể đổi trả 1');
        await expect(customer.locator('.bill')).toContainText('Hạn đổi trả');
        await customer.getByRole('link', {name: /Yêu cầu đổi trả/}).click();
        await customer.locator('#id_item').selectOption({index: 1});
        await customer.locator('#id_resolution').selectOption('refund');
        await expect(customer.locator('.return-form')).toContainText('Tối đa 171.000đ');
        await customer.locator('#id_reason').fill('Giao nhầm loại cây');
        await customer.getByRole('button', {name: 'Gửi yêu cầu'}).click();
        await expect(customer.locator('.return-ticket')).toContainText('Chờ xử lý');
        await expect(customer.getByRole('link', {name: /Yêu cầu đổi trả/})).toHaveCount(0);

        await page.locator('.stock-tools a[href*="returnrequest/?"]').click();
        await expect(page.locator('#result_list')).toContainText(code);
        await page.locator('#result_list tbody th a').click();
        await expect(page.locator('.field-reason')).toContainText('Giao nhầm loại cây');
        await page.locator('#id_condition').selectOption('good');
        await page.locator('#id_status').selectOption('done');
        await expect(page.locator('.field-balance')).toContainText('171.000đ');
        await page.locator('#id_amount').fill('171000');
        await page.locator('#id_reference').fill('REF-' + code);
        await page.locator('#id_reply').fill('Đã nhận lại cây và hoàn tiền hàng.');
        await page.locator('input[name=_save]').click();
        await expect(page.locator('.messagelist .success')).toBeVisible();

        await customer.goto(receipt);
        await expect(customer.locator('.return-ticket')).toContainText('Đã nhận lại cây và hoàn tiền hàng.');
        await expect(customer.locator('.bill')).toContainText('Đã trả sau hoàn · 25.000đ');
        await page.goto(reports);
        const refunds = page.locator('.report-card').filter({hasText:'Tiền hoàn thực hiện trong kỳ'});
        await refunds.getByRole('link', {name:/phiếu/}).first().click();
        await expect(page.locator('#result_list')).toContainText(code);
        await expect(customer.locator('.return-ticket')).toContainText('Đóng lúc');
        await expect(customer.locator('.return-ticket')).not.toContainText('REF-' + code);
        await expect(customer.locator('.bill')).toContainText('Đã hoàn 171.000đ');
        await expect(customer.locator('body')).not.toContainText('Chỉ lưu nội bộ');
        await expect(customer.locator('body')).not.toContainText('REF-' + code);
        await customer.goto(plant);
        await expect(customer.locator('.availability')).toContainText('Còn ' + stock);
        await page.goto(reports);
        const coupons = page.locator('.coupon-table');
        await expect(coupons).toContainText('XANH10');
        for (const width of [viewport.width, 768]) {
            await page.setViewportSize({width, height: viewport.height});
            for (const table of await page.locator('.report-table').all()) {
                expect(await table.evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
            }
        }
        await page.setViewportSize(viewport);
        await coupons.locator('a[href*="status__exact=finish"]').first().click();
        await expect(page.locator('#result_list')).toContainText(code);
    } finally {
        await customer.close();
    }
});

test('zero shipping fee and contact links follow the store settings', async ({page, browser, baseURL, viewport, isMobile}) => {
    const customer = await browser.newPage({baseURL, viewport, isMobile, hasTouch: isMobile});
    await customer.route('https://**/*', route => route.abort());
    await page.goto('/admin/shop/sitesettings/');
    const settings = await page.locator('#result_list tbody th a').first().getAttribute('href');
    await page.goto(settings);
    const fee = await page.locator('#id_shipping_fee').inputValue();
    const zalo = await page.locator('#id_zalo_url').inputValue();
    async function save(fee, zalo) {
        await page.locator('#id_shipping_fee').fill(fee);
        if (!await page.locator('#id_zalo_url').isVisible()) {
            await page.locator('details:has(#id_zalo_url) > summary').click();
        }
        await page.locator('#id_zalo_url').fill(zalo);
        await page.locator('input[name=_save]').click();
        await expect(page.locator('.messagelist .success')).toBeVisible();
    }
    try {
        const link = 'https://zalo.me/0901234567';
        await save('0', link);
        await expect(page.locator('#result_list')).toContainText('Miễn phí mọi đơn');
        await customer.goto('/san-pham/cay-van-loc/');
        await expect(customer.locator('.utility')).toContainText('Miễn phí giao hàng cho mọi đơn');
        if (isMobile) {
            await expect(customer.locator('.quick-contact')).toBeHidden();
            await customer.getByLabel('Menu', {exact: true}).click();
            await expect(customer.locator('.mobile-menu a').filter({hasText: 'Zalo'})).toHaveAttribute('href', link);
            await customer.getByLabel('Menu', {exact: true}).click();
        } else {
            await expect(customer.locator('.quick-contact .qc-zalo')).toBeVisible();
        }
        await customer.locator('#buy-product button[type=submit]').click();
        await expect(customer.locator('#cart-drawer .shipping-note')).toContainText('Đơn hàng được miễn phí giao hàng');
        await expect(customer.locator('#cart-drawer .total')).toContainText('190.000đ');
    } finally {
        await customer.close();
        await page.goto(settings);
        await save(fee, zalo);
    }
});

test('admin editable rows still warn before bulk actions and save by POST', async ({page}) => {
    await page.locator(entry(reviews)).click();
    const checkbox = page.locator('input[name="form-0-is_visible"]');
    const initial = await checkbox.isChecked();
    await checkbox.click();
    await page.locator('select[name=action]').selectOption('hide_reviews');
    const warnings = [];
    page.on('dialog', async dialog => {
        warnings.push(dialog.message());
        await dialog.dismiss();
    });
    await page.locator('button[name=index]').click();
    await page.locator('[name=_save]').click();
    expect(warnings).toHaveLength(2);
    await page.locator('select[name=action]').selectOption('');
    const post = page.waitForRequest(r => r.method() === 'POST');
    await page.locator('[name=_save]').click();
    expect((await post).headers()['hx-request']).toBe('true');
    await expect(page.locator('.messagelist .success')).toBeVisible();
    await expect(checkbox).toBeChecked({checked: !initial});
    await checkbox.click();
    await page.locator('[name=_save]').click();
    await expect(checkbox).toBeChecked({checked: initial});
});

test('admin add and edit pages keep the Django fields across swaps', async ({page}) => {
    await page.locator(entry(products)).click();
    await page.locator('.object-tools .addlink').click();
    await expect(page.locator('#product_form')).toHaveAttribute('enctype', 'multipart/form-data');
    await page.locator('#id_name').fill('Cây Đẹp');
    await expect(page.locator('#id_slug')).toHaveAttribute('placeholder', 'cay-dep');
    await expect(page.locator('#id_image')).toHaveAttribute('type', 'file');
    await page.locator(`.breadcrumbs a[href="${products}"]`).click();
    await expect(page).toHaveURL(products);
    await page.locator('#result_list .field-name a').first().click();
    await expect(page.locator('#product_form')).toHaveAttribute('method', 'post');
    await expect(page.locator('#product_form .stock-tools')).toBeVisible();
});

function watchPageLoads(page) {
    const loads = [];
    page.on('popup', popup => loads.push(popup.url()));
    page.on('request', request => {
        if (request.isNavigationRequest() && request.frame() === page.mainFrame()) loads.push(request.url());
    });
    return loads;
}

test('admin saves TinyMCE and an uploaded image, replaces both and deletes without reloading', async ({page, isMobile}) => {
    const loads = watchPageLoads(page);
    const title = `Cây kiểm thử HTMX ${isMobile ? 'mobile' : 'desktop'}`;
    const editor = page.frameLocator('#id_content_ifr').locator('body');
    const upload = page.locator('#id_image');
    const save = page.locator('.submit-row [name=_save]');
    const keepEditing = page.locator('.submit-row [name=_continue]');
    await page.locator(entry(products)).click();
    await page.locator('.object-tools .addlink').click();
    await expect(page).toHaveURL(products + 'add/');
    await page.locator('#id_name').fill(title);
    await page.locator('#id_price').fill('120000');
    await page.locator('#id_summary').fill('Cây trồng trong nhà');
    await page.locator('#id_category').selectOption({index: 1});
    await page.locator('#id_planting_methods').selectOption({index: 0});
    await editor.fill('Mô tả từ TinyMCE');
    await editor.press('Control+a');
    await editor.press('Control+b');
    await upload.setInputFiles({name: 'bad.jpg', mimeType: 'image/jpeg', buffer: Buffer.from('bad image')});
    const failed = page.waitForRequest(req => req.method() === 'POST');
    await keepEditing.click();
    const request = await failed;
    expect(request.headers()['hx-request']).toBe('true');
    expect(request.headers()['content-type']).toContain('multipart/form-data');
    await expect(page.locator('.field-image .errorlist')).toBeVisible();
    await expect(editor.locator('strong')).toContainText('Mô tả từ TinyMCE');
    await expect(page.locator('.tox-tinymce')).toHaveCount(1);
    await expect(upload).toHaveValue('');
    await upload.setInputFiles(demoPhotos[0]);
    await page.locator('#id_price').fill('0');
    await keepEditing.click();
    await expect(page.locator('.field-price .errorlist')).toBeVisible();
    await expect(upload).not.toHaveValue('');
    await expect(editor.locator('strong')).toContainText('Mô tả từ TinyMCE');
    await page.locator('#id_price').fill('120000');
    await keepEditing.click();
    await expect(page).toHaveURL(/\/product\/\d+\/change\//);
    await expect(page.locator('.messagelist .success')).toContainText(title);
    await expect(editor.locator('strong')).toContainText('Mô tả từ TinyMCE');
    const preview = page.locator('.admin-preview');
    await expect(preview).toBeVisible();
    await preview.evaluate(image => image.decode());
    const firstImage = await preview.getAttribute('src');
    await editor.fill('Mô tả đã sửa');
    await upload.setInputFiles(demoPhotos[1]);
    await save.click();
    await expect(page).toHaveURL(products);
    await expect(page.locator('.tox-tinymce, .tox-tinymce-aux')).toHaveCount(0);
    await page.locator('#result_list .field-name a').filter({hasText: title}).click();
    await expect(editor).toContainText('Mô tả đã sửa');
    await expect(preview).toBeVisible();
    await preview.evaluate(image => image.decode());
    expect(await preview.getAttribute('src')).not.toBe(firstImage);
    await page.locator('.submit-row .deletelink').click();
    await expect(page.locator('#deleted-objects')).toContainText(title);
    await page.locator('.cancel-link').click();
    await expect(editor).toContainText('Mô tả đã sửa');
    await page.locator('.submit-row .deletelink').click();
    await page.locator('.delete-confirmation #content input[type=submit]').click();
    await expect(page).toHaveURL(products);
    await expect(page.locator('.messagelist .success')).toContainText(title);
    await expect(page.locator('#result_list')).not.toContainText(title);
    expect(loads).toEqual([]);
});

test('admin article keeps linked products, calendars and the editor after repeated saves', async ({page}) => {
    const loads = watchPageLoads(page);
    const articles = '/admin/news/article/';
    await page.locator(entry(articles)).click();
    await page.locator('#result_list .field-name a').first().click();
    const editor = page.frameLocator('#id_content_ifr').locator('body');
    await expect(editor).toBeVisible();
    const body = await editor.innerText();
    const linked = page.locator('#id_products_to option');
    const ids = await linked.evaluateAll(options => options.map(o => o.value));
    const day = await page.locator('#id_publish_date_0').inputValue();
    for (let i = 0; i < 2; i++) {
        await page.locator('#calendarlink0').click();
        await expect(page.locator('#calendarbox0')).toBeVisible();
        await page.keyboard.press('Escape');
        await expect(page.locator('#calendarbox0')).toBeHidden();
        await page.locator('#clocklink0').click();
        await expect(page.locator('#clockbox0')).toBeVisible();
        await page.keyboard.press('Escape');
        await expect(page.locator('.datetimeshortcuts')).toHaveCount(2);
        const oldEditor = await page.locator('#id_content_ifr').elementHandle();
        await page.locator('.submit-row [name=_continue]').click();
        await oldEditor.waitForElementState('hidden');
        await expect(page.locator('.messagelist .success')).toBeVisible();
        await expect(editor).toBeVisible();
        expect(await editor.innerText()).toBe(body);
        expect(await linked.evaluateAll(options => options.map(o => o.value))).toEqual(ids);
        await expect(page.locator('#id_publish_date_0')).toHaveValue(day);
        await expect(page.locator('.tox-tinymce')).toHaveCount(1);
    }
    expect(loads).toEqual([]);
});

test('expired admin sessions navigate to login with the requested destination', async ({page, context}) => {
    const loads = watchPageLoads(page);
    await context.clearCookies();
    await page.locator(entry(products)).click();
    await expect(page.locator('#login-form input[name=next]')).toHaveValue(products);
    await expect(page.locator('#user-tools, #nav-sidebar')).toHaveCount(0);
    expect(loads).toEqual([]);
});

test('admin related choices, validation, add and edit keep the unsaved product in place', async ({page, context, isMobile}) => {
    await page.goto(products + 'add/');
    const loads = watchPageLoads(page);
    const pages = [];
    context.on('page', p => pages.push(p));
    const editor = page.frameLocator('#id_content_ifr').locator('body');
    const title = await page.title();
    const categoryName = 'Danh mục HTMX ' + (isMobile ? 'di động' : 'máy tính');
    await page.locator('#id_name').fill('Cây đang nhập');
    await page.locator('#id_price').fill('86500');
    await page.locator('#id_image').setInputFiles(demoPhotos[0]);
    await editor.fill('Nội dung chưa lưu');
    await page.evaluate(() => {
        window.draft = document.querySelector('#product_form');
        window.draftEditor = tinymce.get('id_content');
        window.draftPhoto = document.querySelector('#id_image').files[0];
    });
    const choose = page.locator('.field-category .related-choose');
    const dialog = page.locator('.related-dialog[open]');
    const listRequest = page.waitForRequest(req => req.url().includes('/admin/shop/category/?'));
    await choose.click();
    expect((await listRequest).headers()['hx-request']).toBe('true');
    const category = dialog.locator('[data-popup-opener]').first();
    const selected = await category.getAttribute('data-popup-opener');
    await expect(dialog.locator('[role=alert]')).toBeHidden();
    await category.click();
    await expect(dialog).toHaveCount(0);
    await expect(page.locator('#id_category')).toHaveValue(selected);
    await choose.click();
    await expect(category).toBeVisible();
    await expect(category).toHaveAttribute('aria-current', 'true');
    await page.keyboard.press('Escape');
    await expect(choose).toBeFocused();
    await expect(page.locator('#id_category')).toHaveValue(selected);
    await page.locator('#add_id_category').click();
    await dialog.locator('[name=_save]').click();
    await expect(dialog.locator('.field-name .errorlist')).toBeVisible();
    await dialog.locator('[name=name]').fill(categoryName);
    await expect(dialog.locator('[name=slug]')).toHaveAttribute('placeholder', /danh-muc-htmx/);
    expect(await dialog.locator('.related-body').evaluate(panel => panel.scrollWidth <= panel.clientWidth)).toBe(true);
    await dialog.locator('[name=_save]').click();
    await expect(dialog).toHaveCount(0);
    await expect(page.locator('#id_category option:checked')).toHaveText(categoryName);
    const id = await page.locator('#id_category').inputValue();
    await page.locator('#change_id_category').click();
    await expect(dialog.locator('[name=name]')).toHaveValue(categoryName);
    await dialog.locator('[name=name]').fill(categoryName + ' mới');
    await dialog.locator('[name=_save]').click();
    await expect(dialog).toHaveCount(0);
    await expect(page.locator('#id_category option:checked')).toHaveText(categoryName + ' mới');
    await expect(page.locator('#id_category')).toHaveValue(id);
    await page.locator('#view_id_category').click();
    await expect(dialog.locator('[name=name]')).toHaveValue(categoryName + ' mới');
    await dialog.locator('.related-close').click();
    await expect(dialog).toHaveCount(0);
    await expect(page.locator('#id_name')).toHaveValue('Cây đang nhập');
    await expect(page.locator('#id_price')).toHaveValue('86500');
    await expect(editor).toContainText('Nội dung chưa lưu');
    expect(await page.evaluate(() => draft === document.querySelector('#product_form') &&
        draftEditor === tinymce.get('id_content') && draftPhoto === document.querySelector('#id_image').files[0])).toBe(true);
    await expect(page).toHaveTitle(title);
    await expect(page).toHaveURL(products + 'add/');
    expect(pages).toHaveLength(0);
    expect(loads).toEqual([]);
});

test('admin related product search and nested category picker preserve the article and selected products', async ({page, context, isMobile}) => {
    await page.locator(entry('/admin/news/article/')).click();
    await page.locator('.object-tools .addlink').click();
    await expect(page).toHaveURL('/admin/news/article/add/');
    const loads = watchPageLoads(page);
    const editor = page.frameLocator('#id_content_ifr').locator('body');
    await editor.fill('Bài viết đang soạn');
    const dialog = page.locator('.related-dialog[open]');
    const choose = page.locator('.field-products .related-choose');
    await choose.click();
    await dialog.locator('.paginator a').filter({hasText: /^2$/}).click();
    await expect(dialog.locator('.this-page')).toHaveText('2');
    const item = dialog.locator('[data-popup-opener]').first();
    const selected = await item.getAttribute('data-popup-opener');
    await item.click();
    await expect(page.locator(`#id_products_to option[value="${selected}"]`)).toHaveCount(1);
    await choose.click();
    await dialog.locator('[name=q]').fill('Vạn Lộc');
    await dialog.locator('[name=q]').press('Enter');
    await expect(dialog.locator('[data-popup-opener]')).toHaveCount(1);
    await item.click();
    await expect(page.locator('#id_products_to option')).toHaveCount(2);
    await expect(page.locator('#id_products_to')).toContainText('Vạn Lộc');
    await page.locator('#add_id_products').click();
    const product = dialog.first();
    const name = 'Sản phẩm từ bài viết ' + (isMobile ? 'di động' : 'máy tính');
    await product.locator('[name=name]').fill(name);
    const innerEditor = product.frameLocator('iframe.tox-edit-area__iframe').locator('body');
    await innerEditor.fill('Mô tả sản phẩm mới');
    await innerEditor.press('Control+k');
    await expect(product.locator('.tox-dialog')).toBeVisible();
    await product.locator('.tox-dialog').getByRole('button', {name: /Đóng/i}).click();
    await product.locator('.field-category .related-choose').click();
    await expect(dialog).toHaveCount(2);
    await dialog.last().locator('[data-popup-opener]').first().click();
    await expect(dialog).toHaveCount(1);
    await expect(product.locator('[name=category]')).not.toHaveValue('');
    await expect(product.locator('[name=name]')).toHaveValue(name);
    await expect(innerEditor).toContainText('Mô tả sản phẩm mới');
    await product.locator('[name=image]').setInputFiles(demoPhotos[1]);
    await product.locator('[name=price]').fill('45000');
    await product.locator('[name=summary]').fill('Mô tả ngắn');
    await product.locator('[name=planting_methods]').selectOption({index: 0});
    await product.locator('[name=_save]').click();
    await expect(dialog).toHaveCount(0);
    await expect(editor).toContainText('Bài viết đang soạn');
    await expect(page.locator('.tox-tinymce')).toHaveCount(1);
    await expect(page.locator('#id_products_to option')).toHaveCount(3);
    await expect(page.locator('#id_products_to')).toContainText(name);
    await expect(page.locator('#id_products_to')).toContainText('Vạn Lộc');
    await expect(page.locator(`#id_products_to option[value="${selected}"]`)).toHaveCount(1);
    expect(context.pages()).toHaveLength(1);
    expect(loads).toEqual([]);
    // Remove the temporary product before subsequent storefront tests.
    const id = await page.locator('#id_products_to option').filter({hasText: name}).getAttribute('value');
    await page.goto(products + id + '/delete/');
    await page.locator('.delete-confirmation #content input[type=submit]').click();
    await expect(page.locator('.messagelist .success')).toContainText(name);
});

test('admin related lookup failure and cancel leave both the draft and multi-selection intact', async ({page}) => {
    await page.goto(products + 'add/');
    const loads = watchPageLoads(page);
    const methods = page.locator('#id_planting_methods');
    const [initial] = await methods.selectOption({index: 0});
    const editor = page.frameLocator('#id_content_ifr').locator('body');
    await editor.fill('Giữ lại khi mất kết nối');
    const dialog = page.locator('.related-dialog[open]');
    const lookup = page.locator('.field-planting_methods .related-choose');
    await page.route('**/admin/shop/plantingmethod/?*', route => route.abort(), {times: 1});
    await lookup.click();
    await expect(dialog.getByRole('alert')).toBeVisible();
    await dialog.locator('.related-close').click();
    await expect(page.locator('#id_planting_methods option:checked')).toHaveCount(1);
    await lookup.click();
    await dialog.locator(`[data-popup-opener]:not([data-popup-opener="${initial}"])`).first().click();
    await expect(page.locator('#id_planting_methods option:checked')).toHaveCount(2);
    await page.locator('#add_id_planting_methods').click();
    await dialog.locator('[name=name]').fill('Không lưu phương pháp này');
    await page.keyboard.press('Escape');
    await expect(dialog).toHaveCount(0);
    await expect(page.locator('#id_planting_methods option:checked')).toHaveCount(2);
    await expect(editor).toContainText('Giữ lại khi mất kết nối');
    expect(loads).toEqual([]);
});

test('a slow admin request cannot replace the last menu selection', async ({page}) => {
    let finish;
    const delayed = new Promise(resolve => { finish = resolve; });
    await page.route('**/admin/shop/product/', async route => {
        await delayed;
        await route.continue();
    });
    const cancelled = page.waitForEvent('requestfailed', request => request.url().endsWith(products));
    const requested = page.waitForRequest(request => request.url().endsWith(products));
    try {
        await page.locator(entry(products)).click();
        await requested;
        await page.locator(entry(reviews)).click();
        await expect(page).toHaveURL(reviews);
        await cancelled;
    } finally {
        finish();
    }
    await expect(page.locator('body')).toHaveClass(/model-review/);
    await expect(page.locator('#nav-sidebar a[aria-current]')).toHaveAttribute('href', reviews);
});

test('admin creates a subscriber, exports filtered rows and confirms deletion', async ({page, isMobile}) => {
    const loads = watchPageLoads(page);
    const email = `admin-export-${isMobile ? 'mobile' : 'desktop'}@example.invalid`;
    await page.locator(entry('/admin/shop/subscriber/')).click();
    await page.locator('.object-tools .addlink').click();
    await page.locator('#id_email').fill(email);
    await page.locator('[name=_save]').click();
    await expect(page.locator('.messagelist .success')).toContainText(email);
    await page.locator('#searchbar').fill(email);
    await page.locator('#searchbar').press('Enter');
    await expect(page.locator('.messagelist')).toHaveCount(0);
    await page.locator('input.action-select').check();
    await page.locator('select[name=action]').selectOption('deactivate_selected');
    await page.locator('button[name=index]').click();
    await expect(page.locator('.messagelist')).toContainText('Đã tạm dừng 1 email');
    await page.locator('select[name=action]').selectOption('export_csv');
    await page.locator('button[name=index]').click();
    await expect(page.locator('.messagelist .warning')).toBeVisible();
    expect(loads).toEqual([]);
    await page.locator('input.action-select').check();
    await page.locator('select[name=action]').selectOption('export_csv');
    const download = page.waitForEvent('download');
    await page.locator('button[name=index]').click();
    const csv = await download;
    expect(csv.suggestedFilename()).toMatch(/^nhan-tin-.*\.csv$/);
    expect(await readFile(await csv.path(), 'utf8')).toContain(email);
    await page.locator('select[name=action]').selectOption('delete_selected');
    await page.locator('button[name=index]').click();
    await page.locator('.delete-selected-confirmation #content input[type=submit]').click();
    await expect(page.locator('.messagelist .success')).toBeVisible();
    await expect(page.locator('#changelist')).not.toContainText(email);
    // Only the native CSV download should navigate.
    expect(loads).toHaveLength(1);
    expect(new URL(loads[0]).searchParams.get('q')).toBe(email);
});

test('admin save and add another submits once while an upload or save is pending', async ({page, isMobile}) => {
    const loads = watchPageLoads(page);
    const path = '/admin/shop/subscriber/add/';
    const email = `admin-pending-${isMobile ? 'mobile' : 'desktop'}@example.invalid`;
    await page.locator(entry(path)).click();
    await page.locator('#id_email').fill(email);
    let finish;
    const delayed = new Promise(resolve => { finish = resolve; });
    const posts = [];
    await page.route('**/admin/shop/subscriber/add/', async route => {
        if (route.request().method() === 'POST') {
            posts.push(route.request());
            await delayed;
        }
        await route.continue();
    });
    const form = page.locator('#subscriber_form');
    const button = form.locator('[name=_addanother]');
    try {
        await button.click();
        await expect(form).toHaveAttribute('aria-busy', 'true');
        await button.evaluate(input => input.form.requestSubmit(input));
    } finally {
        finish();
    }
    await expect(page.locator('.messagelist .success')).toContainText(email);
    await expect(page).toHaveURL(path);
    await expect(page.locator('#id_email')).toHaveValue('');
    await expect(form).not.toHaveAttribute('aria-busy', 'true');
    expect(posts).toHaveLength(1);
    expect(loads).toEqual([]);
});

test('admin drafts survive reload, validation and a closed tab with files, selections and rich text', async ({page, context, isMobile}) => {
    const title = 'Cây lưu nháp ' + (isMobile ? 'điện thoại' : 'máy tính');
    const path = products + 'add/';
    const editor = tab => tab.frameLocator('#id_content_ifr').locator('body');
    const upload = tab => tab.locator('#id_image');
    const posts = [];
    page.on('request', request => {
        if (request.method() === 'POST') posts.push(request.url());
    });
    await page.goto(path);
    await page.locator('#id_name').fill(title);
    await page.locator('#id_summary').fill('Cây trồng trong nhà');
    await page.locator('#id_price').fill('0');
    const [category] = await page.locator('#id_category').selectOption({index: 1});
    const methods = await page.locator('#id_planting_methods').selectOption([{index: 0}, {index: 1}]);
    await upload(page).setInputFiles(demoPhotos[0]);
    await editor(page).fill('Giữ định dạng sau khi tải lại');
    await editor(page).press('Control+a');
    await editor(page).press('Control+b');
    await page.reload();
    await expect(page.locator('.draft-notice')).toContainText('Đã khôi phục');
    await expect(editor(page).locator('strong')).toContainText('Giữ định dạng sau khi tải lại');
    await expect(page.locator('#id_category')).toHaveValue(category);
    await expect(page.locator('#id_planting_methods')).toHaveValues(methods);
    await expect(upload(page)).not.toHaveValue('');
    expect(posts).toEqual([]);
    await page.locator('[name=_continue]').click();
    await expect(page.locator('.field-price .errorlist')).toBeVisible();
    await page.locator('#id_price').fill('87000');
    await upload(page).setInputFiles(demoPhotos[1]);
    await expect(page.locator('.draft-notice')).toContainText('Đã lưu nháp');
    await page.close();

    const next = await context.newPage();
    next.on('pageerror', error => errors.get(page).push(error.message));
    await next.goto(path);
    await expect(next.locator('#id_name')).toHaveValue(title);
    await expect(next.locator('#id_price')).toHaveValue('87000');
    await expect(editor(next).locator('strong')).toContainText('Giữ định dạng sau khi tải lại');
    const image = await upload(next).evaluate(async input => {
        const file = input.files[0];
        return [file.name, file.size, (await file.arrayBuffer()).byteLength];
    });
    const bytes = (await readFile(demoPhotos[1])).length;
    expect(image).toEqual([demoPhotos[1].split('/').pop(), bytes, bytes]);
    await next.locator('[name=_continue]').click();
    await expect(next).toHaveURL(/\/product\/\d+\/change\//);
    await expect(next.locator('.messagelist .success')).toContainText(title);
    await next.locator('.admin-preview').evaluate(photo => photo.decode());
    await expect(editor(next).locator('strong')).toContainText('Giữ định dạng sau khi tải lại');
    const edit = next.url();
    await next.goto(path);
    await expect(editor(next)).toBeVisible();
    await expect(next.locator('.draft-notice')).toBeHidden();
    await expect(next.locator('#id_name')).toHaveValue('');
    await expect(upload(next)).toHaveValue('');
    await next.goto(edit.replace('/change/', '/delete/'));
    await next.locator('.delete-confirmation #content input[type=submit]').click();
    await expect(next).toHaveURL(products);
});

test('admin drafts keep each edit separate, restore after HTMX and discard to the server values', async ({page}) => {
    await page.goto(products);
    const links = page.locator('#result_list .field-name a');
    const first = await links.nth(0).getAttribute('href');
    const second = await links.nth(1).getAttribute('href');
    await links.nth(0).click();
    const editor = page.frameLocator('#id_content_ifr').locator('body');
    await expect(editor).toBeVisible();
    const original = await editor.innerText();
    const name = await page.locator('#id_name').inputValue();
    await page.locator('#id_name').fill('Tên chưa lưu');
    await page.locator('#id_image').setInputFiles(demoPhotos[1]);
    await editor.fill('Mô tả mới');
    await page.locator('.breadcrumbs a[href="' + products + '"]').click();
    await page.locator('#result_list .field-name a[href="' + second + '"]').click();
    await expect(editor).toBeVisible();
    await expect(page.locator('#id_name')).not.toHaveValue('Tên chưa lưu');
    await expect(page.locator('#id_image')).toHaveValue('');
    await page.goBack();
    await page.locator('#result_list .field-name a[href="' + first + '"]').click();
    await expect(page.locator('#id_name')).toHaveValue('Tên chưa lưu');
    await expect(editor).toHaveText('Mô tả mới');
    page.once('dialog', dialog => dialog.accept());
    await page.getByRole('button', {name: 'Bỏ bản nháp'}).click();
    await expect(page.locator('.draft-notice')).toBeHidden();
    await expect(page.locator('#id_name')).toHaveValue(name);
    await expect(page.locator('#id_image')).toHaveValue('');
    expect(await editor.innerText()).toBe(original);
    await page.reload();
    await expect(editor).toBeVisible();
    await expect(page.locator('.draft-notice')).toBeHidden();
    await expect(page.locator('#id_name')).toHaveValue(name);
});

test('admin drafts restore the article selector and the unsaved related form independently', async ({page}) => {
    await page.goto('/admin/news/article/add/');
    await page.locator('#id_name').fill('Bài viết chưa lưu');
    const from = page.locator('#id_products_from');
    const [product] = await from.selectOption({index: 0});
    await page.locator('#id_products_add').click();
    await page.locator('#add_id_products').click();
    const dialog = page.locator('.related-dialog[open]');
    await dialog.locator('[name=name]').fill('Tên trong hộp thoại');
    await dialog.locator('[name=image]').setInputFiles(demoPhotos[0]);
    await dialog.frameLocator('iframe').locator('body').fill('Nội dung sản phẩm liên quan');
    await page.reload();
    await expect(page.locator('#id_name')).toHaveValue('Bài viết chưa lưu');
    await expect(page.locator('#id_products_to option')).toHaveAttribute('value', product);
    await expect(page.locator('#id_products_from option[value="' + product + '"]')).toHaveCount(0);
    await page.locator('#add_id_products').click();
    await expect(dialog.locator('[name=name]')).toHaveValue('Tên trong hộp thoại');
    await expect(dialog.locator('[name=image]')).not.toHaveValue('');
    await expect(dialog.frameLocator('iframe').locator('body')).toHaveText('Nội dung sản phẩm liên quan');
    await dialog.locator('.related-close').click();
    await expect(page.locator('#id_name')).toHaveValue('Bài viết chưa lưu');
});

test('admin drafts are account-specific and ask before replacing newer server data', async ({page, isMobile}) => {
    const path = '/admin/shop/subscriber/';
    const address = (isMobile ? 'mobile' : 'desktop') + '@example.invalid';
    const email = page.locator('#id_email');
    const save = page.locator('[name=_continue]');
    await page.goto(path + 'add/');
    await email.fill('original-' + address);
    await save.click();
    await expect(page).toHaveURL(/\/subscriber\/\d+\/change\//);
    const edit = page.url();
    async function switchAccount(account) {
        const loads = watchPageLoads(page);
        await page.locator('.admin-user-trigger').click();
        await page.getByRole('button', {name: 'Đăng xuất'}).click();
        await page.getByRole('link', {name: 'Đăng nhập lại'}).click();
        await signIn(page, account);
        await page.locator(entry(path)).click();
        await page.locator('#result_list a[href="' + new URL(edit).pathname + '"]').first().click();
        await expect(page).toHaveURL(edit);
        expect(loads).toEqual([]);
    }
    await email.fill('draft-' + address);
    await expect(page.locator('.draft-notice')).toContainText('Đã lưu nháp');
    await switchAccount('editor');
    await expect(email).toHaveValue('original-' + address);
    await email.fill('editor-' + address);
    await save.click();
    await expect(page.locator('.messagelist .success')).toBeVisible();
    await switchAccount('admin');
    await expect(page.locator('.draft-notice')).toContainText('đã thay đổi trên máy chủ');
    await expect(page.locator('.draft-notice')).toBeFocused();
    await expect(email).toHaveValue('editor-' + address);
    await page.getByRole('button', {name: 'Dùng bản nháp'}).click();
    await expect(email).toHaveValue('draft-' + address);
    await save.click();
    await expect(page.locator('.messagelist .success')).toBeVisible();
    await page.reload();
    await expect(email).toHaveValue('draft-' + address);
    await expect(page.locator('.draft-notice')).toBeHidden();
    await page.goto(edit.replace('/change/', '/delete/'));
    await page.locator('.delete-confirmation #content input[type=submit]').click();
    await expect(page).toHaveURL(path);
});

test('admin drafts skip credentials, CSRF, row actions and hidden values', async ({page}) => {
    const loads = watchPageLoads(page);
    await page.locator(entry('/admin/auth/user/')).click();
    await page.locator('#result_list .field-username a').filter({hasText: 'staff_e2e'}).click();
    await page.locator('.field-password a[href$="/password/"]').click();
    await expect(page.locator('#id_password1')).toBeVisible();
    await expect(page.locator('.draft-notice')).toHaveCount(0);
    expect(loads).toEqual([]);
    await page.goto('/admin/auth/user/add/');
    await page.locator('#id_username').fill('draft_test');
    await page.locator('#id_password1').fill('never-persist-this');
    await expect(page.locator('.draft-notice')).toContainText('Đã lưu nháp');
    await page.reload();
    await expect(page.locator('#id_username')).toHaveValue('draft_test');
    await expect(page.locator('#id_password1')).toHaveValue('');
    await page.goto(reviews);
    const box = page.locator('input[name=form-0-is_visible]');
    const checked = await box.isChecked();
    await box.click();
    await page.locator('input.action-select').first().check();
    await page.locator('select[name=action]').selectOption('delete_selected');
    await page.reload();
    await expect(box).toBeChecked({checked: !checked});
    await expect(page.locator('input.action-select:checked')).toHaveCount(0);
    await expect(page.locator('select[name=action]')).toHaveValue('');
    const keys = await page.evaluate(async () => {
        const open = indexedDB.open('shopnews-admin-drafts');
        const db = await new Promise(resolve => { open.onsuccess = () => resolve(open.result); });
        const rows = db.transaction('forms').objectStore('forms').getAll();
        return new Promise(resolve => {
            rows.onsuccess = () => resolve(rows.result.flatMap(row => Object.keys(row.values)).sort());
        });
    });
    expect(keys).toEqual(['form-0-is_visible', 'username']);
});

test('admin drafts restore stock notes without submitting movements or changing hidden stock', async ({page}) => {
    await page.goto(products + '24/stock/');
    const expected = page.locator('[name=expected_stock]');
    const current = await expected.inputValue();
    await page.locator('#id_quantity').fill('9');
    await page.locator('#id_note').fill('Kiểm đếm cuối ngày');
    await page.reload();
    await expect(page.locator('#id_note')).toHaveValue('Kiểm đếm cuối ngày');
    await expect(page.locator('#id_quantity')).toHaveValue('9');
    await expect(expected).toHaveValue(current);
});

test('admin drafts warn when storage is blocked and leave the editor and manual validation usable', async ({page}) => {
    await page.addInitScript(() => Object.defineProperty(window, 'indexedDB', {value: undefined}));
    await page.goto(products + 'add/');
    await expect(page.locator('.draft-notice')).toContainText('Không thể lưu');
    const editor = page.frameLocator('#id_content_ifr').locator('body');
    await editor.fill('Vẫn soạn được nội dung');
    await page.locator('#id_image').setInputFiles(demoPhotos[0]);
    await page.locator('[name=_continue]').click();
    await expect(page.locator('.field-name .errorlist')).toBeVisible();
    await expect(editor).toHaveText('Vẫn soạn được nội dung');
    await expect(page.locator('#id_image')).not.toHaveValue('');
});

test.describe('native admin navigation', () => {
    test.use({javaScriptEnabled: false});
    test('lists and GET search work without scripts', async ({page}) => {
        await page.locator(entry(products)).click();
        await page.locator('#searchbar').fill('Vạn Lộc');
        await page.locator('#searchbar').press('Enter');
        await expect(page.locator('#result_list tbody tr')).toHaveCount(1);
        await expect(page.locator('#result_list')).toContainText('Cây Vạn Lộc');
    });
});

test('warehouse inspects failed delivery once and customer sees original delivery date', async ({page, browser, baseURL, viewport}) => {
    test.setTimeout(60000);
    const customer = await browser.newPage({baseURL, viewport});
    await customer.route('https://**/*', route => route.abort());
    try {
        await page.goto(products + '23/stock/');
        await page.locator('#id_movement_type').selectOption('adjust');
        const stock = Number(await page.locator('#id_expected_stock').inputValue()) + 3;
        await page.locator('#id_quantity').fill(String(stock));
        await page.locator('#id_note').fill('Kiểm kê kiện');
        await page.locator('.stock-form button[type=submit]').click();
        await expect(page.locator('.stock-tools').first()).toContainText('Tồn kho · ' + stock);
        await customer.goto('/san-pham/cay-truong-sinh/');
        await customer.locator('#buy-product button[type=submit]').click();
        await expect(customer.locator('#cart-drawer .total')).toBeVisible();
        await customer.goto('/thanh-toan/');
        await customer.getByLabel('Họ và tên').fill('Minh An');
        await customer.getByLabel('Email', {exact:true}).fill('stock@example.invalid');
        await customer.getByLabel('Số điện thoại').fill('0912345678');
        await customer.getByLabel('Địa chỉ giao hàng').fill('Hà Nội');
        await customer.getByRole('button', {name:'Đặt hàng'}).click();
        const code = await customer.locator('#order-code').innerText();
        await expect(customer.locator('.bill')).toContainText('Dự kiến giao');
        await page.goto('/admin/shop/order/?q=' + code);
        await page.locator('#result_list .field-code a').click();
        for (const status of ['confirm','delivery','returned']) {
            await page.locator('#id_status').selectOption(status);
            if (status === 'returned') await page.locator('#id_hold_return_stock').check();
            await page.locator('input[name=_continue]').click();
            await expect(page.locator('#id_status option:checked')).toHaveAttribute('selected','');
        }
        await page.getByRole('link',{name:'Kiểm tra kiện hoàn',exact:true}).last().click();
        await page.locator('#result_list tbody th a').click();
        await page.locator('#id_good').fill('1');
        await page.locator('input[name=_save]').click();
        await expect(page.locator('.messagelist .success')).toBeVisible();
        await customer.reload();
        await expect(customer.locator('main')).toContainText('Bạn không cần thanh toán');
        await customer.goto('/san-pham/cay-truong-sinh/');
        await expect(customer.locator('.availability')).toContainText('Còn ' + stock);
    } finally {
        await customer.close();
    }
});
