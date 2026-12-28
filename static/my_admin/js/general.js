'use strict';
{
    function initSlug(event) {
        const slug = event.target.querySelector('input[name="slug"]');
        const name = event.target.querySelector('input[name="name"]');
        if (!slug || !name) return;
        function preview() {
            const text = name.value.normalize('NFC').toLowerCase().replace(/đ/g, 'd');
            const value = slugify(text.replace(/[^\p{L}\p{N}]+/gu, '-'));
            slug.placeholder = value.slice(0, 100).replace(/-+$/, '');
        }
        name.addEventListener('input', preview);
        preview();
    }
    document.addEventListener('DOMContentLoaded', initSlug);
    document.addEventListener('htmx:afterSwap', initSlug);
}
