function solution(text) {
    const out = [];
    let i = 0;
    while (i < text.length) {
        let j = i;
        while (j < text.length && text[j] === text[i]) j++;
        const length = j - i;
        out.push(length >= 3 ? text[i] + length : text.slice(i, j));
        i = j;
    }
    return out.join("");
}
