document.addEventListener('alpine:init', () => {
    Alpine.directive('api-network', (map, _, {cleanup}) => {
        const hub = map.querySelector('.api-center');
        const nodes = [...map.querySelectorAll('.api-logos li')];
        const lines = [...map.querySelectorAll('.api-lines g')];

        // CSS places the logo anchors. Measure only on layout changes, never on scroll.
        function connect() {
            const vertical = getComputedStyle(map).getPropertyValue('--vertical').trim() === '1';
            const cx = hub.offsetLeft, cy = hub.offsetTop;
            const halfWidth = hub.offsetWidth / 2, halfHeight = hub.offsetHeight / 2;
            const curves = nodes.map(node => {
                const x = node.offsetLeft, y = node.offsetTop;
                const sx = Math.sign(x - cx);
                const sy = Math.sign(y - cy);
                if (node.classList.contains('featured')) {
                    const edge = cx + sx * (halfWidth + 16);
                    if (!vertical) return `M${x},${y} H${edge}`;
                    return `M${x},${y} C${x},${cy} ${edge},${cy} ${edge - sx * 6},${cy}`;
                }
                // Keep the outer curves clear of the larger Meta and TikTok marks.
                const slot = Number(node.dataset.slot);
                if (vertical) {
                    const far = sy < 0 ? slot < 2 : slot >= 2;
                    const tx = cx + sx * halfWidth * (far ? .12 : .39);
                    const ty = cy + sy * (halfHeight + (far ? 18 : 12));
                    return `M${x},${y} C${tx},${y} ${tx},${y + (ty - y) * .38} ${tx},${ty}`;
                }
                const outer = slot === 0 || slot === 3;
                const tx = cx + sx * halfWidth * (outer ? 1.12 : .56);
                const ty = cy + sy * (halfHeight + (outer ? 6 : 20));
                if (outer) {
                    return `M${x},${y} C${x},${y + (ty - y) * .4} ${tx + (x - tx) * .42},${y + (ty - y) * .48} ${tx},${ty}`;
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
