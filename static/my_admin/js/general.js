$(document).ready(function() {
    const slug = $('#id_slug');
    if (!slug.length) return;
    $('#id_name').on('input', function() {
        const name = this.value.normalize('NFC').toLowerCase().replace(/đ/g, 'd');
        const preview = slugify(name.replace(/[^\p{L}\p{N}]+/gu, '-'));
        slug.attr('placeholder', preview.slice(0, 100).replace(/-+$/, ''));
    }).trigger('input');
});
