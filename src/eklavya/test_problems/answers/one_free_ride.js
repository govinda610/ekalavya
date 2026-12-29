function solution(n, roads) {
    const near = Array.from({ length: n }, () => []);
    for (const [a, b, cost] of roads) {
        near[a].push([b, cost]);
        near[b].push([a, cost]);
    }
    // Two states per town: voucher unused (0) or used (1).
    const best = Array.from({ length: n }, () => [Infinity, Infinity]);
    const heap = new MinHeap((a, b) => a[0] < b[0]);
    const offer = (cost, town, used) => {
        if (cost < best[town][used]) {
            best[town][used] = cost;
            heap.push([cost, town, used]);
        }
    };
    offer(0, 0, 0);
    while (heap.size) {
        const [cost, town, used] = heap.pop();
        if (cost > best[town][used]) continue;
        if (town === n - 1) return cost;
        for (const [next, price] of near[town]) {
            offer(cost + price, next, used);
            if (!used) offer(cost + Math.floor(price / 2), next, 1);
        }
    }
    return -1;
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
