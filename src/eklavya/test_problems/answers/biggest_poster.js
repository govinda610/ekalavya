function solution(heights) {
    const stack = []; // [leftmost start, height], heights rising
    let best = 0;
    for (let i = 0; i <= heights.length; i++) {
        const height = i < heights.length ? heights[i] : -1;
        let start = i;
        while (stack.length && stack[stack.length - 1][1] >= height) {
            const [left, tall] = stack.pop();
            best = Math.max(best, tall * (i - left));
            start = left;
        }
        stack.push([start, height]);
    }
    return best;
}
