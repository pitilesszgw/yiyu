const clipFadeEnd = 0.29;

// Run the page's demos only while both the demo and the tab are visible.
function observeDemo(element, update) {
    let visible = false;
    const sync = () => update(visible && !document.hidden);
    const observer = new IntersectionObserver(([entry]) => {
        visible = entry.isIntersecting;
        sync();
    });
    observer.observe(element);
    document.addEventListener('visibilitychange', sync);
    return () => {
        observer.disconnect();
        document.removeEventListener('visibilitychange', sync);
    };
}

// Play all three clips together while visible. Hover only changes the card pose.
function setupPreviews(deck, movie, reducedMotion, language) {
    const videos = deck.querySelectorAll('.pass video');
    let onscreen = false;
    let faded = false;

    for (const video of videos) {
        video.muted = true;
        video.dataset.srcZh = video.src;
        video.dataset.posterZh = video.poster;
        video.addEventListener('playing', () => {
            if (!video.paused) video.classList.remove('is-idle');
        });
    }

    function sync() {
        const postersOnly = reducedMotion.matches || navigator.connection?.saveData;
        const enabled = onscreen && !faded && !movie.open && !document.hidden && !postersOnly;
        for (const video of videos) {
            if (!enabled) {
                // Keep the last frame and playhead intact across scrolls and modal opens.
                if (postersOnly) video.classList.add('is-idle');
                if (!video.paused) video.pause();
            } else if (video.paused) {
                video.play().catch(() => { /* Keep the poster if autoplay is blocked. */ });
            }
        }
    }

    function selectLanguage(lang) {
        const suffix = lang === 'en' ? 'En' : 'Zh';
        for (const video of videos) {
            video.classList.add('is-idle');
            video.poster = video.dataset['poster' + suffix];
            video.parentElement.style.backgroundImage = `url("${video.poster}")`;
            const src = video.dataset['src' + suffix];
            if (video.getAttribute('src') !== src && video.src !== src) {
                video.pause();
                video.src = src;
            }
        }
        sync();
    }
    selectLanguage(language);
    new IntersectionObserver(([entry]) => {
        onscreen = entry.isIntersecting;
        sync();
    }).observe(deck);
    document.addEventListener('visibilitychange', sync);
    reducedMotion.addEventListener('change', sync);
    navigator.connection?.addEventListener('change', sync);

    function setProgress(progress) {
        const folded = progress > 0.065;
        if (deck.inert !== folded) deck.inert = folded;
        // Pause only after the fade. A small gap avoids toggling on tiny scroll reversals.
        const hidden = progress >= (faded ? clipFadeEnd - 0.006 : clipFadeEnd);
        if (hidden === faded) return;
        faded = hidden;
        sync();
    }
    return {setProgress, sync, selectLanguage};
}

// Read untransformed centers only on setup and refresh. The fan and the
// overview fill the same stage, so these offsets share an origin.
function buildStory(story) {
    const deck = story.querySelector('.deck');
    const board = story.querySelector('.hub-board');
    const pose = property => (_, card) => parseFloat(getComputedStyle(card).getPropertyValue(property));
    const dy = () => board.offsetTop + board.offsetHeight / 2 - deck.offsetTop - deck.offsetHeight / 2;
    const scaleX = () => deck.offsetWidth / board.offsetWidth;
    const scaleY = () => deck.offsetHeight / board.offsetHeight;
    const expand = {duration: .34, ease: 'sine.inOut'};
    const motion = gsap.timeline({paused: true, defaults: {ease: 'none'}});

    // Fold the outer two passes into the center, then expand only the rim.
    // Videos and text are never scaled on a single axis.
    motion
        .to('.hero-copy', {yPercent: -34, autoAlpha: 0, duration: .22}, 0)
        .to('.tail', {yPercent: -9, scale: 1.09, autoAlpha: 0, duration: .405}, .015)
        .to('.pass .clip', {autoAlpha: 0, duration: clipFadeEnd - .075}, .075)
        .to('.pass .platform', {autoAlpha: 0, duration: .125}, .12)
        .fromTo('.merge-mark', {autoAlpha: 0}, {autoAlpha: 1, duration: .11}, .225)
        .fromTo(deck.querySelectorAll('.pass.spend, .pass.batch'), {
            x: 0, y: 0, xPercent: pose('--dx'), yPercent: pose('--dy'),
            rotation: pose('--tilt'), scale: pose('--size')
        }, {xPercent: 0, yPercent: 0, rotation: 0, scale: 1, duration: .41, ease: 'sine.inOut'}, 0)
        .to(deck, {y: dy, duration: .425, ease: 'power1.out'}, 0)
        .to(deck, {autoAlpha: 0, duration: .105}, .423)
        .fromTo('.overview', {autoAlpha: 0}, {autoAlpha: 1, duration: .11}, .398)
        .fromTo('.hub-surface', {scaleX, scaleY}, {scaleX: 1, scaleY: 1, ...expand}, .41)
        .fromTo('.hub-content', {scale: () => Math.min(scaleX(), scaleY())}, {scale: 1, ...expand}, .41)
        .fromTo('#overview-title', {autoAlpha: 0, y: 26}, {autoAlpha: 1, y: 0, duration: .17}, .405)
        .fromTo('.hub-content > *', {opacity: 0, y: 8},
            {opacity: 1, y: 0, stagger: .035, duration: .18, ease: 'power1.out'}, .45)
        .to({}, {duration: .25}, .75);
    return motion;
}

document.addEventListener('alpine:init', () => {
    Alpine.data('homepage', () => {
        let trigger;
        let focusTarget;
        let previewTimer;
        let previews;
        let movieFade;
        let detachFilm;
        const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');

        return {
            ...siteState(),
            videoKey: 'intro',

            init() {
                this.$nextTick(() => {
                    previews = setupPreviews(this.$refs.deck, this.$refs.movie, reducedMotion, this.lang);
                    this.$watch('lang', lang => previews.selectLanguage(lang));
                    if (!window.gsap || !window.ScrollTrigger) return;
                    gsap.registerPlugin(ScrollTrigger);
                    const media = gsap.matchMedia();
                    media.add({
                        desktop: '(prefers-reduced-motion: no-preference) and (min-width: 761px) and (min-height: 650px)',
                        mobile: '(prefers-reduced-motion: no-preference) and (max-width: 760px) and (min-height: 720px)'
                    }, () => {
                        const story = this.$refs.story;
                        const hero = story.querySelector('.hero');
                        const overview = story.querySelector('.overview');
                        story.classList.add('is-live');
                        const animation = buildStory(story);
                        const update = progress => {
                            previews.setProgress(progress);
                            if (hero.inert !== (progress >= .235)) hero.inert = progress >= .235;
                            if (overview.inert !== (progress < .70)) overview.inert = progress < .70;
                            if (focusTarget && progress >= .84) {
                                focusTarget.focus({preventScroll: true});
                                focusTarget = null;
                            }
                        };
                        animation.eventCallback('onUpdate', () => update(animation.progress()));
                        const follow = gsap.quickTo(animation, 'progress', {duration: 0.17, ease: 'power2.out'});
                        const stage = story.querySelector('.stage');
                        trigger = ScrollTrigger.create({
                            trigger: story, start: 'top top',
                            end: () => '+=' + (story.offsetHeight - stage.offsetHeight),
                            onUpdate: self => follow(self.progress, animation.progress()),
                            onRefresh: self => {
                                follow.tween.pause();
                                // Re-measure from the initial pose, never a half-folded deck.
                                animation.progress(0, true).invalidate().progress(self.progress, true);
                                update(animation.progress());
                            }
                        });
                        return () => {
                            trigger = focusTarget = null;
                            story.classList.remove('is-live');
                            hero.inert = overview.inert = false;
                            previews.setProgress(0);
                        };
                    });
                    // Keep a dashboard that was in view aligned when rotating a phone
                    // changes the story from a sticky scene to two ordinary sections.
                    const anchor = document.getElementById('product-intro');
                    let previousStop = anchor.offsetTop;
                    let portrait = matchMedia('(orientation: portrait)').matches;
                    window.addEventListener('resize', () => {
                        const upright = matchMedia('(orientation: portrait)').matches;
                        const wasAtStop = Math.abs(window.scrollY - previousStop) < 80;
                        if (upright !== portrait && wasAtStop) {
                            requestAnimationFrame(() => anchor.scrollIntoView({behavior: 'instant'}));
                        }
                        previousStop = anchor.offsetTop;
                        portrait = upright;
                    });
                    // Align deep links after the sticky track has its final height.
                    const followAnchor = () => {
                        const target = document.getElementById(location.hash.slice(1));
                        if (target && trigger) requestAnimationFrame(() => target.scrollIntoView());
                    };
                    if (document.readyState === 'complete') followAnchor();
                    else window.addEventListener('load', followAnchor, {once: true});
                });
            },
            previewVideo(event) {
                // Pointer movement shows intent. Scrolling or uncovering a stationary cursor does not.
                if (event.pointerType !== 'mouse' || event.buttons || previewTimer || reducedMotion.matches) return;
                const button = event.currentTarget;
                const y = window.scrollY;
                previewTimer = setTimeout(() => {
                    previewTimer = null;
                    if (!document.hidden && window.scrollY === y && button.matches(':hover')) {
                        // Let the dialog restore focus to this trigger, not a previously selected card.
                        button.focus({preventScroll: true});
                        this.playVideo('intro', true);
                    }
                }, 300);
            },
            cancelPreview() {
                clearTimeout(previewTimer);
                previewTimer = null;
            },
            playVideo(key = 'intro', preview = false) {
                this.cancelPreview();
                const {movie, player, story} = this.$refs;
                if (movie.open) return;
                const source = key === 'intro' ? player.dataset : story.querySelector(`.pass.${key} video`);
                this.videoKey = key;
                movie.style.setProperty('--poster', `url("${source.poster}")`);
                player.poster = source.poster;
                player.loop = key !== 'intro';
                player.muted = preview || player.loop;
                movie.showModal();
                previews.sync();
                if (!reducedMotion.matches) {
                    movieFade = movie.animate([
                        {opacity: 0, transform: 'scale(.97)'}, {opacity: 1, transform: 'none'}
                    ], {duration: 220, easing: 'ease-in-out'});
                }
                if (key === 'intro') {
                    detachFilm = attachWalkthrough(player, {autoplay: true});
                } else {
                    player.src = source.src;
                    player.play().catch(() => { /* Native playback controls remain available. */ });
                }
            },
            closeVideo() {
                const {movie, player} = this.$refs;
                player.pause();
                if (!movieFade || reducedMotion.matches) return movie.close();
                if (movieFade.playbackRate < 0) return;
                movieFade.onfinish = () => movie.close();
                movieFade.reverse();
            },
            videoClosed() {
                movieFade = null;
                const player = this.$refs.player;
                player.pause();
                detachFilm?.();
                detachFilm = null;
                // Stop buffering the full system walkthrough when a preview is dismissed.
                player.removeAttribute('src');
                player.load();
                previews.sync();
            },
            showAccounts() {
                const title = this.$refs.story.querySelector('#overview-title');
                document.getElementById('product-intro').scrollIntoView({
                    behavior: reducedMotion.matches ? 'instant' : 'smooth'
                });
                if (trigger) focusTarget = title;
                else title.focus({preventScroll: true});
            }
        };
    });
});
