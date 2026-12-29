import { test, expect } from '@playwright/test';
import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';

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

function watchNavigation(page) {
    const navigations = [];
    page.on('request', request => {
        if (request.isNavigationRequest() && request.frame() === page.mainFrame()) navigations.push(request.url());
    });
    page.on('popup', popup => navigations.push(popup.url()));
    return navigations;
}

test('the first frame of a new storefront page starts at the top', async ({ page }) => {
    await page.goto('/');
    const loads = watchNavigation(page);
    const link = page.locator('.site-footer a[href="/gioi-thieu/"]');
    await link.scrollIntoViewIfNeeded();
    expect(await page.evaluate(() => scrollY)).toBeGreaterThan(0);
    await page.evaluate(() => {
        window.headerLogo = document.querySelector('#site-header .brand img');
        window.firstFrame = new Promise(resolve => {
            document.addEventListener('htmx:afterSwap', () => {
                requestAnimationFrame(() => resolve(scrollY));
            }, { once: true });
        });
    });
    await link.click();
    await expect(page).toHaveURL('/gioi-thieu/');
    expect(await page.evaluate(() => window.firstFrame)).toBe(0);
    expect(await page.locator('#site-header .brand img').evaluate(img => img === window.headerLogo)).toBe(true);
    expect(loads).toEqual([]);
});

test('a slow storefront request cannot replace the last menu selection', async ({ page, isMobile }) => {
    await page.goto('/');
    const loads = watchNavigation(page);
    const menu = page.locator(isMobile ? '.mobile-menu nav' : '.desktop-nav');
    if (isMobile) await page.locator('.mobile-menu > summary').click();
    let finish;
    const delayed = new Promise(resolve => { finish = resolve; });
    await page.route('**/gioi-thieu/', async route => {
        await delayed;
        await route.continue();
    });
    const requested = page.waitForRequest(request => request.url().endsWith('/gioi-thieu/'));
    const cancelled = page.waitForEvent('requestfailed', request => request.url().endsWith('/gioi-thieu/'));
    try {
        await menu.getByText('Giới thiệu').click();
        await requested;
        await menu.getByText('Liên hệ').click();
        await expect(page).toHaveURL('/lien-he/');
        await cancelled;
    } finally {
        finish();
    }
    await expect(menu.locator('a[aria-current="page"]')).toHaveAttribute('href', '/lien-he/');
    expect(loads).toEqual([]);
});

async function expectPageMetadata(page, type) {
    const url = new URL(page.url());
    const number = url.searchParams.get('page');
    url.search = number && number !== '1' ? '?page=' + number : '';
    await expect(page.locator('head link[rel=canonical]')).toHaveAttribute('href', url.href);
    await expect(page.locator('head meta[name=robots]')).toHaveCount(0);
    await expect(page.locator('head meta[property="og:url"]')).toHaveAttribute('content', url.href);
    await expect(page.locator('head meta[property="og:title"]')).toHaveAttribute('content', await page.title());
    const description = await page.locator('head meta[name=description]').getAttribute('content');
    expect(description).toBeTruthy();
    await expect(page.locator('head meta[name="twitter:description"]')).toHaveAttribute('content', description);
    const schema = page.locator('head script[type="application/ld+json"]');
    if (type) {
        const graph = JSON.parse(await schema.textContent())['@graph'];
        const node = graph.find(item => item['@type'] === type);
        expect(type === 'BreadcrumbList' ? node.itemListElement.at(-1).item : node.url).toBe(url.href);
    } else {
        await expect(schema).toHaveCount(0);
    }
}

async function backWithoutJump(page) {
    const before = await page.evaluate(() => scrollY);
    const [leavingY] = await Promise.all([
        page.evaluate(() => new Promise(resolve => {
            document.addEventListener('htmx:historyCacheMissLoad', () => resolve(scrollY), {once: true});
        })),
        page.goBack(),
    ]);
    expect(leavingY).toBe(before);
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

test('featured tabs keep the current cards at full opacity until the new photos are ready', async ({ page }) => {
    await page.goto('/');
    await fits(page);
    const tabs = page.locator('.featured-tabs');
    const office = tabs.getByText('Cây văn phòng');
    const featured = page.locator('#featured-products');
    await tabs.evaluate(el => el.scrollIntoView({block: 'start'}));
    await featured.locator('img').first().evaluate(img => img.decode());
    const before = await page.evaluate(() => scrollY);
    const original = await featured.locator('h3').first().innerText();
    const response = Promise.withResolvers();
    const photo = Promise.withResolvers();
    const path = await office.getAttribute('href');
    await page.route(path, async route => {
        await response.promise;
        await route.continue();
    });
    const imagePath = '**/cay-thiet-moc-lan/*-480.webp';
    await page.route(imagePath, async route => {
        await photo.promise;
        await route.continue();
    });
    try {
        const loading = page.waitForRequest(imagePath);
        await office.click();
        await expect(featured).toHaveAttribute('aria-busy', 'true');
        expect(await featured.locator('.product-grid').evaluate(el => getComputedStyle(el).opacity)).toBe('1');
        response.resolve();
        await loading;
        const visible = featured.locator('.product-grid:visible');
        await expect(visible).toHaveCount(1);
        expect(await visible.locator('h3').first().innerText()).toBe(original);
        expect(await visible.locator('img').first().evaluate(img => img.naturalWidth)).toBeGreaterThan(0);
    } finally {
        response.resolve();
        photo.resolve();
    }
    await expect(featured.locator('h3').first()).toHaveText('Cây Thiết Mộc Lan');
    await expect(featured.locator('.product-grid')).toHaveCount(1);
    await expect(office).toHaveAttribute('aria-current', 'true');
    expect(await page.evaluate(() => scrollY)).toBe(before);
    await expect(page).toHaveURL('/');
});

test('a late photo cannot restore a previous featured category', async ({ page }) => {
    await page.goto('/');
    await fits(page);
    const tabs = page.locator('.featured-tabs');
    const featured = page.locator('#featured-products');
    await tabs.evaluate(el => el.scrollIntoView({block: 'start'}));
    const before = await page.evaluate(() => scrollY);
    const photo = Promise.withResolvers();
    const path = '**/cay-thiet-moc-lan/*-480.webp';
    await page.route(path, async route => {
        await photo.promise;
        await route.continue();
    });
    try {
        const loading = page.waitForRequest(path);
        await tabs.getByText('Cây văn phòng').click();
        await loading;
        await tabs.getByText('Cây ăn quả').click();
        await expect(featured.locator('> .product-grid')).toHaveAttribute('data-category', 'cay-an-qua');
    } finally {
        photo.resolve();
    }
    await expect(featured).not.toHaveAttribute('aria-busy', 'true');
    await expect(featured.locator('.product-grid')).toHaveCount(1);
    await expect(featured).toContainText('Cây Siro - Kim Quýt');
    await expect(tabs.locator('[aria-current]')).toHaveText('Cây ăn quả');
    expect(await page.evaluate(() => scrollY)).toBe(before);
});

test('featured products open at the top and Back restores the category without jumping', async ({ page }) => {
    await page.goto('/');
    await fits(page);
    const tabs = page.locator('.featured-tabs');
    const category = tabs.getByText('Cây ăn quả');
    await category.click();
    const product = page.locator('.product-grid a[href="/san-pham/cay-siro-kim-quyt/"] img');
    await expect(product).toBeVisible();
    await expect(product).toHaveAttribute('loading', 'lazy');
    await expect(product).toHaveAttribute('alt', /Siro/);
    await product.evaluate(img => img.scrollIntoView({block: 'center'}));
    await product.evaluate(img => img.decode());
    expect(await product.evaluate(img => img.currentSrc)).toMatch(/-480\.webp$/);
    const position = () => tabs.evaluate(el => [scrollY, el.scrollLeft]);
    const before = await position();
    await expect(page.locator('#featured-products')).not.toHaveAttribute('aria-busy', 'true');
    expect(await position()).toEqual(before);
    expect(before[0]).toBeGreaterThan(0);

    const [firstFrame] = await Promise.all([
        page.evaluate(() => new Promise(resolve => {
            document.addEventListener('htmx:afterSwap', () => requestAnimationFrame(() => resolve(scrollY)), {once: true});
        })),
        product.click(),
    ]);
    await expect(page.locator('.detail-copy')).toBeVisible();
    expect(firstFrame).toBe(0);
    const image = page.locator('.product-detail img');
    await expect(image).toHaveAttribute('fetchpriority', 'high');
    await expect(page.locator('.product-detail .photo-note')).toHaveText('Ảnh minh họa');
    await expect(page.locator('meta[property="og:image"]')).toHaveAttribute('content', /cay-siro-kim-quyt\/.*-share\.jpg$/);
    await expect(page.locator('meta[property="og:image:alt"]')).toHaveAttribute('content', await image.getAttribute('alt'));

    // Hold the response for one frame to check the detail page while Back is pending.
    let leavingY;
    await page.route('/', async route => {
        leavingY = await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => resolve(scrollY))));
        await route.continue();
    }, {times: 1});
    await page.goBack();
    await expect(category).toHaveAttribute('aria-current', 'true');
    expect(leavingY).toBe(0);
    await expect.poll(position).toEqual(before);
    await expect(product).toBeInViewport();
});

function viewProducts(page) {
    return page.locator('.filter-actions').getByRole('button', {name: /^Xem \d+ sản phẩm$/});
}

test('featured categories, product search and catalog filters', async ({ page, isMobile }) => {
    await page.goto('/');
    await fits(page);
    const hero = page.locator('.garden-hero img');
    await hero.evaluate(img => img.decode());
    expect(await hero.evaluate(img => img.currentSrc)).toContain(isMobile ? 'garden-720.webp' : 'garden-1440.webp');
    await expect(page.locator('.plant-guides .story img').first()).not.toHaveAttribute('srcset', /-full\.webp/);
    const tabs = page.locator('.featured-tabs a');
    await expect(page.locator('#featured-products .plant')).toHaveCount(8);
    await expect(page.locator('.product-grid')).toHaveCount(1);
    const tabPath = await tabs.nth(1).getAttribute('href');
    const response = page.waitForResponse(r => new URL(r.url()).pathname === tabPath);
    await tabs.nth(1).click();
    const fragment = await response;
    expect(fragment.request().headers()['hx-target']).toBe('featured-products');
    expect(await fragment.text()).not.toContain('<header');
    await expect(tabs.nth(1)).toHaveAttribute('aria-current', 'true');
    await expect(page).toHaveURL('/');
    await expectPageMetadata(page, 'WebSite');
    await expect(page.locator('.product-grid:visible')).toHaveCount(1);
    await page.getByLabel('Tìm sản phẩm').fill('Vạn');
    await expect(page.locator('#product-suggestions')).toContainText('Cây Vạn Lộc');
    await page.getByLabel('Tìm sản phẩm').press('Enter');
    await expect(page.locator('#catalog')).toContainText('Cây Vạn Lộc');
    await expect(page.locator('#catalog .product-grid img').first()).toHaveAttribute('fetchpriority', 'high');
    await page.getByLabel('Tìm sản phẩm').fill('');
    await expect(page.locator('.catalog-tools')).toContainText('58 sản phẩm');
    await expect(page.locator('.filter-open')).toBeVisible({ visible: isMobile });
    if (isMobile) await page.locator('.filter-open').click();
    await page.getByLabel('Giá đến').fill('300000');
    if (isMobile) await viewProducts(page).click();
    await expect(page).toHaveURL(/maxPrice=300000/);
    await page.locator('#sort-product').selectOption('price');
    await expect(page).toHaveURL(/order=price/);
    await page.locator('.pagination').getByText('2', {exact:true}).click();
    await expect(page).toHaveURL(/page=2/);
    await expect(page).toHaveURL(/maxPrice=300000/);
    await fits(page);
});

test('catalog applies a category with filters, search and sort but drops the page', async ({ page, isMobile }) => {
    await page.goto('/cua-hang/?order=price&maxPrice=200000&keyword=Cây&page=2');
    if (isMobile) await page.locator('.filter-open').click();
    const category = page.locator('.category-list label').filter({hasText: 'Cây văn phòng'});
    const count = await category.locator('.category-count').textContent();
    await category.click();
    await expect(category.getByRole('radio')).toBeChecked();
    if (isMobile) {
        await expect(page).toHaveURL(/page=2/);
        await expect(viewProducts(page)).toHaveText('Xem ' + count);
        await viewProducts(page).click();
    }
    await expect(page).toHaveURL('/cua-hang/cay-van-phong/?order=price&maxPrice=200000&keyword=C%C3%A2y');
    await expect(page.locator('.catalog-tools [role=status]')).toHaveText(count);
    await expect(page.locator('.crumbs')).toContainText('Cây văn phòng');
    await expect(page.getByLabel('Tìm sản phẩm')).toHaveAttribute('placeholder', 'Tìm trong danh mục...');
    await expect(page.locator('.desktop-nav [name=categories] [aria-current]')).toHaveText('Cây văn phòng');
    await page.getByLabel('Tìm sản phẩm').fill('không có cây này');
    await expect(page.locator('#catalog .empty')).toBeVisible();
    await expect(page).toHaveURL(/cua-hang\/cay-van-phong\/\?.*maxPrice=200000/);
    expect(new URL(page.url()).searchParams.getAll('maxPrice')).toEqual(['200000']);
    await page.getByLabel('Xóa từ khóa').click();
    await expect(page.locator('#catalog .product-grid')).toBeVisible();
    await page.locator('.active-filters').getByText('Xóa tất cả').click();
    await expect(page).toHaveURL('/cua-hang/?order=price');
    await expect(page.locator('.desktop-nav [name=categories] [aria-current]')).toHaveCount(0);
    await expect(page.getByLabel('Tìm sản phẩm')).toHaveAttribute('placeholder', /Tìm kiếm sản phẩm/);
    await expect(page.locator('.catalog-tools')).toContainText('58 sản phẩm');
    await expectPageMetadata(page, 'BreadcrumbList');
    await fits(page);
});

test('catalog auto-filters on desktop and previews the draft count on mobile', async ({ page, isMobile }) => {
    await page.goto('/cua-hang/?order=price&minPrice=300000');
    const filters = page.locator('.filters');
    const open = page.locator('.filter-open');
    const apply = viewProducts(page);
    const requests = [];
    page.on('request', request => {
        if (new URL(request.url()).pathname.startsWith('/cua-hang/')) requests.push(request.headers()['hx-target']);
    });
    if (isMobile) {
        await open.click();
        await expect(apply).toHaveText('Xem ' + await page.locator('#catalog-count').textContent());
    } else {
        await expect(filters.locator('button[type=submit]')).toBeHidden();
    }
    const officeLabel = filters.locator('label').filter({hasText: 'Cây văn phòng'});
    const office = officeLabel.getByRole('radio');
    await office.check();
    const officeCount = officeLabel.locator('.category-count');
    if (isMobile) {
        await expect(apply).toHaveText('Xem ' + await officeCount.textContent());
    } else {
        await expect(page.locator('h1')).toHaveText('Cây văn phòng');
        await expect(office).toBeFocused();
    }
    await filters.getByRole('radio', {name: /Tất cả sản phẩm/}).check();
    await expect(page.locator('h1')).toHaveText('Tất cả sản phẩm');
    expect(requests).toEqual(isMobile ? [] : ['catalog-products', 'catalog-products']);
    await page.getByLabel('Giá từ').fill('');
    await page.getByLabel('Giá đến').fill('200.000');
    await page.getByLabel('Đất Nền').check();
    await page.getByLabel('Còn hàng').check();
    await office.check();
    let preview;
    if (isMobile) {
        await expect(page).toHaveURL('/cua-hang/?order=price&minPrice=300000');
        await expect(page.locator('.active-filters')).toContainText('Từ 300.000đ');
        await expect(page.locator('h1')).toHaveText('Tất cả sản phẩm');
        preview = (await apply.textContent()).slice(4);
        await expect(officeCount).toHaveText(preview);
        expect(requests.length).toBeGreaterThan(0);
        expect(requests.every(target => target === 'filter-counts')).toBe(true);
        await apply.click();
    }
    await expect(page).toHaveURL('/cua-hang/cay-van-phong/?order=price&maxPrice=200000&planting=1&inStock=1');
    expect(requests).not.toContain(undefined);
    await expect(page.locator('h1')).toHaveText('Cây văn phòng');
    await expect(page.locator('.active-filters a:not(.text-link)')).toHaveCount(4);
    if (isMobile) {
        await expect(page.locator('#catalog-count')).toHaveText(preview);
        expect(requests.filter(target => target === 'catalog-products')).toHaveLength(1);
        await open.click();
        await filters.getByRole('radio', {name: /Tất cả sản phẩm/}).check();
        await page.keyboard.press('Escape');
        await open.click();
        await expect(apply).toHaveText('Xem ' + preview);
    }
    await expect(office).toBeChecked();
});

test('catalog validates prices and applies all filter groups together', async ({ page, isMobile }) => {
    await page.goto('/cua-hang/');
    const open = page.locator('.filter-open');
    const filters = page.locator('.filters');
    const apply = viewProducts(page);
    if (isMobile) await open.click();
    await expect(filters.locator('button[type=submit]')).toBeVisible({visible: isMobile});
    await page.getByLabel('Giá từ').fill('200.000');
    await page.getByLabel('Giá đến').fill('100.000');
    if (isMobile) await filters.locator('button[type=submit]').click();
    await expect(filters.getByRole('alert')).toContainText('Giá đến phải lớn hơn');
    await expect(page.getByLabel('Giá đến')).toBeFocused();
    await expect(page).toHaveURL('/cua-hang/');
    await page.getByLabel('Giá đến').fill('250.000');
    if (isMobile) await apply.click();
    await expect(page).toHaveURL('/cua-hang/?minPrice=200000&maxPrice=250000');
    if (isMobile) await open.click();
    const requests = [];
    page.on('request', request => {
        if (request.headers()['hx-target'] === 'catalog-products') requests.push(request.url());
    });
    const preset = filters.getByRole('button', {name: '100 – 200 nghìn'});
    await preset.click();
    await expect(preset).toHaveAttribute('aria-pressed', 'true');
    if (!isMobile) await expect(page).toHaveURL('/cua-hang/?minPrice=100000&maxPrice=200000');
    const query = () => Object.fromEntries(new URL(page.url()).searchParams);
    // Change three controls in one burst, independent of test runner speed.
    await filters.evaluate(panel => {
        for (const selector of ['[name=planting][value="1"]', '[name=inStock]', '[name=onSale]']) {
            panel.querySelector(selector).click();
        }
    });
    if (isMobile) {
        await expect(page).toHaveURL('/cua-hang/?minPrice=200000&maxPrice=250000');
        await expect(page.locator('.active-filters a')).toHaveCount(1);
        await expect(apply).toBeInViewport();
        expect(requests).toHaveLength(0);
        await apply.click();
    }
    await expect.poll(query).toEqual({
        minPrice: '100000', maxPrice: '200000', planting: '1', inStock: '1', onSale: '1',
    });
    expect(requests).toHaveLength(isMobile ? 1 : 2);
    await expect(page.locator('.active-filters a:not(.text-link)')).toHaveCount(4);
    await expect(page.locator('.catalog-tools')).toBeInViewport();
    await expect(page.locator('.product-grid .plant')).not.toHaveCount(0);
    await expect(page.locator('.product-grid .plant:not(:has(.sale))')).toHaveCount(0);
    if (isMobile) {
        await open.click();
        await filters.getByLabel('Còn hàng').uncheck();
        await filters.getByLabel('Thủy Sinh').check();
        await filters.getByRole('button', {name: 'Từ 300 nghìn'}).click();
        await page.keyboard.press('Escape');
        await open.click();
        await expect(filters.getByLabel('Còn hàng')).toBeChecked();
    }
    await expect(filters.getByLabel('Đất Nền')).toBeChecked();
    if (isMobile) await expect(apply).toHaveText('Xem ' + await page.locator('#catalog-count').textContent());
    await expect(preset).toHaveAttribute('aria-pressed', 'true');
    await fits(page);
});

test('catalog category and price changes keep the viewport steady', async ({ page, isMobile }) => {
    await page.goto('/cua-hang/');
    await fits(page);
    const filters = page.locator('.filters');
    const openFilters = async () => {
        if (isMobile) await page.locator('.filter-open').click();
    };
    const position = () => page.locator('.catalog-tools').evaluate(toolbar => ({
        scroll: window.scrollY, top: toolbar.getBoundingClientRect().top,
        price: document.querySelector('.price-presets').getBoundingClientRect().top,
    }));
    await page.locator('.catalog-tools').evaluate(el => window.scrollBy(0, el.getBoundingClientRect().top - 120));
    const gridTop = () => page.locator('#catalog .product-grid').evaluate(grid => grid.getBoundingClientRect().top);
    const apply = viewProducts(page);
    for (const name of ['Cây cảnh để bàn', 'Cây văn phòng', 'Sen đá & xương rồng', 'Tất cả sản phẩm']) {
        const before = await position();
        const top = await gridTop();
        await openFilters();
        await filters.locator('.category-list label').filter({hasText: name}).click();
        if (isMobile) await apply.click();
        await expect(page.locator('h1')).toHaveText(name);
        await expect(page.locator('.htmx-settling')).toHaveCount(0);
        expect(await position()).toEqual(before);
        expect(await gridTop()).toBe(top);
        await expectPageMetadata(page, 'BreadcrumbList');
    }
    if (!isMobile) await filters.locator('.filter-group').last().evaluate(el => el.scrollIntoView({block: 'end'}));
    const before = await position();
    for (const [label, query] of [['Đến 100 nghìn', 'maxPrice=100000'], ['Từ 300 nghìn', 'minPrice=300000']]) {
        await openFilters();
        await filters.getByRole('button', {name: label}).click();
        if (isMobile) await apply.click();
        await expect(page).toHaveURL(new RegExp(query));
        await expect(page.locator('.htmx-settling')).toHaveCount(0);
        expect(await position()).toEqual(before);
    }
    await openFilters();
    await filters.getByLabel('Giá từ').fill('9.000.000');
    if (isMobile) {
        await expect(apply).toHaveText('Xem 0 sản phẩm');
        await apply.click();
    }
    await expect(page.locator('#catalog .empty')).toBeInViewport();
    await expect(page.locator('.htmx-settling')).toHaveCount(0);
    expect(await position()).toEqual(before);
    await page.getByRole('link', {name: 'Bỏ lọc Từ 9.000.000đ'}).click();
    await expect(page.locator('.catalog-tools')).toContainText('58 sản phẩm');
    await expect(page.locator('.htmx-settling')).toHaveCount(0);
    expect(await position()).toEqual(before);
});

test('catalog reset, clear all and removing individual filters keep the viewport steady', async ({ page, isMobile }) => {
    const url = '/cua-hang/cay-van-phong/?order=price&keyword=Cây%20Kim%20Tiền&minPrice=70000&planting=1&inStock=1&onSale=1';
    const filters = page.locator('.filters');
    const toolbar = page.locator('.catalog-tools');
    const position = () => toolbar.evaluate(el => ({
        scroll: scrollY, toolbar: el.getBoundingClientRect().top,
        layout: el.closest('.catalog-layout').getBoundingClientRect().top,
    }));
    for (const action of ['Đặt lại', 'Xóa tất cả', 'Bỏ từng lọc']) {
        await page.goto(url);
        await fits(page);
        if (isMobile || action === 'Đặt lại') {
            await toolbar.evaluate(el => window.scrollBy(0, el.getBoundingClientRect().top - 125));
        } else {
            await filters.locator('.method-list').evaluate(el => el.scrollIntoView({block: 'center'}));
        }
        const before = await position();
        if (action === 'Đặt lại') {
            if (isMobile) await page.locator('.filter-open').click();
            await filters.locator('.filter-group summary').first().click();
            if (isMobile) await filters.evaluate(panel => { panel.scrollTop = panel.scrollHeight; });
            if (isMobile) {
                await filters.getByRole('button', {name: action}).click();
                await expect(viewProducts(page)).toHaveText('Xem 58 sản phẩm');
                await expect(page).toHaveURL(url);
                await viewProducts(page).click();
            } else {
                await filters.getByRole('link', {name: action}).click();
            }
        } else if (action === 'Xóa tất cả') {
            await toolbar.getByRole('link', {name: action}).click();
        } else {
            for (const label of ['Bỏ lọc Còn hàng', 'Bỏ lọc Đang giảm giá', 'Bỏ danh mục Cây văn phòng',
                'Bỏ lọc Đất Nền', 'Bỏ lọc “Cây Kim Tiền”', 'Bỏ lọc Từ 70.000đ']) {
                const remove = toolbar.getByRole('link', {name: label});
                const href = await remove.getAttribute('href');
                await remove.evaluate(el => el.scrollIntoView({block: 'nearest', inline: 'nearest'}));
                const left = await toolbar.locator('.active-filters').evaluate(row => row.scrollLeft);
                await remove.click();
                await expect(page).toHaveURL(href);
                await expect(page.locator('.htmx-settling')).toHaveCount(0);
                await expect(remove).toHaveCount(0);
                expect(await position()).toEqual(before);
                if (left && await toolbar.locator('.active-filters').count()) {
                    const row = await toolbar.locator('.active-filters').evaluate(el => ({
                        left: el.scrollLeft, max: el.scrollWidth - el.clientWidth,
                    }));
                    expect(row.left).toBe(Math.min(left, row.max));
                }
            }
        }
        await expect(page).toHaveURL('/cua-hang/?order=price');
        await expect(page.locator('.htmx-settling')).toHaveCount(0);
        expect(await position()).toEqual(before);
        await expect(page.locator('.active-filters')).toHaveCount(0);
        await expect(page.locator('#sort-product')).toHaveValue('price');
        await expect(page.getByLabel('Tìm sản phẩm')).toHaveValue('');
        await expect(toolbar).toContainText('58 sản phẩm');
        await expectPageMetadata(page, 'BreadcrumbList');
        if (isMobile) await page.locator('.filter-open').click();
        if (action === 'Đặt lại') await expect(filters.locator('.category-list')).toBeHidden();
        await expect(filters.getByLabel('Giá từ')).toHaveValue('');
        await expect(filters.getByLabel('Còn hàng')).not.toBeChecked();
        await expect(filters.getByLabel('Đang giảm giá')).not.toBeChecked();
        await expect(filters.getByLabel('Tất cả', {exact: true})).toBeChecked();
        if (!isMobile) await expect(filters.getByRole('button', {name: 'Đặt lại'})).toBeDisabled();
        await filters.getByLabel('Còn hàng').check();
        if (isMobile) await viewProducts(page).click();
        await expect(page).toHaveURL('/cua-hang/?order=price&inStock=1');
    }
});

test('care filters survive sorting and can be removed independently', async ({ page, isMobile }) => {
    await page.goto('/cua-hang/');
    const panel = page.locator('#catalog-filters');
    if (isMobile) await page.locator('.filter-open').click();
    await panel.getByLabel('Dễ chăm', {exact: true}).check();
    if (!isMobile) await expect(page).toHaveURL(/difficulty=easy/);
    await panel.getByLabel('Có cẩm nang', {exact: true}).check();
    if (isMobile) await viewProducts(page).click();
    await expect(page).toHaveURL(/hasGuide=1/);
    await page.locator('#sort-product').selectOption('price');
    await expect(page).toHaveURL(/order=price/);
    await expect(page).toHaveURL(/difficulty=easy/);
    await page.getByRole('link', {name: 'Bỏ lọc Có cẩm nang'}).click();
    await expect(page).not.toHaveURL(/hasGuide/);
    await expect(panel.getByLabel('Dễ chăm', {exact: true})).toBeChecked();
    await expect(panel.getByLabel('Có cẩm nang', {exact: true})).not.toBeChecked();
    await fits(page);
});

test('catalog planting and availability toggles stay in place', async ({ page, isMobile }) => {
    await page.goto('/cua-hang/');
    await fits(page);
    const filters = page.locator('.filters');
    const open = page.locator('.filter-open');
    if (isMobile) {
        await open.evaluate(el => window.scrollBy(0, el.getBoundingClientRect().top - 115));
        await open.click();
    }
    await filters.locator('.method-list').evaluate(el => el.scrollIntoView({block: 'center'}));
    const position = () => filters.evaluate(panel => ({
        scroll: window.scrollY, panel: panel.scrollTop,
        method: panel.querySelector('.method-list').getBoundingClientRect().top,
        stock: panel.querySelector('[name=inStock]').getBoundingClientRect().top,
    }));
    const before = await position();
    const apply = viewProducts(page);
    for (const [label, query] of [
        ['Đất Nền', '?planting=1'], ['Thủy Sinh', '?planting=2'], ['Còn hàng', '?planting=2&inStock=1'],
        ['Đang giảm giá', '?planting=2&inStock=1&onSale=1'], ['Còn hàng', '?planting=2&onSale=1'],
        ['Đang giảm giá', '?planting=2'], ['Tất cả', ''],
    ]) {
        const choice = filters.getByLabel(label, {exact: true});
        await choice.click();
        await expect(page).toHaveURL('/cua-hang/' + (isMobile ? '' : query));
        if (isMobile) await expect(apply).toBeInViewport();
        if (!isMobile) await expect(choice).toBeFocused();
        expect(await position()).toEqual(before);
    }
    await filters.getByLabel('Thủy Sinh').check();
    await filters.getByLabel('Đang giảm giá').check();
    if (isMobile) await apply.click();
    await expect(page).toHaveURL('/cua-hang/?planting=2&onSale=1');
    await expect(filters).toBeVisible({visible: !isMobile});
    expect(await page.evaluate(() => scrollY)).toBe(before.scroll);
    if (isMobile) await open.click();
    await filters.getByLabel('Tất cả', {exact: true}).check();
    await filters.getByLabel('Đang giảm giá').uncheck();
    if (isMobile) {
        await expect(page).toHaveURL('/cua-hang/?planting=2&onSale=1');
        await apply.click();
    }
    await expect(page).toHaveURL('/cua-hang/');
});

test('catalog price fields show VND and submit plain amounts', async ({page, isMobile}) => {
    await page.goto('/cua-hang/');
    const filters = page.locator('.filters');
    const open = page.locator('.filter-open');
    const low = filters.getByLabel('Giá từ');
    const high = filters.getByLabel('Giá đến');
    const preset = filters.getByRole('button', {name: '200 – 300 nghìn'});
    const apply = viewProducts(page);
    const requests = [];
    page.on('request', request => {
        if (request.headers()['hx-target'] === 'catalog-products') requests.push(request.url());
    });
    if (isMobile) await open.click();
    await filters.locator('.price-presets button').evaluateAll(buttons => {
        buttons[0].click();
        buttons[2].click();
    });
    await expect(low).toHaveValue('200.000đ');
    await expect(high).toHaveValue('300.000đ');
    if (isMobile) {
        await expect(page.locator('#catalog-count')).toContainText('58 sản phẩm');
        await expect(page.locator('.active-filters')).toHaveCount(0);
        expect(requests).toHaveLength(0);
        await apply.click();
    }
    await expect(page).toHaveURL('/cua-hang/?minPrice=200000&maxPrice=300000');
    expect(requests).toHaveLength(1);
    await page.reload();
    if (isMobile) await open.click();
    await expect(low).toHaveValue('200.000đ');
    await expect(high).toHaveValue('300.000đ');
    await expect(preset).toHaveAttribute('aria-pressed', 'true');
    await preset.click();
    await expect(low).toHaveValue('');
    await expect(high).toHaveValue('');
    if (isMobile) {
        await expect(page).toHaveURL('/cua-hang/?minPrice=200000&maxPrice=300000');
        await apply.click();
    }
    await expect(page).toHaveURL('/cua-hang/');
    if (isMobile) await open.click();
    await low.fill('125000');
    await high.fill('1.500.000đ');
    await expect(page).toHaveURL('/cua-hang/');
    await high.press('Enter');
    await expect(page).toHaveURL('/cua-hang/?minPrice=125000&maxPrice=1500000');
    if (isMobile) await open.click();
    await expect(low).toHaveValue('125.000đ');
    await expect(high).toHaveValue('1.500.000đ');
});

test('catalog debounces price typing and keeps the cursor ready for more digits', async ({page, isMobile}) => {
    await page.goto('/cua-hang/');
    if (isMobile) await page.locator('.filter-open').click();
    const low = page.getByLabel('Giá từ');
    const targets = [];
    page.on('request', request => {
        if (new URL(request.url()).pathname === '/cua-hang/') targets.push(request.headers()['hx-target']);
    });
    await low.pressSequentially('1250', {delay: 30});
    if (isMobile) await expect(viewProducts(page)).toBeVisible();
    else await expect(page).toHaveURL('/cua-hang/?minPrice=1250');
    await expect(low).toBeFocused();
    await expect(low).toHaveValue('1250');
    await low.pressSequentially('00', {delay: 30});
    if (isMobile) {
        await expect(viewProducts(page)).toBeInViewport();
        await expect(page).toHaveURL('/cua-hang/');
        await viewProducts(page).click();
    }
    await expect(page).toHaveURL('/cua-hang/?minPrice=125000');
    expect(targets).toEqual(isMobile
        ? ['filter-counts', 'filter-counts', 'catalog-products']
        : ['catalog-products', 'catalog-products']);
    if (isMobile) await page.locator('.filter-open').click();
    else await low.blur();
    await expect(low).toHaveValue('125.000đ');
});

test('catalog cancels a slow filter when the selection is undone', async ({page, isMobile}) => {
    await page.goto('/cua-hang/');
    if (isMobile) await page.locator('.filter-open').click();
    const preset = page.getByRole('button', {name: 'Đến 100 nghìn'});
    const pending = page.waitForRequest('**/cua-hang/?maxPrice=100000');
    let release;
    const held = new Promise(resolve => { release = resolve; });
    await page.route('**/cua-hang/?maxPrice=100000', async route => {
        await held;
        await route.continue();
    });
    try {
        await preset.click();
        await pending;
        await preset.click();
        await expect(preset).toHaveAttribute('aria-pressed', 'false');
        await expect(page.locator('#catalog-products')).not.toHaveAttribute('aria-busy', 'true');
        if (isMobile) await expect(viewProducts(page)).toHaveText('Xem 58 sản phẩm');
    } finally {
        release();
    }
    await expect(page).toHaveURL('/cua-hang/');
    await expect(page.locator('#catalog-count')).toHaveText('58 sản phẩm');
});

test('catalog combines a pending desktop filter with a sort change', async ({ page, isMobile }) => {
    test.skip(isMobile, 'Mobile commits the filters before the sort control is available.');
    await page.goto('/cua-hang/');
    const requests = [];
    page.on('request', request => {
        if (new URL(request.url()).pathname === '/cua-hang/') requests.push(request.url());
    });
    await page.locator('#catalog').evaluate(catalog => {
        catalog.querySelector('[name=onSale]').click();
        const sort = catalog.querySelector('#sort-product');
        sort.value = 'price';
        sort.dispatchEvent(new Event('change', {bubbles: true}));
    });
    await expect(page).toHaveURL('/cua-hang/?order=price&onSale=1');
    await expect(page.locator('#sort-product')).toHaveValue('price');
    await expect(page.locator('.active-filters')).toContainText('Đang giảm giá');
    expect(requests).toHaveLength(1);
});

test('catalog sorting stays steady when switching orders', async ({ page, isMobile }) => {
    await page.goto('/cua-hang/cay-canh-de-ban/?order=newest');
    await fits(page);
    const sort = page.locator('#sort-product');
    if (!isMobile) await page.locator('.filter-group > summary').first().click();
    await sort.evaluate(el => window.scrollBy(0, el.getBoundingClientRect().top - 130));
    const position = () => sort.evaluate(el => ({
        scroll: window.scrollY, top: el.getBoundingClientRect().top,
        grid: document.querySelector('#catalog .product-grid').getBoundingClientRect().top,
    }));
    const before = await position();
    const names = () => page.locator('#catalog .plant h3 a').allTextContents();
    const newest = await names();
    for (const order of ['price', '-price', 'newest']) {
        const request = page.waitForResponse(r => new URL(r.url()).searchParams.get('order') === order);
        await sort.click();
        await sort.selectOption(order);
        await page.mouse.move(2, 2);
        await request;
        await expect(page).toHaveURL(new RegExp('order=' + order + '$'));
        await expect(page.locator('#catalog')).not.toHaveClass(/htmx-settling/);
        await expect(sort).toHaveValue(order);
        await expect(sort).toHaveCSS('outline-style', 'none');
        expect(await position()).toEqual(before);
        if (!isMobile) await expect(page.locator('.category-list')).toBeHidden();
        await expect(page.locator('#filter-order')).toHaveValue(order);
        await expect(page.locator('.category-list input:checked')).toHaveValue('cay-canh-de-ban');
        if (order === 'newest') {
            expect(await names()).toEqual(newest);
        } else {
            const prices = await page.locator('#catalog .plant .price').evaluateAll(nodes =>
                nodes.map(node => Number(node.firstChild.textContent.replace(/\D/g, ''))));
            expect(prices.length).toBeGreaterThan(1);
            expect(prices).toEqual([...prices].sort((a, b) => order === 'price' ? a - b : b - a));
        }
    }
    if (!isMobile) {
        // selectOption can leave Chromium's native menu open after a mouse click.
        await page.keyboard.press('Escape');
        await sort.press('ArrowDown');
        await expect(page).toHaveURL(/order=-price$/);
        await expect(sort).toBeFocused();
        await expect(sort).toHaveCSS('outline-style', 'solid');
    }
});

async function changePage(page, link, number, start) {
    await page.locator('.pagination').getByRole('link', {name: link, exact: true}).click();
    await expect(page.locator('.pagination [aria-current]')).toHaveText(String(number));
    await expect.poll(() => page.locator(start).evaluate(el => {
        const padding = parseFloat(getComputedStyle(document.documentElement).scrollPaddingTop);
        return Math.abs(el.getBoundingClientRect().top - padding);
    }), {intervals: [50, 100]}).toBeLessThan(1);
    await expect(page.locator('#shop-page [aria-busy="true"]')).toHaveCount(0);
}

test('pagination scrolls up smoothly unless reduced motion is enabled', async ({ page }) => {
    await page.goto('/cua-hang/');
    await fits(page);
    for (const reduced of [false, true]) {
        await page.emulateMedia({reducedMotion: reduced ? 'reduce' : 'no-preference'});
        await page.locator('.pagination').evaluate(el => el.scrollIntoView({block: 'center'}));
        const [frames] = await Promise.all([
            page.evaluate(() => new Promise(resolve => {
                document.addEventListener('htmx:afterSwap', () => {
                    const layout = document.querySelector('.catalog-layout');
                    const padding = parseFloat(getComputedStyle(document.documentElement).scrollPaddingTop);
                    const positions = [];
                    function sample() {
                        positions.push(scrollY);
                        if (Math.abs(layout.getBoundingClientRect().top - padding) < 1) resolve(positions);
                        else requestAnimationFrame(sample);
                    }
                    requestAnimationFrame(sample);
                }, {once: true});
            })),
            changePage(page, reduced ? 'Trang trước' : 'Trang sau', reduced ? 1 : 2, '.catalog-layout'),
        ]);
        if (reduced) expect(frames).toHaveLength(1);
        else {
            expect(new Set(frames).size).toBeGreaterThan(2);
            expect(frames).toEqual([...frames].sort((a, b) => b - a));
        }
    }
});

test('Escape interrupts pagination scrolling without changing the selected page', async ({ page }) => {
    await page.emulateMedia({reducedMotion: 'no-preference'});
    await page.goto('/cua-hang/');
    await fits(page);
    const pager = page.locator('.pagination');
    await pager.evaluate(el => el.scrollIntoView({block: 'center'}));
    const before = await page.evaluate(() => scrollY);
    await pager.getByLabel('Trang sau').click();
    await expect(pager.locator('[aria-current]')).toHaveText('2');
    await page.waitForFunction(y => scrollY < y, before);
    await page.keyboard.press('Escape');
    const stopped = await page.evaluate(() => scrollY);
    const next = await page.evaluate(() => new Promise(resolve =>
        requestAnimationFrame(() => requestAnimationFrame(() => resolve(scrollY)))));
    expect(next).toBe(stopped);
    expect(await page.locator('.catalog-layout').evaluate(el => el.getBoundingClientRect().top)).toBeLessThan(0);
    await expect(page).toHaveURL('/cua-hang/?page=2');
});

test('product pagination keeps photos visible while the next page loads', async ({ page }) => {
    await page.goto('/cua-hang/');
    await fits(page);
    const products = page.locator('#catalog-products');
    const pager = products.locator('.pagination');
    await pager.evaluate(el => el.scrollIntoView({block: 'center'}));
    await products.locator('img').evaluateAll(images => Promise.all(images.map(img => img.decode())));
    const previous = await products.locator('h3').first().innerText();
    const delayed = Promise.withResolvers();
    const requested = Promise.withResolvers();
    await page.route('**/media/shop/images/product/**', async route => {
        requested.resolve();
        await delayed.promise;
        await route.continue();
    });
    try {
        const before = await page.evaluate(() => scrollY);
        const [first] = await Promise.all([
            page.evaluate(() => new Promise(resolve => {
                document.addEventListener('htmx:afterSwap', () => requestAnimationFrame(() => resolve(scrollY)), {once: true});
            })),
            pager.getByText('7', {exact: true}).click(),
        ]);
        expect(first).toBe(before);
        await requested.promise;
        await expect(pager.locator('[aria-current]')).toHaveText('7');
        await page.waitForFunction(() => document.querySelector('.catalog-layout').getBoundingClientRect().top > 0);
        const visible = products.locator('.product-grid:visible');
        await expect(visible).toHaveCount(1);
        expect(await visible.locator('h3').first().innerText()).toBe(previous);
        expect(await visible.locator('img').evaluateAll(images => images.every(img => img.naturalWidth > 0))).toBe(true);
    } finally {
        delayed.resolve();
    }
    await expect(products.locator('.plant')).toHaveCount(4);
    await expect(products.locator('h3').first()).not.toHaveText(previous);
    expect(await products.locator('img').evaluateAll(images =>
        images.every(img => img.complete && img.naturalWidth > 0))).toBe(true);
    await products.locator('.plant .add').first().click();
    await expect(page.locator('#cart-drawer')).toBeVisible();
});

test('one stalled photo does not block product pagination', async ({ page }) => {
    const delayed = Promise.withResolvers();
    await page.route('**/media/shop/images/product/cay-si-bonsai/**', async route => {
        await delayed.promise;
        await route.continue();
    });
    await page.goto('/cua-hang/');
    const products = page.locator('#catalog-products');
    const photo = products.locator('img[src*="cay-si-bonsai"]');
    try {
        await changePage(page, '7', 7, '.catalog-layout');
        await expect(products.locator('.plant')).toHaveCount(4);
        expect(await photo.evaluate(img => img.complete)).toBe(false);
        await changePage(page, '1', 1, '.catalog-layout');
    } finally {
        delayed.resolve();
    }
    await expect(photo).toHaveCount(0);
    await expect(products.locator('.plant')).toHaveCount(9);
});

test('catalog pagination brings the toolbar and first row into view', async ({ page }) => {
    await page.goto('/cua-hang/?order=price');
    await fits(page);
    const first = page.locator('#catalog .plant h3').first();
    const name = await first.innerText();
    await changePage(page, 'Trang sau', 2, '.catalog-layout');
    await expect(first).not.toHaveText(name);
    await expect(page.locator('#sort-product')).toHaveValue('price');
    await changePage(page, '7', 7, '.catalog-layout');
    await expect(page.locator('#catalog .plant')).toHaveCount(4);
    await changePage(page, 'Trang trước', 6, '.catalog-layout');
    await changePage(page, '1', 1, '.catalog-layout');
    await expect(first).toHaveText(name);
    await expect(page).toHaveURL('/cua-hang/?order=price');
});

test('article pagination scrolls to the start of the list', async ({ page }) => {
    await page.goto('/cam-nang/tim-kiem/');
    await fits(page);
    await changePage(page, '2', 2, '.news-layout');
    await expect(page).toHaveTitle(/Trang 2/);
    await changePage(page, 'Trang trước', 1, '.news-layout');
    await expect(page).toHaveURL('/cam-nang/tim-kiem/');
});

test('the last pagination click wins and Back restores the original position', async ({ page }) => {
    await page.goto('/cua-hang/');
    await fits(page);
    const pager = page.locator('.pagination');
    await pager.evaluate(el => el.scrollIntoView({block: 'center'}));
    const before = await page.evaluate(() => scrollY);
    // Hold the first response until the second click cancels it.
    const slowPage = '/cua-hang/?page=2';
    await page.route(slowPage, () => {});
    const pending = page.waitForRequest(slowPage);
    await pager.getByText('2', {exact: true}).click();
    const request = await pending;
    await changePage(page, '3', 3, '.catalog-layout');
    expect(await request.response()).toBeNull();
    const after = await page.evaluate(() => scrollY);
    await backWithoutJump(page);
    await expect(pager.locator('[aria-current]')).toHaveText('1');
    await expect.poll(() => page.evaluate(() => scrollY)).toBe(before);
    await page.goForward();
    await expect(pager.locator('[aria-current]')).toHaveText('3');
    await expect.poll(() => page.evaluate(() => scrollY)).toBe(after);
});

test('review pagination keeps the draft and selected product quantity', async ({ page }) => {
    await registerCustomer(page);
    await page.goto('/san-pham/cay-trang-nguyen/');
    await page.locator('.buy-form').getByLabel('Tăng').click();
    const comment = page.getByLabel('Nhận xét');
    await comment.fill('Đang viết');
    await changePage(page, 'Trang sau', 2, '#review-list');
    await expect(page.locator('#reviews article')).toHaveCount(1);
    await expect(comment).toHaveValue('Đang viết');
    await expect(page.getByRole('spinbutton', {name: 'Số lượng'})).toHaveValue('2');
    await changePage(page, 'Trang trước', 1, '#review-list');
    await expect(page.locator('#reviews article')).toHaveCount(5);
    await expect(comment).toHaveValue('Đang viết');
});

test('catalog metadata follows pagination, filters and Back', async ({ page }) => {
    await page.goto('/cua-hang/');
    await changePage(page, '2', 2, '.catalog-layout');
    await expect(page).toHaveTitle(/Trang 2/);
    await expectPageMetadata(page, 'BreadcrumbList');
    // Live search replaces the current history entry, sorting pushes a new one.
    await page.locator('#sort-product').selectOption('price');
    await expect(page).toHaveURL(/order=price/);
    await expectPageMetadata(page, 'BreadcrumbList');
    await page.getByLabel('Tìm sản phẩm').fill('Vạn');
    await expect(page.locator('head meta[name=robots]')).toHaveAttribute('content', 'noindex, follow');
    await expect(page.locator('head link[rel=canonical], head [property^="og:"], head script[type="application/ld+json"]')).toHaveCount(0);
    await page.goBack();
    await expect(page).toHaveTitle(/Trang 2/);
    await expectPageMetadata(page, 'BreadcrumbList');
});

test('Back from a product keeps the filtered catalog and scroll position', async ({ page, isMobile }) => {
    await page.goto('/cua-hang/?keyword=Cây&minPrice=70000&maxPrice=300000&planting=1');
    await page.locator('#sort-product').selectOption('price');
    await expect(page).toHaveURL(/order=price/);
    await changePage(page, '2', 2, '.catalog-layout');
    await fits(page);
    const links = page.locator('#catalog .plant h3 a');
    const products = await links.allTextContents();
    const url = page.url();
    await links.last().evaluate(link => link.scrollIntoView({block: 'center'}));
    const y = await page.evaluate(() => scrollY);
    expect(y).toBeGreaterThan(0);
    await links.last().click();
    await expect(page.locator('.detail-copy h1')).toHaveText(products.at(-1));
    await page.goBack();

    await expect(page).toHaveURL(url);
    await expect(links).toHaveText(products);
    await expect(page.locator('.pagination [aria-current]')).toHaveText('2');
    await expect(page.getByLabel('Tìm sản phẩm')).toHaveValue('Cây');
    await expect(page.locator('#sort-product')).toHaveValue('price');
    await expect(page.locator('.filters')).toBeVisible({visible: !isMobile});
    await expect(links.last()).toBeInViewport();
    expect(await page.evaluate(() => scrollY)).toBe(y);
    if (isMobile) await page.locator('.filter-open').click();
    await expect(page.getByLabel('Giá từ')).toHaveValue('70.000đ');
    await expect(page.getByLabel('Giá đến')).toHaveValue('300.000đ');
    await expect(page.locator('.filters').getByLabel('Đất Nền')).toBeChecked();
});

test('Back from a related product restores the original product and scroll position', async ({ page }) => {
    await page.goto('/san-pham/cay-van-loc/');
    await fits(page);
    const related = page.locator('.product-grid .plant').filter({ hasText: 'Cây Nha Đam' });
    const heading = page.locator('.detail-copy h1');
    for (const link of [related.locator('h3 a'), related.locator('.plant-photo > a:first-child')]) {
        await link.evaluate(el => el.scrollIntoView({ block: 'start' }));
        const y = await page.evaluate(() => scrollY);
        expect(y).toBeGreaterThan(0);
        await link.click();
        await expect(heading).toHaveText('Cây Nha Đam');
        expect(await page.evaluate(() => scrollY)).toBe(0);
        await page.evaluate(() => scrollTo(0, 200));
        await backWithoutJump(page);
        await expect(heading).toHaveText('Cây Vạn Lộc');
        await expect.poll(() => page.evaluate(() => scrollY)).toBe(y);
        await expect(link).toBeInViewport();
    }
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
    const loads = watchNavigation(page);
    await page.locator('.plant:visible .add').first().click();
    const drawer = page.locator('#cart-drawer');
    await expect(drawer).toBeVisible();
    await expect(drawer.locator('.total')).toContainText('215.000đ');
    await expect(drawer.locator('.stepper [value=decrease]')).toBeDisabled();
    await expect(drawer.locator('.bill-line').last()).toContainText('25.000đ');
    await expect(drawer.locator('progress')).toHaveAttribute('value', '63');
    await drawer.getByLabel('Mã giảm giá').fill('xanh10');
    await drawer.getByRole('button', {name: 'Áp dụng'}).click();
    await expect(drawer.locator('.total')).toContainText('196.000đ');
    expect(await drawer.evaluate(el => el.scrollWidth <= el.clientWidth)).toBeTruthy();
    await drawer.getByRole('button', {name: 'Gỡ mã XANH10'}).click();
    await expect(drawer.locator('.total')).toContainText('215.000đ');
    const increase = drawer.getByLabel('Tăng');
    const before = await increase.boundingBox();
    await increase.click();
    await expect(drawer.locator('.total')).toContainText('380.000đ');
    expect((await increase.boundingBox()).y).toBe(before.y);
    await expect(page.locator('.bag span')).toHaveText('2');
    await drawer.getByLabel('Đóng giỏ hàng').click();
    await page.locator('.bag').click();
    await drawer.getByText('Xem trang giỏ hàng').click();
    await expect(page).toHaveURL('/gio-hang/');
    await page.getByRole('button', {name: 'Giảm', exact: true}).click();
    await expect(page.locator('.total')).toContainText('215.000đ');
    await page.getByLabel('Mã giảm giá').fill('XANH10');
    await page.getByRole('button', {name: 'Áp dụng'}).click();
    await expect(page.locator('.total')).toContainText('196.000đ');
    await fits(page);
    await page.getByText('Tiến hành thanh toán').click();
    await expect(page.locator('.summary')).toContainText('−19.000đ');
    await expect(page.locator('.total')).toContainText('196.000đ');
    await page.getByLabel('Họ và tên').fill('Nguyễn An');
    await page.getByLabel('Email', {exact:true}).fill('an@example.invalid');
    await page.getByLabel('Số điện thoại').fill('0912345678');
    await page.getByLabel('Địa chỉ giao hàng').fill('Thủ Đức');
    await page.getByLabel('Ghi chú đơn hàng').fill('Gọi trước khi giao cây');
    await expect(page.locator('.order-method')).toHaveCount(2);
    await fits(page);
    await page.getByRole('button', {name:'Đặt hàng'}).click();
    await expect(page.locator('#order-code')).toBeVisible();
    await expect(page.locator('.total')).toContainText('196.000đ');
    await expect(page.locator('.payment-label')).toContainText('COD');
    await page.getByRole('button', {name: 'Sao chép'}).click();
    await expect(page.locator('#notice')).toContainText('sao chép');
    await fits(page);
    await page.getByText('Kiểm tra đơn hàng', {exact:true}).click();
    await page.getByRole('button', {name:'Tra cứu'}).click();
    await expect(page.locator('.track')).toContainText('Chờ xác nhận');
    await expect(page.locator('main')).toContainText('Thủ Đức');
    await expect(page.locator('main')).toContainText('Gọi trước khi giao cây');
    await expect(page.locator('.total')).toContainText('196.000đ');
    expect(loads).toEqual([]);
});

async function paymentCheckout(page) {
    await page.goto('/san-pham/cay-van-loc/');
    await page.locator('.buy-form button[type=submit]').click();
    await page.locator('#cart-drawer .checkout-link').click();
    await page.getByLabel('Họ và tên').fill('Nguyễn An');
    await page.getByLabel('Email', {exact: true}).fill('an@example.invalid');
    await page.getByLabel('Số điện thoại').fill('0912345678');
    await page.getByLabel('Địa chỉ giao hàng').fill('Hà Nội');
    await expect(page.getByRole('radio')).toHaveCount(4);
    await expect(page.getByRole('radio', {name: /COD/})).toBeChecked();
    await fits(page);
}

test('VietQR payment updates after the authenticated SePay webhook', async ({page}) => {
    await page.route('https://vietqr.app/**', route => route.abort());
    await page.route('https://img.vietqr.io/**', route => route.abort());
    await paymentCheckout(page);
    await page.getByRole('radio', {name: /VietQR/}).check();
    await page.getByRole('button', {name: 'Đặt hàng'}).click();
    await expect(page.locator('.payment-label')).toContainText('Chờ thanh toán');
    const reference = await page.locator('#transfer-code').innerText();
    expect(reference).toMatch(/^NP\d{12}$/);
    await expect(page.locator('.online-payment img')).toHaveAttribute('src', /amount=215000&des=NP/);
    await expect(page.locator('.online-payment img')).toBeHidden();
    await expect(page.getByText(/Không tải được mã VietQR/)).toBeVisible();
    await expect(page.getByRole('link', {name: 'Cập nhật thanh toán'})).toHaveCount(1);
    await expect(page.getByRole('button', {name: 'Chuyển khoản thử qua SePay'})).toBeVisible();
    await expect(page.getByRole('button', {name: 'Mô phỏng nhận tiền'})).toHaveCount(0);
    await fits(page);
    const loads = watchNavigation(page);
    const result = await page.request.post('/thanh-toan/sepay/webhook/', {
        headers: {Authorization: 'Apikey test-sepay'},
        data: {transferType: 'in', accountNumber: 'SBSEPAY1234', transferAmount: 215000,
            content: 'FT ' + reference, id: Date.now()},
    });
    expect(await result.json()).toEqual({success: true});
    await expect(page.locator('.payment-label')).toContainText('Đã thanh toán', {timeout: 12000});
    await expect(page.locator('.online-payment')).toHaveCount(0);
    expect(loads).toEqual([]);
});

test('VietQR updates the order history when a different tab completes the payment', async ({page}) => {
    await registerCustomer(page);
    await page.goto('/thanh-toan/?mau=1');
    await page.getByRole('radio', {name: /VietQR/}).check();
    await page.getByRole('button', {name: 'Đặt hàng'}).click();
    const reference = await page.locator('#transfer-code').innerText();
    const code = await page.locator('#order-code').innerText();
    const history = await page.context().newPage();
    try {
        await history.goto('/lich-su-mua-hang/');
        const loads = watchNavigation(history);
        await expect(history.locator('article .payment-label strong')).toHaveText('Chờ thanh toán');
        const result = await page.request.post('/thanh-toan/sepay/webhook/', {
            headers: {Authorization: 'Apikey test-sepay'},
            data: {transferType: 'in', accountNumber: 'SBSEPAY1234', transferAmount: 215000,
                content: reference, id: Date.now()},
        });
        expect(await result.json()).toEqual({success: true});
        await expect(history.locator('article .payment-label strong')).toHaveText('Đã thanh toán', {timeout: 21000});
        await expect(history).toHaveURL('/lich-su-mua-hang/');
        await expect(history.locator('article')).toContainText(code);
        await expect(history.locator('article .order-status')).toHaveText('Đã xác nhận');
        await expect(history.getByText('Xem thanh toán')).toHaveCount(0);
        await expect(page.locator('.receipt-status .order-status')).toHaveText('Đã xác nhận');
        expect(loads).toEqual([]);
    } finally {
        await history.close();
    }
});

test('VNPAY checkout uses a top-level redirect with the saved amount', async ({page}) => {
    await page.route('https://sandbox.vnpayment.vn/**', route => route.fulfill({body: 'VNPAY sandbox'}));
    await paymentCheckout(page);
    await page.getByRole('radio', {name: /VNPAY/}).check();
    await page.getByRole('button', {name: 'Đặt hàng'}).click();
    await expect(page).toHaveURL(/^https:\/\/sandbox\.vnpayment\.vn\//);
    const params = new URL(page.url()).searchParams;
    expect(params.get('vnp_Amount')).toBe('21500000');
    expect(params.get('vnp_TxnRef')).toMatch(/^PAY[a-f0-9]{24}$/);
});

test('localhost sandbox only offers official online gateways and their test cards', async ({page}) => {
    await page.goto('/thanh-toan/?mau=1');
    await expect(page.locator('.total')).toContainText('215.000đ');
    await expect(page.getByLabel('Họ và tên')).toHaveValue('Nguyễn An');
    await expect(page.locator('input[name=payment_method]')).toHaveCount(4);
    await expect(page.locator('.payment-options label small')).toHaveCount(0);
    await expect(page.locator('input[name=simulate]')).toHaveCount(0);
    await expect(page.getByText('Mô phỏng trên máy')).toHaveCount(0);
    const card = page.locator('.sandbox-card:visible');
    for (const key of ['cod', 'vnpay', 'zalopay', 'bank']) {
        await page.locator('input[name=payment_method][value=' + key + ']').check();
        if (key === 'vnpay' || key === 'zalopay') {
            await expect(card).toHaveCount(1);
            await expect(card).toContainText(key === 'vnpay' ? '9704198526191432198' : '9704540000000062');
            await card.getByRole('button', {name: 'Sao chép số thẻ'}).click();
            await expect(page.locator('#notice')).toContainText('số thẻ thử');
        } else {
            await expect(card).toHaveCount(0);
        }
        await fits(page);
    }
});

test('localhost sandbox accepts COD and lets the owner cancel an unpaid order', async ({page}) => {
    await page.goto('/thanh-toan/?mau=1');
    await expect(page.locator('input[value=cod]')).toBeChecked();
    await page.getByRole('button', {name: 'Đặt hàng'}).click();
    await expect(page.locator('.receipt-status .order-status')).toHaveText('Chờ xác nhận');
    await expect(page.locator('.payment-label strong')).toHaveText('Thu khi giao hàng');
    await expect(page.getByRole('button', {name: /Mô phỏng/})).toHaveCount(0);
    const code = await page.locator('#order-code').innerText();
    const old = await page.request.post('/thu-thanh-toan/' + code + '/', {form: {action: 'deliver'}});
    expect(old.status()).toBe(404);
    await page.locator('summary').filter({hasText: 'Hủy đơn hàng'}).click();
    await page.getByRole('button', {name: 'Xác nhận hủy đơn'}).click();
    await expect(page.locator('.receipt-status .order-status')).toHaveText('Đã hủy');
    await expect(page.locator('.payment-label strong')).toHaveText('Đã hủy · Chưa thu tiền');
    await expect(page.locator('.order-receipt form')).toHaveCount(0);
    await fits(page);
});

function verificationLink(email) {
    const dir = join('test-results', 'outbox');
    for (const file of readdirSync(dir)) {
        const mail = readFileSync(join(dir, file), 'utf8');
        if (mail.includes('To: ' + email)) {
            const link = mail.match(/^http:\/\/127\.0\.0\.1:8029\/dang-ky\/xac-minh\/[^\s/]+\//m);
            if (link) return link[0];
        }
    }
    throw new Error('No registration email in the isolated test outbox');
}

test('registration offers login and recovery before and after requesting a link', async ({page}) => {
    const help = page.getByRole('region', {name: 'Bạn đã có tài khoản?'});
    const login = help.getByRole('link', {name: 'Đăng nhập'});
    const reset = help.getByRole('link', {name: 'Quên mật khẩu'});
    for (const path of ['/dang-ky/', '/dang-ky/kiem-tra-email/']) {
        await page.goto(path);
        await expect(help).toContainText('sẽ không gửi thư xác minh mới');
        await expect(login).toHaveAttribute('href', '/dang-nhap/');
        await expect(reset).toHaveAttribute('href', '/quen-mat-khau/');
        for (const action of [login, reset]) {
            await expect(action).toBeVisible();
            expect((await action.boundingBox()).height).toBeGreaterThanOrEqual(44);
        }
        await fits(page);
    }
    await login.click();
    await expect(page).toHaveURL('/dang-nhap/');
    await page.goto('/dang-ky/kiem-tra-email/');
    await reset.click();
    await expect(page).toHaveURL('/quen-mat-khau/');
    await page.goto('/dang-ky/kiem-tra-email/');
    await page.getByRole('link', {name: 'Gửi lại hoặc đổi email'}).click();
    await expect(page).toHaveURL('/dang-ky/');
});

async function registerCustomer(page) {
    const name = 'buyer' + test.info().workerIndex + Date.now();
    const password = 'Test-' + Date.now() + '-garden';
    const email = name + '@example.invalid';
    await page.goto('/dang-ky/');
    await page.locator('.account [name=email]').fill(email);
    await page.getByRole('button', {name: 'Gửi liên kết xác minh'}).click();
    await expect(page.getByRole('heading', {name: 'Kiểm tra email'})).toBeVisible();
    await fits(page);
    await page.goto(verificationLink(email));
    await expect(page).toHaveURL('/dang-ky/hoan-tat/');
    await expect(page.locator('.verified-email')).toContainText(email);
    await fits(page);
    await page.locator('[name=username]').fill(name);
    await page.locator('[name=password1]').fill(password);
    await page.locator('[name=password2]').fill(password);
    await page.locator('.account button').click();
    await expect(page.locator('[name=password]')).toBeVisible();
    await page.locator('[name=username]').fill(name);
    await page.locator('[name=password]').fill(password);
    await page.locator('.account button').click();
    await expect(page.locator('.garden-hero')).toBeVisible();
    return name;
}

test('Back from a favorite keeps the page, product and scroll position', async ({ page }) => {
    await registerCustomer(page);
    for (const number of [1, 2]) {
        await page.goto('/cua-hang/?page=' + number);
        for (const heart of await page.locator('#catalog .favorite-button').all()) {
            await heart.click();
            await expect(heart).toHaveAttribute('aria-pressed', 'true');
        }
    }
    await page.getByLabel('Sản phẩm yêu thích', {exact: true}).click();
    // The outgoing catalog already shows 2 as its current page during the HTMX request.
    await expect(page).toHaveURL('/san-pham-yeu-thich/');
    await changePage(page, '2', 2, '.chips');
    await expect(page).toHaveURL('/san-pham-yeu-thich/?page=2');
    await expect(page.locator('head meta[name=robots]')).toHaveAttribute('content', 'noindex, follow');
    await fits(page);
    const tabs = page.getByRole('navigation', {name: 'Tài khoản'});
    await tabs.evaluate(nav => nav.scrollLeft = nav.scrollWidth);
    const product = page.locator('.plant h3 a').last();
    const title = await product.innerText();
    await product.evaluate(link => link.scrollIntoView({block: 'center'}));
    const position = () => tabs.evaluate(nav => [scrollY, nav.scrollLeft]);
    const before = await position();
    expect(before[0]).toBeGreaterThan(0);
    await product.click();
    await expect(page.locator('.detail-copy h1')).toHaveText(title);
    await page.evaluate(() => scrollTo(0, 160));
    await expectPageMetadata(page, 'Product');
    await backWithoutJump(page);
    await expect(page).toHaveURL('/san-pham-yeu-thich/?page=2');
    await expect(page.locator('head meta[name=robots]')).toHaveAttribute('content', 'noindex, follow');
    await expect(product).toHaveText(title);
    await expect.poll(position).toEqual(before);
    await expect(product).toBeInViewport();

    // A second visit should reflect changes made on the product page.
    await page.goForward();
    const heart = page.locator('.product-detail .favorite-button');
    await heart.click();
    await expect(heart).toHaveAttribute('aria-pressed', 'false');
    await page.goBack();
    await expect(page.locator('.pagination [aria-current]')).toHaveText('2');
    await expect(page.locator('.plant')).toHaveCount(8);
    await expect(page.locator('.plant h3')).not.toContainText([title]);
});

test('account, favorites, product reviews and logout', async ({ page, browser, baseURL, viewport }) => {
    test.setTimeout(60000);
    const name = await registerCustomer(page);
    const loads = watchNavigation(page);
    await page.locator('.plant:visible .favorite-button').first().click();
    await expect(page.locator('.favorite-button[aria-pressed=true]')).toHaveCount(1);
    await expect(page.locator('#notice')).toContainText('Đã lưu vào yêu thích.');
    await page.getByLabel('Sản phẩm yêu thích', {exact:true}).click();
    await expect(page.locator('.plant')).toHaveCount(1);
    await page.locator('.plant .favorite-button').click();
    await expect(page.locator('main')).toContainText('Bạn chưa có sản phẩm yêu thích nào.');
    await page.locator('.chips').getByText('Hồ sơ cá nhân').click();
    await page.getByLabel('Họ và tên').fill('Nguyễn An');
    await page.getByRole('button', {name:'Lưu thay đổi'}).click();
    await expect(page.locator('.message')).toContainText('Đã cập nhật hồ sơ');
    await expect(page.locator('.purchase-summary')).toContainText('Tổng tiền sau hoàn');
    await page.locator('.chips').getByText('Ưu đãi của tôi').click();
    await expect(page.locator('main h1')).toHaveText('Ưu đãi của tôi');
    await expect(page.locator('main')).not.toContainText('XANH10');
    await page.locator('.chips').getByText('Quản lý nhận tin').click();
    await page.locator('main button[value=subscribe]').click();
    await page.locator('main button[value=unsubscribe]').click();
    await expect(page.locator('main button[value=subscribe]')).toBeVisible();
    await page.locator('.chips').getByText('Lịch sử tư vấn').click();
    await expect(page.locator('main')).toContainText('Bạn chưa gửi lời nhắn');
    expect(loads).toEqual([]);
    await page.goto('/san-pham/cay-van-loc/');
    await page.getByLabel('Số sao').selectOption('5');
    await page.getByLabel('Nhận xét').fill('Cây rất đẹp');
    await page.getByRole('button', {name: 'Gửi đánh giá'}).click();
    const review = page.locator('#reviews article').filter({hasText: name});
    await expect(review).toContainText('Cây rất đẹp');
    const admin = await browser.newPage({baseURL, viewport});
    await admin.route('https://**/*', route => route.abort());
    try {
        await admin.goto('/admin/login/');
        await admin.locator('#id_username').fill('admin_e2e');
        await admin.locator('#id_password').fill('admin-test-only');
        await admin.getByRole('button', {name:'Đăng nhập', exact:true}).click();
        await expect(admin).toHaveURL('/admin/');
        const listing = '/admin/shop/review/?q=' + name;
        await admin.goto(listing);
        await admin.locator('#result_list tbody th a').first().click();
        await admin.locator('#id_reply').fill('Cảm ơn bạn đã chấm 5 sao');
        await admin.locator('input[name=_save]').click();
        await expect(admin.locator('.messagelist .success')).toBeVisible();
        await page.reload();
        await expect(review).toContainText('Cảm ơn bạn đã chấm 5 sao');
        await page.getByLabel('Số sao').selectOption('1');
        await page.getByRole('button', {name: 'Cập nhật đánh giá'}).click();
        await expect(review).not.toContainText('Cảm ơn bạn đã chấm 5 sao');
        await admin.goto(listing + '&low_rating=yes');
        await expect(admin.locator('#result_list')).toContainText(name);
    } finally {
        await admin.close();
    }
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

test('admin login supports password visibility, help and theme switching', async ({page, isMobile}) => {
    await page.goto('/admin/login/');
    const loads = watchNavigation(page);
    await expect(page.getByRole('heading', {name: 'Đăng nhập'})).toBeVisible();
    await expect(page.locator('.admin-user-menu')).toHaveCount(0);
    const password = page.getByLabel('Mật khẩu', {exact: true});
    await expect(password).toHaveAttribute('autocomplete', 'current-password');
    await expect(page.getByLabel('Tên đăng nhập')).toHaveAttribute('autocomplete', 'username');
    await page.getByRole('button', {name: 'Hiện mật khẩu'}).click();
    await expect(password).toHaveAttribute('type', 'text');
    await page.getByRole('button', {name: 'Ẩn mật khẩu'}).click();
    await expect(password).toHaveAttribute('type', 'password');
    await page.getByRole('link', {name: 'Quên mật khẩu?'}).click();
    await expect(page).toHaveURL('/admin/password_reset/');
    await page.getByRole('link', {name: 'Quay lại đăng nhập'}).click();
    const theme = page.getByRole('button', {name: /Đổi giao diện/});
    await theme.click();
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
    await theme.click();
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
    await fits(page);
    await page.setViewportSize(isMobile ? {width: 320, height: 640} : {width: 891, height: 517});
    await fits(page);
    await expect(page.getByRole('button', {name: 'Đăng nhập', exact: true})).toBeInViewport({ratio: 1});
    expect(loads).toEqual([]);
});

test('admin password recovery stays in admin and offers a new link', async ({page}) => {
    await page.goto('/admin/password_reset/');
    const loads = watchNavigation(page);
    await expect(page.getByRole('heading', {name: 'Quên mật khẩu?'})).toBeVisible();
    const email = page.getByLabel('Email tài khoản quản trị');
    await expect(email).toHaveAttribute('autocomplete', 'email');
    await fits(page);
    await email.fill('unlisted@example.invalid');
    await page.getByRole('button', {name: 'Gửi liên kết'}).click();
    await expect(page).toHaveURL('/admin/password_reset/done/');
    await expect(page.getByRole('heading', {name: 'Kiểm tra email'})).toBeVisible();
    await expect(page.locator('main')).not.toContainText('unlisted@example.invalid');
    await fits(page);
    await page.getByRole('link', {name: 'Nhập lại email'}).click();
    await expect(email).toHaveValue('');
    expect(loads).toEqual([]);
    await page.goto('/admin/reset/invalid/invalid/');
    await expect(page.getByRole('heading', {name: 'Liên kết không hợp lệ'})).toBeVisible();
    await fits(page);
    await page.getByRole('link', {name: 'Yêu cầu liên kết mới'}).click();
    await expect(page).toHaveURL('/admin/password_reset/');
});

test('storefront admin menu edits the current product and signs out', async ({page, isMobile}) => {
    await page.goto('/admin/login/');
    await page.getByLabel('Tên đăng nhập').fill('admin_e2e');
    await page.getByLabel('Mật khẩu', {exact: true}).fill('admin-test-only');
    await page.getByRole('button', {name: 'Đăng nhập', exact: true}).click();
    await expect(page).toHaveURL('/admin/');
    await page.goto('/san-pham/cay-van-loc/');
    const trigger = page.getByLabel('Tài khoản admin_e2e');
    const menu = page.locator('.staff-account .popup');
    await trigger.click();
    await expect(menu).toContainText('Quản trị viên');
    await expect(menu).toBeInViewport({ratio: 1});
    await fits(page);
    await page.keyboard.press('Escape');
    await expect(menu).toBeHidden();
    await expect(trigger).toBeFocused();
    await trigger.click();
    const edit = page.waitForRequest(request => request.url().endsWith('/change/'));
    await menu.getByRole('link', {name: 'Sửa sản phẩm này'}).click();
    expect((await edit).headers()['hx-request']).toBe('true');
    await expect(page).toHaveURL(/\/admin\/shop\/product\/\d+\/change\/$/);
    await expect(page.locator('#id_name')).toHaveValue('Cây Vạn Lộc');
    await expect(page.locator('.field-category .related-choose')).toBeVisible();
    await expect(page.locator('#id_content_ifr')).toBeAttached();
    await page.goBack();
    await expect(page.locator('#buy-product')).toBeVisible();
    await expect(page.locator('.tox-tinymce, .tox-tinymce-aux')).toHaveCount(0);
    await page.goto('/cua-hang/');
    if (isMobile) await page.setViewportSize({width: 320, height: 568});
    await trigger.click();
    await expect(menu).toBeInViewport({ratio: 1});
    await expect(menu.getByText('Sửa sản phẩm này')).toHaveCount(0);
    await menu.getByRole('button', {name: 'Đăng xuất'}).click();
    await expect(page.locator('.garden-hero')).toBeVisible();
    await expect(page.locator('.staff-account')).toHaveCount(0);
});

test('admin authentication keeps the requested page and ends the staff session', async ({page}) => {
    await page.goto('/admin/password_change/');
    const loads = watchNavigation(page);
    await expect(page.locator('#login-form input[name=next]')).toHaveValue('/admin/password_change/');
    const username = page.getByLabel('Tên đăng nhập');
    const password = page.getByLabel('Mật khẩu', {exact: true});
    await username.fill('staff_e2e');
    await password.fill('incorrect');
    await password.press('Enter');
    await expect(page.getByRole('alert')).toContainText('Thông tin đăng nhập chưa đúng');
    await expect(username).toHaveValue('staff_e2e');
    await expect(password).toHaveValue('');
    await password.fill('staff-test-only');
    await page.getByRole('button', {name: 'Đăng nhập', exact: true}).click();
    await expect(page).toHaveURL('/admin/password_change/');
    await page.locator('#id_old_password').fill('incorrect');
    await page.locator('#id_new_password1').fill('test');
    await page.locator('#id_new_password2').fill('mismatch');
    await page.locator('.submit-row input').click();
    await expect(page.locator('.errornote')).toBeVisible();
    await page.locator('.admin-user-trigger').click();
    await page.getByRole('button', {name: 'Đăng xuất'}).click();
    await expect(page.getByRole('heading', {name: 'Đã đăng xuất'})).toBeVisible();
    await expect(page.getByRole('link', {name: 'Đăng nhập lại'})).toHaveAttribute('href', '/admin/login/');
    await expect(page.getByRole('link', {name: 'Về cửa hàng'})).toHaveAttribute('href', '/');
    await expect(page.locator('.admin-user-menu, #login-form')).toHaveCount(0);
    await expect(page.locator('body')).not.toContainText('staff_e2e');
    await fits(page);
    const admin = await page.request.get('/admin/', {maxRedirects: 0});
    expect(admin.status()).toBe(302);
    expect(admin.headers().location).toContain('/admin/login/');
    await page.getByRole('link', {name: 'Đăng nhập lại'}).click();
    await expect(page).toHaveURL('/admin/login/');
    await expect(password).toHaveAttribute('type', 'password');
    await page.getByRole('link', {name: 'Về cửa hàng'}).click();
    await expect(page).toHaveURL('/');
    await expect(page.locator('.garden-hero')).toBeVisible();
    expect(loads).toEqual([]);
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
    const loads = watchNavigation(page);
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
        await expectPageMetadata(page, path === '/' ? 'Organization' : path === '/cam-nang/' ? null : 'BreadcrumbList');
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
        const intro = page.locator('main h1 + p, #catalog-products > p.muted');
        await expect(intro).toBeVisible();
        await expect(page.locator('head meta[name=description]')).toHaveAttribute('content', await intro.innerText());
        await fits(page);
        await expect(menu.locator('a[aria-current=true]')).toHaveText(label);
    }
    expect(loads).toEqual([]);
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
    await expectPageMetadata(page, 'BlogPosting');
    await expect(page.locator('.article .prose h2')).toHaveCount(4);
    await expect(page.locator('.guide-plants .plant')).toHaveCount(1);
    await fits(page);
    await expect(page.locator('#news-page')).not.toContainText('Tin tổng hợp');
    const plant = page.locator('.guide-plants .plant').filter({hasText: 'Cây Lưỡi Hổ'});
    await plant.evaluate(el => el.scrollIntoView({block: 'center'}));
    const position = () => plant.evaluate(el => [scrollY, el.getBoundingClientRect().top]);
    const before = await position();
    expect(before[0]).toBeGreaterThan(0);
    await plant.locator('h3 a').click();
    await expect(page.locator('.detail-copy h1')).toHaveText('Cây Lưỡi Hổ');
    await expect(page).toHaveURL('/san-pham/cay-luoi-ho/');
    await expectPageMetadata(page, 'Product');
    await expect(page.locator('.detail-copy')).toContainText('vân xanh và viền vàng');
    await expect(page.locator('.reading .prose h3').first()).toBeVisible();
    await expect(page.locator('.plant-guides')).toContainText('Tưới cây Lưỡi Hổ');
    await page.evaluate(() => scrollTo(0, 200));
    await backWithoutJump(page);
    await expectPageMetadata(page, 'BlogPosting');
    await expect.poll(position).toEqual(before);
    await expect(plant).toBeInViewport();
    await plant.locator('.plant-photo > a:first-child').click();
    await expect(page.locator('.detail-copy h1')).toHaveText('Cây Lưỡi Hổ');
    await page.getByRole('link', {name:'Tư vấn về Cây Lưỡi Hổ'}).click();
    await expect(page).toHaveURL('/lien-he/?cay=cay-luoi-ho');
    await expect(page.locator('.consultation')).toHaveAttribute('href', '/san-pham/cay-luoi-ho/');
    await expect(page.getByLabel('Lời nhắn', {exact:true})).toHaveValue(/Cây Lưỡi Hổ/);
    await page.locator('.bag').click();
    await page.getByLabel('Xóa', {exact:true}).click();
    await expect(page.locator('#cart-drawer')).toContainText('Giỏ hàng đang trống');
});

test('related articles stay in place while the cover loads and after Back', async ({ page }) => {
    const path = '/cam-nang/cham-soc-cay/tuoi-cay-luoi-ho-the-nao-de-tranh-ung-re/';
    let releaseCover;
    const pending = new Promise(resolve => { releaseCover = resolve; });
    let requested = false;
    await page.route(/\/news\/images\/article\/tuoi-cay-luoi-ho-the-nao-de-tranh-ung-re\/.*\.webp$/, async route => {
        requested = true;
        await pending;
        await route.continue();
    });
    await page.goto(path, {waitUntil: 'domcontentloaded'});
    await fits(page);
    const cover = page.locator('.article-cover');
    await expect.poll(() => requested).toBeTruthy();
    await expect(cover).toHaveAttribute('fetchpriority', 'high');
    const reservedHeight = await cover.evaluate(img => img.offsetHeight);
    expect(reservedHeight).toBeGreaterThan(0);
    releaseCover();
    await cover.evaluate(img => img.decode());
    expect(await cover.evaluate(img => img.offsetHeight)).toBe(reservedHeight);

    await checkRelatedStoryBack(page, page.locator('.story-grid .story').last());
});

test('Back from a related guide restores the product and the selected story', async ({ page }) => {
    await page.goto('/san-pham/cay-van-loc/');
    await fits(page);
    await checkRelatedStoryBack(page, page.locator('.plant-guides .story').last());
});

test('Back from a homepage guide keeps the article in place below the selected products', async ({ page }) => {
    await page.goto('/');
    await fits(page);
    const category = page.locator('.featured-tabs').getByText('Cây ăn quả');
    await category.click();
    const list = page.locator('[data-slider="recommendations"]');
    await list.locator('[data-next]').click();
    await expectGroup(list, 1);
    const picks = list.locator('.swiper-slide-active .pick');
    const products = await picks.allTextContents();
    await checkRelatedStoryBack(page, page.locator('.plant-guides .story').last());
    await expect(category).toHaveAttribute('aria-current', 'true');
    await expect(picks).toHaveText(products);
});

async function checkRelatedStoryBack(page, story) {
    const path = page.url();
    const heading = page.locator('main h1');
    const original = await heading.innerText();
    const title = await story.locator('h3').innerText();
    for (const link of [story.locator('.story-photo'), story.locator('h3 a')]) {
        await link.evaluate(el => el.scrollIntoView({block: 'center'}));
        const position = () => link.evaluate(el => [scrollY, el.getBoundingClientRect().top]);
        const before = await position();
        expect(before[0]).toBeGreaterThan(0);
        await link.click();
        await expect(page.locator('.article h1')).toHaveText(title);
        expect(await page.evaluate(() => scrollY)).toBe(0);
        await page.evaluate(() => scrollTo(0, 200));
        await backWithoutJump(page);
        await expect(page).toHaveURL(path);
        await expect(heading).toHaveText(original, {useInnerText: true});
        await expect.poll(position).toEqual(before);
    }
}

test('guide homepage puts the first picks in the slider and keeps all three lists distinct', async ({ page }) => {
    await page.goto('/cam-nang/');
    await fits(page);
    await expect(page.locator('.lead-story .headline h2')).toHaveText([
        /Ý nghĩa của cây Hạnh Phúc/, /Cách giữ lá Vạn Lộc/, /Bốn loại cây dễ bắt đầu/,
    ]);
    await expect(page.locator('.side-stories .headline h2')).toHaveText([
        /Chọn cây văn phòng/, /Tưới cây Lưỡi Hổ/,
    ]);
    await expect(page.locator('.ticker span')).toHaveText('Khi nào nên thay chậu cho sen đá?');
    const links = page.locator('.headlines .headline, .ticker, .recent-articles .pick');
    const urls = await links.evaluateAll(items => items.map(item => item.href));
    expect(urls).toHaveLength(11);
    expect(new Set(urls).size).toBe(11);
});

test('guide topics show two stories and link to more only when available', async ({ page }) => {
    await page.goto('/cam-nang/');
    await fits(page);
    const topics = page.locator('.topic');
    await expect(topics).toHaveCount(5);
    for (const topic of await topics.all()) await expect(topic.locator('.story')).toHaveCount(2);
    await expect(topics.getByRole('link', {name: 'Xem thêm'})).toHaveCount(4);
    const promotions = topics.filter({hasText: 'Khuyến mãi & sự kiện'});
    await expect(promotions.getByRole('link', {name: 'Xem thêm'})).toHaveCount(0);
    await expect(promotions.locator('h2 a')).toHaveAttribute('href', '/cam-nang/khuyen-mai-su-kien/');
    await topics.filter({hasText: 'Kiến thức cây cảnh'}).getByRole('link', {name: 'Xem thêm'}).click();
    await expect(page).toHaveURL('/cam-nang/kien-thuc-cay-canh/');
    await expect(page.locator('.news-layout .story')).toHaveCount(4);
});

test('Back to the guide restores the ticker, story, headline and topic bar', async ({ page }) => {
    await page.goto('/cam-nang/');
    await fits(page);
    const headline = page.locator('.lead-story .swiper-slide').nth(1);
    await page.locator('.lead-story [data-next]').click();
    await expect(headline).toHaveClass(/swiper-slide-active/);
    const ticker = await page.locator('.ticker').getAttribute('href');
    const topics = page.locator('.news-links');
    await topics.evaluate(nav => nav.scrollLeft = nav.scrollWidth);
    for (const story of [page.locator('.ticker span'), page.locator('.topic .story h3 a').last()]) {
        await story.evaluate(link => link.scrollIntoView({block: 'center'}));
        const position = () => story.evaluate(el => [
            scrollY, el.getBoundingClientRect().top, document.querySelector('.news-links').scrollLeft,
        ]);
        const before = await position();
        expect(before[0]).toBeGreaterThan(0);
        const title = await story.innerText();
        await story.click();
        await expect(page.locator('.article h1')).toHaveText(title);
        expect(await page.evaluate(() => scrollY)).toBe(0);
        await page.evaluate(() => scrollTo(0, 200));
        await backWithoutJump(page);
        await expect(headline).toHaveClass(/swiper-slide-active/);
        await expect(page.locator('.ticker')).toHaveAttribute('href', ticker);
        await expect(story).toHaveText(title);
        await expect.poll(position).toEqual(before);
        await expect(story).toBeInViewport();
    }
});

test('Back restores the headline opened while the slider is moving', async ({ page, isMobile }) => {
    await page.goto('/cam-nang/');
    await fits(page);
    const slider = page.locator('.lead-story');
    const active = slider.locator('.swiper-slide-active .headline');
    await slider.evaluate(el => el.scrollIntoView({block: 'start'}));
    await slider.locator('[data-next]').click();
    await expect(slider.locator('.swiper-slide').nth(1)).toHaveClass(/swiper-slide-active/);
    const href = await active.getAttribute('href');
    const position = () => slider.evaluate(el => [scrollY, el.getBoundingClientRect().top]);
    const before = await position();
    for (const moving of [false, true]) {
        if (moving) {
            // Open the still visible headline in the same frame as the next button.
            await slider.evaluate(el => {
                const link = el.querySelector('.swiper-slide-active .headline');
                el.querySelector('[data-next]').click();
                link.click();
            });
        } else if (isMobile) await active.tap();
        else await active.click();
        await expect(page).toHaveURL(href);
        await expect(page.locator('.article h1')).toBeVisible();
        expect(await page.evaluate(() => scrollY)).toBe(0);
        await page.evaluate(() => scrollTo(0, 480));
        await backWithoutJump(page);
        await expect(active).toHaveAttribute('href', href);
        await expect.poll(position).toEqual(before);
        await expect(active).toBeInViewport({ratio: 0.99});
    }
});

test('guide navigation and suggested plants fit the page', async ({ page, isMobile }) => {
    await page.goto('/cam-nang/');
    await fits(page);
    await expect(page.locator('.news-title')).toBeVisible();
    const topics = page.locator('.news-links');
    await topics.getByText('Kiến thức cây cảnh').click();
    await expect(page.locator('#breadcrumbs [aria-current]')).toHaveText('Kiến thức cây cảnh');
    await expect(page.locator('.news-title')).toHaveCount(0);
    await expect(page.locator('.news-aside')).not.toContainText('Chuyên mục');
    const plants = page.locator('.suggested-plants .pick');
    await expect(plants).toHaveCount(3);
    await expect(plants.first().locator('.price')).toBeVisible();
    await fits(page);
    const content = await page.locator('.news-layout > div').boundingBox();
    const aside = await page.locator('.news-aside').boundingBox();
    if (isMobile) expect(aside.y).toBeGreaterThanOrEqual(content.y + content.height);
    else expect(aside.x).toBeGreaterThanOrEqual(content.x + content.width);
    const href = await plants.first().getAttribute('href');
    await plants.first().click();
    await expect(page).toHaveURL(href);
    await expect(page.locator('.detail-copy h1')).toBeVisible();
    await backWithoutJump(page);
    await page.locator('.story h3 a').first().click();
    await expect(page.locator('.article h1')).toBeVisible();
    await expect(page.locator('.news-title')).toHaveCount(0);
    await expect(topics.locator('[aria-current]')).toHaveText('Kiến thức cây cảnh');
    await fits(page);
});

test('Back restores the recent articles in order at the same scroll position', async ({ page }) => {
    await page.goto('/cam-nang/');
    await fits(page);
    const recent = page.locator('.recent-articles .pick');
    const articles = await recent.allTextContents();
    for (const link of [recent.first().locator('img'), recent.last().locator('div')]) {
        await link.evaluate(el => el.scrollIntoView({block: 'center'}));
        const position = () => link.evaluate(el => [scrollY, el.getBoundingClientRect().top]);
        const before = await position();
        expect(before[0]).toBeGreaterThan(0);
        await link.click();
        await expect(page.locator('.article h1')).toBeVisible();
        await page.evaluate(() => scrollTo(0, 200));
        await backWithoutJump(page);
        await expect(page).toHaveURL('/cam-nang/');
        await expect(recent).toHaveText(articles);
        await expect.poll(position).toEqual(before);
    }
});

test('Back from a category article keeps the story and topic bar in place', async ({ page }) => {
    await page.goto('/cam-nang/');
    await fits(page);
    const topics = page.locator('.news-links');
    for (const name of ['Khuyến mãi & sự kiện', 'Chăm sóc cây']) {
        await topics.getByText(name, {exact: true}).click();
        await expect(page.locator('.news-layout h1')).toHaveText(name);
        await expect(topics.locator('[aria-current]')).toBeInViewport({ratio: 0.99});
        await topics.evaluate(nav => nav.scrollLeft = nav.scrollWidth);
        const left = await topics.evaluate(nav => nav.scrollLeft);
        await checkRelatedStoryBack(page, page.locator('.news-layout .story').last());
        await expect(topics.locator('[aria-current]')).toHaveText(name);
        expect(await topics.evaluate(nav => nav.scrollLeft)).toBe(left);
    }
});

test('category, article pagination and contact validation', async ({ page }) => {
    await page.goto('/cam-nang/');
    await page.locator('.news-links').getByText('Chăm sóc cây').click();
    await expect(page.locator('.news-layout h1')).toContainText('Chăm sóc cây');
    await expect(page).toHaveURL('/cam-nang/cham-soc-cay/');
    await page.locator('.news-links').getByText('Tất cả bài viết').click();
    await changePage(page, '2', 2, '.news-layout');
    await expect(page).toHaveURL(/page=2/);
    await expect(page.locator('body')).not.toHaveClass(/htmx-settling/);
    const story = page.locator('.story-list .story').last();
    await checkRelatedStoryBack(page, story);
    await expect(page.locator('.news-links [aria-current]')).toHaveText('Tất cả bài viết');
    await expect(page.locator('.pagination [aria-current]')).toHaveText('2');
    await expect(story.locator('.story-photo')).toBeInViewport();
    await page.locator('.site-footer').getByText('Liên hệ').click();
    await page.locator('input[name=name]').fill('Nguyễn An');
    await page.locator('#loi-nhan input[name=email]').fill('an@example.invalid');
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

test('search by keyboard and remove filters without losing the sort order', async ({ page }) => {
    await page.goto('/');
    const search = page.getByLabel('Tìm sản phẩm');
    await search.fill('Vạn');
    const first = page.locator('#product-suggestions a').first();
    await expect(first).toBeVisible();
    await search.press('ArrowDown');
    await expect(first).toBeFocused();
    await first.press('Escape');
    await expect(search).toBeFocused();
    await expect(first).toBeHidden();
    await page.getByLabel('Xóa từ khóa').click();
    await expect(search).toHaveValue('');
    await page.goto('/cua-hang/?keyword=Cây&minPrice=70000&order=-price&page=2');
    await expect(page.locator('#sort-product')).toHaveValue('-price');
    await page.getByRole('link', {name: 'Bỏ lọc “Cây”'}).click();
    await expect(page).toHaveURL('/cua-hang/?order=-price&minPrice=70000');
    await expect(search).toHaveValue('');
    await expect(page.locator('head meta[name=robots]')).toHaveAttribute('content', 'noindex, follow');
    await page.getByRole('link', {name: 'Bỏ lọc Từ 70.000đ'}).click();
    await expect(page).toHaveURL('/cua-hang/?order=-price');
    await expect(page.locator('.active-filters')).toHaveCount(0);
    await expectPageMetadata(page, 'BreadcrumbList');
    await fits(page);
});

test('spotlight search palette supports chips, footer controls, ESC and news live suggestions', async ({ page }) => {
    await page.goto('/');
    const box = page.locator('.search-box');
    const search = page.getByLabel('Tìm sản phẩm');

    // Mở bằng Ctrl+K và kiểm tra bố cục giống ảnh mẫu + giữ cố định chiều cao slot (không giật header)
    const slot = page.locator('.search-slot');
    const slotHeightBefore = (await slot.boundingBox()).height;
    await page.keyboard.press('Control+k');
    await expect(box).toHaveClass(/is-open/);
    expect((await slot.boundingBox()).height).toBe(slotHeightBefore);
    await expect(box.getByText('Gợi ý từ khóa tìm kiếm')).toBeVisible();
    await expect(box.locator('.search-chip')).toHaveCount(6);
    await expect(box.locator('.search-esc')).toBeVisible();
    await expect(box.locator('.search-footer')).toContainText('Di chuyển');
    await expect(box.locator('.search-footer')).toContainText('Chọn');
    await expect(box.locator('.search-footer')).toContainText('ESC');
    await expect(box.locator('.search-footer')).toContainText('Nopiko');
    await fits(page);

    // Điều hướng giữa các chip bằng mũi tên và chọn bằng Enter (chỉ gửi 1 request HTMX)
    const chipRequests = [];
    page.on('request', req => {
        if (req.url().includes('/cua-hang/?keyword=') && req.headers()['hx-target'] === 'product-suggestions') {
            chipRequests.push(req.url());
        }
    });
    await search.press('ArrowDown');
    await expect(box.locator('.search-chip').first()).toBeFocused();
    await page.keyboard.press('ArrowRight');
    await expect(box.locator('.search-chip').nth(1)).toBeFocused();
    await box.getByRole('button', { name: 'Vạn Lộc' }).press('Enter');
    await expect(search).toHaveValue('Vạn Lộc');
    const suggestion = box.locator('#product-suggestions a').first();
    await expect(suggestion).toContainText('Cây Vạn Lộc');
    expect(chipRequests).toHaveLength(1);

    // Dùng nút Di chuyển xuống & Chọn ở thanh chân hộp
    await box.getByRole('button', { name: 'Di chuyển xuống' }).click();
    await expect(suggestion).toHaveClass(/is-active/);
    await box.getByRole('button', { name: 'Chọn mục đang chọn' }).click();
    await expect(page).toHaveURL('/san-pham/cay-van-loc/');
    await expect(box).not.toHaveClass(/is-open/);

    // Đóng bằng nút ESC góc trên phải
    await search.click();
    await expect(box).toHaveClass(/is-open/);
    await box.locator('.search-esc').click();
    await expect(box).not.toHaveClass(/is-open/);

    // Đóng bằng click vào nền mờ .search-backdrop (không xuyên click xuống trang)
    await search.click();
    await expect(box).toHaveClass(/is-open/);
    await page.mouse.click(10, 500);
    await expect(box).not.toHaveClass(/is-open/);
    await expect(page).toHaveURL('/san-pham/cay-van-loc/');

    // Cẩm nang: gợi ý trực tiếp bài viết + Escape
    await page.goto('/cam-nang/');
    const newsSearch = page.getByLabel('Tìm bài viết');
    await newsSearch.fill('Lưỡi Hổ');
    const articleResult = page.locator('#article-suggestions a').first();
    await expect(articleResult).toContainText('Lưỡi Hổ');
    await newsSearch.press('ArrowDown');
    await expect(articleResult).toBeFocused();
    await articleResult.press('Escape');
    await expect(newsSearch).toBeFocused();
    await expect(articleResult).toBeHidden();
    await fits(page);
});

test('photo zoom, shared purchase quantity and checkout summary', async ({ page, isMobile }) => {
    await page.goto('/san-pham/cay-van-loc/');
    const photo = page.locator('#product-photo img');
    await expect(photo).toHaveCount(0);
    await page.locator('.zoom-photo').click();
    await expect(photo).toBeVisible();
    await expect(photo).toHaveJSProperty('src', await page.locator('.product-detail img').evaluate(img => img.src));
    await photo.evaluate(img => img.decode());
    await page.keyboard.press('Escape');
    await expect(photo).toBeHidden();
    await page.locator('.buy-form').getByLabel('Tăng').click();
    await page.locator('#reviews').evaluate(el => el.scrollIntoView());
    const quick = page.locator('#quick-add');
    await expect(quick).toBeVisible({visible: isMobile});
    if (isMobile) {
        await expect(page.locator('.quick-buy')).toContainText('× 2');
        await quick.click();
    } else {
        await page.locator('.buy-form button[type=submit]').click();
    }
    const drawer = page.locator('#cart-drawer');
    await expect(drawer.locator('.total')).toContainText('380.000đ');
    await expect(drawer.locator('.shipping-note')).toContainText('Đơn hàng được miễn phí giao hàng');
    await expect(quick).toBeHidden();
    await drawer.getByText('Tiến hành thanh toán').click();
    await expect(page.locator('.checkout-item')).toBeVisible({visible: !isMobile});
    if (isMobile) await page.locator('.summary summary').click();
    await expect(page.locator('.checkout-item')).toContainText('Số lượng 2');
    await expect(page.locator('.total')).toContainText('380.000đ');
    await fits(page);
});

test('an interrupted featured category can be retried from the notice', async ({ page }) => {
    await page.goto('/');
    const tab = page.locator('.featured-tabs a').nth(1);
    const path = await tab.getAttribute('href');
    await page.route(path, route => route.abort(), {times: 1});
    await tab.click();
    await page.locator('#notice').getByRole('button', {name: 'Thử lại'}).click({timeout: 5000});
    await expect(tab).toHaveAttribute('aria-current', 'true');
    await expect(page.locator('#featured-products')).not.toHaveAttribute('aria-busy', 'true');
    await expect(page).toHaveURL('/');
});

test('article contents jump to the heading and preserve the article URL in SEO', async ({ page }) => {
    const url = '/cam-nang/cham-soc-cay/tuoi-cay-luoi-ho-the-nao-de-tranh-ung-re/';
    await page.goto(url);
    await expect(page.locator('.article .byline')).toContainText('phút đọc');
    await page.locator('.article-index summary').click();
    const headings = page.locator('.article .prose h2');
    const links = page.locator('.article-index a');
    await expect(links).toHaveText(await headings.allTextContents());
    await links.last().click();
    await expect(headings.last()).toBeInViewport();
    await expect(page.locator('head link[rel=canonical]')).toHaveAttribute('href', new URL(url, page.url()).href);
});

test('shop layouts fit phone, tablet and desktop widths', async ({ page, isMobile }) => {
    for (const path of [
        '/', '/cua-hang/', '/san-pham/cay-van-loc/', '/cam-nang/', '/cam-nang/kien-thuc-cay-canh/',
        '/cam-nang/cham-soc-cay/tuoi-cay-luoi-ho-the-nao-de-tranh-ung-re/',
    ]) {
        await page.goto(path);
        for (const width of isMobile ? [320, 360, 375, 390, 430] : [768, 990, 1024, 1141, 1366, 1440, 1920]) {
            await page.setViewportSize({width, height: 812});
            await fits(page);
            const newsletter = page.locator('.footer-newsletter');
            expect(await newsletter.evaluate(el => el.scrollWidth <= el.clientWidth)).toBeTruthy();
            if (isMobile) {
                const targets = page.locator('.actions .round, .plant .add, .favorite-button, .buy-form .stepper button, .news-links a');
                expect(await targets.evaluateAll(elements => elements.every(el => el.offsetWidth >= 44 && el.offsetHeight >= 44))).toBeTruthy();
            }
        }
    }
});

test.describe('Django fallback', () => {
    test.use({ javaScriptEnabled: false });
    test('email verification and customer login work without JavaScript', async ({page}) => {
        await registerCustomer(page);
        await fits(page);
    });
    test('admin login and logout work without JavaScript', async ({page}) => {
        await page.goto('/admin/login/');
        await expect(page.locator('.password-toggle, .theme-toggle').filter({visible: true})).toHaveCount(0);
        await page.getByLabel('Tên đăng nhập').fill('staff_e2e');
        await page.getByLabel('Mật khẩu', {exact: true}).fill('staff-test-only');
        await page.getByRole('button', {name: 'Đăng nhập', exact: true}).click();
        await expect(page).toHaveURL('/admin/');
        await page.locator('.admin-user-trigger').click();
        await page.getByRole('link', {name: 'Xem cửa hàng', exact: true}).click();
        await expect(page).toHaveURL('/');
        await page.getByLabel('Tài khoản staff_e2e').click();
        await page.getByRole('link', {name: 'Trang quản trị'}).click();
        await expect(page).toHaveURL('/admin/');
        await page.locator('.admin-user-trigger').click();
        await page.getByRole('button', {name: 'Đăng xuất'}).click();
        await expect(page.getByRole('heading', {name: 'Đã đăng xuất'})).toBeVisible();
    });
    test('pagination links preserve sorting without JavaScript', async ({ page }) => {
        await page.goto('/cua-hang/?order=price');
        const pager = page.locator('.pagination');
        await pager.getByLabel('Trang sau').click();
        await expect(page).toHaveURL('/cua-hang/?order=price&page=2');
        await expect(pager.locator('[aria-current]')).toHaveText('2');
        await pager.getByLabel('Trang trước').click();
        await expect(page).toHaveURL('/cua-hang/?order=price');
    });

    test('catalog applies the category and other filters together without JavaScript', async ({ page }) => {
        await page.goto('/cua-hang/?order=-price');
        await page.getByLabel('Giá đến').fill('200.000');
        await page.getByLabel('Đất Nền').check();
        await page.getByLabel('Đang giảm giá').check();
        await page.getByRole('radio', {name: /Cây văn phòng/}).check();
        await expect(page).toHaveURL('/cua-hang/?order=-price');
        await page.getByRole('button', {name: 'Áp dụng bộ lọc'}).click();
        await expect(page).toHaveURL('/cua-hang/cay-van-phong/?order=-price&maxPrice=200000&planting=1&onSale=1');
        await expect(page.locator('.catalog-tools')).toContainText('3 sản phẩm');
        await fits(page);
    });
    test('featured categories link to the full catalog without JavaScript', async ({ page }) => {
        await page.goto('/');
        const link = page.locator('.featured-tabs a').nth(1);
        const url = await link.getAttribute('href');
        await link.click();
        await expect(page).toHaveURL(url);
        await expect(page.locator('#catalog .product-grid')).toBeVisible();
    });
    test('checkout works with COD and a delivery fee without JavaScript', async ({ page }) => {
        await page.goto('/san-pham/cay-van-loc/');
        await page.locator('.buy-form button[type=submit]').click();
        await page.locator('.checkout-link').click();
        await expect(page.locator('.checkout-item')).toBeVisible();
        await expect(page.locator('.total')).toContainText('215.000đ');
        await expect(page.locator('head meta[name=robots]')).toHaveAttribute('content', /noindex/);
        await page.getByLabel('Họ và tên').fill('Nguyễn An');
        await page.getByLabel('Email', {exact: true}).fill('an@example.invalid');
        await page.getByLabel('Số điện thoại').fill('0912345678');
        await page.getByLabel('Địa chỉ giao hàng').fill('Quận 1');
        await page.getByRole('button', {name:'Đặt hàng'}).click();
        await expect(page.locator('#order-code')).toBeVisible();
        await expect(page.locator('.payment-label')).toContainText('COD');
        await expect(page.locator('.total')).toContainText('215.000đ');
        await expect(page.locator('[data-copy-order]')).toBeHidden();
        await fits(page);
    });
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
        await expect(page.locator('.checkout-steps')).toBeHidden();
    });
});

test('a pasted link in a product description follows storefront navigation', async ({ page }) => {
    await page.route('**/san-pham/cay-van-loc/', async route => {
        const response = await route.fetch();
        const body = (await response.text()).replace('<div class="prose" x-ignore>',
            '$&<a href="/lien-he/" target="_blank">Tư vấn riêng</a>');
        await route.fulfill({response, body});
    });
    await page.goto('/san-pham/cay-van-loc/');
    const loads = watchNavigation(page);
    await page.getByRole('link', {name: 'Tư vấn riêng'}).click();
    await expect(page.locator('#loi-nhan')).toBeVisible();
    expect(loads).toEqual([]);
});

test('Zalo opens the current product or article in the same tab', async ({ page }) => {
    await page.route('https://sp.zalo.me/share?*', route => route.fulfill({ contentType: 'text/html', body: 'Zalo' }));

    async function checkZaloShare() {
        const bar = page.locator('.share-bar');
        await expect(bar).toBeVisible();
        const canonical = await page.locator('head link[rel=canonical]').getAttribute('href');
        await bar.getByRole('link', { name: 'Zalo' }).click();
        await expect(page).toHaveURL(/^https:\/\/sp\.zalo\.me\/share\?/);
        const url = new URL(page.url());
        expect(url.origin + url.pathname).toBe('https://sp.zalo.me/share');
        const payload = Buffer.from(url.searchParams.get('d'), 'base64').toString('utf8');
        expect(JSON.parse(payload)).toEqual({ url: canonical });
        expect(page.context().pages()).toHaveLength(1);
    }

    await page.goto('/san-pham/cay-van-loc/?utm_source=test');
    await checkZaloShare();
    await page.goto('/cam-nang/');
    await page.locator('.headline').first().click();
    await checkZaloShare();
});

test('buy now, share link, recently viewed, and newsletter signup', async ({ page }) => {
    await page.goto('/gio-hang/');
    await expect(page.locator('#cart-content')).toContainText('Giỏ hàng đang trống');
    await expect(page.locator('.checkout-steps')).toBeHidden();
    await fits(page);

    await page.goto('/san-pham/cay-van-loc/');
    await fits(page);
    await expect(page.locator('.share-bar')).toBeVisible();
    await page.locator('.share-bar [data-copy-link]').click();
    await expect(page.locator('#notice')).toContainText('Đã sao chép liên kết.');

    await page.goto('/san-pham/cay-nha-dam/');
    const recent = page.locator('.recent-viewed');
    await expect(recent).toBeVisible();
    await expect(recent).toContainText('Cây Vạn Lộc');
    await fits(page);

    const newsletter = page.locator('.newsletter-form');
    const email = `guest-${Date.now()}@example.invalid`;
    await newsletter.locator('input[name="email"]').fill(email);
    await newsletter.locator('button[type="submit"]').click();
    await expect(page.locator('#notice')).toContainText('Cảm ơn bạn đã đăng ký nhận tin!');
    await expect(newsletter.locator('input[name="email"]')).toHaveValue('');

    const loads = watchNavigation(page);
    await page.getByRole('button', { name: 'Mua ngay' }).click();
    await expect(page).toHaveURL('/thanh-toan/');
    await expect(page.locator('.checkout-item')).toContainText('Cây Nha Đam');
    await expect(page.locator('.place-order a[href="/chinh-sach/"]')).toBeVisible();
    await page.locator('[data-cart]').click();
    await expect(page).toHaveURL('/gio-hang/');
    expect(loads).toEqual([]);
    await fits(page);
});

test('policy page and article newsletter signup', async ({ page }) => {
    await page.goto('/chinh-sach/');
    await expect(page.locator('h1')).toContainText('Chính sách giao hàng & đổi trả');
    await fits(page);

    await page.goto('/cam-nang/');
    await page.locator('.headline').first().click();
    await expect(page.locator('.guide-subscribe')).toBeVisible();
    await expect(page.locator('.share-bar')).toBeVisible();
    const form = page.locator('.guide-subscribe .newsletter-form');
    await form.locator('input[name="email"]').fill(`reader-${Date.now()}@example.invalid`);
    await form.locator('button[type="submit"]').click();
    await expect(page.locator('#notice')).toContainText('Cảm ơn bạn đã đăng ký nhận tin!');
    await expect(form.locator('input[name="email"]')).toHaveValue('');
    await fits(page);
});

test('customer saves delivery address and continues a plant consultation', async ({page}) => {
    test.setTimeout(60000);
    await registerCustomer(page);
    await page.goto('/lien-he/?cay=cay-van-loc');
    await page.locator('#loi-nhan [name=name]').fill('An');
    await page.locator('#loi-nhan [name=phone]').fill('0912345678');
    await page.locator('#loi-nhan [name=message]').fill('Xin tư vấn cách tưới');
    await page.locator('#loi-nhan button[type=submit]').click();
    await expect(page.locator('main')).toContainText('đã nhận được lời nhắn');
    await page.goto('/lich-su-tu-van/');
    const loads = watchNavigation(page);
    await page.getByRole('link',{name:'Hỏi thêm'}).click();
    await expect(page.locator('.consultation')).toContainText('Vạn Lộc');
    await expect(page).toHaveURL(/#loi-nhan$/);
    await expect(page.locator('#loi-nhan')).toBeInViewport();
    expect(loads).toEqual([]);
    await page.goto('/san-pham/cay-van-loc/');
    await page.locator('#buy-product button[type=submit]').click();
    await expect(page.locator('#cart-drawer .total')).toBeVisible();
    await page.goto('/thanh-toan/');
    await page.getByLabel('Họ và tên').fill('Bình An');
    await page.getByLabel('Số điện thoại').fill('0912345678');
    await page.getByLabel('Địa chỉ giao hàng').fill('Huế');
    await expect(page.locator('[name=save_address]')).not.toBeChecked();
    await page.locator('[name=save_address]').check();
    await page.getByRole('button',{name:'Đặt hàng'}).click();
    const code = await page.locator('#order-code').innerText();
    await page.goto('/ho-so-ca-nhan/');
    await expect(page.locator('[name=address]')).toHaveValue('Huế');
    await page.goto('/lich-su-mua-hang/');
    await fits(page);
    await page.locator('.order-cancel summary').first().click();
    const cancellations = watchNavigation(page);
    await page.getByRole('button',{name:'Xác nhận hủy đơn'}).click();
    await expect(page.locator('.order-filters [name=code]')).toHaveValue(code);
    await expect(page.locator('.order-status')).toHaveText('Đã hủy');
    expect(cancellations).toEqual([]);
    await page.locator('.order-filters select').selectOption('returning');
    await page.getByRole('button',{name:'Lọc đơn'}).click();
    await expect(page.locator('main')).toContainText('Không có đơn phù hợp');
    await fits(page);
});
