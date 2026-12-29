function solution(weights, trips) {
    const tripsNeeded = (capacity) => {
        let count = 1;
        let load = 0;
        for (const w of weights) {
            if (load + w > capacity) {
                count++;
                load = 0;
            }
            load += w;
        }
        return count;
    };
    let low = 0;
    let high = 0;
    for (const w of weights) {
        low = Math.max(low, w);
        high += w;
    }
    while (low < high) {
        const mid = Math.floor((low + high) / 2);
        if (tripsNeeded(mid) <= trips) high = mid;
        else low = mid + 1;
    }
    return low;
}
