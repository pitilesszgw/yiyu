document.addEventListener('alpine:init', () => {
    Alpine.directive('api-network', (map, _, {cleanup}) => {
        const hub = map.querySelector('.api-center');
        const nodes = [...map.querySelectorAll('.api-logos li')];
        const upperCount = map.querySelectorAll('.api-logos .upper').length;
        const lines = [...map.querySelectorAll('.api-lines g')];

        // CSS places the logo anchors. Measure only on layout changes, never on scroll.
        function connect() {
            const vertical = getComputedStyle(map).getPropertyValue('--vertical').trim() === '1';
            const cx = map.clientWidth / 2, cy = map.clientHeight / 2;
            const halfWidth = hub.offsetWidth / 2, halfHeight = hub.offsetHeight / 2;
            const curves = nodes.map((node, index) => {
                const x = node.offsetLeft, y = node.offsetTop;
                // Use the slot for the horizontal direction so the middle logo
                // connects straight down even when its position rounds by half a pixel.
                const slot = Number(node.dataset.slot);
                const last = (index < upperCount ? upperCount : nodes.length - upperCount) - 1;
                const sx = vertical ? Math.sign(x - cx) : Math.sign(slot - last / 2);
                const sy = Math.sign(y - cy);
                const rank = Math.min(slot, last - slot);
                const tx = cx + sx * halfWidth * (vertical ? [.09, .31, .53] : [1.18, 1.03, .64])[rank];
                const ty = cy + sy * halfHeight * (vertical ? [1.96, 1.65, 1.26] : [.19, 1.1, 1.83])[rank];
                if (vertical) {
                    return `M${x},${y} C${tx},${y} ${tx},${y + (ty - y) * .38} ${tx},${ty}`;
                }
                return `M${x},${y} C${x},${y + (ty - y) * .65} ${tx + (x - tx) * .48},${ty} ${tx},${ty}`;
            });
            curves.forEach((curve, i) => lines[i].querySelector('path').setAttribute('d', curve));
        }

        // Reveal a route once its own logo reaches the viewport. A single
        // section-level trigger would finish early on a tall phone layout.
        const arrivals = new IntersectionObserver(entries => {
            for (const entry of entries) {
                if (!entry.isIntersecting) continue;
                const node = entry.target.parentElement;
                node.classList.add('has-arrived');
                lines[nodes.indexOf(node)].classList.add('has-arrived');
                arrivals.unobserve(entry.target);
            }
        });

        // A tap or keyboard activation keeps the route lit after the pointer leaves.
        let pinned;
        function light(index) {
            nodes.forEach((node, i) => {
                node.classList.toggle('is-lit', index === i);
                lines[i].classList.toggle('is-lit', index === i);
            });
        }
        function pin(index) {
            pinned = index;
            nodes.forEach((node, i) => node.querySelector('button').setAttribute('aria-pressed', String(i === pinned)));
            light(pinned);
        }
        nodes.forEach((node, index) => {
            const button = node.querySelector('button');
            arrivals.observe(button);
            button.addEventListener('pointerenter', e => {
                if (e.pointerType !== 'touch') light(index);
            });
            button.addEventListener('pointerleave', () => light(pinned));
            button.addEventListener('focus', () => light(index));
            button.addEventListener('blur', () => light(pinned));
            button.addEventListener('click', () => pin(index === pinned ? undefined : index));
        });
        map.addEventListener('keydown', e => { if (e.key === 'Escape') pin(); });
        const observer = new ResizeObserver(connect);
        observer.observe(map);
        observer.observe(hub);
        cleanup(() => {
            observer.disconnect();
            arrivals.disconnect();
        });
    });
});
