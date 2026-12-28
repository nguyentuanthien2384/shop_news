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
    await page.getByLabel('Tên đăng nhập').fill(account + '_e2e');
    await page.getByLabel('Mật khẩu', {exact: true}).fill(account + '-test-only');
    await page.getByRole('button', {name: 'Đăng nhập', exact: true}).click();
    await expect(page).toHaveURL('/admin/');
    await page.waitForLoadState('load');
}

test.beforeEach(async ({page}) => {
    errors.set(page, []);
    page.on('pageerror', error => errors.get(page).push(error.message));
    await page.route('https://**/*', route => route.abort());
    await login(page);
});
test.afterEach(async ({page}) => expect(errors.get(page)).toEqual([]));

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
    await page.locator('#searchbar').fill('Vạn Lộc');
    await page.locator('#searchbar').press('Enter');
    await expect(boxes).toHaveCount(1);
    await expect(page.locator('#result_list')).toContainText('Cây Vạn Lộc');
    expect(new URL(page.url()).searchParams.get('q')).toBe('Vạn Lộc');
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
    await expect(page.locator('#searchbar')).toHaveValue('Vạn Lộc');
    expect(loads).toEqual([]);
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
    await context.clearCookies();
    await page.locator(entry(products)).click();
    await expect(page.locator('#login-form input[name=next]')).toHaveValue(products);
    await expect(page.locator('#user-tools, #nav-sidebar')).toHaveCount(0);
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

test('admin drafts are account-specific and ask before replacing newer server data', async ({page, context, isMobile}) => {
    const path = '/admin/shop/subscriber/';
    const address = (isMobile ? 'mobile' : 'desktop') + '@example.invalid';
    const email = page.locator('#id_email');
    const save = page.locator('[name=_continue]');
    await page.goto(path + 'add/');
    await email.fill('original-' + address);
    await save.click();
    await expect(page).toHaveURL(/\/subscriber\/\d+\/change\//);
    const edit = page.url();
    await email.fill('draft-' + address);
    await expect(page.locator('.draft-notice')).toContainText('Đã lưu nháp');
    await context.clearCookies();
    await login(page, 'editor');
    await page.goto(edit);
    await expect(email).toHaveValue('original-' + address);
    await email.fill('editor-' + address);
    await save.click();
    await expect(page.locator('.messagelist .success')).toBeVisible();
    await context.clearCookies();
    await login(page);
    await page.goto(edit);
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
