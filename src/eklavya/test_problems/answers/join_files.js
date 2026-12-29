function solution(sizes) {
    const heap = new MinHeap((a, b) => a < b);
    for (const size of sizes) heap.push(size);
    let total = 0;
    while (heap.size > 1) {
        const joined = heap.pop() + heap.pop();
        total += joined;
        heap.push(joined);
    }
    return total;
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
