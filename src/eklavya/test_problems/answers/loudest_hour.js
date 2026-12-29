function solution(levels, k) {
    const queue = []; // indices with falling levels; queue[head] is the loudest
    let head = 0;
    const out = [];
    for (let i = 0; i < levels.length; i++) {
        while (queue.length > head && levels[queue[queue.length - 1]] <= levels[i]) queue.pop();
        queue.push(i);
        if (queue[head] === i - k) head++;
        if (i >= k - 1) out.push(levels[queue[head]]);
    }
    return out;
}
