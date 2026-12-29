'use strict';

function initPasswordToggle(toggle) {
    const password = document.getElementById(toggle.getAttribute('aria-controls'));
    const warning = toggle.closest('.auth-field').querySelector('.caps-warning');

    function showPassword(visible) {
        password.type = visible ? 'text' : 'password';
        toggle.title = (visible ? 'Ẩn ' : 'Hiện ') + toggle.dataset.label;
        toggle.setAttribute('aria-label', toggle.title);
    }

    showPassword(false);
    toggle.hidden = false;
    toggle.addEventListener('click', () => showPassword(password.type === 'password'));
    password.form.addEventListener('submit', () => showPassword(false));

    function checkCapsLock(event) {
        warning.hidden = !event.getModifierState('CapsLock');
    }
    password.addEventListener('keydown', checkCapsLock);
    password.addEventListener('keyup', checkCapsLock);
    password.addEventListener('blur', () => { warning.hidden = true; });
}

function initLogin() {
    document.querySelectorAll('.auth-shell .password-toggle[hidden]').forEach(initPasswordToggle);
}
initLogin();
document.addEventListener('auth:mount', initLogin);
window.addEventListener('pageshow', () => {
    for (const toggle of document.querySelectorAll('.auth-shell .password-toggle')) {
        if (document.getElementById(toggle.getAttribute('aria-controls')).type === 'text') toggle.click();
    }
});
