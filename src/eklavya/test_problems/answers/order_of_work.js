function solution(n, rules) {
    const after = Array.from({ length: n }, () => []);
    const waits = new Array(n).fill(0);
    for (const [a, b] of rules) {
        after[a].push(b);
        waits[b]++;
    }
    const ready = new MinHeap((a, b) => a < b);
    for (let job = 0; job < n; job++) {
        if (waits[job] === 0) ready.push(job);
    }
    const order = [];
    while (ready.size) {
        const job = ready.pop();
        order.push(job);
        for (const next of after[job]) {
            if (--waits[next] === 0) ready.push(next);
        }
    }
    return order.length === n ? order : [];
}

class MinHeap {
    constructor(less) {
        this.items = [];
        this.less = less;
    }

    get size() {
        return this.items.length;
    }

    push(item) {
        const items = this.items;
        let i = items.length;
        while (i > 0) {
            const parent = (i - 1) >> 1;
            if (!this.less(item, items[parent])) break;
            items[i] = items[parent];
            i = parent;
        }
        items[i] = item;
    }

    pop() {
        const items = this.items;
        const top = items[0];
        const last = items.pop();
        if (items.length) {
            // Sift the last item down from the root.
            let i = 0;
            while (2 * i + 1 < items.length) {
                let child = 2 * i + 1;
                if (child + 1 < items.length && this.less(items[child + 1], items[child])) child++;
                if (!this.less(items[child], last)) break;
                items[i] = items[child];
                i = child;
            }
            items[i] = last;
        }
        return top;
    }
}
