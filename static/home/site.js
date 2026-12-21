function siteState() {
    const alternate = lang => document.querySelector('link[hreflang="' + (lang === 'en' ? 'en' : 'zh-CN') + '"]');
    const localized = !!alternate('en');
    let lang = document.documentElement.lang === 'en' ? 'en' : 'zh';
    if (!localized) {
        try { if (localStorage.getItem('yiyu_lang') === 'en') lang = 'en'; } catch { /* Private browsing. */ }
    }

    function updateLinks(language) {
        for (const link of document.querySelectorAll('a[data-localized]')) {
            const path = link.getAttribute('href').replace(/^\/en\//, '/');
            link.setAttribute('href', language === 'en' ? '/en' + path : path);
        }
    }
    if (!localized) updateLinks(lang);
    return {
        lang,
        t: JSON.parse(document.getElementById('translations').textContent),
        menu: false,
        toggleLang() {
            const next = this.lang === 'zh' ? 'en' : 'zh';
            try { localStorage.setItem('yiyu_lang', next); } catch { /* Session only. */ }
            if (localized) {
                const target = alternate(next);
                const url = new URL(target.href).pathname + location.search + location.hash;
                // Articles have one server-rendered body per URL. Keep interactive demos in place.
                if (document.body.hasAttribute('data-localized-content')) {
                    location.assign(url);
                    return;
                }
                history.replaceState(history.state, '', url);
                document.querySelector('link[rel="canonical"]').href = target.href;
            }
            this.lang = next;
            updateLinks(next);
        }
    };
}

document.addEventListener('alpine:init', () => {
    Alpine.directive('inview', (element, _, { cleanup }) => {
        const observer = new IntersectionObserver(([entry]) => {
            element.toggleAttribute('data-visible', entry.isIntersecting);
        });
        observer.observe(element);
        cleanup(() => observer.disconnect());
    });
});
