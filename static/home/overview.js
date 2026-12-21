// The demo is entirely local. Keep the rows out of Alpine's reactive state and
// only render the current page, even when searching across all accounts.
document.addEventListener('alpine:init', () => {
    const number = new Intl.NumberFormat('en-US');
    const networks = [
        {name: 'Meta', prefix: 'ACT', start: 10293, spend: 124800, balance: 65800},
        {name: 'Google', prefix: 'ADS', start: 8156, spend: 83200, balance: 3200},
        {name: 'TikTok', prefix: 'ADV', start: 7721, spend: 62500, balance: 36800}
    ];
    const pageSize = 3;

    function demoAccounts() {
        const accountCount = 12860;
        const pendingTickets = 120;
        const ticketRows = new Set(Array.from({length: pendingTickets},
            (_, i) => 1 + Math.floor(i * accountCount / pendingTickets)));
        const rows = Array.from({length: accountCount}, (_, i) => {
            const network = networks[i % networks.length];
            const id = network.prefix + '-' + (network.start + Math.floor(i / networks.length));
            return {
                id, network: network.name, ticket: ticketRows.has(i),
                spend: i < 3 ? network.spend : (i * 37 % 179) + 18,
                balance: i < 3 ? network.balance : (i * 67 % 461) + 64
            };
        });
        // Apportion the remaining totals by weight, rounding cumulative amounts
        // so paginated results and filtered summaries always reconcile to the dollar.
        for (const [field, total] of [['spend', 1284600], ['balance', 3568200]]) {
            const rest = rows.slice(3);
            const budget = total - networks.reduce((sum, n) => sum + n[field], 0);
            const weight = rest.reduce((sum, row) => sum + row[field], 0);
            let cumulative = 0, allocated = 0;
            for (const row of rest) {
                cumulative += row[field];
                const target = Math.round(budget * cumulative / weight);
                row[field] = target - allocated;
                allocated = target;
            }
        }
        return rows;
    }

    const accounts = demoAccounts();
    function withTrend(row) {
        const spend = row.spend;
        const series = Array.from({length: 6}, (_, day) =>
            Math.round(spend * (.65 + .24 * Math.sin(day * 2 + row.balance) + .045 * day)));
        series.push(spend);
        const max = Math.max(...series);
        const points = series.map((n, i) => (i * 18) + ',' + (33 - n / max * 30)).join(' ');
        return {...row, series, points, max, low: row.balance < spend * .4};
    }

    Alpine.data('accountHub', () => {
        let matches = accounts;
        return {
            platform: '', query: '', page: 0, rows: [], metrics: [], selected: null,
            count: accounts.length, range: '',
            format: n => number.format(n),
            init() { this.filter(); },
            filter(platform = this.platform) {
                this.platform = platform;
                const term = this.query.trim().toLowerCase();
                matches = accounts.filter(row => (!platform || row.network === platform)
                    && (!term || (row.network + ' ' + row.id).toLowerCase().includes(term)));
                this.count = matches.length;
                const sum = key => number.format(matches.reduce((total, row) => total + row[key], 0));
                this.metrics = [number.format(matches.length), '$' + sum('spend'), '$' + sum('balance'), sum('ticket')];
                this.showPage(0);
            },
            showPage(page) {
                this.selected = null;
                this.page = page;
                const start = page * pageSize;
                this.rows = matches.slice(start, start + pageSize).map(withTrend);
                this.range = matches.length ? number.format(start + 1) + '–' + number.format(start + this.rows.length)
                    + ' / ' + number.format(matches.length) : '0 / 0';
            },
            get atEnd() { return (this.page + 1) * pageSize >= this.count; },
            toggleTrend(row) {
                const id = this.selected?.id;
                this.selected = row;
                this.$nextTick(() => {
                    const target = row ? this.$refs.back : this.$root.querySelector('[data-account="' + id + '"]');
                    target?.focus({preventScroll: true});
                });
            }
        };
    });
});
