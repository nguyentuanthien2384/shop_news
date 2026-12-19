function initializeNews() {
    $('#navigation').slicknav({
        prependTo: '.mobile_menu', closedSymbol: '+', openedSymbol: '-'
    });
    $('.sticky-logo').addClass('info-open');
    $('.slider-active')
        .on('init', function () {
            doAnimations($(this).find('.single-slider:first-child [data-animation]'));
        })
        .on('beforeChange', function (event, slider, current, next) {
            doAnimations($(this).find('.single-slider[data-slick-index="' + next + '"] [data-animation]'));
        })
        .slick({autoplay: true, autoplaySpeed: 3500, fade: true, arrows: false});

    $('.search-switch').on('click', function () {
        $('.search-model-box').fadeIn(400);
        $('#search-input').trigger('focus');
    });
    $('.search-close-btn').on('click', function () {
        $('.search-model-box').fadeOut(400, () => $('#search-input').val(''));
    });
    $('#scrollUp').on('click', function (event) {
        event.preventDefault();
        window.scrollTo({top: 0, behavior: 'smooth'});
    });
    updateNewsHeader();
}

function updateNewsHeader() {
    if (!document.getElementById('news-page')) return;
    const sticky = window.scrollY >= 245;
    $('.header-sticky').toggleClass('sticky-bar sticky', sticky);
    $('.header-flex').toggleClass('sticky-flex', sticky);
    $('#scrollUp').toggle(window.scrollY >= 300);
}

window.addEventListener('scroll', updateNewsHeader, {passive: true});

function doAnimations(elements) {
  var animationEndEvents = 'webkitAnimationEnd mozAnimationEnd MSAnimationEnd oanimationend animationend';
  elements.each(function () {
    var $this = $(this);
    var $animationDelay = $this.data('delay');
    var $animationType = 'animated ' + $this.data('animation');
    $this.css({
      'animation-delay': $animationDelay,
      '-webkit-animation-delay': $animationDelay
    });
    $this.addClass($animationType).one(animationEndEvents, function () {
      $this.removeClass($animationType);
    });
  });
}
