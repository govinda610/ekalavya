function solution(needs, tills) {
    // Entries are [free at, till number].
    const heap = new MinHeap((a, b) => a[0] < b[0] || (a[0] === b[0] && a[1] < b[1]));
    for (let till = 0; till < tills; till++) heap.push([0, till]);
    const work = new Array(tills).fill(0);
    for (const need of needs) {
        const [freeAt, till] = heap.pop();
        work[till] += need;
        heap.push([freeAt + need, till]);
    }
    return work;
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
