'use strict';
{
    const menuSelector = '.admin-user-menu';

    document.addEventListener('click', event => {
        const openMenus = document.querySelectorAll(`${menuSelector}[open]`);
        openMenus.forEach(menu => {
            if (!menu.contains(event.target) || event.target.closest('.admin-user-dropdown a')) {
                menu.open = false;
            }
        });
    });

    document.addEventListener('keydown', event => {
        if (event.key !== 'Escape') return;
        const openMenu = document.querySelector(`${menuSelector}[open]`);
        if (!openMenu) return;
        openMenu.open = false;
        openMenu.querySelector('summary')?.focus();
    });
}

