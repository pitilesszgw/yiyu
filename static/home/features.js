document.addEventListener('alpine:init', () => {
    Alpine.data('tenantDemo', brands => {
        const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
        let visible = false;
        let timer;
        return {
            index: 0,
            get tenant() { return brands[this.index]; },
            init() {
                this.stopObserving = observeDemo(this.$refs.stage, active => {
                    visible = active;
                    this.restart();
                });
                this.onMotionChange = () => this.restart();
                reducedMotion.addEventListener('change', this.onMotionChange);
            },
            select(index) {
                this.index = index;
                this.restart();
            },
            restart() {
                clearInterval(timer);
                if (!visible || reducedMotion.matches || brands.length < 2) return;
                timer = setInterval(() => {
                    this.index = (this.index + 1) % brands.length;
                }, 3000);
            },
            destroy() {
                clearInterval(timer);
                this.stopObserving();
                reducedMotion.removeEventListener('change', this.onMotionChange);
            }
        };
    });

    // The chart, ranking and CSV share the same sample spend. Weekly buckets start on
    // the labelled date. The last week and last month include the shorter ranges.
    const days = [2680, 3400, 3050, 3920, 3540, 4790, 3480];
    const sum = values => values.reduce((total, value) => total + value, 0);
    const weeks = [18420, 21630, 19880, sum(days)];
    const months = [52410, 61840, 50600, 70310, 64220, 5900 + sum(weeks)];
    const accounts = [
        {platform: 'Meta Ads', logo: 'meta', id: 'ACT-10293', client: 0, owner: 0, share: 4, kind: 'open', ticket: 'WO-1023'},
        {platform: 'Google Ads', logo: 'google', id: 'ADS-8156', client: 1, owner: 1, share: 3, kind: 'topup', ticket: 'WO-1062'},
        {platform: 'TikTok Ads', logo: 'tiktok', id: 'ADV-7721', client: 2, owner: 0, share: 2, kind: 'limit', ticket: 'WO-1085'},
        {platform: 'Meta Ads', logo: 'meta', id: 'ACT-0721', client: 0, owner: 0, share: 1}
    ];

    Alpine.data('accountRequests', () => ({
        kind: 'open',
        stage: 0,
        get account() { return accounts.find(a => a.kind === this.kind); },
        get requestCopy() { return this.t[this.lang].featRequests[this.kind]; },
        get currentStage() { return this.requestCopy.steps[this.stage]; }
    }));

    Alpine.data('spendReport', () => ({
        period: 0,
        groupBy: 'platform',
        selectedPoint: null,
        get values() { return [days, weeks, months][this.period]; },
        get total() { return sum(this.values); },
        get points() {
            const values = this.values;
            const low = Math.min(...values);
            const range = Math.max(...values) - low;
            const month = new Intl.DateTimeFormat(this.lang, {month: 'short'});
            return values.map((value, i) => ({
                x: i * 100 / (values.length - 1),
                y: 85 - (value - low) * 72 / range,
                label: this.period === 2
                    ? month.format(new Date(2026, i, 1))
                    : '6/' + (this.period === 0 ? 24 + i : 3 + i * 7),
                value
            }));
        },
        get curve() {
            const points = this.points;
            return points.reduce((path, p, i) => {
                if (!i) return 'M0 ' + p.y;
                const last = points[i - 1];
                const mid = (last.x + p.x) / 2;
                return path + ' C' + mid + ' ' + last.y + ' ' + mid + ' ' + p.y + ' ' + p.x + ' ' + p.y;
            }, '');
        },
        money(value) { return '$' + value.toLocaleString('en-US'); },
        get ranking() {
            const copy = this.t[this.lang];
            const rows = new Map();
            for (const a of accounts) {
                const name = {
                    platform: a.platform,
                    account: a.platform + ' · ' + a.id,
                    client: copy.featClients[a.client],
                    owner: copy.featOwners[a.owner]
                }[this.groupBy];
                if (!rows.has(name)) rows.set(name, {name, logo: a.logo, value: 0});
                rows.get(name).value += this.total * a.share / 10;
            }
            return [...rows.values()].sort((a, b) => b.value - a.value);
        },
        exportReport() {
            const copy = this.t[this.lang];
            const headers = [copy.featBucket, copy.featPlatform, copy.featAccount, copy.featClient, copy.featSales, copy.featSpend + ' (USD)'];
            const rows = [headers];
            for (const [index, value] of this.values.entries()) {
                const month = this.period === 2 ? index + 1 : 6;
                const day = [24 + index, 3 + index * 7, 1][this.period];
                const date = ['2026', String(month).padStart(2, '0'), String(day).padStart(2, '0')].join('-');
                for (const a of accounts) {
                    rows.push([date, a.platform, a.id, copy.featClients[a.client], copy.featOwners[a.owner], value * a.share / 10]);
                }
            }
            const csv = rows.map(row => row.map(v => '"' + String(v).replaceAll('"', '""') + '"').join(',')).join('\r\n');
            const file = new Blob(['\uFEFF', csv], {type: 'text/csv;charset=utf-8'});
            const link = document.createElement('a');
            link.href = URL.createObjectURL(file);
            link.download = [copy.sample, copy.featSpend, [copy.featDayRange, copy.featWeekRange, copy.featMonthRange][this.period]].join('-') + '.csv';
            link.click();
            setTimeout(() => URL.revokeObjectURL(link.href), 1000);
        }
    }));
});
