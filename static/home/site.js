function siteState() {
    let savedLang;
    try { savedLang = localStorage.getItem('yiyu_lang'); } catch { /* Private browsing. */ }
    return {
        lang: savedLang === 'en' ? 'en' : 'zh',
        t: JSON.parse(document.getElementById('translations').textContent),
        menu: false,
        toggleLang() {
            this.lang = this.lang === 'zh' ? 'en' : 'zh';
            try { localStorage.setItem('yiyu_lang', this.lang); } catch { /* Session only. */ }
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
