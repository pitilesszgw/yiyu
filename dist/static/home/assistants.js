document.addEventListener('alpine:init', () => {
    Alpine.data('telegramAssistant', () => ({
        command: 0,
        visible: false,
        init() {
            this.stopObserving = observeDemo(this.$refs.chat, visible => { this.visible = visible; });
        },
        destroy() {
            this.stopObserving();
        }
    }));
});
