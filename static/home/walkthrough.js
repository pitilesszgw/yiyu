// Share the 1080p stream between the home dialog and the chapter player.
// Native HLS needs no library. Other browsers load the light build on demand.
function attachWalkthrough(video, {autoplay = false, startAt = 0} = {}) {
    const {src, fallback} = video.dataset;
    let stream;
    let disposed = false;

    function play() {
        video.play().catch(() => { /* The user can start playback with the controls. */ });
    }

    function detach() {
        if (disposed) return;
        disposed = true;
        video.removeEventListener('error', useFallback);
        stream?.destroy();
    }

    function useFallback() {
        if (disposed) return;
        const position = video.currentTime || startAt;
        const resume = video.readyState ? !video.paused : autoplay;
        detach();
        video.src = fallback;
        if (position) video.currentTime = position;
        if (resume) play();
    }

    if (video.canPlayType('application/vnd.apple.mpegurl')) {
        video.addEventListener('error', useFallback, {once: true});
        video.src = src;
        if (autoplay) play();
    } else {
        import('../vendor/hls.light.min.mjs').then(({default: Hls}) => {
            // The dialog may have closed or switched to a card during import.
            if (disposed) return;
            if (!Hls.isSupported()) return useFallback();
            stream = new Hls({
                startPosition: startAt,
                backBufferLength: 15,
                maxBufferLength: 12,
                maxMaxBufferLength: 18
            });
            stream.on(Hls.Events.ERROR, (_, error) => {
                if (error.fatal) useFallback();
            });
            stream.loadSource(src);
            stream.attachMedia(video);
            if (autoplay) play();
        }).catch(useFallback);
    }
    return detach;
}
