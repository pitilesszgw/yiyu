document.addEventListener('alpine:init', () => {
    const topics = JSON.parse(document.getElementById('topics').textContent);
    const chapterFromURL = () => Math.max(0, topics.findIndex(([slug]) => '#' + slug === location.hash));
    const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
    let started = false;
    Alpine.data('productTour', () => ({
        ...siteState(),
        topics,
        active: chapterFromURL(),
        muted: true,
        init() {
            this.onChapterChange = () => this.select(chapterFromURL());
            window.addEventListener('hashchange', this.onChapterChange);
            this.$nextTick(() => {
                this.detachFilm = attachWalkthrough(this.$refs.film, {startAt: topics[this.active][1]});
            });
        },
        destroy() {
            window.removeEventListener('hashchange', this.onChapterChange);
            this.detachFilm?.();
        },
        start() {
            if (started) return;
            started = true;
            const film = this.$refs.film;
            if (this.active) film.currentTime = topics[this.active][1];
            if (!reducedMotion.matches && !navigator.connection?.saveData) this.play();
        },
        play() {
            this.$refs.film.play().catch(() => { /* Native controls stay available. */ });
        },
        select(index) {
            const film = this.$refs.film;
            this.active = index;
            history.replaceState(null, '', '#' + topics[index][0]);
            film.currentTime = topics[index][1];
            this.play();
            if (film.getBoundingClientRect().top < 0) {
                film.scrollIntoView({ block: 'start', behavior: reducedMotion.matches ? 'auto' : 'smooth' });
            }
        },
        follow() {
            const film = this.$refs.film;
            if (!started || film.seeking) return;
            const next = topics.findIndex(topic => topic[1] > film.currentTime);
            this.active = (next === -1 ? topics.length : next) - 1;
        },
        toggleAudio() {
            const film = this.$refs.film;
            film.muted = !film.muted;
            if (!film.muted && film.paused) this.play();
        }
    }));
});
