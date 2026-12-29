function solution(a, b) {
    const out = [];
    let i = 0, j = 0;
    while (i < a.length && j < b.length) {
        if (a[i] < b[j]) {
            out.push(a[i]);
            i++;
        } else if (a[i] > b[j]) {
            out.push(b[j]);
            j++;
        } else {
            i++;
            j++;
        }
    }
    return out;
}
