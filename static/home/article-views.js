async function syncArticleViews() {
    const counters = Array.from(document.querySelectorAll('.article-view-count'));
    const ids = counters.map((counter) => counter.dataset.articleId).filter(Boolean);
    if (!ids.length) return;

    try {
        const response = await fetch(`/api/article-views?ids=${encodeURIComponent(ids.join(','))}`, {
            cache: 'no-store'
        });
        if (!response.ok) return;
        const payload = await response.json();
        const views = payload.views || {};

        counters.forEach((counter) => {
            const articleId = counter.dataset.articleId;
            const baseViews = Number.parseInt(counter.dataset.baseViews || counter.textContent, 10) || 0;
            const remoteViews = Number.parseInt(views[articleId], 10);
            if (Number.isInteger(remoteViews) && remoteViews > baseViews) {
                counter.textContent = remoteViews.toLocaleString();
            }
        });
    } catch (error) {
        console.debug('Article view sync skipped:', error);
    }
}

async function incrementArticleView() {
    const counter = document.getElementById('article-view-count');
    if (!counter) return;

    const articleId = counter.dataset.articleId;
    const baseViews = Number.parseInt(counter.dataset.baseViews || counter.textContent, 10) || 0;
    if (!articleId) return;

    try {
        const response = await fetch(`/api/article-view/${encodeURIComponent(articleId)}`, {
            method: 'POST',
            headers: { 'content-type': 'application/json' },
            body: JSON.stringify({ baseViews }),
            cache: 'no-store'
        });
        if (!response.ok) return;
        const payload = await response.json();
        const views = Number.parseInt(payload.views, 10);
        if (Number.isInteger(views) && views > baseViews) {
            counter.textContent = views.toLocaleString();
        }
    } catch (error) {
        console.debug('Article view increment skipped:', error);
    }
}

async function copyArticleLink() {
    try {
        if (navigator.clipboard) {
            await navigator.clipboard.writeText(location.href);
            return 'copied';
        }
        // LAN previews over HTTP may not expose the async clipboard API.
        const field = document.createElement('textarea');
        field.value = location.href;
        field.readOnly = true;
        field.style.cssText = 'position:fixed;top:0;left:-100vw';
        document.body.append(field);
        const button = document.activeElement;
        try {
            field.select();
            return document.execCommand('copy') ? 'copied' : 'copyFailed';
        } finally {
            field.remove();
            button.focus({preventScroll: true});
        }
    } catch {
        return 'copyFailed';
    }
}

// Only count the final language page, even if navigation is still pending.
if (!document.documentElement.hasAttribute('data-language-redirect')) {
    if (document.getElementById('article-view-count')) incrementArticleView();
    else syncArticleViews();
}
