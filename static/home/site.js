function savedLanguage() {
    try {
        const saved = localStorage.getItem('yiyu_lang');
        if (saved === 'zh' || saved === 'en') return saved;
    } catch { /* Storage may be disabled. */ }
}

function browserLanguage() {
    try {
        const languages = Array.isArray(navigator.languages) ? navigator.languages : [];
        const first = languages.find(value => typeof value === 'string' && value.trim()) || navigator.language;
        if (typeof first === 'string' && first.trim()) {
            return /^zh(?:[-_]|$)/i.test(first.trim()) ? 'zh' : 'en';
        }
    } catch { /* Keep the Chinese default. */ }
    return 'zh';
}

// Run in the head before rendering. Only pages with a published translation can redirect.
function selectInitialLanguage() {
    const english = document.querySelector('link[hreflang="en"]');
    if (!english) return savedLanguage();
    const preferred = savedLanguage() || browserLanguage();
    // Explicit language URLs stay in place and can offer the other language.
    if (document.documentElement.lang === 'en') return preferred;

    // A manual switch to Chinese must survive an article reload when storage is blocked.
    const search = location.search.replace(/[?&]yiyu_lang=zh$/, '');
    if (search !== location.search) {
        history.replaceState(history.state, '', location.pathname + search + location.hash);
        return 'zh';
    }

    if (preferred === 'en') {
        document.documentElement.dataset.languageRedirect = '';
        location.replace(new URL(english.href).pathname + location.search + location.hash);
    }
    return preferred;
}

const preferredLanguage = selectInitialLanguage();

function siteState() {
    const alternate = lang => document.querySelector('link[hreflang="' + (lang === 'en' ? 'en' : 'zh-CN') + '"]');
    const localized = !!alternate('en');
    let lang = document.documentElement.lang === 'en' ? 'en' : 'zh';
    if (!localized) lang = preferredLanguage || lang;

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
        showLanguageSuggestion: localized && lang !== preferredLanguage
            && !document.documentElement.hasAttribute('data-language-redirect'),
        rememberLanguage(language) {
            this.showLanguageSuggestion = false;
            try {
                localStorage.setItem('yiyu_lang', language);
                return true;
            } catch { return false; }
        },
        toggleLang() {
            const next = this.lang === 'zh' ? 'en' : 'zh';
            const saved = this.rememberLanguage(next);
            if (localized) {
                const target = alternate(next);
                const path = new URL(target.href).pathname;
                // Articles have one server-rendered body per URL. Keep interactive demos in place.
                if (document.body.hasAttribute('data-localized-content')) {
                    let search = location.search;
                    if (!saved && next === 'zh') search += (search ? '&' : '?') + 'yiyu_lang=zh';
                    location.assign(path + search + location.hash);
                    return;
                }
                history.replaceState(history.state, '', path + location.search + location.hash);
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
