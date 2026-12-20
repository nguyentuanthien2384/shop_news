import { test, expect } from '@playwright/test';

const errors = new WeakMap();
test.beforeEach(async ({ page }) => {
    errors.set(page, []);
    page.on('pageerror', error => errors.get(page).push(error.message));
    page.on('response', response => {
        if (response.url().startsWith('http://127.0.0.1:') && response.status() >= 400)
            errors.get(page).push(response.status() + ' ' + response.url());
    });
    await page.route('https://**/*', route => route.abort());
});
test.afterEach(async ({ page }) => expect(errors.get(page)).toEqual([]));

async function fits(page) {
    await page.evaluate(() => document.fonts.ready);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
}

// Swiper reorders the same elements to keep the next and previous groups adjacent.
function group(list, index) {
    return list.locator(`[data-swiper-slide-index="${index}"]`);
}

async function groupOffset(list, index) {
    return group(list, index).evaluate(slide =>
        slide.getBoundingClientRect().left - slide.closest('.swiper').getBoundingClientRect().left);
}

async function expectGroup(list, index) {
    const slide = group(list, index);
    await expect(slide).toHaveClass(/swiper-slide-active/);
    await expect(slide).toHaveCSS('opacity', '1');
    await expect.poll(async () => Math.abs(await groupOffset(list, index))).toBeLessThan(1);
}

test('dragging recommendations follows the mouse and snaps without opening a product', async ({ page }) => {
    await page.goto('/');
    const track = page.locator('[data-slider="recommendations"] .swiper');
    await track.evaluate(el => el.scrollIntoView({block: 'center'}));
    const { x, y, width } = await track.boundingBox();
    const mouse = page.mouse;
    await mouse.move(x + 32, y + 30);
    await mouse.down();
    await mouse.move(x - 48, y + 30, {steps: 6});
    expect(await groupOffset(track, 0)).toBeCloseTo(-80, 0);
    await expect(group(track, 0)).toHaveCSS('opacity', '1');
    await expect(group(track, 1)).toHaveCSS('opacity', '1');
    await mouse.move(x + 32 - width * 0.7, y + 30, {steps: 8});
    expect(Math.abs(await groupOffset(track, 0) + width * 0.7)).toBeLessThan(1);
    await mouse.up();
    await expectGroup(track, 1);

    // A fast flick may produce only one move event over the same link.
    await mouse.move(x + width - 20, y + 30);
    await mouse.down();
    await mouse.move(x + width - 120, y + 30);
    await mouse.up();
    await expectGroup(track, 2);

    // Losing focus or reversing the drag must leave the current group in place.
    await mouse.down();
    await mouse.move(x + width - 20, y + 30, {steps: 4});
    expect(await groupOffset(track, 2)).toBeCloseTo(100, 0);
    await page.evaluate(() => window.dispatchEvent(new Event('blur')));
    await mouse.up();
    await expectGroup(track, 2);
    await mouse.down();
    await mouse.move(x + width - 120, y + 30, {steps: 4});
    await mouse.move(x + width - 20, y + 30, {steps: 4});
    await mouse.up();
    await expectGroup(track, 2);
    await mouse.down();
    await mouse.move(x + width - 2, y + 30, {steps: 3});
    expect(await groupOffset(track, 2)).toBeCloseTo(18, 0);
    await mouse.up();
    await expectGroup(track, 2);

    // Grab the track again before the first snap has finished.
    for (let i = 0; i < 2; i++) {
        await mouse.move(x + 40, y + 30);
        await mouse.down();
        await mouse.move(x + 130, y + 30);
        await mouse.up();
    }
    await expectGroup(track, 0);
    await expect(page).toHaveURL('/');
    await group(track, 0).locator('.pick').first().click();
    await expect(page.locator('.detail-copy')).toBeVisible();
});

test('product groups wrap in both directions without gaps or duplicate links', async ({ page }) => {
    await page.goto('/');
    const track = page.locator('[data-slider="recommendations"] .swiper');
    await track.evaluate(el => el.scrollIntoView({block: 'center'}));
    const { x, y, width } = await track.boundingBox();
    const stride = await groupOffset(track, 1);
    const products = await group(track, 2).locator('.pick').allTextContents();
    const mouse = page.mouse;
    let current = 0;
    for (const direction of [1, -1, -1, -1, -1, 1]) {
        const next = (current - direction + 3) % 3;
        const start = x + width * (direction === 1 ? 0.2 : 0.8);
        await mouse.move(start, y + 30);
        await mouse.down();
        for (const distance of [30, 100, 240]) {
            await mouse.move(start + direction * distance, y + 30, {steps: 3});
            expect(await groupOffset(track, current)).toBeCloseTo(direction * distance, 0);
            expect(await groupOffset(track, next)).toBeCloseTo(direction * (distance - stride), 0);
        }
        await mouse.up();
        await expectGroup(track, next);
        current = next;
    }
    await expect(track.locator('.pick')).toHaveCount(9);
    await expect(track.locator('.swiper-slide-active .pick')).toHaveText(products);
    await group(track, 2).locator('.pick').first().click();
    await expect(page.locator('.detail-copy')).toBeVisible();
    await page.goBack();
    await expectGroup(track, 2);
    await expect(track.locator('.swiper-slide-active .pick')).toHaveText(products);
});

test('horizontal wheel moves one product list and vertical wheel scrolls the page', async ({page}) => {
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await page.goto('/');
    const list = page.locator('[data-slider="recommendations"]');
    await list.locator('.swiper').hover();
    await expect(list.locator('.swiper-wrapper')).toHaveCSS('transition-duration', '0s');
    const y = await page.evaluate(() => scrollY);
    await page.mouse.wheel(-100, 0);
    await expectGroup(list, 2);
    expect(await page.evaluate(() => scrollY)).toBe(y);
    await page.mouse.wheel(0, 100);
    await expect.poll(() => page.evaluate(() => scrollY)).toBeGreaterThan(y);
    await expectGroup(list, 2);
    await expectGroup(page.locator('[data-slider="latest"]'), 0);
    await list.locator('[data-next]').click();
    await expectGroup(list, 0);
});

test('returning from a product keeps each slider on the same group', async ({ page }) => {
    await page.goto('/');
    const lists = page.locator('.rankings .pick-list');
    const positions = [1, 2, 1];
    for (const [i, position] of positions.entries()) {
        const list = lists.nth(i);
        await list.locator(position === 1 ? '[data-next]' : '[data-prev]').click();
        await expectGroup(list, position);
    }

    const picks = lists.locator('.swiper-slide-active .pick');
    const products = await picks.allTextContents();
    for (const list of [lists.first(), lists.last()]) {
        const product = list.locator('.swiper-slide-active .pick').first();
        await product.click();
        await expect(page.locator('.detail-copy')).toBeVisible();
        await page.goBack();
        await expect(lists.locator('.swiper-initialized')).toHaveCount(3);
        await expect(picks).toHaveText(products);
        await expect(product).toBeInViewport();
    }

    await page.goForward();
    await expect(page.locator('.detail-copy')).toBeVisible();
    await page.goBack();
    await expect(picks).toHaveText(products);

    for (const [i, position] of positions.entries()) {
        const list = lists.nth(i);
        await expect(list.locator('.swiper-wrapper')).not.toHaveCSS('overflow-x', /auto|scroll/);
        await list.locator('[data-prev]').click();
        await expectGroup(list, position - 1);
        await list.locator('[data-next]').click();
        await expectGroup(list, position);
    }
});

test('featured categories, product search and catalog filters', async ({ page, isMobile }) => {
    await page.goto('/');
    await fits(page);
    const tabs = page.locator('.featured-tabs a');
    await tabs.nth(1).click();
    await expect(tabs.nth(1)).toHaveAttribute('aria-current', 'true');
    await expect(page.locator('.product-grid:visible')).toHaveCount(1);
    await page.getByLabel('Tìm sản phẩm').fill('Vạn');
    await expect(page.locator('#product-suggestions')).toContainText('Cây Vạn Lộc');
    await page.getByLabel('Tìm sản phẩm').press('Enter');
    await expect(page.locator('#catalog')).toContainText('Cây Vạn Lộc');
    await page.getByLabel('Tìm sản phẩm').fill('');
    await expect(page.locator('.catalog-tools')).toContainText('58 sản phẩm');
    await expect(page.locator('.filter-open')).toBeVisible({ visible: isMobile });
    if (isMobile) await page.locator('.filter-open').click();
    await page.getByLabel('Giá đến').fill('300000');
    await page.getByRole('button', {name: 'Áp dụng'}).click();
    await expect(page).toHaveURL(/maxPrice=300000/);
    await page.locator('#sort-product').selectOption('price');
    await expect(page).toHaveURL(/order=price/);
    await page.locator('.pagination').getByText('2', {exact:true}).click();
    await expect(page).toHaveURL(/page=2/);
    await expect(page).toHaveURL(/maxPrice=300000/);
    await fits(page);
});

test('stock limits on the product page and in the cart drawer', async ({ page }) => {
    await page.goto('/san-pham/cay-trang-nguyen/');
    await expect(page.locator('.detail-copy')).toContainText('Còn 2 sản phẩm');
    const increase = page.locator('.buy-form').getByLabel('Tăng');
    await increase.click();
    await increase.click();
    await expect(page.getByRole('spinbutton', {name: 'Số lượng'})).toHaveValue('2');
    await page.locator('.buy-form button[type=submit]').click();
    const drawer = page.locator('#cart-drawer');
    await expect(drawer.getByLabel('Tăng')).toBeDisabled();
    await drawer.getByRole('button', {name: 'Giảm', exact: true}).click();
    await expect(drawer.getByLabel('Tăng')).toBeEnabled();
    await fits(page);
});

test('cart drawer, full cart, checkout and order tracking', async ({ page }) => {
    await page.goto('/');
    await page.locator('.plant:visible .add').first().click();
    const drawer = page.locator('#cart-drawer');
    await expect(drawer).toBeVisible();
    await expect(drawer.locator('.total')).toContainText('190.000đ');
    await drawer.getByLabel('Mã giảm giá').fill('xanh10');
    await drawer.getByRole('button', {name: 'Áp dụng'}).click();
    await expect(drawer.locator('.total')).toContainText('171.000đ');
    expect(await drawer.evaluate(el => el.scrollWidth <= el.clientWidth)).toBeTruthy();
    await drawer.getByRole('button', {name: 'Gỡ mã XANH10'}).click();
    await expect(drawer.locator('.total')).toContainText('190.000đ');
    await drawer.getByLabel('Tăng').click();
    await expect(drawer.locator('.total')).toContainText('380.000đ');
    await expect(page.locator('.bag span')).toHaveText('2');
    await drawer.getByLabel('Đóng giỏ hàng').click();
    await page.locator('.bag').click();
    await drawer.getByText('Xem trang giỏ hàng').click();
    await expect(page).toHaveURL('/gio-hang/');
    await page.getByRole('button', {name: 'Giảm', exact: true}).click();
    await expect(page.locator('.total')).toContainText('190.000đ');
    await page.getByLabel('Mã giảm giá').fill('XANH10');
    await page.getByRole('button', {name: 'Áp dụng'}).click();
    await expect(page.locator('.total')).toContainText('171.000đ');
    await fits(page);
    await page.getByText('Tiến hành đặt hàng').click();
    await expect(page.locator('.summary')).toContainText('−19.000đ');
    await expect(page.locator('.total')).toContainText('171.000đ');
    await page.getByLabel('Họ và tên').fill('Nguyễn An');
    await page.getByLabel('Email', {exact:true}).fill('an@example.invalid');
    await page.getByLabel('Số điện thoại').fill('0912345678');
    await page.getByLabel('Địa chỉ giao hàng').fill('Thủ Đức');
    await fits(page);
    await page.getByRole('button', {name:'Đặt hàng'}).click();
    await expect(page.locator('#order-code')).toBeVisible();
    await page.getByText('Kiểm tra đơn hàng', {exact:true}).click();
    await page.getByRole('button', {name:'Tra cứu'}).click();
    await expect(page.locator('.track')).toContainText('Chờ Xác Nhận');
    await expect(page.locator('main')).toContainText('Thủ Đức');
    await expect(page.locator('.total')).toContainText('171.000đ');
});

test('account, favorites, product reviews and logout', async ({ page }) => {
    const name = 'buyer' + Date.now();
    const password = 'Test-' + Date.now() + '-garden';
    await page.goto('/dang-ky/');
    await page.locator('[name=username]').fill(name);
    await page.locator('[name=email]').fill(name + '@example.invalid');
    await page.locator('[name=password1]').fill(password);
    await page.locator('[name=password2]').fill(password);
    await page.locator('.account button').click();
    await expect(page.locator('[name=password]')).toBeVisible();
    await page.locator('[name=username]').fill(name);
    await page.locator('[name=password]').fill(password);
    await page.locator('.account button').click();
    await page.locator('.plant:visible .favorite-button').first().click();
    await expect(page.locator('.favorite-button[aria-pressed=true]')).toHaveCount(1);
    await page.getByLabel('Sản phẩm yêu thích', {exact:true}).click();
    await expect(page.locator('.plant')).toHaveCount(1);
    await page.locator('.plant .favorite-button').click();
    await expect(page.locator('main')).toContainText('Bạn chưa có sản phẩm yêu thích nào.');
    await page.locator('.chips').getByText('Hồ sơ cá nhân').click();
    await page.getByLabel('Họ và tên').fill('Nguyễn An');
    await page.getByRole('button', {name:'Lưu thay đổi'}).click();
    await expect(page.locator('.message')).toContainText('Đã cập nhật hồ sơ');
    await page.goto('/san-pham/cay-van-loc/');
    await page.getByLabel('Số sao').selectOption('5');
    await page.getByLabel('Nhận xét').fill('Cây rất đẹp');
    await page.getByRole('button', {name: 'Gửi đánh giá'}).click();
    const review = page.locator('#reviews article').filter({hasText: name});
    await expect(review).toContainText('Cây rất đẹp');
    await page.getByLabel('Số sao').selectOption('4');
    await page.getByRole('button', {name: 'Cập nhật đánh giá'}).click();
    await expect(review.getByRole('img')).toHaveAccessibleName('4 sao');
    await fits(page);
    await page.locator('.actions summary').click();
    await page.getByRole('button', {name:'Đăng xuất'}).click();
    await expect(page.locator('.garden-hero')).toBeVisible();
});

test('storefront, guides and admin share the store brand', async ({ page }) => {
    await page.goto('/cam-nang/');
    const icon = await page.locator('link[rel=icon]').getAttribute('href');
    const brand = page.locator('.brand');
    await expect(brand).toHaveText(['Nopiko', 'Nopiko']);
    await expect(brand.first()).toHaveAccessibleName('Nopiko, trang chủ');
    for (const logo of await brand.locator('img').all()) {
        await expect(logo).toHaveAttribute('src', icon);
        expect(await logo.evaluate(img => img.naturalWidth)).toBeGreaterThan(0);
    }
    await page.locator('header .brand').click();
    await expect(page).toHaveURL('/');
    await expect(page).toHaveTitle(/Nopiko$/);
    await expect(page.locator('footer a[href^="mailto:"]')).toHaveText('chao@nopiko.example');
    await page.locator('footer').getByRole('link', { name: 'Liên hệ' }).click();
    const info = page.locator('.contact-info');
    await expect(info.locator('a[href="tel:02800006868"]')).toHaveText('028 0000 6868');
    await expect(info.locator('a[href="mailto:chao@nopiko.example"]')).toBeVisible();
    await expect(info).toContainText('08:00–18:00 hằng ngày');
    await expect(page.locator('#loi-nhan')).toBeVisible();
    await fits(page);
    await page.goto('/admin/login/');
    await expect(brand).toHaveText('Nopiko');
    await expect(brand).toHaveAccessibleName('Nopiko, trang quản trị');
    await expect(brand).toHaveAttribute('href', '/admin/');
    await expect(brand.locator('img')).toHaveAttribute('src', icon);
    await expect(page.locator('link[rel=icon]')).toHaveAttribute('href', icon);
    await fits(page);
});

test('about page links to the shop, guides and contact form', async ({ page, isMobile }) => {
    if (isMobile) await page.setViewportSize({width: 320, height: 640});
    await page.goto('/gioi-thieu/');
    await fits(page);
    const main = page.locator('main');
    await expect(main.getByRole('link', {name: 'Khám phá cửa hàng'})).toHaveAttribute('href', '/cua-hang/');
    await expect(main.getByRole('link', {name: 'Đọc cẩm nang chăm cây'})).toHaveAttribute('href', '/cam-nang/');
    await main.getByRole('link', {name: 'Nhờ tư vấn chọn cây'}).click();
    await expect(page.locator('#loi-nhan')).toBeInViewport();
    const directions = page.getByRole('link', {name: 'Xem đường đi'});
    const map = page.getByTitle('Bản đồ Nopiko');
    const address = await page.locator('.contact-details dd').first().innerText();
    expect(new URL(await directions.getAttribute('href')).searchParams.get('query')).toBe(address);
    expect(new URL(await map.getAttribute('src')).searchParams.get('q')).toBe(address);
    await fits(page);
});

test('primary navigation, both submenus and metadata stay in sync', async ({ page, isMobile }) => {
    await page.goto('/');
    const menu = page.locator(isMobile ? '.mobile-menu nav' : '.desktop-nav');
    async function showMenu() {
        if (isMobile) await page.locator('.mobile-menu > summary').click();
        await expect(menu).toBeVisible();
    }
    for (const [label, path, search] of [
        ['Cửa hàng', '/cua-hang/', 'Tìm sản phẩm'],
        ['Cẩm nang', '/cam-nang/', 'Tìm bài viết'],
        ['Giới thiệu', '/gioi-thieu/', 'Tìm sản phẩm'],
        ['Liên hệ', '/lien-he/', 'Tìm sản phẩm'],
        ['Trang chủ', '/', 'Tìm sản phẩm'],
    ]) {
        await showMenu();
        await menu.getByRole('link', {name:label, exact:true}).click();
        await expect(page).toHaveURL(path);
        await expect(menu.locator('a[aria-current="page"]')).toHaveText(label);
        await expect(page.getByLabel(search, {exact:true})).toBeVisible();
        await expect(page.locator('link[rel=canonical]')).toHaveAttribute('href', page.url());
        await expect(page.locator('meta[name=description]')).toHaveAttribute('content', await page.locator('main').getAttribute('data-description'));
        await fits(page);
    }
    for (const [name, label] of [['Danh mục cây', 'Cây văn phòng'], ['Chuyên mục cẩm nang', 'Chăm sóc cây']]) {
        await showMenu();
        const toggle = menu.getByLabel(name, {exact:true});
        await toggle.click();
        const item = menu.getByRole('link', {name:label, exact:true});
        await expect(item).toBeVisible();
        await fits(page);
        await item.click();
        await expect(page.locator('main h1')).toHaveText(label);
        await expect(menu.locator('a[aria-current=true]')).toHaveText(label);
    }
    if (isMobile) {
        await page.setViewportSize({width:320, height:640});
        await fits(page);
        expect(await page.locator('.masthead .brand span').evaluate(el => el.scrollWidth <= el.clientWidth)).toBeTruthy();
    }
});

test('store, plant guide, related products and cart continuity', async ({ page, isMobile }) => {
    await page.goto('/san-pham/cay-van-loc/');
    await page.getByLabel('Tăng').click();
    await page.getByRole('button', {name:'Thêm vào giỏ hàng', exact:true}).click();
    await expect(page.locator('#cart-drawer .total')).toContainText('380.000đ');
    await page.keyboard.press('Escape');
    if (isMobile) await page.locator('.mobile-menu > summary').click();
    await page.locator('.site-header').getByRole('link', {name:'Cẩm nang'}).click();
    await expect(page.locator('#news-page')).toBeVisible();
    await expect(page.locator('.bag span')).toHaveText('2');
    await fits(page);
    const search = page.getByLabel('Tìm bài viết');
    await search.fill('Lưỡi Hổ');
    await search.press('Enter');
    await page.locator('.story .highlight').first().click();
    await expect(page.locator('.article')).toBeVisible();
    await expect(page).toHaveURL('/cam-nang/cham-soc-cay/tuoi-cay-luoi-ho-the-nao-de-tranh-ung-re/');
    await fits(page);
    await expect(page.locator('#news-page')).not.toContainText('Tin tổng hợp');
    await page.locator('.guide-plants h3').getByText('Cây Lưỡi Hổ').click();
    await expect(page.locator('.detail-copy h1')).toHaveText('Cây Lưỡi Hổ');
    await expect(page).toHaveURL('/san-pham/cay-luoi-ho/');
    await expect(page.locator('.plant-guides')).toContainText('Tưới cây Lưỡi Hổ');
    await page.getByRole('link', {name:'Tư vấn về Cây Lưỡi Hổ'}).click();
    await expect(page).toHaveURL('/lien-he/?cay=cay-luoi-ho');
    await expect(page.getByLabel('Lời nhắn', {exact:true})).toHaveValue(/Cây Lưỡi Hổ/);
    await page.locator('.bag').click();
    await page.getByLabel('Xóa', {exact:true}).click();
    await expect(page.locator('#cart-drawer')).toContainText('Giỏ hàng đang trống');
});

test('category, article pagination and contact validation', async ({ page }) => {
    await page.goto('/cam-nang/');
    await page.locator('.news-links').getByText('Chăm sóc cây').click();
    await expect(page.locator('.news-layout h1')).toContainText('Chăm sóc cây');
    await expect(page).toHaveURL('/cam-nang/cham-soc-cay/');
    await page.locator('.news-links').getByText('Tất cả bài viết').click();
    await page.locator('.pagination').getByText('2', { exact: true }).click();
    await expect(page).toHaveURL(/page=2/);
    await page.locator('.site-footer').getByText('Liên hệ').click();
    await page.locator('input[name=name]').fill('Nguyễn An');
    await page.locator('input[name=email]').fill('an@example.invalid');
    await page.locator('input[name=phone]').fill('123');
    await page.locator('textarea[name=message]').fill('Xin chào');
    await page.getByRole('button', { name: 'Gửi lời nhắn' }).click();
    await expect(page.locator('.error-message')).toContainText('Số điện thoại', { ignoreCase: true });
    await expect(page.locator('.error-message')).toBeInViewport({ratio: 1});
    await expect(page.locator('input[name=phone]')).toBeFocused();
    await expect(page.locator('textarea[name=message]')).toHaveValue('Xin chào');
    await page.locator('input[name=phone]').fill('0912345678');
    await page.getByRole('button', { name: 'Gửi lời nhắn' }).click();
    await expect(page.locator('main h1')).toContainText('Cảm ơn bạn đã liên hệ');
});

test.describe('Django fallback', () => {
    test.use({ javaScriptEnabled: false });
    test('ordinary forms still add and remove products', async ({ page }) => {
        await page.goto('/san-pham/cay-van-loc/');
        await page.locator('.buy-form input[type=number]').fill('2');
        await page.locator('.buy-form button[type=submit]').click();
        await expect(page.locator('.total')).toContainText('380.000đ');
        await page.getByLabel('Mã giảm giá').fill('XANH10');
        await page.getByRole('button', {name: 'Áp dụng'}).click();
        await expect(page.locator('.total')).toContainText('342.000đ');
        await page.getByLabel('Xóa', {exact:true}).click();
        await expect(page.locator('#cart-content')).toContainText('Giỏ hàng đang trống');
    });
});
