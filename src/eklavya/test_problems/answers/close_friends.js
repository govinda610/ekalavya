function solution(homes, far) {
    const sorted = [...homes].sort((a, b) => a - b);
    let left = 0;
    let pairs = 0;
    for (let right = 0; right < sorted.length; right++) {
        while (sorted[right] - sorted[left] > far) left++;
        pairs += right - left;
    }
    return pairs;
}
