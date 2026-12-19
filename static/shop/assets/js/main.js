/*  ---------------------------------------------------
    Template Name: Ogani
    Description:  Ogani eCommerce  HTML Template
    Author: Colorlib
    Author URI: https://colorlib.com
    Version: 1.0
    Created: Colorlib
---------------------------------------------------------  */

'use strict';

function initializeShop() {
    initializeCatalog();
    $('.mobile-menu').slicknav({prependTo: '#mobile-menu-wrap', allowParentLinks: true});
    $('.humberger__open').on('click', function () {
        $('.humberger__menu__wrapper').addClass('show__humberger__menu__wrapper');
        $('.humberger__menu__overlay').addClass('active');
        $('body').addClass('over_hid');
    });
    $('.humberger__menu__overlay').on('click', function () {
        $('.humberger__menu__wrapper').removeClass('show__humberger__menu__wrapper');
        $(this).removeClass('active');
        $('body').removeClass('over_hid');
    });
    $('.hero__categories__all').on('click', () => $('.hero__categories ul').slideToggle(400));

    const gallery = document.querySelector('.featured__filter');
    if (gallery) {
        const first = document.querySelector('.featured__controls li');
        const mixer = mixitup(gallery, {load: {filter: first ? first.dataset.filter : 'all'}});
        gallery.addEventListener('htmx:beforeCleanupElement', event => {
            if (event.target === gallery) mixer.destroy();
        });
        $('.featured__controls li').on('click', function () {
            $(this).addClass('active').siblings().removeClass('active');
        });
    }

    $('.pro-qty').on('click', 'span.qtybtn', function () {
        const input = this.parentElement.querySelector('input');
        if (this.classList.contains('inc')) input.stepUp();
        else input.stepDown();
    });
}

function initializeCatalog() {
    highlightShopNavigation();
    $('.latest-product__slider').owlCarousel({
        loop: true, items: 1, dots: false, nav: true, smartSpeed: 1200, autoplay: true,
        navText: ["<span class='fa fa-angle-left'></span>", "<span class='fa fa-angle-right'></span>"]
    });
    $('#sort-product').niceSelect().on('change', function () {
        this.form.requestSubmit();
    });
}
